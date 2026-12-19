"""StarLoc single-array benchmark. Use GNSS only after fitting the RF data."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib import import_module
from itertools import combinations
import json
from pathlib import Path
import re
from statistics import median

import numpy as np
from scipy.interpolate import CubicHermiteSpline
from scipy.io import loadmat
from sgp4.api import Satrec

from misko import distance, nonlinear, solve
from starangle import geometry

fetch = import_module("fetch-field")
FS, N, FC = 2_000_000, 28_000, 11.325e9
HANN = np.hanning(N)


def bind(rows):
    ids = set()
    for i, r in enumerate(rows):
        match = re.fullmatch(r"(.+_ts_([0-9.]+)_inrx)([0-2])\.dat", r["path"])
        if not match or int(match[3]) != i:
            raise ValueError("Expected RX0, RX1, RX2 in order")
        ids.add((match[1], float(match[2]), r["session"], r["bytes"], r["first_sample"]))
    if len(rows) != 3 or len(ids) != 1:
        raise ValueError("Missing or mismatched StarLoc channel")
    return ids.pop()[1]


def groups(manifest):
    sessions = defaultdict(list)
    for row in manifest:
        if row["group"] in ("box", "box-duplicate"):
            sessions[Path(row["path"]).parent.name].append(row)
    if set(sessions) != {f"obs_{i}" for i in range(11)}:
        raise ValueError("Expected eleven StarLoc sessions")
    for k in sorted(sessions, key=lambda v: int(v[4:])):
        rows = sorted(sessions[k], key=lambda r: r["path"])
        yield k, rows, bind(rows)


def collapse(rows):
    # Count a time once per satellite. Repeated bins cannot increase its weight.
    stamps = rows[:, 0].real*FS
    if (rows.shape[1] != 5 or not np.isfinite(rows).all()
            or np.max(abs(stamps-np.rint(stamps))) > 1e-4):
        raise ValueError("Bad tone timestamps")
    pairs = np.unique(np.c_[np.rint(stamps), rows[:, 1].real], axis=0)
    ticks, first, n = np.unique(pairs[:, 0].astype(np.int64), return_index=True, return_counts=True)
    return ticks, (pairs[first+n//2, 1]+pairs[first+(n-1)//2, 1])/2


def tracks(root, session):
    mat = loadmat(root/"starloc/data"/session/"tracked_tones.mat", simplify_cells=True)
    data = {}
    for key, table in zip(mat["id_dict"], mat["main_tone_dict"], strict=True):
        if str(key) in data:
            raise ValueError("Duplicate track label")
        data[str(key)] = collapse(table)
    return data


def coverage(stamps):
    by_time = defaultdict(set)
    for label, ticks in stamps.items():
        for tick in ticks:
            by_time[tick].add(label)
    hist = Counter(len(s) for s in by_time.values())
    return dict(epochs=len(by_time), max_simultaneous=max(hist), multi_epochs=len(by_time)-hist[1],
                four_plus=sum(n for k, n in hist.items() if k >= 4))


def overlap(periods):
    return sum(max(a, c) < min(b, d) for (a, b), (c, d) in combinations(periods, 2))


def power(samples, hz):
    if (samples.shape != (N,) or not np.isfinite(samples).all() or not np.any(samples)
            or abs(hz) >= FS/2 - 80*FS/N):
        raise ValueError("Invalid 14 ms spectrum input")
    spectrum = abs(np.fft.fftshift(np.fft.fft(samples*HANN)))**2
    k = round(hz*N/FS)+N//2
    floor = max(float(np.median(spectrum[k-70:k+71])), 1e-30)
    # Same five-bin search on signal and a fixed displaced-frequency control.
    return [float(10*np.log10(max(spectrum[i-2:i+3].max(), 1e-30)/floor)) for i in (k, k+40)]


def imu_path(paths, start):
    candidates = []
    for path in paths:
        t = datetime.strptime(path.stem, "imu_utctime_%Y_%m_%d_%H_%M_%S")
        if 0 <= start-t.replace(tzinfo=timezone.utc).timestamp() < 60:
            candidates.append(path)
    if len(candidates) != 1:
        raise ValueError("Need a unique contemporaneous GNSS log")
    return candidates[0]


def gnss(path, start, end):
    # The March 6 logs use day-month-time, the others time-month-day-year.
    pattern = re.compile(r"UTC Time: (.*?) \|.*?Lat:\s*([\d.-]+), Lon:\s*([\d.-]+)")
    buckets = defaultdict(list)
    with path.open(encoding="utf8") as f:
        for line in f:
            m = pattern.search(line)
            if m:
                buckets[m[1]].append([float(m[2]), float(m[3])])
    points = []
    for key, records in buckets.items():
        if ":" in key.split()[0]:
            ts = datetime.strptime(key, "%H:%M:%S %b %d %Y")
        else:
            ts = datetime.strptime(path.stem[12:16]+" "+key, "%Y %d %b %H:%M:%S")
        if start <= ts.replace(tzinfo=timezone.utc).timestamp() < end:
            points.append(np.median(records, axis=0))
    if len(points) < 600:
        raise ValueError("Insufficient overlapping GNSS samples")
    site = np.median(points, axis=0)
    scatter = [distance(site, pt) for pt in points]
    return site, dict(seconds=len(points), horizontal_scatter_p95_m=round(float(np.percentile(scatter, 95)), 3))


def orbits(path, labels, start):
    lines = path.read_text(encoding="ascii").splitlines()
    result, later = {}, set()
    for i in range(len(lines)-2):
        key = lines[i].strip()
        if key in labels:
            s = Satrec.twoline2rv(lines[i+1], lines[i+2])
            if key in result:
                raise ValueError("Multiple TLEs for label")
            if s.jdsatepoch+s.jdsatepochF > 2440587.5+start/86400:
                later.add(key)
            result[key] = s
    if set(result) != set(labels) or len({s.satnum for s in result.values()}) != len(result):
        raise ValueError("Incomplete or ambiguous satellite association")
    return result, later


def downsample(tracks_by_id):
    # Median time and frequency in each 100 ms bin, limiting the effect of
    # overlapping STFT windows and repeated bins on least squares.
    data = []
    for i, (ticks, freq) in enumerate(tracks_by_id.values()):
        _, first, sizes = np.unique(ticks//(FS//10), return_index=True, return_counts=True)
        for j, n in zip(first, sizes):
            data.append((np.median(ticks[j:j+n])/FS, np.median(freq[j:j+n]), i))
    t, y, idx = map(np.asarray, zip(*data))
    return t, y, idx


def estimate(data, elements, start):
    t, y, idx = downsample(data)
    f = np.full(len(t), FC)
    epoch = datetime.fromtimestamp(int(start), timezone.utc)
    curves, centers = {}, []
    p = np.empty((len(t), 3))
    v = np.empty_like(p)
    for i, label in enumerate(data):
        sel = idx == i
        grid = np.arange(t[sel].min()-11, t[sel].max()+12, .25)
        states = geometry(elements[label], epoch, grid+(start-int(start)))
        curves[i] = CubicHermiteSpline(grid, *states, extrapolate=False)
        p[sel], v[sel] = curves[i](t[sel]), curves[i](t[sel], 1)
        centers.append(p[sel].mean(axis=0))
    # No receiver position, IMU attitude or reference phase enters the fit.
    x, yy, z = np.mean(centers, axis=0)
    seed = np.degrees([np.arctan2(z, np.hypot(x, yy)), np.arctan2(yy, x)])
    result = {}
    for model in ("fixed", "along_track"):
        try:
            if model == "fixed":
                fit = solve(p, v, f, y, idx, idx, seed, None)
            else:
                fit = nonlinear(curves, t, idx, idx, f, y, seed)
            result[model] = fit
        except (ValueError, np.linalg.LinAlgError) as err:
            result[model] = {"failure": str(err)}
    return len(t), result

def score_models(records, use):
    fits = [r["models"][use] for r in records]
    errors = [r["horizontal_m"] for r in fits if "horizontal_m" in r]
    return dict(attempts=len(fits), solved=len(errors),
                within_cm=sum(x <= .01 for x in errors),
                median_m=round(median(errors), 3) if errors else None,
                best_m=min(errors, default=None))


def replay(root):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    for row in manifest:
        if row["group"] == "starloc":
            fetch.download(row, root, 1, True)
    base = root/"starloc/data"
    records, periods = [], []
    for name, rows, start in groups(manifest):
        session = rows[0]["session"]
        data = tracks(root, session)
        end = start+rows[0]["bytes"]/(8*FS)
        if any(t[0] < N//2 or t[-1]+N//2 > rows[0]["bytes"]//8 for t, _ in data.values()):
            raise ValueError("Tone timestamp outside recording")
        periods.append((start, end))
        eph, later = orbits(base/session/"Starlink.tle", data, start)
        cov = coverage({k: t for k, (t, _) in data.items()})
        n, models = estimate(data, eph, start)
        past = {k: v for k, v in data.items() if k not in later}
        if not later:
            earlier = {k: v.copy() for k, v in models.items()}
        elif len(past) >= 4:
            _, earlier = estimate(past, eph, start)
        else:
            earlier = {k: dict(failure="fewer than four earlier-epoch labels") for k in models}
        # Post-fit scoring against a separate GNSS receiver, never a cm truth claim.
        path = imu_path((base/"imus").glob("*.txt"), start)
        site, ref = gnss(path, start, end)
        for fit in [*models.values(), *earlier.values()]:
            if "site" in fit:
                fit["horizontal_m"] = round(distance(fit.pop("site"), site), 3)
        records.append(dict(observation=name, duration_s=round(end-start, 6), labels=len(data),
                            unique_satellite_ticks=sum(len(t) for t, _ in data.values()),
                            fit_points=n, coverage=cov, tle_after_start=len(later), gnss=ref,
                            models=models, earlier_epoch_only=earlier))
    summary = dict(sessions=len(records), overlapping_pairs=overlap(periods),
                   labels_per_session_sum=sum(r["labels"] for r in records),
                   satellite_ticks=sum(r["unique_satellite_ticks"] for r in records),
                   epochs=sum(r["coverage"]["epochs"] for r in records),
                   multi_epochs=sum(r["coverage"]["multi_epochs"] for r in records),
                   max_simultaneous=max(r["coverage"]["max_simultaneous"] for r in records),
                   four_plus=sum(r["coverage"]["four_plus"] for r in records),
                   later_tle_labels=sum(r["tle_after_start"] for r in records),
                   simultaneous_sites=1, calibrated_pseudoranges=0, beam_ids=0,
                   independent_cm_reference=False, absolute_cm_validated=False)
    for tag in ("models", "earlier_epoch_only"):
        summary[tag] = {k: score_models([dict(models=r[tag]) for r in records], k)
                        for k in ("fixed", "along_track")}
    return dict(summary=summary, records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--out", type=Path, default=Path("target/starloc.json"))
    args = parser.parse_args()
    result = replay(args.root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(result["summary"], indent=2))
