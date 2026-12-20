"""Paired synthetic position and integer integrity trials."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import numpy as np

from arc_study import fixture
from network_arc import Network, position, rms, score

PANELS = ("clean", "code_delay", "pre_latch", "unknown_tie", "measured_tie", "wrong_tie", "shared_tie", "noisy")
SHIFT = np.array([.03, 0., 0.])


def tie_for(doc, seed, delta, check=None):
    ties = []
    for i, value in enumerate((delta, delta if check is None else check)):
        error = np.random.default_rng([seed, 9402+i]).uniform(-.0005, .0005, 3)
        ties.append(dict(source_id=f"synthetic-metrology-{i}", station="test", gps_ns=doc["epochs"][0]["gps_ns"],
                         antenna_minus_mark_ecef_m=(value+error).tolist(), bound_3d_m=.001))
    return ties


def trial(seed):
    clean, truth = fixture(seed, .01, phase_sigma=.0002)
    shifted, target = fixture(seed, .01, phase_sigma=.0002, antenna_offset_m=SHIFT)
    delayed = deepcopy(clean)
    for e in delayed["epochs"]:
        row = next(r for r in e["observations"] if r["station"] == "test" and r["satellite"] == "1")
        row["corrected_range_m"] += .025
    data = dict(clean=(clean, truth), code_delay=(delayed, truth),
                pre_latch=fixture(seed, .01, phase_sigma=.0002, pre_latch_cycles=1.),
                unknown_tie=(shifted, target), measured_tie=(shifted, target), wrong_tie=(shifted, target),
                shared_tie=(shifted, target), noisy=fixture(seed, .01, phase_sigma=.002))
    # Calibration uses identical reference observations in all paired trials.
    try:
        calibration = Network(clean).calibrate()
    except (ValueError, np.linalg.LinAlgError) as exc:
        return {k: dict(failure=str(exc)) for k in PANELS}
    reports = {}
    for name in PANELS:
        doc, reference = data[name]
        tie = None if name == "unknown_tie" else tie_for(
            doc, seed, SHIFT if name == "measured_tie" else 0., SHIFT if name == "wrong_tie" else None)
        try:
            sol = position(Network(doc), calibration, doc["carrier"], fix=True, integrity=True, antenna_tie=tie)
        except (ValueError, np.linalg.LinAlgError) as exc:
            reports[name] = dict(failure=str(exc))
            continue
        a = sol["integrity"]
        measured = score(sol, reference)
        reports[name] = dict(error_3d_m=measured["error_3d_m"], fixed=sol["carrier"]["status"] == "fixed",
                             wrong_arcs=measured.get("wrong_integer_arcs"), residual=a["residual_passed"],
                             bias_flag="persistent_bias" in a["position_alerts"], conditional=a["conditional_pass"],
                             primary=a["primary_pass"], disagreement="reference_disagreement" in a["position_alerts"],
                             screened=a["position_screen_passed"], trusted_fix=a["fixed_screen_passed"])
    return reports


def summarize(rows):
    valid = [r for r in rows if "failure" not in r]
    s = dict(attempts=len(rows), solved=len(valid), rms_3d_m=rms([r["error_3d_m"] for r in valid]))
    for k in ("fixed", "residual", "bias_flag", "conditional", "primary", "disagreement", "screened", "trusted_fix"):
        subset = [r for r in valid if r[k]]
        s[k] = len(subset)
        if k in ("fixed", "trusted_fix"):
            s[k+"_wrong"] = sum(r["wrong_arcs"] > 0 for r in subset) if subset else None
        if k in ("residual", "conditional", "primary", "screened"):
            s[k+"_over_cm"] = sum(r["error_3d_m"] > .01 for r in subset)
    return s


def study(n):
    if n < 1:
        raise ValueError("Positive trial count required")
    trials = [trial(i) for i in range(n)]
    return dict(synthetic_only=True, first_seed=0, absolute_cm_validated=False,
                panels={k: summarize([r[k] for r in trials]) for k in PANELS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trials", type=int, default=100)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = study(args.trials)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(report["panels"])
