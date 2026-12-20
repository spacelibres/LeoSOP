"""Three-site single-fault isolation and float baseline replay on a held GPS week."""
import argparse
import json
from pathlib import Path

import numpy as np

from cors_control import BASE, WINDOWS, common, fit, paired_rows, projector, satellites
from cors_observations import L1, L2, l1_reference, light_geometry, read_site, read_sp3
from field_controls import products

TARGET, CHECK = "GODS", "GODE"
SITES = (BASE, TARGET, CHECK)
DAYS = tuple(range(2, 9))
LIMIT = .5
PANELS = ("original", "guarded", "constant", "step", "guarded_step", "base_step", "check_step")


def remove_clocks(times):
    _, index, sizes = np.unique(times, return_inverse=True, return_counts=True)

    def residual(x):
        sums = np.zeros((len(sizes), x.shape[1]))
        np.add.at(sums, index, x)
        return x-(sums/sizes[:, None])[index]
    return residual


def innovations(base, rows):
    # Estimate geometry from code only. No phase or survey truth enters this fit.
    times, _, phase, reference, _, sats, code, _, second = rows
    estimate = fit(base, sats, reference, code, remove_clocks(times))
    distance, _ = light_geometry(sats, np.array(estimate["ecef_m"]))
    return phase-(distance-reference), second-(distance-reference)


def links(times, arcs):
    """Consecutive same-track pairs, grouped by time. No bridging missing epochs."""
    last, grouped = {}, {}
    for j, (t, k) in enumerate(zip(times, arcs, strict=True)):
        if k in last:
            prior = last[k]
            if t-times[prior] != 30:
                raise ValueError("Clock gap or repeated satellite in continuous arc")
            grouped.setdefault(t, []).append((prior, j))
        last[k] = j
    return [np.asarray(v).T for v in grouped.values()]


def changes(before, after, residuals, wavelength):
    step = (residuals[after]-residuals[before])/wavelength
    triples = np.column_stack((step, step[:, 0]-step[:, 1]))
    return triples-np.median(triples, axis=0)


def annotate(groups, residuals, second, events, diagnostics, times, sv):
    """L2 diagnostics after detection. Neither the site nor cuts use these values."""
    flags = []
    for before, after in groups:
        if not any(i in events for i in after):
            continue
        valid = np.isfinite(second[before]).all(axis=1) & np.isfinite(second[after]).all(axis=1)
        l2 = {}
        if valid.sum() >= 4:
            values = changes(before[valid], after[valid], second, L2)
            l2 = dict(zip(after[valid], values.tolist(), strict=True))
        for a, b in zip(before, after, strict=True):
            if b not in events:
                continue
            gf = (residuals[b]-residuals[a])-(second[b]-second[a])
            flags.append(dict(gps_s=int(times[b]), satellite=str(sv[b]), suspected_station=events[b],
                              centered_cycles=diagnostics[b], l2_centered_cycles=l2.get(b),
                              geometry_free_steps_m=[float(x) if np.isfinite(x) else None for x in gf]))
    return flags


def detect(groups, residuals):
    """Three differenced links, two independent. Attribute only a single-endpoint signature."""
    if not np.isfinite(residuals).all() or residuals.shape[1] != 2:
        raise ValueError("Expected two finite station differences")
    events, unsupported, diagnostics = {}, [], {}
    for before, after in groups:
        if len(after) < 4:
            unsupported.extend(map(int, after))
            continue
        delta = changes(before, after, residuals, L1)
        for i in np.flatnonzero((abs(delta) > LIMIT).any(axis=1)):
            a, b, c = delta[i]
            mask = tuple(abs(delta[i]) > LIMIT)
            site = None
            if mask == (True, False, True) and a*c > 0:
                site = TARGET
            if mask == (True, True, False) and a*b > 0:
                site = BASE
            if mask == (False, True, True) and b*c < 0:
                site = CHECK
            events[int(after[i])] = site or "unresolved"
            diagnostics[int(after[i])] = delta[i].tolist()
    return events, unsupported, diagnostics


def split(arcs, cuts):
    """Give each interrupted arc a new nuisance parameter, with no integer rounding."""
    current, labels = {}, []
    count = 0
    for i, k in enumerate(arcs):
        if k not in current or i in cuts:
            current[k] = count
            count += 1
        labels.append(current[k])
    return np.array(labels)


