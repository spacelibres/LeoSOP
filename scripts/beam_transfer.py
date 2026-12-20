"""Independent satellite receiver -> frame timestamp transfer in the network anchor datum."""
from collections import Counter
from hashlib import sha256
import json

import numpy as np
from scipy.linalg import solve_triangular
from scipy.stats import chi2, norm

from arc_orbit import C
from waveform import SIZE

M_PER_PS = C*1.e-12


def load_transfer(folder, spec):
    raw = (folder/spec["path"]).read_bytes()
    if sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("Changed clock transfer evidence")
    return json.loads(raw)


def bind_events(document, plan, devices, series):
    """Reject records that cannot be attached to the independent burst schedule."""
    if (document["source_id"] in devices or document["comparator_id"] in devices
            or not all(k in plan for k in ("pps_files", "burst_file"))):
        raise ValueError("Need separate transfer, PPS and burst assignment equipment")
    mapping = {r["burst_id"]: r for r in plan["burst_schedule"]["events"]}
    for tick in document["samples"]:
        row = mapping.get(tick["burst_id"])
        if (row is None or type(row.get("tx_gps_ns")) is not int
                or any(row[k] != tick[k] for k in ("satellite", "beam", "tx_gps_ns"))):
            raise ValueError("Unmatched transmitted burst")
        for site in row["stations"]:
            packet = series[site][row["gps_ns"]]
            clip, = [c for c in packet.get("waveforms", []) if c["burst_id"] == tick["burst_id"]]
            # A coarse causal check only. The waveform window brackets the wavefront.
            rate = packet["sample_rate_hz"]
            delay = (clip["start_pps_gps_ns"]-tick["tx_gps_ns"])*rate+clip["start_sample_since_pps"]*10**9
            if delay+SIZE*10**9 <= 0 or delay >= 50000000*rate:
                raise ValueError("Burst outside light-time window")


class Transfer:
    """Map two measurements per burst to the same affine clock used for code TOA."""

    def __init__(self, document, net):
        names = document["source_id"], document["comparator_id"]
        forbidden = set(net.refs) | {net.test}
        if net.radial:
            forbidden.add(net.radial.source)
        if (any(not isinstance(s, str) or not s.strip() or s in forbidden for s in names)
                or names[0] == names[1] or document["anchor"] != net.anchor
                or document["time_scale"] != "GPS" or document["observable"] != "frame_clock"):
            raise ValueError("Clock datum, independence or time-scale mismatch")
        self.source, self.comparator = names
        samples = document["samples"]
        n = len(samples)
        self.h = np.zeros((n, net.size))
        self.values = np.empty(n)
        self.labels = []
        events, seen = set(), set()
        for j, tick in enumerate(samples):
            beam = tick["satellite"], tick["beam"]
            time, event = tick["tx_gps_ns"], tick["burst_id"]
            if (beam not in net.beams or type(time) is not int or not net.origin <= time <= net.times[-1]
                    or (beam, time) in seen or not isinstance(event, str) or not event.strip() or event in events):
                raise ValueError("Unknown beam, repeated event or unsupported transmit epoch")
            seen.add((beam, time))
            events.add(event)
            ticks = [tick.get(k) for k in ("receiver_minus_anchor_ps", "frame_minus_receiver_ps",
                                           "comparator_bias_ps")]
            if any(type(v) is not int or abs(v) >= 10**12 for v in ticks):
                raise ValueError("Need bounded signed picoseconds from both paths")
            self.labels.append(beam)
            self.values[j] = (ticks[0]+ticks[1]-ticks[2])*M_PER_PS
            self.h[j, net.beams[beam]] = [1., (time-net.origin)*1.e-9]
        if not n or min(Counter(self.labels).values()) < 2:
            raise ValueError("Need two distinct transmitter measurements per tied beam")
        raw = np.asarray(document["joint_covariance_ps2"], dtype=float)
        if (raw.shape != (2*n, 2*n) or not np.isfinite(raw).all()
                or not np.allclose(raw, raw.T, rtol=1.e-11, atol=0.) or np.any(np.diag(raw) <= 0.)
                or np.linalg.eigvalsh(raw)[0] < -1.e-10*np.max(np.diag(raw))):
            raise ValueError("Invalid joint receiver and comparator covariance")
        # Interleaved [RX, corrected TX-RX] uncertainties may share a counter.
        self.noise = raw.reshape(n, 2, n, 2).sum(axis=(1, 3))*M_PER_PS**2
        try:
            self.root = np.linalg.cholesky(self.noise)
        except np.linalg.LinAlgError as exc:
            raise ValueError("Degenerate frame-clock covariance") from exc
        self.design = solve_triangular(self.root, self.h, lower=True)
        self.z = solve_triangular(self.root, self.values, lower=True)

    def modes(self):
        for sv in sorted({s for s, _ in self.labels}):
            yield "satellite", sv, np.array([s == sv for s, _ in self.labels], dtype=float)
        for beam in sorted(set(self.labels)):
            yield "beam", list(beam), np.array([k == beam for k in self.labels], dtype=float)

    def response(self, cov):
        for kind, key, v in self.modes():
            yield kind, key, cov @ self.design.T @ solve_triangular(self.root, v, lower=True)

    def compare(self, state, cov):
        """Predict all transfer measurements before using any in the adjustment."""
        root = np.linalg.cholesky(self.noise+self.h @ cov @ self.h.T)
        residual = solve_triangular(root, self.values-self.h@state, lower=True)
        directions = list(self.modes())
        threshold = float(norm.isf(.001/(4*len(directions))))
        rows = []
        for kind, key, v in directions:
            u = solve_triangular(root, v, lower=True)
            sigma = float(1./np.linalg.norm(u))
            z = float((u @ residual)*sigma)
            rows.append(dict(kind=kind, key=key, z=z, estimated_bias_m=z*sigma, sigma_m=sigma))
        stat = float(residual@residual)
        passed = stat <= chi2.ppf(.9995, len(residual)) and all(abs(r["z"]) <= threshold for r in rows)
        return dict(source_id=self.source, comparator_id=self.comparator, physically_verified=False,
                    samples=len(residual), passed=bool(passed), prefit_chi2=stat,
                    z_threshold=threshold, modes=rows)
