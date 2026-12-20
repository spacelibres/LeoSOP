"""Three-station GPS timing control, with a held L1 phase-center reference."""
import argparse
import json
from pathlib import Path

import numpy as np

from cors_observations import (C, l1_reference, light_geometry, read_site, read_sp3,
                               transmit_position)
from field_controls import products


BASE = "GODN"
TARGETS = ("GODS", "GODE")
WINDOWS = tuple(range(1, 22, 3))
PANELS = ("equal_epoch", "code_timed")


def common(data, *, reference=BASE):
    """Use all three sites on an identical, complete 30 s grid in both panels."""
    times = sorted(data[reference])
    if any(sorted(d) != times for d in data.values()):
        raise ValueError("Missing or misaligned station epoch")
    return {t: sorted(set.intersection(*(set(d[t]) for d in data.values()))) for t in times}


def satellites(grid, data, orbits):
    positions = {site: {} for site in data}
    for sv in sorted(set().union(*grid.values())):
        t = np.array([k for k, names in grid.items() if sv in names and 3600 <= k < 79200])
        if not len(t):
            continue
        for site, obs in data.items():
            tx = t - np.array([obs[k][sv][0] for k in t])/C
            pos = transmit_position(orbits[sv], tx)
            positions[site].update({(int(k), sv): p for k, p in zip(t, pos)})
    return positions


def paired_rows(base, target, data, positions, start, *, include_code=False, reference=BASE):
    ids = [k for k in positions[reference] if start <= k[0] < start+10800]
    ids.sort()
    s0 = np.array([positions[reference][k] for k in ids])
    distance, unit = light_geometry(s0, base)
    mask = unit @ (base/np.linalg.norm(base)) >= np.sin(np.deg2rad(15.))
    times = np.array([k[0] for k in ids])
    unique, ix, counts = np.unique(times[mask], return_inverse=True, return_counts=True)
    mask[mask] = counts[ix] >= 4
    selected = [k for k, use in zip(ids, mask) if use]
    if not selected:
        raise ValueError("No shared geometry")
    previous, arcs, phase = {}, [], []
    n = 0
    for t, sv in selected:
        a, b = data[reference][t][sv], data[target][t][sv]
        gf = None if a[2] is None or b[2] is None else (b[1]-a[1])-(b[2]-a[2])
        prior, last, label = previous.get(sv, (-1, None, None))
        if (t-prior != 30 or a[3] or b[3]
                or (gf is not None and last is not None and abs(gf-last) > .05)):
            label, n = n, n+1
        previous[sv] = t, gf, label
        arcs.append(label)
        phase.append(b[1]-a[1])
    rows = (times[mask], np.array(arcs), np.array(phase), distance[mask],
            s0[mask], np.array([positions[target][k] for k in selected]))
    if not include_code:
        return rows
    l2 = []
    for t, sv in selected:
        a, b = data[reference][t][sv][2], data[target][t][sv][2]
        l2.append(np.nan if a is None or b is None else b-a)
    return (*rows, np.array([data[target][t][sv][0]-data[reference][t][sv][0] for t, sv in selected]),
            np.array([sv for _, sv in selected]), np.array(l2))


def projector(times, labels):
    """Remove epoch clocks and satellite arc constants in the same metric."""
    unique, lookup, sizes = np.unique(times, return_inverse=True, return_counts=True)
    def demean(values):
        sums = np.zeros((len(unique), values.shape[1]))
        np.add.at(sums, lookup, values)
        return values - (sums/sizes[:, None])[lookup]
    design = demean(np.eye(int(labels.max())+1)[labels])
    u, singular, _ = np.linalg.svd(design, full_matrices=False)
    keep = singular > np.finfo(float).eps * max(design.shape) * singular[0]
    u = u[:, keep]
    def residual(values):
        v = demean(values)
        return v - u @ (u.T @ v)
    return residual


