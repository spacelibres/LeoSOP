"""A shared jump can disappear in both cross-receiver and cross-site differences."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import numpy as np

from arc_study import fixture
from network_arc import Network, position, score
from split_study import inject

SCENARIOS = ("clean", "both_sites", "pivot", "local_pair", "all_satellites", "from_start")


def modify(doc, mode, seed):
    if mode not in SCENARIOS:
        raise ValueError("Unknown perturbation")
    inject(doc, "shared_pair" if mode == "from_start" else "calibrated", seed)
    if mode in ("clean", "from_start"):
        return
    for epoch in doc["epochs"][2:]:
        for row in epoch["observations"]:
            if "phase" not in row:
                continue
            if mode in ("local_pair", "all_satellites") and row["station"] != "test":
                continue
            sv = "0" if mode == "pivot" else "1"
            if mode != "all_satellites" and row["satellite"] != sv:
                continue
            step = -1. if mode == "pivot" else 1.
            row["phase"]["cycles"] += step
            row["phase"]["witness"]["cycles"] += step


def study(n):
    results = {s: dict(attempted=n, solved=0, fixed=0, code_only=0, float=0,
                       flagged=0, matched_both_sites=0, wrong_labels=0, within_cm=0)
               for s in SCENARIOS}
    for seed in range(n):
        original, truth = fixture(seed, .01, phase_sigma=.002)
        cal = Network(original).calibrate()
        for scenario, totals in results.items():
            d = deepcopy(original)
            modify(d, scenario, seed)
            try:
                sol = position(Network(d), cal, d["carrier"], fix=True)
            except (ValueError, np.linalg.LinAlgError):
                continue
            metrics = score(sol, truth)
            report = sol["carrier"]
            totals["solved"] += 1
            totals[report["status"]] += 1
            totals["within_cm"] += int(metrics["error_3d_m"] <= .01)
            totals["wrong_labels"] += int(metrics.get("wrong_integer_arcs", 0) > 0)
            checks = report["continuity_checks"]
            totals["flagged"] += int(any(not c["passed"] for c in checks))
            sv = "0" if scenario == "pivot" else "1"
            sign = -1. if scenario == "pivot" else 1.
            at = d["epochs"][2]["gps_ns"]
            hits = {c["station"] for c in checks if c["end_gps_ns"] == at
                    and any(j["satellite"] == sv and j["beam"] == "0"
                            and abs(j["delta_cycles"]-sign) < .5 for j in c["jumps"])}
            totals["matched_both_sites"] += int(hits == {"R0", "test"})
    return dict(synthetic_only=True, first_seed=0, phase_sigma_m=.002, code_sigma_m=.01,
                threshold_cycles=.5, scenarios=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Require at least one seed")
    result = study(args.trials)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(result, indent=2))
