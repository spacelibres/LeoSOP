"""Track differential phase on a single array. No absolute phase or integer claims."""
import argparse
from contextlib import ExitStack, nullcontext
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from starloc import FS, HANN, N, fetch, groups, tracks
from starloc_iq import read_at, source
from starloc_phase import MAX_DISAGREEMENT, PAIRS


def project(samples, hz):
    """Matched complex amplitudes, with the same taper and a +40 bin control."""
    if (samples.shape != (3, N) or not np.isfinite(samples).all()
            or not np.isfinite(hz) or max(abs(hz), abs(hz+40*FS/N)) >= FS/2):
        raise ValueError("Invalid array samples or tone")
    # Factor the complex exponential into 175 x 160 elements to limit trig calls.
    step = (-2j*np.pi/FS)*np.array([hz, hz+40*FS/N])[:, None]
    a = np.exp(step*(160*np.arange(N//160)))
    b = np.exp(step*np.arange(160))
    weights = (a[:, :, None]*b[:, None, :]).reshape(2, N)*HANN
    return weights @ samples.T


class DifferentialTrack:
    """One stream of non-overlapping simultaneous three-channel windows."""

    def __init__(self, step=N):
        if type(step) is not int or step <= 0:
            raise ValueError("Invalid sampling interval")
        self.step = step
        self.previous = None
        self.count = self.strong = self.links = self.arcs = self.longest = 0
        self.start = self.end = None

    def push(self, tick, identity, z, other):
        if (type(tick) is not int or tick < 0 or not isinstance(identity, tuple) or len(identity) != 3
                or not all(isinstance(v, str) and v.strip() for v in identity)
                or z.shape != (3,) or other.shape != (3,)
                or not np.isfinite([z, other]).all()):
            raise ValueError("Invalid time, station/satellite/beam key or amplitudes")
        prior = self.previous
        if prior and tick < prior[0]+self.step:
            raise ValueError("Repeated, reversed or overlapping sample")
        self.count += 1
        if not np.all(abs(z) > abs(other)):
            self.previous = (tick, identity, None, None, 0)
            return None
        self.strong += 1
        unit = z/abs(z)
        cross = np.array([unit[j]*unit[i].conjugate() for i, j in PAIRS])
        phase = np.angle(cross)/(2*np.pi)
        length = 1
        if prior and tick == prior[0]+self.step and identity == prior[1] and prior[2] is not None:
            delta = np.angle(cross*prior[2].conj())/(2*np.pi)
            if np.max(abs(delta)) <= MAX_DISAGREEMENT:
                phase = prior[3]+delta
                length += prior[4]
                self.links += 1
        if length == 1:
            self.arcs += 1
        elif length > self.longest:
            self.longest = length
            self.start = tick-(length-1)*self.step
            self.end = tick
        self.previous = tick, identity, cross, phase, length
        return dict(arc=self.arcs, length=length, differential_cycles=phase.tolist())

    def stats(self):
        return dict(windows=self.count, above=self.strong, linked_pairs=self.links,
                    arcs=self.arcs, longest_linked_windows=self.longest,
                    first_center=self.start, last_center=self.end)


def nonoverlap(ticks, frequencies):
    end, last = 0, -1
    for t, f in zip(ticks, frequencies, strict=True):
        if not isinstance(t, (int, np.integer)) or t <= last or t < N//2 or not np.isfinite(f):
            raise ValueError("Invalid track order, time or frequency")
        last = int(t)
        if last >= end:
            yield last, float(f)
            end = last+N


def replay(root, stream=None):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    digest, verified, records, inputs = sha256(), set(), [], {}
    for case, rows, _ in groups(manifest):
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        data = tracks(root, session)
        with ExitStack() as stack:
            channels = [stack.enter_context(source(root, row, archive, verified)) for row in rows]
            if any(c[0] is None for c in channels):
                raise ValueError("Three completed channels required for "+case)
            inputs[case] = [c[2] for c in channels]
            for label, (ticks, freq) in sorted(data.items()):
                # Same-label continuity is only a proxy in this recording.
                key = (case, label, "unidentified")
                signal, control = DifferentialTrack(), DifferentialTrack()
                for tick, hz in nonoverlap(ticks, freq):
                    digest.update(json.dumps([key, tick, hz]).encode()+b"\n")
                    raw = [read_at(f, tick, offset) for f, offset, _ in channels]
                    for buf in raw:
                        digest.update(buf)
                    z, q = project(np.stack([np.frombuffer(b, "<c8") for b in raw]), hz)
                    event = signal.push(tick, key, z, q)
                    control.push(tick, key, q, z)
                    if stream is not None:
                        stream.write(json.dumps(dict(observation=case, satellite_label=label,
                                                     beam=None, tick=tick, hz=hz, phase=event),
                                                allow_nan=False)+"\n")
                records.append(dict(observation=case, label=label, available=len(ticks),
                                    signal=signal.stats(), control=control.stats()))
        print(case, len(data), flush=True)
    summary = {}
    for panel in ("signal", "control"):
        totals = {k: sum(r[panel][k] for r in records) for k in ("windows", "above", "linked_pairs", "arcs")}
        longest = max(r[panel]["longest_linked_windows"] for r in records)
        summary[panel] = dict(**totals, longest_linked_windows=longest, longest_ms=1000*N*longest/FS)
    return dict(channels=inputs, available=sum(r["available"] for r in records), tracks=len(records),
                identified_beams=False, hardware_lock_verified=False, absolute_cycles=False,
                threshold_cycles=MAX_DISAGREEMENT, pairs=PAIRS, samples_per_window=N, sample_rate_hz=FS,
                ordered_inputs_sha256=digest.hexdigest(), summary=summary, records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--series", type=Path)
    args = parser.parse_args()
    with args.series.open("w", encoding="utf8") if args.series else nullcontext() as output:
        report = replay(args.root, output)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
