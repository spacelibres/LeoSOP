"""Conditional replay of the public StarAngle AE data, doi:10.5281/zenodo.13881520.

The authors used known station coordinates to label detected chirp tracks.
This is an association-assisted benchmark, never blind position validation.
Requires Python >=3.11, numpy, scipy, sgp4. No MATLAB code is executed.
"""
import argparse
import hashlib
import io
import json
import math
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.optimize import least_squares
from sgp4.api import Satrec, jday
from sgp4.propagation import gstime

C = 299792458.
FC = 11.950e9
FS = 2000000
OMEGA = 7.292115e-5
ZIP_MD5 = "2cffe46e4a5ed19a194d9135677a0b38"
SUFFIX = "_foundbeacons.mat"


def ecef(lat, lon):
    """WGS-84, fixed zero ellipsoidal height. Angles in radians."""
    e2 = 6.6943799901413165e-3
    n = 6378137. / math.sqrt(1 - e2 * math.sin(lat)**2)
    return np.array([n*math.cos(lat)*math.cos(lon), n*math.cos(lat)*math.sin(lon),
                     n*(1-e2)*math.sin(lat)])


def elements(data):
    lines = data.decode("ascii").splitlines()
    result = {}
    for a, b in zip(lines, lines[1:]):
        if a.startswith("1 ") and b.startswith("2 "):
            sat = Satrec.twoline2rv(a, b)
            result[sat.satnum] = sat
    return result


def geometry(sat, time, seconds):
    """TEME to rotating Earth with GMST. UTC approximates UT1, no polar motion."""
    day, frac = jday(time.year, time.month, time.day, time.hour, time.minute, time.second)
    f = frac + seconds / 86400.
    status, pos, vel = sat.sgp4_array(np.full(len(f), day), f)
    if np.any(status):
        raise ValueError("SGP4 error")
    theta = np.array([gstime(day+t) for t in f])
    c, s = np.cos(theta), np.sin(theta)

    def rotate(v):
        return np.column_stack((c*v[:, 0]+s*v[:, 1], -s*v[:, 0]+c*v[:, 1], v[:, 2]))*1000.

    p = rotate(pos)
    v = rotate(vel) - np.cross([0., 0., OMEGA], p)
    return p, v


def observed(tracks):
    # Only author-associated catalog numbers, one-second bin and measured
    # Doppler rate. Never use cal_pos, cal_dechirp, calmatchtimeshiftval or site.
    bins = defaultdict(list)
    for track in tracks:
        sat = int(track["tle"]["SatelliteCatalogNumber"])
        for row in np.atleast_2d(track["info"]):
            second = int(row[0])-1
            if not (0 <= second < 40 and row[0] == second+1 and np.isfinite(row[2])):
                raise ValueError("Invalid chirp record")
            bins[second, sat].append(row)
    # Do not count two detections of the same ID as two satellites.
    return {k: v[0] for k, v in bins.items() if len(v) == 1}, sum(len(v) for v in bins.values() if len(v) > 1)


def solve(eph, time, rows):
    """Fit a static surface point, common time shift and common frequency slope."""
    keys = sorted(rows)
    rates = np.array([rows[k][2] for k in keys])
    # Precompute orbital positions at 1 s intervals around each epoch.
    # Local cubic interpolation avoids rerunning SGP4 at each iteration.
    from scipy.interpolate import CubicHermiteSpline
    grid = np.arange(-4., 45.)
    ids = sorted({i for _, i in keys})
    paths = []
    for i in ids:
        p, v = geometry(eph[i], time, grid)
        paths.append(CubicHermiteSpline(grid, p, v))
    secs = np.array([t for t, _ in keys])
    ids_idx = np.array([ids.index(i) for _, i in keys])
    mid = np.mean([path(20.) for path in paths], axis=0)
    origin = [math.atan2(mid[2], math.hypot(*mid[:2])), math.atan2(mid[1], mid[0])]

    def residual(x):
        site = ecef(x[0], x[1])
        epochs = np.arange(41.) + x[2]
        p = np.array([path(epochs) for path in paths])
        v = np.array([path(epochs, 1) for path in paths])
        delta = p-site
        fd = -FC/C * np.sum(delta*v, axis=2)/np.linalg.norm(delta, axis=2)
        return np.diff(fd, axis=1)[ids_idx, secs] + x[3] - rates

    fit = least_squares(residual, [*origin, 0., 0.], bounds=([-np.pi/2, -np.inf, -3., -np.inf],
                        [np.pi/2, np.inf, 3., np.inf]), loss="soft_l1", f_scale=10.,
                        x_scale=[.01, .01, 1., 10.], max_nfev=200)
    if not fit.success or np.linalg.matrix_rank(fit.jac) < 4:
        return None
    return fit.x, float(np.sqrt(np.mean(fit.fun**2)))


