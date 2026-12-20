"""STARLINK-30178 channel freshness, timing and time-differenced phase controls."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from arc_orbit import C, ecef_state, propagate, rotation
from cors_observations import light_geometry
from field_controls import ROOT, products
from starlink_onboard import (GPS_MINUS_UTC, check_l5, gps_at, measurements, metrics,
                              read_gps, read_inputs, screen)

CYCLE_M = C/1575420000.
MS_M = C*.001
FIELDS = ("txid", "cn0db", "doppler", "pseudorange", "carrier_phase", "channel_status")


def live(rows, band):
    """Compare the entire slot to the preceding epoch before resolving duplicates."""
    n = {"l1": 12, "l5": 8}[band]
    prev = set()
    series, repeats, conflicts = [], [], 0
    for row in rows:
        now = [tuple(row[f"gps_{band}_{k}_{i}_1"] for k in FIELDS) for i in range(n)]
        repeats.append([i for i, sample in enumerate(now) if sample in prev])
        active = [v for v in now if v not in prev]
        prev = set(now)
        counts = Counter(int(v[0]) for v in active)
        conflicts += int(max(counts.values(), default=0) > 1)
        epoch = {}
        for item in active:
            key = int(item[0])
            if not 1 <= key <= 32:
                raise ValueError("Invalid PRN")
            if counts[key] != 1 or not item[3] or item[5] != "7":
                continue
            code = float(item[3])
            if not 1.e7 < code < 4.e7:
                raise ValueError("Invalid code")
            epoch[key] = dict(code=code, phase=float(item[4]) if item[4] else None,
                              doppler=float(item[2]) if item[2] else None)
        series.append(epoch)
    counts = [sum(i in a for a in repeats) for i in range(n)]
    return series, dict(repeated_by_slot=counts, repeated=sum(counts), conflict_epochs=conflicts,
                        eligible=sum(map(len, series)))


def difference(first, second, elapsed):
    """Return an unwrapped change only after code and Doppler checks."""
    if (not 59. < elapsed < 61. or any(row[k] is None or not np.isfinite(row[k])
            for row in (first, second) for k in ("phase", "doppler", "code"))):
        return None
    phase = (second["phase"]-first["phase"])*CYCLE_M
    doppler = (first["doppler"]+second["doppler"])*.5*elapsed*CYCLE_M
    if abs(phase-(second["code"]-first["code"])) > 6. or abs(phase+doppler) > 500.:
        return None
    return phase


def cross_frequency(first, second):
    """Only the preceding dual-frequency observation determines the correction."""
    last = {}
    before, after, shifts = [], [], []
    paired = 0
    for a, b in zip(first, second, strict=True):
        current = {k: b[k]["code"]-a[k]["code"] for k in a.keys() & b.keys()}
        paired += len(current)
        for sv in sorted(current.keys() & last.keys()):
            n = round(last[sv]/MS_M)
            if abs(n) <= 1 and abs(last[sv]-n*MS_M) <= 20.:
                before.append(current[sv])
                after.append(current[sv]-n*MS_M)
                shifts.append(n)
        last = current
    def stats(values):
        return dict(**metrics(values), over_100m=sum(abs(x) > 100. for x in values))
    return dict(paired=paired, shifts={str(k): shifts.count(k) for k in (-1, 0, 1)},
                before_m=stats(before), after_m=stats(after))


def code_series(grid, rows, gps, band, samples):
    codes = [{k: v["code"] for k, v in row.items()} for row in samples]
    return measurements(grid, rows, gps, band, selected=codes)


def prepare(grid, gps, samples, groups, records):
    """Freeze L1 selection. Add velocity and periodic GPS clock correction."""
    data = [{} for _ in records]
    indices, ids = zip(*[(j, k) for j, row in enumerate(records) for k in row.get("keep", [])])
    raw = [samples[j][k] for j, k in zip(indices, ids)]
    seq = [groups[j][k] for j, k in zip(indices, ids)]
    tx = gps[list(indices)]-np.array([v[1] for v in seq])/C
    p = np.array([v[0] for v in seq])
    v = (gps_at(grid, np.array(ids), tx+.5)[0]-gps_at(grid, np.array(ids), tx-.5)[0])
    relativity = -2*np.sum(p*v, axis=1)/C
    for i, (j, sv) in enumerate(zip(indices, ids)):
        y = float(seq[i][1]+relativity[i])
        data[j][sv] = dict(p=p[i], v=v[i], y=y, raw=raw[i], correction=y-raw[i]["code"])
    return data


def phase_pairs(data, times):
    links = []
    for j in range(1, len(data)):
        for sv in sorted(data[j-1].keys() & data[j].keys()):
            a, b = data[j-1][sv], data[j][sv]
            delta = difference(a["raw"], b["raw"], times[j]-times[j-1])
            if delta is not None:
                links.append((j, sv, delta+b["correction"]-a["correction"]))
    return links


def orbit_fit(records, data, times, target, *, timing, phase, model="egm2008_70"):
    """Solve six initial states with independent receiver clocks and optional epoch jitter."""
    n = len(times)
    if n != len(records) or n != len(data) or not np.all(np.diff(times) > 0) or target <= times[-1]:
        raise ValueError("Require a separate future epoch")
    live_ids = [i for i, row in enumerate(data) if row]
    if len(live_ids) < 3:
        raise ValueError("Insufficient live training epochs")
    # Reject gaps in phase pairs before compressing the clock state.
    links = phase_pairs(data, times) if phase else []
    ia, ib = live_ids[:2]
    dt = times-times[ia]+.05
    end = target-times[ia]+.05
    pa, pb = [np.asarray(records[i]["ecef_m"]) for i in (ia, ib)]
    v = (pb-pa)/(dt[ib]-dt[ia])
    p0 = pa-v*dt[ia]
    size = 6+len(live_ids)*(2 if timing else 1)
    x = np.r_[p0, v, [records[i]["receiver_clock_m"] for i in live_ids], np.zeros(len(live_ids) if timing else 0)]
    for step in range(9):
        path = propagate(x[:6], end, model)
        equations, predicted = [], {}
        for idx, j in enumerate(live_ids):
            clk = 6+idx
            tau = clk+len(live_ids)
            shift = x[tau] if timing else 0.
            if abs(shift) > .020:
                raise ValueError("Timing extrapolation rejected")
            state, phi = ecef_state(path, dt[j]+shift)
            keys = list(data[j])
            rows = [data[j][s] for s in keys]
            velocity = np.array([r["v"] for r in rows])
            p = np.array([r["p"] for r in rows])+velocity*shift
            distance, los = light_geometry(p, state[:3])
            h = np.zeros((len(keys), size))
            h[:, :6] = -los @ phi[:3]
            h[:, clk] = 1.
            if timing:
                rot = rotation(-distance/C)
                v_rx = np.einsum("ijk,ik->ij", rot, velocity)
                h[:, tau] = np.sum((v_rx-state[3:])*los, axis=1)
                equations.append((np.eye(1, size, tau)[0], -shift, .002))
            for i, k in enumerate(keys):
                value = distance[i]+x[clk]
                predicted[j, k] = value, h[i]
                equations.append((h[i], data[j][k]["y"]-value, 4.))
        for j, sv, delta in links:
            y, h = predicted[j, sv]
            prev, hp = predicted[j-1, sv]
            equations.append((h-hp, delta-(y-prev), .6))
        design, residual, scale = map(np.array, zip(*equations))
        # Huber IRLS, with independent time priors left Gaussian.
        if 2 <= step <= 3:
            weights = np.where(scale > .01, np.sqrt(np.maximum(1., abs(residual)/(2*scale))), 1.)
        if step >= 2:
            scale *= weights
        dx, _, rank, _ = np.linalg.lstsq(design/scale[:, None], residual/scale, rcond=1.e-11)
        if rank != size or not np.isfinite(dx).all():
            raise ValueError("Rank deficient orbit fit")
        x += dx
        if step >= 2 and np.linalg.norm(dx, np.inf) < .001:
            break
    if np.linalg.norm(dx, np.inf) > .1:
        raise ValueError("No stable orbit adjustment")
    state = ecef_state(propagate(x[:6], end, model), end)[0]
    return dict(predicted_ecef_m=state[:3].tolist(), phase_links=len(links),
                timing_ms=(x[6+len(live_ids):]*1000.).tolist())

PANELS = ("previous", "code", "time", "phase")


def evaluate(trials):
    valid = [r for r in trials if "target_ecef_m" in r and all("predicted_ecef_m" in r[k] for k in PANELS)]
    panels = {}
    for k in PANELS:
        diffs = np.array([np.subtract(r[k]["predicted_ecef_m"], r["target_ecef_m"]) for r in valid])
        radius = [float(np.linalg.norm(r[k]["predicted_ecef_m"])-np.linalg.norm(r["target_ecef_m"]))
                  for r in valid]
        panels[k] = dict(predictions=sum("predicted_ecef_m" in r[k] for r in trials),
                         paired_3d_m=metrics(np.linalg.norm(diffs, axis=1) if len(valid) else []),
                         paired_radius_m=metrics(radius))
    return panels


def paired_uncertainty(trials):
    """Paired hourly block resampling for the observed day only."""
    sums = np.zeros((24, 4))
    for r in trials:
        if "target_ecef_m" not in r or not all("predicted_ecef_m" in r[k] for k in PANELS):
            continue
        a, b = [np.linalg.norm(np.subtract(r[k]["predicted_ecef_m"], r["target_ecef_m"]))
                for k in ("previous", "phase")]
        sums[r["index"]//60] += [1, a*a, b*b, int(b < a)]
    if np.any(sums[:, 0] == 0):
        return None
    count, a, b, _ = sums[np.random.default_rng(92).integers(24, size=(10000, 24))].sum(axis=1).T
    delta = np.sqrt(a/count)-np.sqrt(b/count)
    return dict(hours=24, samples=10000, improved=int(sums[:, 3].sum()),
                rms_reduction_percentiles_m=np.percentile(delta, [2.5, 50, 97.5]).tolist())


def study(files):
    original = json.loads((ROOT/"docs/ut-30178-study.json").read_bytes())
    old = {r["index"]: r for r in original["tests"]["forecast"]}
    obs, t, f = read_inputs(files)
    gps = t+f+GPS_MINUS_UTC
    grid = read_gps(files)
    l1, a = live(obs, "l1")
    l5, b = live(obs, "l5")
    codes = code_series(grid, obs, gps, "l1", l1)
    records = screen(codes)
    data = prepare(grid, gps, l1, codes, records)
    trials = []
    for j in range(5, len(t), 6):
        trial = dict(index=j)
        for key in PANELS[1:]:
            try:
                trial[key] = orbit_fit(records[j-5:j], data[j-5:j], gps[j-5:j], gps[j],
                                       timing=key != "code", phase=key == "phase")
            except (ValueError, np.linalg.LinAlgError) as exc:
                trial[key] = dict(failure=str(exc))
        trial["previous"] = old[j]
        if "keep" in original["observations"][j]:
            trial["target_ecef_m"] = original["observations"][j]["ecef_m"]
        trials.append(trial)
    valid = [row for row in records if "keep" in row]
    return dict(independent_truth=False, cm_validated=False, summary=dict(
        l1=a, l5=b, l1_solved=len(valid), l1_fit_m=metrics([r["rms_m"] for r in valid]),
        unfitted_l5=check_l5(records, code_series(grid, obs, gps, "l5", l5)),
        dual_frequency=cross_frequency(l1, l5),
        available_phase_links=len(phase_pairs(data, gps)),
        hour_blocks=paired_uncertainty(trials), forecasts=evaluate(trials)), trials=trials)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = study(products("ut-30178", args.fetch))
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(result["summary"], indent=2))
