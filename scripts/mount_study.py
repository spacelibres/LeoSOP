"""Paired synthetic mount occupations with distinct sky geometries."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from arc_study import fixture
from integrity_study import SHIFT, tie_for
from mount_survey import check_ranges, survey
from network_arc import Network, position, rms

SCENARIOS = ("correct", "shared_wrong_ties", "common_translation", "shared_datum")


def ranges(seed, mark, epoch):
    # Six controls seen from different elevations and azimuths. Noise includes
    # a common instrument offset plus a separate term for each distance.
    rng = np.random.default_rng([seed, 384])
    cov = .00025**2*np.ones((6, 6))+.0005**2*np.eye(6)
    noise = rng.multivariate_normal(np.zeros(6), cov)
    vectors = np.array([[0, 8, 11], [3, -9, 4], [9, 2, -4], [4, 2, -15], [10, 11, 1], [1, -4, -3]])
    targets = [dict(id=f"control-{i}", ecef_m=(mark+v).tolist(),
                    distance_m=float(np.linalg.norm(v)+noise[i])) for i, v in enumerate(vectors)]
    return dict(station="test", gps_ns=epoch, instrument_id="simulated-rangefinder",
                targets=targets, joint_covariance_m2=cov.tolist())


def occupations(seed):
    matrices = Rotation.from_rotvec(np.deg2rad([[0, 0, 0], [0, 55, 0], [0, 0, -55]])).as_matrix()
    plan = dict(station="test", orientation_source_id="simulated-encoder", occupations=[],
                additional_covariance_m2=(np.eye(9)*.0005**2).tolist())
    cases = []
    for j, matrix in enumerate(matrices):
        delta = matrix @ SHIFT
        k = seed+10000*j
        doc, truth = fixture(k, .01, phase_sigma=.0002, layout_seed=seed,
                             start_gps_ns=1400000000000000000+3600*10**9*j, antenna_offset_m=delta)
        plan["occupations"].append(dict(gps_ns=doc["epochs"][0]["gps_ns"], body_to_ecef=matrix.tolist()))
        doc["antenna_tie"] = tie_for(doc, k, delta)
        cases.append((doc, truth))
    return plan, cases


def trial(seed):
    plan, cases = occupations(seed)
    panels = {k: [] for k in SCENARIOS}
    try:
        for j, (doc, _) in enumerate(cases):
            net = Network(doc)
            cal = net.calibrate()
            for name, ties in (("correct", doc["antenna_tie"]),
                               ("shared_wrong_ties", tie_for(doc, seed+10000*j, 0.))):
                sol = position(net, cal, doc["carrier"], fix=True, integrity=True, antenna_tie=ties)
                panels[name].append(sol)
        # An unreported common datum shift of the returned coordinates is
        # indistinguishable from moving the entire monument.
        shifted = panels["common_translation"] = deepcopy(panels["correct"])
        for sol in shifted:
            sol["test_ecef_m"] = (sol["test_ecef_m"]+SHIFT).tolist()
            a = sol["integrity"]
            a["antenna_ecef_m"] = (a["antenna_ecef_m"]+SHIFT).tolist()
        panels["shared_datum"] = shifted
        estimates = {name: survey(plan, results) for name, results in panels.items()}
    except (ValueError, np.linalg.LinAlgError) as exc:
        return {name: dict(failure=str(exc)) for name in SCENARIOS}
    mark = np.asarray(cases[0][1]["ecef_m"])
    epoch = plan["occupations"][0]["gps_ns"]
    controls = ranges(seed, mark, epoch)
    rows = {}
    for name, results in panels.items():
        result = estimates[name]
        control = deepcopy(controls)
        if name == "shared_datum":
            for target in control["targets"]:
                target["ecef_m"] = (target["ecef_m"]+SHIFT).tolist()
        external = check_ranges(result, control, plan["station"], epoch, {plan["orientation_source_id"]})
        rows[name] = dict(all_inputs_passed=all(r["integrity"]["position_screen_passed"] for r in results),
                          range_alarm=external["disagreement"], weak_geometry=external["weak_geometry"],
                          controlled_pass=external["controlled_pass"],
                          rotation_alarm="lever_inconsistent" in result["alerts"],
                          passed=result["screen_passed"], alerts=result["alerts"],
                          mark_error_m=float(np.linalg.norm(result["mark_ecef_m"]-mark)),
                          first_error_m=float(np.linalg.norm(results[0]["test_ecef_m"]-mark)),
                          lever_error_m=float(np.linalg.norm(result["lever_body_m"]-SHIFT)))
    return rows


def summarize(trials):
    summary = {}
    for name in SCENARIOS:
        valid = [r[name] for r in trials if "failure" not in r[name]]
        candidates = [r for r in valid if r["all_inputs_passed"]]
        passed = [r for r in valid if r["passed"]]
        checked = [r for r in valid if r["controlled_pass"]]
        summary[name] = dict(attempts=len(trials), solved=len(valid), all_inputs_passed=len(candidates),
                             range_alarm=sum(r["range_alarm"] for r in valid),
                             weak_geometry=sum(r["weak_geometry"] for r in valid),
                             controlled_pass=len(checked),
                             controlled_over_cm=sum(r["mark_error_m"] > .01 for r in checked),
                             rotation_alarm=sum(r["rotation_alarm"] for r in valid),
                             alarm_among_candidates=sum(r["rotation_alarm"] for r in candidates),
                             passed=len(passed), passed_over_cm=sum(r["mark_error_m"] > .01 for r in passed),
                             first_rms_m=rms([r["first_error_m"] for r in valid]),
                             mark_rms_m=rms([r["mark_error_m"] for r in valid]),
                             lever_rms_m=rms([r["lever_error_m"] for r in valid]))
    return summary


def example(folder):
    plan, cases = occupations(0)
    folder.mkdir(parents=True, exist_ok=False)
    mark = {k: cases[0][1][k] for k in ("station", "gps_ns", "ecef_m")}
    controls = ranges(0, np.array(mark["ecef_m"]), mark["gps_ns"])
    raw = json.dumps(controls, allow_nan=False).encode()
    (folder/"controls.json").write_bytes(raw)
    plan["control_file"] = dict(path="controls.json", sha256=sha256(raw).hexdigest())
    for name, obj in (("setup", plan), ("arcs", [doc for doc, _ in cases]), ("truth", mark)):
        (folder/(name+".json")).write_text(json.dumps(obj, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trials", type=int, default=100)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--sample", type=Path)
    args = cli.parse_args()
    if args.sample:
        example(args.sample)
        raise SystemExit(0)
    if args.trials < 1:
        cli.error("Need positive trial count")
    trials = [trial(i) for i in range(args.trials)]
    report = dict(synthetic_only=True, absolute_cm_validated=False, summary=summarize(trials), trials=trials)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(report["summary"])
