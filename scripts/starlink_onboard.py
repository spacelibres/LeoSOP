"""Offline Starlink-30178 onboard GPS consistency experiment, 2024-02-23 only."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

import numpy as np
from sgp4.api import Satrec

from cors_observations import C, light_geometry, transmit_position
from field_controls import products
from starangle import geometry

DATE = datetime(2024, 2, 23, tzinfo=timezone.utc)
BASE = 1392681600
GPS_MINUS_UTC = 18


def read_gps(files):
    """Read three consecutive 15 minute IGS grids, keeping invalid clocks missing."""
    grid = np.full((33, 288, 4), np.nan)
    for d in range(3):
        path = files[f"IGS0OPSFIN_2024{53+d:03d}0000_01D_15M_ORB.SP3.gz"]
        with gzip.open(path, "rt", encoding="ascii") as f:
            i, gps = -1, False
            for line in f:
                if line.startswith("%c G "):
                    gps = "GPS" in line.split()
                if line.startswith("* "):
                    i += 1
                    if list(map(float, line[1:].split())) != [2024, 2, 22+d, i//4, (i%4)*15, 0.]:
                        raise ValueError("Nonuniform IGS grid")
                if line.startswith("PG"):
                    prn = int(line[2:4])
                    j = 96*d+i
                    if not 1 <= prn <= 32 or i < 0 or np.isfinite(grid[prn, j, 0]):
                        raise ValueError("Bad IGS satellite or epoch")
                    p = np.array([float(line[k:k+14]) for k in (4, 18, 32)])*1000.
                    clk = float(line[46:60])
                    if not 2.e7 < np.linalg.norm(p) < 3.e7:
                        raise ValueError("Bad GPS position")
                    grid[prn, j, :3] = p
                    if abs(clk) < 1.e4 and not line[78:80].strip():
                        grid[prn, j, 3] = clk*1.e-6
            if not gps or i != 95:
                raise ValueError("Incomplete GPS day")
    return grid


def seconds(row):
    t = datetime.strptime(row["t_utc"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return int((t-DATE).total_seconds())


def read_inputs(files):
    def rows(kind):
        path, = [p for name, p in files.items() if name.endswith(f"receiver_{kind}_1.csv")]
        with path.open("rt", encoding="ascii", newline="") as f:
            return list(csv.DictReader(f))
    obs, clocks = rows("obs"), rows("time")
    t, ticks = (np.array([seconds(r) for r in series]) for series in (obs, clocks))
    if (not np.array_equal(t, np.arange(51, 86400, 60))
            or not np.array_equal(ticks, np.r_[np.arange(11, 86400, 60), 86391])):
        raise ValueError("Unexpected UTC sampling grid")
    delta = np.array([float(r["receiver_t_nav_1"]) for r in clocks])-BASE-ticks-GPS_MINUS_UTC
    if not ((delta >= 0) & (delta < 1)).all():
        raise ValueError("Invalid navigation epoch fraction")
    return obs, t, np.interp(t, ticks, delta)


def channels(row, band):
    n = {"l1": 12, "l5": 8}[band]
    def get(k, i):
        return row[f"gps_{band}_{k}_{i}_1"]
    ids = [int(get("txid", i)) for i in range(n)]
    counts = Counter(ids)
    out = {}
    for i, prn in enumerate(ids):
        value = get("pseudorange", i)
        if not 1 <= prn <= 32:
            raise ValueError("Bad GPS TXID")
        if counts[prn] == 1 and value and get("channel_status", i) == "7":
            if not 1.e7 < float(value) < 4.e7:
                raise ValueError("Invalid pseudorange")
            out[prn] = float(value)
    return out


def gps_at(grid, ids, tx):
    if not np.isfinite(tx).all() or np.any(tx < 0) or np.any(tx > 86420.):
        raise ValueError("GPS transmit epoch outside the experiment")
    p = np.empty((len(tx), 3))
    clk = np.empty(len(tx))
    for sv in np.unique(ids):
        mask = ids == sv
        t = tx[mask]+86400.
        p[mask] = transmit_position(grid[sv, :, :3], t)
        i = np.floor(t/900).astype(int)
        f = t/900-i
        clk[mask] = (1-f)*grid[sv, i, 3]+f*grid[sv, i+1, 3]
    return p, clk


def measurements(grid, obs, receive, band, *, selected=None):
    data = [channels(row, band) for row in obs] if selected is None else selected
    if len(data) != len(obs) or len(receive) != len(obs):
        raise ValueError("Unmatched channel selection or time grid")
    indices, ids, code = map(np.array, zip(*[(j, k, v) for j, row in enumerate(data) for k, v in row.items()]))
    tx = receive[indices]-code/C
    _, clk = gps_at(grid, ids, tx)
    good = np.isfinite(clk)
    p, correction = gps_at(grid, ids[good], tx[good]-clk[good])
    if not np.isfinite(p).all() or not np.isfinite(correction).all():
        raise ValueError("Missing final GPS orbit or clock support")
    groups = [dict() for _ in obs]
    for j, sv, rho, x in zip(indices[good], ids[good], code[good]+C*correction, p, strict=True):
        groups[j][int(sv)] = (x, float(rho))
    return groups


def fit_code(group):
    if len(group) < 5:
        raise ValueError("Need redundant pseudoranges")
    p, measured = map(np.array, zip(*group.values()))
    x = np.zeros(4)
    for _ in range(12):
        distance, u = light_geometry(p, x[:3])
        h = np.column_stack((-u, np.ones(len(p))))
        residual = measured-distance-x[3]
        step, _, rank, _ = np.linalg.lstsq(h, residual, rcond=1.e-10)
        if rank != 4:
            raise ValueError("Insufficient geometry")
        if np.linalg.norm(step) < .0001:
            return x, residual, h
        x += step
    raise ValueError("GPS adjustment failed")


def tle_path(files, t):
    line = json.loads(files["57447-2024054.json"].read_bytes())[0]["orbital_data"][0]
    tle = Satrec.twoline2rv(line["tle_line1"], line["tle_line2"])
    if tle.satnum != 57447:
        raise ValueError("Wrong comparison orbit")
    return geometry(tle, DATE, t)[0]

MAX_RMS_M = 30.


def accepted(group):
    """Screen L1 codes alone. Never look up a comparison satellite position here."""
    g = group.copy()
    for iteration in range(3):
        if len(g) < 6:
            break
        x, residual, h = fit_code(g)
        rms = float(np.sqrt(np.mean(residual**2)))
        if rms <= MAX_RMS_M:
            if not 6.5e6 < np.linalg.norm(x[:3]) < 7.5e6:
                raise ValueError("Outside LEO shell")
            return x, rms, list(g)
        if iteration < 2:
            # Standardize for leverage before dropping at most two channels.
            leverage = np.sum(np.linalg.qr(h)[0]**2, axis=1)
            worst = int(np.argmax(abs(residual)/np.sqrt(np.maximum(1.-leverage, 1.e-10))))
            del g[list(g)[worst]]
    raise ValueError("L1 redundancy or residual rejected")


def transfer(p, q, target, end, model="egm2008_70"):
    """Two-boundary orbit, ECEF position endpoints only. No held code or clock."""
    from arc_orbit import ecef_state, propagate
    if not 0 < target < 2*end or not 115. < end < 125.:
        raise ValueError("Invalid two-minute baseline or target")
    v = (q-p)/end
    for _ in range(5):
        path = propagate(np.r_[p, v], max(end, target), model)
        final, phi = ecef_state(path, end)
        diff = q-final[:3]
        if np.linalg.norm(diff) < .0001:
            return ecef_state(path, target)[0][:3]
        v += np.linalg.solve(phi[:3, 3:], diff)
    raise ValueError("Boundary integration did not converge")


def metrics(values):
    r = np.asarray(values)
    return dict(n=len(r), rms=float(np.sqrt(np.mean(r*r))) if len(r) else None,
                median_absolute=float(np.median(abs(r))) if len(r) else None,
                p95_absolute=float(np.percentile(abs(r), 95)) if len(r) else None)


def screen(groups):
    records = []
    for group in groups:
        row = dict(eligible=len(group))
        records.append(row)
        try:
            x, rms, used = accepted(group)
            row.update(keep=used, ecef_m=x[:3].tolist(), receiver_clock_m=float(x[3]), rms_m=rms)
        except (ValueError, np.linalg.LinAlgError) as e:
            row["failure"] = str(e)
    return records

def compare(records, t, tle, *, forward):
    diffs, baseline, radial, by_time = [], [], [], []
    for i in range(1, len(records), 2):
        start, stop = (i-3, i-1) if forward else (i-1, i+1)
        row = dict(index=i)
        by_time.append(row)
        if start < 0 or stop >= len(records):
            row.update(failure="outside arc")
            continue
        if "failure" in records[start] or "failure" in records[stop]:
            row.update(failure="missing training state")
            continue
        try:
            prediction = transfer(np.array(records[start]["ecef_m"]), np.array(records[stop]["ecef_m"]),
                                  t[i]-t[start], t[stop]-t[start])
        except (ValueError, np.linalg.LinAlgError) as e:
            row.update(failure=str(e))
            continue
        row.update(predicted_ecef_m=prediction.tolist())
        if "failure" in records[i]:
            row.update(failure="missing comparison state")
            continue
        held = np.array(records[i]["ecef_m"])
        d = prediction-held
        diffs.append(float(np.linalg.norm(d)))
        baseline.append(float(np.linalg.norm(tle[i]-held)))
        radial.append(float(d @ held/np.linalg.norm(held)))
        row.update(difference_m=diffs[-1], tle_difference_m=baseline[-1], radial_m=radial[-1])
    return dict(attempts=len(by_time), predictions=sum("predicted_ecef_m" in r for r in by_time),
                orbit_3d_m=metrics(diffs), tle_3d_m=metrics(baseline), radial_m=metrics(radial),
                trials=by_time)


def inventory(obs, groups, band):
    keys = [k for k in obs[0] if k.startswith("gps_"+band+"_txid_")]
    unique = 0
    raw, phases = [], []
    for row in obs:
        ids = [row[k] for k in keys]
        unique += int(len(ids) == len(set(ids)))
        for k in keys:
            value = row[k.replace("txid", "pseudorange")]
            phase = row[k.replace("txid", "carrier_phase")]
            if value:
                raw.append(float(value))
            if phase:
                phases.append(float(phase))
    return dict(unique_epochs=unique, code_values=len(raw), code_on_2m_grid=sum(v % 2 == 0 for v in raw),
                phase_values=len(phases), whole_phase_values=sum(v.is_integer() for v in phases),
                eligible_codes=sum(map(len, groups)))


def check_l5(records, groups):
    # Second frequency withheld from all L1 solves. Keep gross discrepancies.
    residuals, epochs = [], 0
    for r, g in zip(records, groups, strict=True):
        if "failure" in r or len(g) < 3:
            continue
        p, m = map(np.array, zip(*g.values()))
        rho, _ = light_geometry(p, np.asarray(r["ecef_m"]))
        d = m-rho
        residuals.extend(d-np.median(d))
        epochs += 1
    return dict(epochs=epochs, centered_residual_m=metrics(residuals),
                over_100m=sum(abs(float(x)) > 100. for x in residuals))


def time_control(grid, obs, utc, records):
    """Keep the same L1 channels and change only the assumed fractional time."""
    whole = measurements(grid, obs, utc+GPS_MINUS_UTC, "l1")
    shifts, fits = [], []
    for row, choices in zip(records, whole, strict=True):
        if "keep" not in row or not set(row["keep"]) <= choices.keys():
            continue
        try:
            x, residual, _ = fit_code({k: choices[k] for k in row["keep"]})
        except (ValueError, np.linalg.LinAlgError):
            continue
        shifts.append(float(np.linalg.norm(x[:3]-row["ecef_m"])))
        fits.append(float(np.sqrt(np.mean(residual**2))))
    return dict(position_shift_m=metrics(shifts), code_fit_m=metrics(fits))


def study(files):
    obs, t, fraction = read_inputs(files)
    grid = read_gps(files)
    gps = t+fraction+GPS_MINUS_UTC
    l1 = measurements(grid, obs, gps, "l1")
    records = screen(l1)
    valid = [r for r in records if "keep" in r]
    l5 = measurements(grid, obs, gps, "l5")
    # No TLE, held frequency or station truth enters an onboard fit.
    tle = tle_path(files, t+fraction)
    tests, summary = {}, {}
    for name, forward in (("bracket", False), ("forecast", True)):
        result = compare(records, t+fraction, tle, forward=forward)
        tests[name] = result.pop("trials")
        summary[name] = result
    summary.update(epochs=len(obs), solved=len(valid), code_fit_m=metrics([r["rms_m"] for r in valid]),
                   integer_time_control=time_control(grid, obs, t, records),
                   exclusions={str(j): sum(r["eligible"]-len(r["keep"]) == j for r in valid) for j in range(3)},
                   l1=inventory(obs, l1, "l1"), l5=inventory(obs, l5, "l5"), withheld_l5=check_l5(records, l5),
                   fractional_s=[float(np.min(fraction)), float(np.max(fraction))],
                   tle_3d_m=metrics([np.linalg.norm(r["ecef_m"]-q) for r, q in zip(records, tle, strict=True)
                                     if "keep" in r]))
    return dict(norad=57447, date="2024-02-23", independent_truth=False, ku_downlink=False,
                absolute_cm_validated=False, summary=summary, observations=records,
                inferred_utc_s=(t+fraction).tolist(), tests=tests)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = study(products("ut-30178", args.fetch))
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