def fit(base, positions, ranges, phase, project):
    """Estimate three coordinates only. Never round ambiguities to integers."""
    site = base.copy()
    for _ in range(6):
        distance, los = light_geometry(positions, site)
        y = phase-(distance-ranges)
        block = project(np.column_stack((-los, y)))
        a, b = block[:, :3], block[:, 3]
        step, _, rank, _ = np.linalg.lstsq(a, b, rcond=1e-10)
        if rank != 3 or not np.isfinite(step).all():
            raise ValueError("Unobservable baseline")
        site += step
        if np.linalg.norm(step) < 1e-6:
            return dict(ecef_m=site.tolist(), residual_rms_m=float(np.sqrt(np.mean(b*b))))
    raise ValueError("Baseline failed to converge")


def estimate(base, data, orbits):
    grid = common(data)
    positions = satellites(grid, data, orbits)
    records = []
    for target in TARGETS:
        for hour in WINDOWS:
            t, arcs, phase, ranges, naive, timed = paired_rows(base, target, data, positions, hour*3600)
            project = projector(t, arcs)
            result = dict(target=target, start_hour_gps=hour, epochs=len(set(t)),
                          rows=len(t), arcs=len(set(arcs)))
            for panel, antenna in zip(PANELS, (naive, timed)):
                try:
                    result[panel] = fit(base, antenna, ranges, phase, project)
                except ValueError as exc:
                    result[panel] = dict(failure=str(exc))
            records.append(result)
    counts = [len(s) for s in grid.values()]
    return dict(epochs=len(grid), common_gps_rows=sum(counts), min_common_gps=min(counts),
                max_common_gps=max(counts), at_least_four=sum(n >= 4 for n in counts)), records


def score(records, refs, antennas, base):
    """Held coordinates are introduced only after all panels have been estimated."""
    summary, windows = {}, []
    for target in TARGETS:
        antenna, point = refs[target]
        stats = summary[target] = dict(baseline_m=float(np.linalg.norm(point-base)),
                                       reference_antenna=antenna, recorded_antenna=antennas[target],
                                       antenna_match=antenna == antennas[target])
        errors = {panel: [] for panel in PANELS}
        for record in records:
            if record["target"] != target:
                continue
            window = record.copy()
            for panel in PANELS:
                solution = record[panel]
                if "failure" not in solution:
                    e = float(np.linalg.norm(np.subtract(solution["ecef_m"], point)))
                    errors[panel].append(e)
                    window[panel] = dict(solution, error_3d_m=e)
            windows.append(window)
        for panel, values in errors.items():
            metric = dict(attempted=len(WINDOWS), solved=len(values), within_1cm=sum(e <= .01 for e in values))
            if values:
                metric.update(rms_m=float(np.sqrt(np.mean(np.square(values)))),
                              p95_m=float(np.percentile(values, 95)), max_m=max(values))
            stats[panel] = metric
    return summary, windows


def study(files):
    observations, antennas, clocks = {}, {}, {}
    for site in (BASE, *TARGETS):
        antennas[site], observations[site], clocks[site] = read_site(files[site.lower()+"0010.25o.gz"], site)
    orbit, = [p for name, p in files.items() if name.endswith(".SP3.gz")]
    antenna, base = l1_reference(files[BASE.lower()+"_20.coord.txt"])
    if antennas[BASE] != antenna:
        raise ValueError("Base antenna mismatch")
    common_summary, records = estimate(base, observations, read_sp3(orbit))
    refs = {k: l1_reference(files[k.lower()+"_20.coord.txt"]) for k in TARGETS}
    summary, windows = score(records, refs, antennas, base)
    offsets = [abs(v-clocks[BASE][t])*1e6 for t, v in clocks["GODS"].items()]
    return dict(gps_day="2025-01-01", starlink=False, integer_fixing=False, base=BASE,
                held_antenna_point="GPS L1 PC ITRF2020 at 2025.0", nominal_grid=common_summary,
                godn_gods_clock_delta_us=dict(epochs=len(offsets), median=float(np.median(offsets)),
                                               maximum=max(offsets)),
                baselines=summary, windows=windows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = study(products("cors", args.fetch))
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k != "windows"}, indent=2))
