"""Recompute paired scores and conditionally refit DS24 Doppler data.

Only data members of checksum-verified archives are read. No upstream source,
executable, fitted position or evaluation coordinate is used by the solver.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import tarfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from statistics import median

import numpy as np
from scipy.optimize import least_squares
from sgp4.api import Satrec

from starangle import C, ecef, geometry

fetch = import_module("fetch-field")
METHODS = ("zero", "native", "reversed_polarity", "shift75", "prior_only")
CASES = ("DS24-0087", "DS24-0095")


def check(ok, label):
    if not ok:
        raise ValueError(label)


def finite(value):
    x = float(value)
    check(math.isfinite(x), "nonfinite measurement")
    return x


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def paired(rows):
    """Count each physical recording once, including failed and withheld fits."""
    groups = defaultdict(dict)
    for r in rows:
        case, arm = r["case"], r["algorithm"]
        check(arm not in groups[case] and r["raw_authority_sha256"]
              and r["raw_authority_sha256"] == r["requested_raw_authority_sha256"]
              and r["release_100"] in ("0", "1") and finite(r["elapsed_s"]) > 0, case)
        valid = r["fitted_c_fix"] == "True"
        check(r["fitted_c_fix"] in ("True", "False")
              and valid == bool(r["fitted_c_error_km"]) == (r["outcome"] == "complete"), case)
        err = finite(r["fitted_c_error_km"])*1000 if valid else None
        check(err is None or err >= 0, case)
        groups[case][arm] = (r, err)

    seen = set()
    panels = defaultdict(list)
    for case, pair in groups.items():
        check(set(pair) == {"installed", "successor"}, case)
        (a, x), (b, y) = pair["installed"], pair["successor"]
        digest = a["physical_content_sha256"]
        check(digest and digest not in seen and all(a[k] == b[k] for k in
              ("physical_content_sha256", "raw_authority_sha256", "release_100")), case)
        seen.add(digest)
        for name in ["all", "release_100" if a["release_100"] == "1" else "other"]:
            panels[name].append((x, y, float(a["elapsed_s"]), float(b["elapsed_s"])))

    def metrics(err):
        fixed = [x for x in err if x is not None]
        return dict(fixes=len(fixed), within_km=sum(x <= 1000 for x in fixed),
                    within_cm=sum(x <= .01 for x in fixed),
                    median_m=round(median(fixed), 3) if fixed else None)

    result = {}
    for name, samples in panels.items():
        x, y, a, b = zip(*samples)
        mx, my = metrics(x), metrics(y)
        both = sum(i is not None and j is not None and max(i, j) <= 1000 for i, j in zip(x, y))
        result[name] = dict(attempts=len(x), installed=mx, successor=my, both_km=both,
                            installed_only_km=mx["within_km"] - both,
                            successor_only_km=my["within_km"] - both,
                            summed_speedup=round(sum(a)/sum(b), 5),
                            median_speedup=round(median(i/j for i, j in zip(a, b)), 5))
    return result


def contrast_stats(rows):
    """Recompute the held-family RMS. Projections already supplied by DS24."""
    anchors, endpoints, labels = {}, set(), set()
    methods = defaultdict(set)
    losses = {k: defaultdict(list) for k in METHODS}
    for r in rows:
        key, arm, case = r["RX1_ID"], r["method"], r["case"]
        evidence = {k: v for k, v in r.items() if k not in ("method", "predicted_differential_hz")}
        check(arm in METHODS and arm not in methods[key] and
              anchors.setdefault(key, evidence) == evidence, "unpaired control")
        methods[key].add(arm)
        left, right = (finite(r[k]) for k in ("RX2_left_weight", "RX2_right_weight"))
        check(0 <= finite(r["interpolation_gap_s"]) <= 2 and min(left, right) >= 0
              and abs(left+right-1) < 1e-10, "unbracketed contrast")
        endpoints.update([r["RX2_left_ID"], r["RX2_right_ID"]])
        labels.add((case, r["norad"]))
        error = finite(r["projected_differential_hz"]) - finite(r["predicted_differential_hz"])
        losses[arm][case].append(error**2)
    check(anchors and all(len(v) == len(METHODS) for v in methods.values()), "incomplete panel")
    rms = {k: round(math.sqrt(sum(map(sum, v.values()))/len(anchors)), 6)
           for k, v in losses.items()}
    wins = sum(sum(v) < sum(losses["zero"][k]) for k, v in losses["native"].items())
    return dict(recordings=len(losses["native"]), families=len(labels), anchors=len(anchors),
                rx2_endpoints=len(endpoints), projected_rms_hz=rms, native_lower_rms_scans=wins)


def contrasts(path):
    with tarfile.open(path) as t:
        return contrast_stats(row for m in t if m.name.endswith("_native_time_contrasts.csv")
                              for row in csv.DictReader(io.TextIOWrapper(t.extractfile(m))))


def rooftop(later, retrospective):
    updates = {r["norad"]: r for r in retrospective if r["update_available"] == "1"}
    check(len(updates) == len(later) == len({r["norad"] for r in later})
          and set(updates) == {r["norad"] for r in later}, "later TLE coverage")
    before, after = [], []
    for r in later:
        u = updates[r["norad"]]
        check(int(u["update_first_collected_ns"]) > int(u["median_utc_ns"]), "update chronology")
        before.append(finite(r["median_prescan_to_later_3d_km"]))
        after.append(finite(r["median_xyz_to_later_3d_km"]))
    return dict(labels=len(retrospective), later_available=len(later),
                prescan_median_km=round(median(before), 5), xyz_median_km=round(median(after), 5),
                closer_to_later=sum(x > y for x, y in zip(before, after)))


def frames(rows):
    check(len({r["id"] for r in rows}) == len(rows), "duplicate FS03 recording")
    def reads(arm, r):
        return sum(int(r[arm+"_new_"+axis] or 0) for axis in "XY")
    return dict(recordings=len(rows), triplets=len({r["id"].rsplit("-", 1)[0] for r in rows}),
                status=dict(Counter(r["status"] for r in rows)),
                additional_starts=sum(int(r["added_starts"] or 0) for r in rows),
                recordings_with_new_reads=sum(reads("timing", r) > 0 for r in rows),
                timing_new_xy=sum(reads("timing", r) for r in rows),
                combined_new_xy=sum(reads("combined", r) for r in rows))


def coverage(times, norad):
    ticks, bins = defaultdict(set), defaultdict(set)
    for t, label in zip(times, norad, strict=True):
        check(0 <= t < 300, "outside 300 s recording")
        ticks[t].add(label)
        bins[int(t)].add(label)
    return dict(exact_epochs=len(ticks), max_exact=max(map(len, ticks.values())),
                exact_four_plus=sum(len(v) >= 4 for v in ticks.values()),
                max_per_second=max(map(len, bins.values())), seconds_empty=300-len(bins),
                seconds_four_plus=sum(len(v) >= 4 for v in bins.values()))


def causal(receipt, elements):
    cutoff = receipt["cutoff_utc_ns"]
    check(not receipt["reference_position_used"] and cutoff <= receipt["origin_utc_ns"], "cutoff")
    for key, el in elements.items():
        p = el["provenance"]
        check(str(p["norad"]) == key and p["element_epoch_utc_ns"] <= cutoff
              and p["collected_utc_ns"] <= cutoff, "future or mismatched TLE")


def lift(measured, track):
    period = 250e6 / 1100
    value = measured + round((track-measured)/period)*period
    check(abs(value-track) < 1e-5, "non-integral CFO alias")
    return value

def doppler(pos, vel, freq, site):
    delta = pos - ecef(*np.radians(site))
    return -freq/C * (delta*vel).sum(axis=1) / np.linalg.norm(delta, axis=1)


def solve(p, v, f, y, track, family, origin, stencil):
    """Profile track constants and optionally one regularized time shift per satellite.

    Every track belongs to one satellite. After centering, the satellite design
    columns have disjoint support, so their ridge normal equations are diagonal.
    """
    _, group = np.unique(track, return_inverse=True)
    _, sat = np.unique(family, return_inverse=True)
    count = np.bincount(group)
    check(len(set(zip(group, sat))) == len(count) and len(set(sat)) >= 3, "bad associations")

    def center(a):
        return a - (np.bincount(group, weights=a)/count)[group]

    def residual(site):
        err = center(y-doppler(p, v, f, site))
        if stencil is None:
            return err
        # Linearize along each SGP4 orbit using a centered 100 ms interval.
        pm, vm, pp, vp = stencil
        slope = center((doppler(pp, vp, f, site)-doppler(pm, vm, f, site))/.1)
        ratio = 100. / 1.  # nominal 100 Hz scatter, 1 s orbit phase prior
        step = np.bincount(sat, weights=slope*err)/(np.bincount(sat, weights=slope**2)+ratio**2)
        return np.r_[err - step[sat]*slope, step*ratio]

    fit = least_squares(residual, origin, bounds=([-89.99, -180], [89.99, 180]), max_nfev=100)
    check(fit.success and not fit.active_mask.any() and np.linalg.matrix_rank(fit.jac) == 2,
          "singular or failed position fit")
    return dict(site=fit.x, rms_hz=round(float(np.mean(fit.fun[:len(y)]**2)**.5), 4),
                max_abs_shift_s=round(float(max(abs(fit.fun[len(y):]), default=0))/100, 5))


def distance(a, b):
    lat, lon = np.radians(a)
    y, x = np.radians(b)
    h = math.sin((lat-y)/2)**2 + math.cos(lat)*math.cos(y)*math.sin((lon-x)/2)**2
    return 2*6371008.8*math.asin(math.sqrt(min(1., h)))


def nonlinear(curves, times, ids, tracks, freq, y, init):
    """Evaluate orbit shifts on cubic Hermite ECEF curves; never shift the measured times."""
    _, group = np.unique(tracks, return_inverse=True)
    count = np.bincount(group)
    labels, idx = np.unique(ids, return_inverse=True)
    blocks = [(curves[label], np.flatnonzero(ids == label)) for label in labels]

    def residual(x):
        p, v = np.empty((len(y), 3)), np.empty((len(y), 3))
        for step, (curve, sel) in zip(x[2:], blocks):
            tick = times[sel]+step
            p[sel], v[sel] = curve(tick), curve(tick, 1)
        error = y - doppler(p, v, freq, x[:2])
        bias = np.bincount(group, weights=error)/count
        return np.r_[error - bias[group], 100.*x[2:]]

    def jac(x):
        # Satellite-specific columns are disjoint even after track centering.
        out = np.zeros((len(y)+len(labels), len(x)))
        for i in range(3):
            step = np.zeros_like(x)
            if i < 2:
                step[i] = 1e-5
            else:
                step[2:] = 1e-4
            diff = (residual(x+step)-residual(x-step))/(2*step[i])
            if i < 2:
                out[:, i] = diff
            else:
                out[np.arange(len(y)), idx+2] = diff[:len(y)]
                out[len(y):, 2:] = 100.*np.eye(len(labels))
        return out

    fit = least_squares(residual, np.r_[init, np.zeros(len(labels))], jac=jac, method="lm",
                        max_nfev=100, xtol=1e-11)
    check(fit.success and np.linalg.matrix_rank(fit.jac) == len(fit.x)
          and np.max(abs(fit.x[2:])) < 10, "nonlinear orbit fit")
    return dict(site=fit.x[:2], rms_hz=round(float(np.mean(fit.fun[:len(y)]**2)**.5), 4),
                max_abs_shift_s=round(float(max(abs(fit.x[2:]))), 5))


def refit(data, els, receipt):
    """Propagate TLEs independently and refit with whole satellite labels withheld."""
    times, ids, tracks, freq, y = map(np.array, zip(*data))
    seconds, nano = divmod(receipt["origin_utc_ns"], 10**9)
    start = datetime.fromtimestamp(seconds, timezone.utc)
    state = [np.empty((len(y), 3)) for _ in range(6)]
    from scipy.interpolate import CubicHermiteSpline
    grid = np.arange(-11., 312., .5)
    curves = {}
    labels = sorted(set(ids))
    for label in labels:
        sat = Satrec.twoline2rv(*els[str(label)]["lines"])
        check(sat.satnum == label, "TLE number mismatch")
        curves[label] = CubicHermiteSpline(grid, *geometry(sat, start, grid+nano*1e-9),
                                         extrapolate=False)
        sel = ids == label
        for i, step in enumerate([0., -.05, .05]):
            state[2*i][sel], state[2*i+1][sel] = geometry(sat, start, times[sel]+nano*1e-9+step)
    result = {}
    for arm in ("fixed_tle", "linearized_orbit", "nonlinear_orbit"):
        def run(mask):
            if arm == "nonlinear_orbit":
                return nonlinear(curves, times[mask], ids[mask], tracks[mask], freq[mask], y[mask],
                                 receipt["regional_center"])
            p, v, *stencil = (x[mask] for x in state)
            return solve(p, v, freq[mask], y[mask], tracks[mask], ids[mask],
                         receipt["regional_center"], stencil if arm == "linearized_orbit" else None)
        fit = run(np.ones(len(ids), dtype=bool))
        # Sensitivity to removing an entire family, including both receivers.
        shifts = [distance(fit["site"], run(ids != i)["site"]) for i in labels]
        fit.update(deletion_median_m=round(median(shifts), 3), deletion_max_m=round(max(shifts), 3))
        result[arm] = fit
    return result


def frozen(path, case, membership):
    prefix = "input/ds25/"+case+"/"
    with tarfile.open(path) as t:
        def load(name):
            return json.load(t.extractfile(prefix+name+".json"))
        inp, receipt = load("input_receipt"), load("receipt")
        check(inp["case"] == case and inp["existing_GLRT_only"] and
              not inp["GPS_or_localization_result_used"] and
              membership[int(case[-4:])-1].startswith(inp["recording_id"]+"-"), "scan binding")
        els = load("nominal_elements")
        causal(receipt, els)
        bank = t.extractfile(prefix+"bank.npz").read()
        check(hashlib.sha256(bank).hexdigest() == receipt["bank_sha256"], "bank receipt")
        with np.load(io.BytesIO(bank), allow_pickle=False) as z:
            catalog, sigma = z["norad"], z["phase_sigma_s"]
        obs = load("observations")
        by_id = {r["observation_id"]: r for r in obs}
        tracks = {r["key"]: r for r in load("tracks")}
        check(len(by_id) == len(obs) and len(els) == len(catalog) == receipt["candidate_count"],
              "duplicate observation or incomplete catalogue")
        file = "input/ds25/family_cavity/position/"+case+".json"
        gates = json.load(t.extractfile(file))["baseline_arms"]["c0"]["gates"]["tracks"]

    used, data = set(), []
    for j, gate in enumerate(gates):
        label, idx = gate["norad"], gate["candidate_index"]
        check(gate["compatible"] and 0 <= idx < len(catalog) and catalog[idx] == label
              and sigma[idx] == 1, "inconsistent family")
        t = tracks[gate["component"]]
        source = dict(zip(t["observation_ids"], zip(t["times"], t["values"], strict=True), strict=True))
        check(gate["points"] == len(gate["observation_ids"]), "point count")
        for key in gate["observation_ids"]:
            row = by_id[key]
            stamp, lifted = source[key]
            check(key not in used and row["receiver"] == t["receiver"] and row["channel"] == t["channel"]
                  and row["time_s"] == stamp and row["actual_rf_hz"] == t["rf_hz"], "point mismatch")
            used.add(key)
            data.append((stamp, label, j, row["actual_rf_hz"], lift(row["measured_cfo_hz"], lifted)))

    times, ids = zip(*[(r[0], r[1]) for r in data])
    return dict(observations=len(obs), by_receiver=dict(Counter(str(r["receiver"]) for r in obs)),
                catalogue=len(els), selected=len(used), tracks=len(gates), labels=len(set(ids)),
                coverage=coverage(times, ids), models=refit(data, els, receipt)), set(by_id)


def score(results, paths):
    """Only now open the user-confirmed site and historical baseline errors."""
    ref = json.loads(paths["reference"].read_bytes())
    site = [ref["latitude_deg"], ref["longitude_deg"]]
    published = csv_rows(paths["published"])
    for case, result in results.items():
        row, = [r for r in published if r["case"] == case and r["method"] == "ALGO05"
                and r["arm"] == "c0"]
        err = distance(site, json.loads(row["endpoint_latlon"]))
        check(abs(err-finite(row["error_m"])) < .01, "reference mismatch")
        result["published_c0_m"] = round(err, 3)
        for fit in result["models"].values():
            fit["horizontal_error_m"] = round(distance(site, fit.pop("site")), 3)


def legacy(captures, events):
    """Report upstream row counts and a conservative count by event ID."""
    counts = Counter(r["report"] for r in events)
    reports = {r["report"]: r for r in captures}
    check(len(reports) == len(captures) and counts.keys() <= reports.keys()
          and all(counts[k] == int(v["track_count"]) for k, v in reports.items()),
          "legacy capture membership")
    slopes, strong = [], []
    for r in events:
        check(r["capture_id"] == reports[r["report"]]["capture_id"], "legacy ID")
        dual = r["dual_valid"] == "True"
        valid = dual and int(r["consensus_count"]) >= 3 and bool(r["doppler_drift_hz_s"])
        good = dual and finite(r["best_weak_receiver_margin"] or 0) >= .10
        check(valid == (r["slope_qualified"] == "True") and good == (r["strong"] == "True"),
              "legacy gate disagreement")
        if valid:
            slopes.append(finite(r["doppler_drift_hz_s"]))
            if good:
                strong.append(r)
    return dict(reports=len(reports), capture_ids=len({r["capture_id"] for r in captures}),
                event_rows=len(events), event_ids=len({r["event_id"] for r in events}),
                slope_rows=len(slopes), strong_slope_rows=len(strong),
                strong_slope_ids=len({r["event_id"] for r in strong}),
                strong_capture_ids=len({r["capture_id"] for r in strong}),
                strong_row_median_snr_proxy_db=round(median(
                    finite(r["median_matched_filter_snr_proxy_db"]) for r in strong), 4))


def replay(root):
    manifest = json.loads(fetch.MISKO.read_bytes())
    paths = {}
    for row in manifest["files"]:
        if row["group"] == "misko-core":
            fetch.download(row, root, 1, True)
            paths[row["role"]] = root / row["path"]
    units = json.loads(paths["membership"].read_bytes())["case_ids"]
    cases, seen = {}, set()
    for case in CASES:
        cases[case], obs = frozen(paths[case], case, units)
        check(not seen.intersection(obs), "reused observation across recordings")
        seen.update(obs)
    score(cases, paths)
    narrow = legacy(csv_rows(paths["captures"]), csv_rows(paths["events"]))
    panels = paired(csv_rows(paths["ds30"]))
    fs = frames(csv_rows(paths["fs03"]))
    rx = contrasts(paths["contrasts"])
    orbit = rooftop(csv_rows(paths["later"]), csv_rows(paths["retro"]))
    check(panels["all"]["attempts"] == 455 and panels["release_100"]["attempts"] == 100
          and fs["recordings"] == 477 and rx["recordings"] == 24
          and orbit["labels"] == 46, "incomplete upstream release")
    return dict(upstream_commit=manifest["commit"], legacy_commit=manifest["legacy_commit"],
                legacy=narrow, unique_cfo=len(seen), ds24=cases,
                ds24_controls=rx, ds30_fitted_c=panels, fs03=fs, rooftop=orbit,
                precise_orbit_clock_pairs=0, absolute_cm_validated=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = json.dumps(replay(args.root), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(text+"\n", encoding="utf-8")
    else:
        print(text)
