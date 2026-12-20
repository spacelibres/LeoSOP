"""Freeze GPS baseline predictions without access to the target coordinate files."""
import argparse
import json
from pathlib import Path

import numpy as np

from cors_control import WINDOWS, common, fit, paired_rows, projector, satellites
from cors_net import product_name
from cors_observations import L1, l1_reference, read_site, read_sp3
from cors_week import innovations, links, split
from field_controls import products

DAYS = tuple(range(19, 24))
PAIRS = (("FAIR", "GCGO"), ("HAL1", "MAUI"), ("NYBP", "NYBR"))


def cut_slips(times, labels, residual):
    cuts = set()
    for a, b in links(times, labels):
        delta = residual[b]-residual[a]
        if len(b) < 4:
            cuts.update(b)
        else:
            cuts.update(b[abs(delta-np.median(delta)) >= .5*L1])
    return split(labels, cuts), len(cuts)


def allowed_names():
    return ({a.lower()+"_20.coord.txt" for a, b in PAIRS}
            | {f"{site.lower()}{day:03d}0.25o.gz" for pair in PAIRS for site in pair for day in DAYS}
            | {product_name(day, "FIN") for day in DAYS})


def solve_day(files, day, ref, target, orbits):
    expected, base = l1_reference(files[ref.lower()+"_20.coord.txt"], day=day)
    antennas, obs = {}, {}
    for station in (ref, target):
        antennas[station], obs[station], _ = read_site(files[f"{station.lower()}{day:03d}0.25o.gz"],
                                                       station, day=day, allow_gaps=True, rinex211=True)
    records = []
    for hour in WINDOWS:
        rec = dict(reference=ref, target=target, day=day, gps_hour=hour, target_antenna=antennas[target],
                   reference_match=antennas[ref] == expected)
        records.append(rec)
        t0 = hour*3600
        data = {s: {t: row for t, row in d.items() if t0 <= t < t0+10800} for s, d in obs.items()}
        if any(len(d) != 360 for d in data.values()):
            rec["failure"] = "Incomplete three-hour window"
            continue
        try:
            grid = common(data, reference=ref)
            rec["missing_orbit"] = sorted(set().union(*grid.values())-orbits.keys())
            positions = satellites({t: [s for s in sv if s in orbits] for t, sv in grid.items()},
                                    data, orbits)
            rows = paired_rows(base, target, data, positions, t0, reference=ref, include_code=True)
            t, labels, phase, reference, _, sat = rows[:6]
            labels, cuts = cut_slips(t, labels, innovations(base, rows)[0])
            rec.update(fit(base, sat, reference, phase, projector(t, labels)),
                       epochs=len(np.unique(t)), rows=len(t), cuts=cuts, arcs=len(np.unique(labels)))
        except (ValueError, np.linalg.LinAlgError) as exc:
            rec["failure"] = str(exc)
    return records


def freeze(files):
    if files.keys() != allowed_names():
        raise ValueError("Require exactly the registered inputs, excluding held coordinates")
    records = []
    for day in DAYS:
        orbit = read_sp3(files[product_name(day, "FIN")], day=day)
        for ref, target in PAIRS:
            records.extend(solve_day(files, day, ref, target, orbit))
    return dict(gps_only=True, primary="antenna_match_both_ends", records=records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = freeze(products("cors-blind", args.fetch, include=allowed_names().__contains__))
    with args.out.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    print("attempted", len(result["records"]), "solved", sum("ecef_m" in r for r in result["records"]))
