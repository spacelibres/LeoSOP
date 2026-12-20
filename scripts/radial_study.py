"""Controlled short LEO arcs with a separate noisy radius channel."""
import argparse
import json
from pathlib import Path

import numpy as np

from arc_study import fixture
from network_arc import solve, score

PANELS = ("code", "independent", "biased")
COMMON, WHITE = .008, .006


def instrument(truth, seed, bias=0.):
    rng = np.random.default_rng([seed, 8741])
    offsets = {s: rng.normal()*COMMON for s in truth["products"][0]["orbits"]}
    records = []
    for epoch in truth["products"]:
        for s, sat in epoch["orbits"].items():
            y = np.linalg.norm(sat["ecef_m"])+offsets[s]+rng.normal()*WHITE
            records.append(dict(satellite=s, gps_ns=epoch["gps_ns"],
                                radius_m=float(y+(bias if s == "0" else 0.))))
    labels = np.array([r["satellite"] for r in records])
    cov = COMMON**2*(labels[:, None] == labels)+WHITE**2*np.eye(len(labels))
    return dict(source_id="synthetic-orbit", quantity="geocentric_radius_m",
                time_scale="GPS", samples=records, covariance_m2=cov.tolist())


def trial(seed):
    document, truth = fixture(seed, .01)
    result = {}
    for name in PANELS:
        data = dict(document)
        if name != "code":
            data["radial_observations"] = instrument(truth, seed, .10 if name == "biased" else 0.)
        try:
            output = solve(data)
        except (ValueError, np.linalg.LinAlgError) as exc:
            result[name] = dict(failure=str(exc))
            continue
        delta = []
        for p, t in zip(output["products"], truth["products"], strict=True):
            clocks = {(b["satellite"], b["beam"]): b["clock_m"] for b in t["beams"]}
            delta.extend(b["clock_m"]-clocks["0", b["beam"]] for b in p["beams"] if b["satellite"] == "0")
        result[name] = dict(**score(output, truth), sv0_mean_clock_error_m=float(np.mean(delta)),
                            formal_3d_rms_m=output["formal_3d_rms_m"])
    if "failure" not in result["independent"] and "failure" not in result["biased"]:
        result["bias_clock_shift_m"] = (result["biased"]["sv0_mean_clock_error_m"]
                                        -result["independent"]["sv0_mean_clock_error_m"])
    return result


def summarize(trials):
    summary = {}
    for name in PANELS:
        valid = [r[name] for r in trials if "failure" not in r[name]]
        stats = summary[name] = dict(attempts=len(trials), solved=len(valid),
                                    within_cm=sum(r["error_3d_m"] <= .01 for r in valid))
        if valid:
            for k in ("orbit_3d_rms_m", "beam_rms_m", "error_3d_m", "formal_3d_rms_m"):
                stats[k] = float(np.sqrt(np.mean([r[k]**2 for r in valid])))
    changes = [r["bias_clock_shift_m"] for r in trials if "bias_clock_shift_m" in r]
    summary["paired_bias_count"] = len(changes)
    summary["median_bias_clock_shift_m"] = float(np.median(changes)) if changes else None
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trials", type=int, default=30)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.trials < 1:
        cli.error("Positive trial count required")
    trials = [trial(i) for i in range(args.trials)]
    report = dict(synthetic_only=True, first_seed=0, common_m=COMMON, white_m=WHITE,
                  summary=summarize(trials), trials=trials)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
