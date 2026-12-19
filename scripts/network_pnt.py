"""Joint network calibration from calibrated common-epoch pseudoranges.

All clock parameters are in equivalent metres relative to a reference receiver.
No ground-truth file is opened until all station solutions are frozen.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import solve_triangular


def vector(point):
    p = np.asarray(point, dtype=float)
    if p.shape != (3,) or not np.isfinite(p).all():
        raise ValueError("Invalid ECEF coordinate")
    return p


def check_epoch(doc):
    t = doc["gps_ns"]
    if type(t) is not int or t < 0:
        raise ValueError("Require integer GPS nanoseconds")
    return t


def validate(doc, *, require_tx=True):
    time = check_epoch(doc)
    refs, test = doc["references"], doc["test_station"]
    if test in refs or doc["anchor"] not in refs:
        raise ValueError("Clock anchor must be a reference. No test station in calibration")
    if len(set(tuple(vector(point)) for point in refs.values())) != len(refs):
        raise ValueError("Co-located receivers cannot count as independent stations")
    used, stations = set(), set()
    for r in doc["observations"]:
        key = (r["station"], r["satellite"], r["beam"])
        if not all(isinstance(k, str) and k.strip() for k in key):
            raise ValueError("Missing station, satellite or beam")
        if key in used or check_epoch(r) != time:
            raise ValueError("Repeated observation or time mismatch")
        used.add(key)
        stations.add(r["station"])
        if require_tx:
            vector(r["tx_ecef_m"])
        for k in ("corrected_range_m", "sigma_m"):
            if not np.isfinite(r[k]) or r[k] <= 0:
                raise ValueError("Require finite positive range and sigma")
    if stations != set(refs) | {test}:
        raise ValueError("Station inventory mismatch")


def fit(initial, model, noise):
    """Iterated weighted least squares without priors or rank-deficient fallback."""
    x = np.array(initial, dtype=float)
    if len(noise) < len(x):
        raise ValueError("Fewer observations than unknowns")
    if noise.ndim == 1:
        def whiten(a):
            return a/noise[:, None]
    else:
        lower = np.linalg.cholesky(noise)

        def whiten(a):
            return solve_triangular(lower, a, lower=True)

    for _ in range(20):
        residual, design = model(x)
        matrix = whiten(np.column_stack((design, residual)))
        u, d, vt = np.linalg.svd(matrix[:, :-1], full_matrices=False)
        if d[-1] <= d[0]*1e-10 or not np.isfinite(d).all():
            raise ValueError("Unobservable orbit/clock geometry or disconnected clock datum")
        delta = vt.T @ ((u.T @ matrix[:, -1])/d)
        if not np.isfinite(delta).all():
            raise ValueError("Numerical failure")
        if np.linalg.norm(delta, np.inf) < 1e-6:
            cov = (vt.T / d**2) @ vt
            return x, cov, dict(condition=float(d[0]/d[-1]), dof=len(residual)-len(x),
                                chi2=float(matrix[:, -1] @ matrix[:, -1]))
        x += delta
    raise ValueError("Network adjustment did not converge")


def unit(delta):
    rho = np.linalg.norm(delta, axis=1)
    if (rho < 1).any():
        raise ValueError("Invalid satellite-receiver geometry")
    return rho, delta/rho[:, None]


def solve(epoch):
    validate(epoch)
    test, anchor = epoch["test_station"], epoch["anchor"]
    refs = {k: vector(v) for k, v in epoch["references"].items()}
    cal = [r for r in epoch["observations"] if r["station"] != test]
    held = [r for r in epoch["observations"] if r["station"] == test]
    if len({r["satellite"] for r in held}) < 4:
        raise ValueError("Need at least four distinct satellites at held station")
    labels = sorted({r["satellite"] for r in cal})
    beams = sorted({(r["satellite"], r["beam"]) for r in cal})
    if any((r["satellite"], r["beam"]) not in beams for r in held):
        raise ValueError("Cannot extrapolate an uncalibrated beam clock")
    orbit = {k: slice(i*3, i*3+3) for i, k in enumerate(labels)}
    beam = {k: 3*len(labels)+i for i, k in enumerate(beams)}
    clocks = {k: 3*len(labels)+len(beams)+i for i, k in enumerate(sorted(set(refs)-{anchor}))}
    size = 3*len(labels)+len(beams)+len(clocks)
    rx = np.array([refs[r["station"]] for r in cal])
    tx = np.array([r["tx_ecef_m"] for r in cal])
    y = np.array([r["corrected_range_m"] for r in cal])
    sigma = np.array([r["sigma_m"] for r in cal])

    def columns(rows, direction):
        h = np.zeros((len(rows), size))
        for i, r in enumerate(rows):
            h[i, orbit[r["satellite"]]] = direction[i]
            h[i, beam[r["satellite"], r["beam"]]] = -1.
            if r["station"] in clocks:
                h[i, clocks[r["station"]]] = 1.
        return h

    def reference_model(x):
        shift = np.array([x[orbit[r["satellite"]]] for r in cal])
        ranges, los = unit(tx+shift-rx)
        h = columns(cal, los)
        # Only clocks enter linearly. The range term already includes the shift.
        clock_start = 3*len(labels)
        return y-ranges-h[:, clock_start:] @ x[clock_start:], h

    state, cov, info = fit(np.zeros(size), reference_model, sigma)
    corrected = np.array([vector(r["tx_ecef_m"])+state[orbit[r["satellite"]]] for r in held])
    target = np.array([r["corrected_range_m"]+state[beam[r["satellite"], r["beam"]]]
                       for r in held])
    instrument = np.diag([r["sigma_m"]**2 for r in held])

    def local_model(x):
        ranges, los = unit(corrected-x[:3])
        return target-ranges-x[3], np.column_stack((-los, np.ones(len(held))))

    # Obtain initial line of sight without a test coordinate. Propagate the
    # full joint covariance, including correlations between orbits and clocks.
    initial = np.r_[np.mean(list(refs.values()), axis=0), 0.]
    estimate, _, _ = fit(initial, local_model, instrument)
    for _ in range(8):
        _, direction = unit(corrected-estimate[:3])
        g = columns(held, direction)
        uncertainty = instrument + g @ cov @ g.T
        updated, position_cov, local = fit(estimate, local_model, uncertainty)
        if np.linalg.norm(updated-estimate) < 1e-5:
            break
        estimate = updated
    else:
        raise ValueError("Held-station covariance iteration did not converge")
    return dict(gps_ns=epoch["gps_ns"], station=test, anchor=anchor,
                test_ecef_m=updated[:3].tolist(), test_clock_m=float(updated[3]),
                formal_3d_rms_m=float(np.sqrt(np.trace(position_cov[:3, :3]))),
                reference_dof=info["dof"], calibration=info, test_fit=local,
                orbit_delta_m={k: state[v].tolist() for k, v in orbit.items()},
                orbit_sigma_m={k: np.sqrt(np.diag(cov)[v]).tolist() for k, v in orbit.items()},
                beam_clock_m={k: {b: float(state[beam[k, b]]) for s, b in beams if s == k}
                              for k in labels},
                beam_sigma_m={k: {b: float(np.sqrt(cov[beam[k, b], beam[k, b]]))
                                  for s, b in beams if s == k} for k in labels},
                receiver_clock_m={anchor: 0., **{k: float(state[v]) for k, v in clocks.items()}})


def evaluate(result, truth):
    if check_epoch(truth) != result["gps_ns"] or result["station"] != truth["station"]:
        raise ValueError("Truth epoch or station mismatch")
    delta = vector(result["test_ecef_m"])-vector(truth["ecef_m"])
    return dict(error_3d_m=float(np.linalg.norm(delta)))


def screen(replay):
    """Data eligibility only. Never invent ranges or beam IDs from tones."""
    s = replay["summary"]
    if s["calibrated_pseudoranges"] or s["beam_ids"] or s["overlapping_pairs"]:
        raise ValueError("Changed StarLoc inventory. Review the actual network records")
    records = [r["coverage"] for r in replay["records"]]
    return dict(screened_epochs=sum(r["epochs"] for r in records),
                max_labels=max(r["max_simultaneous"] for r in records),
                usable_epochs=0, absolute_cm_validated=False,
                reasons=["single array", "no common station epochs", "no calibrated pseudoranges",
                         "no beam identity", "no independent centimetre truth"])


def batch(data, truth_path=None):
    results, seen = [], set()
    for epoch in data:
        key = check_epoch(epoch), epoch["test_station"]
        if key in seen:
            raise ValueError("Duplicate test epoch")
        seen.add(key)
        try:
            results.append(solve(epoch))
        except (ValueError, np.linalg.LinAlgError) as e:
            results.append(dict(gps_ns=key[0], station=key[1], failure=str(e)))
    if not results:
        raise ValueError("No epochs")
    summary = dict(attempts=len(results), solved=sum("failure" not in r for r in results))
    if truth_path:
        truth = json.loads(truth_path.read_bytes())
        keyed = {(check_epoch(t), t["station"]): t for t in truth}
        if len(keyed) != len(truth) or set(keyed) != seen:
            raise ValueError("Need exactly one independent truth record per attempted epoch")
        errors = []
        for r in results:
            if "failure" not in r:
                r.update(evaluate(r, keyed[r["gps_ns"], r["station"]]))
                errors.append(r["error_3d_m"])
        summary.update(within_1cm=sum(e <= .01 for e in errors),
                       rms_3d_m=float(np.mean(np.square(errors))**.5) if errors else None)
    return dict(summary=summary, epochs=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--observations", type=Path)
    mode.add_argument("--screen-starloc", action="store_true")
    cli.add_argument("--truth", type=Path)
    args = cli.parse_args()
    if args.screen_starloc:
        if args.truth:
            cli.error("No station solutions to score in screen mode")
        raw = Path(__file__).resolve().parents[1]/"docs/starloc.json"
        out = screen(json.loads(raw.read_bytes()))
    else:
        out = batch(json.loads(args.observations.read_bytes()), args.truth)
    print(json.dumps(out, allow_nan=False, indent=2))