def challenge(arcs):
    # Freeze the longest common arc and its midpoint using availability only.
    values, counts = np.unique(arcs, return_counts=True)
    member = arcs == values[np.argmax(counts)]
    indices = np.flatnonzero(member)
    if len(indices) < 4:
        raise ValueError("No long continuous common arc")
    center = int(indices[len(indices)//2])
    return member, center, member & (np.arange(len(arcs)) >= center)


def experiment(base, target, witness):
    times, labels, phase, reference, _, sats, _, sv, _ = target
    if (not np.array_equal(times, witness[0]) or not np.array_equal(reference, witness[3])
            or not np.array_equal(sv, witness[7])):
        raise ValueError("Mismatched station rows")
    _, arcs = np.unique(np.column_stack((labels, witness[1])), axis=0, return_inverse=True)
    arcs = arcs.reshape(-1)
    pairs = links(times, arcs)
    primary, secondary = innovations(base, target), innovations(base, witness)
    residuals = np.column_stack((primary[0], secondary[0]))
    second = np.column_stack((primary[1], secondary[1]))
    member, center, shifted = challenge(arcs)
    # Inject after the standard lock and dual-frequency screens. A shift at
    # the reference affects both station differences with the opposite sign.
    panels, diagnostic, flags = {}, {}, []
    original = projector(times, arcs)

    def solve(values, projection):
        return fit(base, sats, reference, values, projection)

    for name, delta, scale, site in (
        ("original", member, 0., None), ("constant", member, .99, TARGET),
        ("step", shifted, .99, TARGET), ("base_step", shifted, -.99, BASE),
        ("check_step", shifted, .99, CHECK)):
        offset = np.array({TARGET: (1., 0.), BASE: (-1., -1.), CHECK: (0., 1.),
                           None: (0., 0.)}[site])
        injected = delta[:, None]*(scale*L1*offset)
        observed = phase+injected[:, 0]
        events, unsupported, triples = detect(pairs, residuals+injected)
        if name == "original":
            flags = annotate(pairs, residuals, second, events, triples, times, sv)
        cuts = set(unsupported) | {k for k, who in events.items() if who != CHECK}
        if name in ("original", "step"):
            panels[name] = solve(observed, original)
        tag = {"original": "guarded", "step": "guarded_step"}.get(name, name)
        panels[tag] = solve(observed, projector(times, split(arcs, cuts)) if cuts else original)
        diagnostic[name] = dict(events=len(events), unsupported=len(unsupported), cuts=len(cuts),
                                at_injection=events.get(center) if name.endswith("step") else None)
    return dict(epochs=len(np.unique(times)), common_rows=len(times), arcs=len(np.unique(arcs)),
                original_flags=flags, challenge_satellite=str(sv[center]),
                challenge_gps_s=int(times[center]), challenge_arc_epochs=int(member.sum()),
                detections=diagnostic, panels=panels)


def day_solutions(files, day):
    data, antennas = {}, {}
    for site in SITES:
        antennas[site], data[site], _ = read_site(files[f"{site.lower()}{day:03d}0.25o.gz"],
                                                  site, day=day, allow_gaps=True)
    antenna, base = l1_reference(files["godn_20.coord.txt"], day=day)
    if antenna != antennas[BASE]:
        raise ValueError("Base antenna mismatch")
    orbits = read_sp3(files[f"IGS0OPSFIN_2025{day:03d}0000_01D_15M_ORB.SP3.gz"], day=day)
    results = []
    for hour in WINDOWS:
        start = hour*3600
        stamps = range(start, start+10800, 30)
        missing = {site: sum(t not in data[site] for t in stamps) for site in SITES}
        record = dict(day=day, hour=hour, missing_epochs=missing, target_antenna=antennas[TARGET])
        results.append(record)
        if any(missing.values()):
            record["failure"] = "Incomplete three-station window"
            continue
        selected = {station: {t: obs[t] for t in stamps} for station, obs in data.items()}
        try:
            positions = satellites(common(selected), selected, orbits)
            rows = [paired_rows(base, site, selected, positions, start, include_code=True)
                    for site in (TARGET, CHECK)]
            record.update(experiment(base, *rows))
        except (ValueError, np.linalg.LinAlgError) as exc:
            record["failure"] = str(exc)
    return results


def score(records, truth):
    totals = {}
    complete = [r for r in records if "failure" not in r]
    for row in complete:
        antenna, point = truth[row["day"]]
        if antenna != row["target_antenna"]:
            raise ValueError("Held antenna mismatch")
        for panel in row["panels"].values():
            panel["error_3d_m"] = float(np.linalg.norm(np.subtract(panel["ecef_m"], point)))
    for name in PANELS:
        errors = [r["panels"][name]["error_3d_m"] for r in complete]
        stats = dict(attempted=len(records), solved=len(errors), within_1cm=sum(x <= .01 for x in errors))
        if errors:
            stats.update(rms_m=float(np.sqrt(np.mean(np.square(errors)))),
                         p95_m=float(np.percentile(errors, 95)), maximum_m=max(errors))
        totals[name] = stats
    hits = {site: sum(r["detections"][k]["at_injection"] == site for r in complete)
            for k, site in (("step", TARGET), ("base_step", BASE), ("check_step", CHECK))}
    return dict(starlink=False, integer_fixing=False, frame="ITRF2020 GPS L1 PC",
                target=TARGET, base=BASE, diagnostic_station=CHECK, threshold_cycles=LIMIT,
                attempted=len(records), solved=len(complete), correct_injected_site=hits,
                original_events=sum(r["detections"]["original"]["events"] for r in complete),
                panels=totals, windows=records)


def study(files):
    records = [r for day in DAYS for r in day_solutions(files, day)]
    # Do not read the held survey coordinate until every fit has finished.
    truth = {d: l1_reference(files["gods_20.coord.txt"], day=d) for d in DAYS}
    return score(records, truth)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    report = study(products("cors-week", args.fetch))
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k != "windows"}, indent=2))
