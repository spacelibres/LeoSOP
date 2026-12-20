"""Paired synthetic tests of phase fixing, including wrong-model controls."""
import argparse
import json
from pathlib import Path

import numpy as np

from arc_study import fixture
from network_arc import Network, position, rms, score


def case(seed, sigma, fault="none"):
    doc, truth = fixture(seed, .01, phase_sigma=sigma)
    for e in doc["epochs"]:
        row = next(r for r in e["observations"] if r["station"] == "test" and r["satellite"] == "1")
        if fault == "slip" and e["gps_ns"] >= doc["epochs"][2]["gps_ns"]:
            row["phase"]["cycles"] += 1.
        elif fault in ("bias", "calibrated", "uncertain", "blind", "transient", "unmonitored"):
            # Equipment delay, not a change to the injected integer.
            row["phase"]["cycles"] += .90
    if fault in ("calibrated", "uncertain"):
        calibration = next(c for c in doc["carrier"]["calibration"]
                           if c["station"] == "test" and c["satellite"] == "1")
        if fault == "calibrated":
            calibration.update(bias_cycles=.90, sigma_cycles=.02)
        else:
            calibration.update(sigma_cycles=.5)
    # A monitor that sees a transient can veto it. A monitor blind to the
    # affected path is deliberately wrong in the blind control.
    if fault in ("transient", "unmonitored"):
        ev = next(r for r in doc["carrier"]["evidence"]
                  if r["station"] == "test" and r["satellite"] == "1")
        if fault == "unmonitored":
            ev["measurements"] = ev["measurements"][:16]
        else:
            for row in ev["measurements"][16:]:
                row["observed_cycles"] += .90
    if fault in ("bias", "calibrated"):
        evidence = next(r for r in doc["carrier"]["evidence"]
                        if r["station"] == "test" and r["satellite"] == "1")
        h = next(r for r in doc["carrier"]["output_history"]
                 if r["station"] == "test" and r["satellite"] == "1")
        from split_study import bias_counter
        bias_counter(doc["carrier"], "test", "1", .90)
        for m in h["samples"]:
            m["cycles"] += .90
        for row in evidence["measurements"]:
            row["observed_cycles"] += .90
    return doc, truth


def run(trials):
    controls = [("clean", .0002, "none"), ("noisy", .002, "none"),
                ("weak", .005, "none"), ("slip", .0002, "slip"), ("bias", .002, "bias"),
                ("calibrated", .002, "calibrated"), ("uncertain", .002, "uncertain"),
                ("transient", .002, "transient"), ("unmonitored", .002, "unmonitored"),
                ("blind", .002, "blind")]
    errors = {name: [] for name, _, _ in controls}
    records = {name: dict(attempts=trials, phase_sigma_m=sigma, fault=fault,
                          fixed=0, false_fixes=0, float_only=0, code_only=0, failed=0)
               for name, sigma, fault in controls}
    for seed in range(trials):
        calibration = None
        for name, sigma, fault in controls:
            d, truth = case(seed, sigma, fault)
            counts = records[name]
            try:
                net = Network(d)
                # Phase RNG is separate. Every panel uses the identical reference code.
                if calibration is None:
                    calibration = net.calibrate()
                result = position(net, calibration, d["carrier"], fix=True)
            except (ValueError, np.linalg.LinAlgError):
                counts["failed"] += 1
                continue
            check = score(result, truth)
            phase = result["carrier"]
            mode = phase["status"]
            counts["float_only" if mode == "float" else mode] += 1
            counts["false_fixes"] += int(check.get("wrong_integer_arcs", 0) > 0)
            float_error = float(np.linalg.norm(np.subtract(phase["float_test_ecef_m"], truth["ecef_m"])))
            errors[name].append((check["error_3d_m"], float_error))
    for name, pairs in errors.items():
        final = [p[0] for p in pairs]
        floating = [p[1] for p in pairs]
        records[name].update(within_1cm=sum(e <= .01 for e in final), rms_m=rms(final),
                             p95_m=float(np.percentile(final, 95)) if pairs else None,
                             before_validation_float_rms_m=rms(floating),
                             before_validation_float_within_1cm=sum(e <= .01 for e in floating))
    return dict(synthetic_only=True, absolute_cm_validated=False, seed_start=0,
                code_sigma_m=.01, rate_sigma_mps=.001, carrier_hz=11325000000, panels=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args()
    if args.sample:
        args.sample.mkdir(parents=True, exist_ok=True)
        for filename, d in zip(("observations", "truth"), case(0, .0002)):
            (args.sample/f"{filename}.json").write_text(json.dumps([d]), encoding="utf8")
    else:
        if args.trials < 1:
            parser.error("Need at least one trial")
        print(json.dumps(run(args.trials), indent=2, allow_nan=False))
