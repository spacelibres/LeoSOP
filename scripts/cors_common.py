"""Common phase steps before station differencing, with a held GPS baseline."""
import argparse
import json
from pathlib import Path

import numpy as np

from cors_control import WINDOWS, common, fit, paired_rows, projector, satellites
from cors_net import SITES as NETWORK, product_name, read_product
from cors_observations import C, L1, l1_reference, light_geometry, read_site, transmit_position
from cors_week import BASE, TARGET, CHECK, SITES, challenge, detect, innovations, links, split
from field_controls import products

DAYS = (9, 11, 12)
REMOTE = [s for s in NETWORK if s not in SITES]
LIMIT = .5


def reference_median(values, minimum):
    """Median where enough independent channels are available. Keep missing entries."""
    count = np.isfinite(values).sum(axis=-1)
    out = np.full(count.shape, np.nan)
    use = count >= minimum
    out[use] = np.nanmedian(values[use], axis=-1)
    return out


def reference_changes(files, orbit, day):
    """Estimate same-satellite phase curvature outside all three local receivers."""
    labels = sorted(orbit)
    remote = []
    for site in REMOTE:
        code = site.lower()
        antenna, xyz = l1_reference(files[code+"_20.coord.txt"], day=day)
        name, obs, _ = read_site(files[f"{code}{day:03d}0.25o.gz"], site, day=day, allow_gaps=True)
        if name != antenna:
            raise ValueError("Remote antenna mismatch")
        phase = np.full((2880, len(labels)), np.nan)
        for j, sv in enumerate(labels):
            data = [(t, row[sv][0], row[sv][1]) for t, row in obs.items()
                    if 3600 <= t < 79200 and sv in row and not row[sv][3]]
            if not data:
                continue
            t, ranges, carrier = np.array(data).T
            sat = transmit_position(orbit[sv][:, :3], t-ranges/C)
            distance, los = light_geometry(sat, xyz)
            use = los @ xyz/np.linalg.norm(xyz) >= np.sin(np.deg2rad(15.))
            phase[t[use].astype(int)//30, j] = (carrier[use]-distance[use])/L1
        delta = np.diff(phase, n=2, axis=0)
        remote.append(delta-reference_median(delta, 4)[:, None])
    correction = reference_median(np.stack(remote, axis=-1), 3)
    return {s: correction[:, j] for j, s in enumerate(labels)}


def support(times, arcs, spacing):
    """Four consecutive epochs in each arc, grouped by first sample after a step."""
    if spacing <= 0 or len(times) != len(arcs):
        raise ValueError("Invalid sampling grid")
    history, grouped = {}, {}
    for i, (t, arc) in enumerate(zip(times, arcs, strict=True)):
        indices = history.get(arc, [])
        if indices and t <= times[indices[-1]]:
            raise ValueError("Reversed or duplicate arc sample")
        if indices and t-times[indices[-1]] != spacing:
            indices = []
        indices = indices[-3:]+[i]
        history[arc] = indices
        if len(indices) == 4:
            grouped.setdefault(times[indices[2]], []).append(indices)
    return [np.asarray(rows).T for rows in grouped.values() if len(rows) >= 4]


def jumps(groups, phase_cycles, remote=None):
    """Centered second differences at each site, with one sample of look-ahead."""
    if phase_cycles.ndim != 2 or not np.isfinite(phase_cycles).all():
        raise ValueError("Expected finite per-site unwrapped phases")
    events = {}
    for a, b, c, d in groups:
        left = phase_cycles[c]-2*phase_cycles[b]+phase_cycles[a]
        right = phase_cycles[d]-2*phase_cycles[c]+phase_cycles[b]
        if remote is not None:
            both = np.isfinite(remote[b]) & np.isfinite(remote[c])
            left[both] -= remote[b[both], None]
            right[both] -= remote[c[both], None]
        left -= np.median(left, axis=0)
        right -= np.median(right, axis=0)
        valid = ((abs(left) > LIMIT) & (abs(right) > LIMIT) & (left*right < 0)
                 & (abs(left+right) <= LIMIT))
        for i in np.flatnonzero(valid.any(axis=1)):
            events[int(c[i])] = {int(j): float((left[i, j]-right[i, j])/2)
                                 for j in np.flatnonzero(valid[i])}
    return events


def experiment(base, base_obs, primary, witness, remote):
    times, labels, phase, reference, _, sats, _, sv, _ = primary
    if any(not np.array_equal(primary[k], witness[k]) for k in (0, 3, 7)):
        raise ValueError("Mismatched stations")
    _, arcs = np.unique(np.column_stack([labels, witness[1]]), axis=0, return_inverse=True)
    arcs = arcs.reshape(-1)
    adjacent = links(times, arcs)
    groups = support(times, arcs, 30)
    # Recover three undifferenced residuals. Each remote site uses the
    # geometry from its code-only solution, never the held survey point.
    common_phase = np.array([base_obs[t][s][1] for t, s in zip(times, sv, strict=True)])-reference
    residual = np.column_stack([innovations(base, r)[0] for r in (primary, witness)])
    raw = np.column_stack([common_phase, common_phase[:, None]+residual])/L1
    # diff(..., n=2)[j] is centered at sample j+1.
    correction = np.array([remote[s][t//30-1] for s, t in zip(sv, times, strict=True)])
    available = np.isfinite(correction)
    member, center, shifted = challenge(arcs)
    outputs = {}
    raw_projection = projector(times, arcs)
    for name, mask, fault in (
            ("original", member, [0, 0, 0]),
            ("pair", shifted, [0, 1, 1]),
            ("negative_pair", shifted, [-1, 0, -1]),
            ("all", shifted, [1, 1, 1]),
            ("constant_pair", member, [0, 1, 1])):
        injected = mask[:, None]*np.array(fault)
        observed = raw+injected
        before = jumps(groups, observed)
        current = jumps(groups, observed, correction)
        diff = (injected[:, 1:]-injected[:, :1])*L1
        old, unsupported, _ = detect(adjacent, residual+diff)
        corrected = phase+diff[:, 0]
        cuts = set(unsupported) | {i for i, site in old.items() if site != CHECK}
        prior = projector(times, split(arcs, cuts)) if cuts else raw_projection
        # Split once, without forcing a sign, integer, or hardware attribution.
        cuts.update(i for i, sites in current.items() if 0 in sites or 1 in sites)
        projection = projector(times, split(arcs, cuts)) if cuts else raw_projection
        result = fit(base, sats, reference, corrected, projection)
        result.update(prior_at_boundary=old.get(center), local_events=len(before),
                      local_at_boundary={SITES[j]: v for j, v in before.get(center, {}).items()},
                      detected_at_boundary={SITES[j]: v for j, v in current.get(center, {}).items()},
                      events=len(current), cuts=len(cuts))
        if name in ("original", "pair"):
            result["uncut"] = fit(base, sats, reference, corrected, raw_projection)
            result["prior"] = fit(base, sats, reference, corrected, prior)
        if name == "original":
            result["candidates"] = [dict(gps_s=int(times[i]), satellite=str(sv[i]),
                                         cycles={SITES[j]: v for j, v in sites.items()})
                                    for i, sites in current.items()]
        outputs[name] = result
    b = next((g[1][i] for g in groups for i in np.flatnonzero(g[2] == center)), None)
    return dict(common_rows=len(times), remote_rows=int(available.sum()),
                remote_at_boundary=bool(b is not None and available[b] and available[center]),
                challenge_gps_s=int(times[center]),
                challenge_satellite=str(sv[center]), supported=any(center in g[2] for g in groups),
                eligible_boundaries=sum(len(g[2]) for g in groups), panels=outputs)


def run_day(files, day):
    antenna, base = l1_reference(files["godn_20.coord.txt"], day=day)
    orbit, excluded = read_product(files[product_name(day, "FIN")], day)
    remote = reference_changes(files, orbit, day)
    data, antennas = {}, {}
    for s in SITES:
        antennas[s], data[s], _ = read_site(files[f"{s.lower()}{day:03d}0.25o.gz"],
                                            s, day=day, allow_gaps=True)
    if antennas[BASE] != antenna:
        raise ValueError("Reference antenna mismatch")
    records = []
    for hour in WINDOWS:
        start = 3600*hour
        row = dict(day=day, hour=hour, excluded_orbits=excluded, target_antenna=antennas[TARGET])
        records.append(row)
        try:
            times = range(start, start+10800, 30)
            if any(t not in data[s] for s in SITES for t in times):
                raise ValueError("Incomplete three-site window")
            selected = {s: {t: {k: v for k, v in data[s][t].items() if k in orbit}
                            for t in times} for s in SITES}
            positions = satellites(common(selected), selected, {s: g[:, :3] for s, g in orbit.items()})
            pairs = [paired_rows(base, s, selected, positions, start, include_code=True)
                     for s in (TARGET, CHECK)]
            row.update(experiment(base, selected[BASE], *pairs, remote))
        except (ValueError, np.linalg.LinAlgError) as exc:
            row["failure"] = str(exc)
    return records


def score(records, held):
    errors = {}
    solved = [r for r in records if "failure" not in r]
    for row in solved:
        antenna, truth = held[row["day"]]
        if row["target_antenna"] != antenna:
            raise ValueError("Target antenna mismatch")
        def add(name, solution):
            delta = float(np.linalg.norm(solution["ecef_m"]-truth))
            solution["error_3d_m"] = delta
            errors.setdefault(name, []).append(delta)
        for name, entry in row["panels"].items():
            add(name, entry)
            if "uncut" in entry:
                add(name+"_uncut", entry["uncut"])
                add(name+"_prior", entry["prior"])
    stats = {k: dict(rms_m=float(np.sqrt(np.mean(np.square(a)))), maximum_m=max(a),
                     within_cm=sum(y <= .01 for y in a)) for k, a in errors.items()}
    for name, sites, sign in (("pair", {TARGET, CHECK}, 1), ("negative_pair", {BASE, CHECK}, -1),
                              ("all", set(SITES), 1), ("constant_pair", {TARGET, CHECK}, 1)):
        for field in ("local_at_boundary", "detected_at_boundary"):
            matched = 0
            for r in solved:
                found = r["panels"][name][field]
                matched += int(set(found) == sites and all(abs(y-sign) < .5 for y in found.values()))
            if name in stats:
                stats[name][field+"_matches"] = matched
    return dict(attempted=len(records), solved=len(solved),
                supported=sum(r["supported"] for r in solved),
                local_events=sum(r["panels"]["original"]["local_events"] for r in solved),
                remote_at_boundary=sum(r["remote_at_boundary"] for r in solved),
                remote_rows=sum(r["remote_rows"] for r in solved),
                events=sum(r["panels"]["original"]["events"] for r in solved),
                common_rows=sum(r["common_rows"] for r in solved), panels=stats)


def study(files):
    records = [r for d in DAYS for r in run_day(files, d)]
    # All positions and cuts are frozen before reading the GODS survey coordinate.
    held = {day: l1_reference(files["gods_20.coord.txt"], day=day) for day in DAYS}
    return dict(gps_only=True, integer_fixing=False, absolute_origin_observable=False,
                days=DAYS, sites=SITES, remote_sites=REMOTE, threshold_cycles=LIMIT,
                summary=score(records, held), windows=records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = study(products("cors-net", args.fetch))
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
