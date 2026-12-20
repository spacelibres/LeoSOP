"""External geocentric radii, with joint covariance, for the short-arc adjustment."""
from hashlib import sha256
import json

import numpy as np
from scipy.linalg import solve_triangular

from arc_orbit import ecef_state


def read(folder, item):
    raw = (folder/item["path"]).read_bytes()
    if sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Changed external radius file")
    return json.loads(raw)


class Radial:
    def __init__(self, data, net):
        self.source = data["source_id"]
        if (not isinstance(self.source, str) or not self.source.strip()
                or self.source in set(net.refs) | {net.test}
                or data["time_scale"] != "GPS" or data["quantity"] != "geocentric_radius_m"):
            raise ValueError("Invalid external radius source, time scale or quantity")
        seen, rows = set(), []
        for item in data["samples"]:
            sv, t, value = item["satellite"], item["gps_ns"], item["radius_m"]
            if (sv not in net.orbits or type(t) is not int or not net.origin <= t <= net.times[-1]
                    or (sv, t) in seen or type(value) not in (int, float) or not 6.37e6 < value < 9.e6):
                raise ValueError("Invalid, duplicate or unsupported LEO radius")
            seen.add((sv, t))
            rows.append((sv, (t-net.origin)*1.e-9, value, net.orbits[sv]))
        self.rows = rows
        n = len(rows)
        self.size = net.size
        cov = np.asarray(data["covariance_m2"], dtype=float)
        if (not n or cov.shape != (n, n) or not np.isfinite(cov).all()
                or not np.allclose(cov, cov.T, rtol=1.e-12, atol=0)):
            raise ValueError("Require joint radius covariance aligned with samples")
        try:
            self.root = np.linalg.cholesky(cov)
        except np.linalg.LinAlgError as e:
            raise ValueError("Radius covariance must be positive definite") from e

    def linearize(self, paths):
        # Only the orbital state columns have nonzero partials. Whiten all
        # rows together so a shared product bias cannot be averaged away.
        a = np.zeros((len(self.rows), self.size+1))
        for j, (sv, dt, observed, sl) in enumerate(self.rows):
            state, phi = ecef_state(paths[sv], dt)
            p = state[:3]
            radius = np.linalg.norm(p)
            a[j, 0] = observed-radius
            a[j, 1+sl.start:1+sl.stop] = (p/radius)@phi[:3]
        white = solve_triangular(self.root, a, lower=True)
        return white[:, 0], white[:, 1:]

    def response(self, paths, cov):
        _, design = self.linearize(paths)
        sats = sorted({r[0] for r in self.rows})
        # Each column perturbs every external radius for one satellite by
        # one metre. Keep correlations across satellites and observation times.
        selector = np.array([[r[0] == s for s in sats] for r in self.rows], dtype=float)
        gains = cov @ design.T @ solve_triangular(self.root, selector, lower=True)
        return sats, gains

    def report(self, paths, cov, net):
        residual, _ = self.linearize(paths)
        sats, gains = self.response(paths, cov)
        response = []
        for (sv, beam), sl in net.beams.items():
            for t in net.times:
                if any(r["gps_ns"] == t and r["satellite"] == sv and r["beam"] == beam for r in net.cal):
                    h = np.array([1., (t-net.origin)*1.e-9])
                    response.append(dict(satellite=sv, beam=beam, gps_ns=t,
                                         clock_m_per_m=(h@gains[sl]).tolist()))
        return dict(source_id=self.source, samples=len(self.rows), satellites=sats,
                    coherent_shift_response=response,
                    weighted_residual_sq=float(residual@residual),
                    physical_independence_verified=False)