def verify_windows(z, stem, rows, seconds):
    """Check every labelled peak in selected seconds directly on antenna 1 IQ."""
    count = exact = 0
    with z.open(stem + "_ant1") as stream:
        t2 = (np.arange(FS)/FS)**2
        for sec in sorted(seconds):
            stream.seek(sec * 4 * FS)
            raw = stream.read(4 * FS)
            if len(raw) != 4*FS:
                raise ValueError("Truncated antenna recording")
            iq = np.frombuffer(raw, dtype="<i2").astype(np.float32).view(np.complex64)
            for (k, _), row in rows.items():
                if k != sec:
                    continue
                # MATLAB uses one-based FFT bin numbers. The complex
                # projection is the exact DFT at the released peak bin.
                bin_no = int(row[5])-1
                if not (0 <= bin_no < FS and row[6] > 0):
                    raise ValueError("Invalid peak label")
                tone = np.exp(-1j*np.pi*(row[2]*t2+2*(bin_no/FS)*np.arange(FS)))
                peak = abs(np.sum(iq*tone))
                exact += int(math.isclose(peak, float(row[6]), rel_tol=1e-6))
                count += 1
    return dict(checked=count, matched=exact)


def replay(z, name, verify):
    stem = name[:-len(SUFFIX)]
    mat = loadmat(io.BytesIO(z.read(name)), simplify_cells=True)
    tracks = mat["SAT"]
    rows, ambiguous = observed(tracks)
    times = Counter(t for t, _ in rows)
    multi = {t for t, n in times.items() if n >= 4}
    record = dict(capture=stem.split("/", 1)[1], tracks=len(tracks), usable=len(rows),
                  ambiguous=ambiguous, distinct_ids=len({i for _, i in rows}),
                  windows_by_satellites=dict(sorted(Counter(times.values()).items())),
                  multi_seconds=sorted(multi))
    if verify:
        record["iq"] = verify_windows(z, stem, rows, multi or {max(times, key=times.get)})
    cfg = z.read(stem+".cfg").decode().splitlines()
    time = datetime.strptime(cfg[0], "%d-%b-%Y %H:%M:%S")
    fit = solve(elements(z.read(stem+".tle")), time, rows)
    if fit is None:
        record["fit"] = None
    else:
        x, rms = fit
        # Read station coordinates for scoring only. Labels themselves have
        # already been conditioned on these coordinates by the publisher.
        reference = ecef(*np.radians([float(cfg[2]), float(cfg[3])]))
        record["fit"] = dict(surface_chord_error_m=float(np.linalg.norm(ecef(*x[:2])-reference)),
                             shift_s=float(x[2]), shift_at_bound=bool(abs(x[2])>2.9999),
                             common_hz_s=float(x[3]), rms_hz_s=rms)
    return record


def summarize(records):
    scores = sorted(r["fit"]["surface_chord_error_m"] for r in records if r["fit"])
    return dict(attempts=len(records), converged=len(scores),
                within_1cm=sum(e <= .01 for e in scores),
                time_at_bound=sum(r["fit"]["shift_at_bound"] for r in records if r["fit"]),
                median_m=float(np.median(scores)) if scores else None,
                p95_m=scores[math.ceil(.95*len(scores))-1] if scores else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, default=Path("data/field/starangle/own_starlink_trace_int.zip"))
    parser.add_argument("--out", type=Path, default=Path("target/starangle.json"))
    parser.add_argument("--verify-iq", action="store_true")
    args = parser.parse_args()
    with args.archive.open("rb") as f:
        if hashlib.file_digest(f, "md5").hexdigest() != ZIP_MD5:
            raise ValueError("Archive differs from Zenodo checksum")
    with zipfile.ZipFile(args.archive) as z:
        names = sorted(n for n in z.namelist() if n.endswith(SUFFIX))
        if len(names) != 52:
            raise ValueError("Expected 52 recordings")
        records = [replay(z, name, args.verify_iq) for name in names]
    multi = [r for r in records if r["multi_seconds"]]
    summary = dict(source="doi:10.5281/zenodo.13881520", md5=ZIP_MD5,
                   model="site-assisted association, TLE, fixed height, Doppler rate",
                   blind=False, precise_orbit_clock=False, complete_3d_validation=False,
                   all=summarize(records), with_four_or_more=summarize(multi),
                   multi_windows=sum(len(r["multi_seconds"]) for r in records),
                   iq={k: sum(r["iq"][k] for r in records) for k in ("checked","matched")}
                   if args.verify_iq else None)
    args.out.parent.mkdir(exist_ok=True,parents=True)
    args.out.write_text(json.dumps(dict(summary=summary, records=records), indent=2, allow_nan=False)+"\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
