"""Survey a static mark and rotating antenna lever arm across separate occupations."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag, solve_triangular
from scipy.stats import chi2, ncx2

from network_arc import solve, vector


def adjust(positions, rotations, covariance):
    """GLS with all six mark and lever coordinates free. No angle or location priors."""
    n = len(positions)
    p = np.array(positions, dtype=float)
    rot = np.asarray(rotations, dtype=float)
    r = np.asarray(covariance, dtype=float)
    if (n < 3 or p.shape != (n, 3) or rot.shape != (n, 3, 3) or r.shape != (3*n, 3*n)
            or not all(np.isfinite(a).all() for a in (p, rot, r))
            or not np.allclose(r, r.T, rtol=1.e-10, atol=0.)
            or not np.allclose(rot @ rot.transpose(0, 2, 1), np.eye(3), atol=1.e-8, rtol=0.)
            or np.any(np.linalg.det(rot) < 0)):
        raise ValueError("Need proper measured rotations and a joint position covariance")
    h = np.hstack((np.tile(np.eye(3), (n, 1)), rot.reshape(3*n, 3)))
    # Subtract a local origin before solving, then restore it for the mark only.
    y = (p-p[0]).ravel()
    w = solve_triangular(np.linalg.cholesky(r), np.column_stack((h, y)), lower=True)
    u, s, vt = np.linalg.svd(w[:, :6], full_matrices=False)
    if s[-1] <= s[0]*1.e-9:
        raise ValueError("Rotations cannot separate mark and lever arm")
    x = vt.T @ ((u.T @ w[:, 6])/s)
    cov = (vt.T/s**2) @ vt
    error = w[:, 6]-w[:, :6]@x
    x[:3] += p[0]
    return x, cov, float(error @ error), float(s[0]/s[-1])


def envelope(cov, probability):
    return float(np.sqrt(chi2.ppf(probability, 3)*np.linalg.eigvalsh(cov)[-1]))


def check_ranges(solution, controls, station, epoch, reserved):
    """External mark-to-target distances are a veto, never fitting observations."""
    source, targets = controls["instrument_id"], controls["targets"]
    n = len(targets)
    if (not isinstance(source, str) or not source.strip() or source in reserved
            or controls["station"] != station or type(controls["gps_ns"]) is not int
            or controls["gps_ns"] != epoch or n < 4):
        raise ValueError("Require an independent range survey at this mark and time")
    seen, y, g = set(), [], []
    for target in targets:
        name, measured = target["id"], target["distance_m"]
        if (not isinstance(name, str) or not name.strip() or name in seen or name in reserved
                or type(measured) not in (int, float) or not np.isfinite(measured) or measured <= 0):
            raise ValueError("Invalid control point")
        seen.add(name)
        diff = np.subtract(solution["mark_ecef_m"], vector(target["ecef_m"]))
        d = np.linalg.norm(diff)
        if d < 1.:
            raise ValueError("Control point too close to survey mark")
        y.append(measured-d)
        g.append(diff/d)
    noise = np.asarray(controls["joint_covariance_m2"], dtype=float)
    if (noise.shape != (n, n) or not np.isfinite(noise).all()
            or not np.allclose(noise, noise.T, rtol=1.e-10, atol=0.)
            or np.linalg.eigvalsh(noise)[0] <= 0.):
        raise ValueError("Need positive definite joint control point uncertainty")
    h = np.array(g)
    r = noise+h@np.asarray(solution["covariance"])[:3, :3]@h.T
    w = solve_triangular(np.linalg.cholesky(r), np.column_stack((h, y)), lower=True)
    s = np.linalg.svd(w[:, :3], compute_uv=False)
    if s[-1] < s[0]*1.e-9:
        raise ValueError("Control points cannot detect translation in every direction")
    stat, threshold = float(w[:, 3]@w[:, 3]), float(chi2.ppf(.999, n))
    power = float(ncx2.sf(threshold, n, (.01*s[-1])**2))
    return dict(chi2=stat, threshold=threshold, disagreement=stat > threshold,
                worst_direction_1cm_power=power, weak_geometry=power < .95,
                controlled_pass=solution["screen_passed"] and stat <= threshold and power >= .95,
                physical_independence_verified=False)


def survey(plan, results):
    """Detect shared antenna tie mistakes independently of the two claimed local ties."""
    runs = plan["occupations"]
    source = plan["orientation_source_id"]
    epochs = [r["gps_ns"] for r in runs]
    if (not isinstance(source, str) or not source.strip() or source == plan["station"]
            or any(type(t) is not int for t in epochs) or epochs != sorted(set(epochs))
            or len(results) != len(runs)):
        raise ValueError("Invalid orientation record or repeated occupation")
    extra = np.asarray(plan["additional_covariance_m2"], dtype=float)
    if (extra.shape != (3*len(runs),)*2 or not np.isfinite(extra).all()
            or not np.allclose(extra, extra.T, rtol=1.e-10, atol=0.)
            or np.linalg.eigvalsh(extra)[0] < -1.e-16 or np.any(np.diag(extra) <= 0)):
        raise ValueError("Need positive setup uncertainty including angular and centering errors")
    p, rot, blocks, ties = [], [], [], []
    for item, sol in zip(runs, results, strict=True):
        report = sol["integrity"]
        if (sol["station"] != plan["station"] or item["gps_ns"] != sol["products"][0]["gps_ns"]
                or not report["residual_passed"] or source in {sol["anchor"], sol["station"]}):
            raise ValueError("Inconsistent receiver, time or residual")
        p.append(vector(report["antenna_ecef_m"]))
        rot.append(item["body_to_ecef"])
        blocks.append(np.asarray(sol["covariance_m2"]))
        ties.append(report["antenna_tie"] or [])
    x, cov, stat, cond = adjust(p, rot, block_diag(*blocks)+extra)
    limit = envelope(cov[3:, 3:], .999)
    checks = []
    for item, matrix, entries in zip(runs, rot, ties, strict=True):
        for tie in entries:
            if tie["source_id"] == source:
                raise ValueError("Orientation source aliases survey calibration")
            difference = float(np.linalg.norm(matrix@x[3:]-tie["antenna_minus_mark_ecef_m"]))
            checks.append(dict(gps_ns=item["gps_ns"], source_id=tie["source_id"],
                               discrepancy_m=difference, threshold_m=limit+tie["bound_3d_m"],
                               passed=difference <= limit+tie["bound_3d_m"]))
    dof = 3*len(runs)-6
    nominal = envelope(cov[:3, :3], .95)
    alerts = []
    if stat > chi2.ppf(.999, dof):
        alerts.append("inconsistent_occupations")
    if any(len(pair) != 2 for pair in ties):
        alerts.append("missing_ties")
    if any(not row["passed"] for row in checks):
        alerts.append("lever_inconsistent")
    if not all(r["integrity"]["position_screen_passed"] for r in results):
        alerts.append("input_position_alert")
    if nominal > .01:
        alerts.append("mark_uncertainty")
    return dict(mark_ecef_m=x[:3].tolist(), lever_body_m=x[3:].tolist(), covariance=cov.tolist(),
                nominal_mark_95_m=nominal, chi2=stat, dof=dof, condition=cond,
                tie_checks=checks, alerts=alerts, screen_passed=not alerts, certified=False,
                common_ecef_translation_observable=False)


def process(plan, arcs, directory):
    if len(arcs) != len(plan["occupations"]):
        raise ValueError("Occupation inventory mismatch")
    previous = -1
    results = []
    for doc in arcs:
        if plan["orientation_source_id"] in doc["epochs"][0]["references"]:
            raise ValueError("Orientation source aliases a radio reference")
        if doc["epochs"][0]["gps_ns"] <= previous:
            raise ValueError("Overlapping or reordered occupations")
        previous = doc["epochs"][-1]["gps_ns"]
        results.append(solve(doc, fix=doc.get("carrier") is not None, integrity=True))
    result = survey(plan, results)
    result["range_check"] = None
    if "control_file" in plan:
        # Only after all antennas, lever and mark are frozen.
        item = plan["control_file"]
        raw = (directory/item["path"]).read_bytes()
        if sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Control point file changed")
        reserved = {plan["orientation_source_id"], plan["station"]}
        for doc in arcs:
            reserved.update(doc["epochs"][0]["references"])
            reserved.update(tie["source_id"] for tie in doc.get("antenna_tie", []))
        result["range_check"] = check_ranges(result, json.loads(raw), plan["station"],
                                              plan["occupations"][0]["gps_ns"], reserved)
    return result


def score_mark(result, plan, path):
    """Read the withheld absolute mark only after estimation and control checks."""
    truth = json.loads(path.read_bytes())
    if truth["station"] != plan["station"] or truth["gps_ns"] != plan["occupations"][0]["gps_ns"]:
        raise ValueError("Mismatched independent mark")
    return float(np.linalg.norm(vector(truth["ecef_m"])-result["mark_ecef_m"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", type=Path, required=True)
    cli.add_argument("--observations", type=Path, required=True)
    cli.add_argument("--truth", type=Path)
    args = cli.parse_args()
    setup = json.loads(args.plan.read_bytes())
    result = process(setup, json.loads(args.observations.read_bytes()), args.plan.parent)
    if args.truth is not None:
        result["mark_error_m"] = score_mark(result, setup, args.truth)
    print(json.dumps(result, indent=2, allow_nan=False))
