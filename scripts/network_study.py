"""Controlled simulation to test identifiability. Does not ingest field data."""
import argparse
import json
from pathlib import Path

import numpy as np

from network_pnt import solve, evaluate


def fixture(seed=17, noise=0.0):
    rng = np.random.default_rng(seed)
    # Earth-centred synthetic network with a common sky. Each satellite serves
    # two groups of stations. Nominal positions are deliberately displaced.
    names = [f"R{i}" for i in range(14)] + ["test"]
    xy = rng.uniform(-220000, 220000, (len(names), 2))
    sites = np.c_[np.sqrt(6371000.**2-(xy**2).sum(axis=1)), xy]
    sat = np.c_[rng.uniform(6800000, 7120000, 7), rng.uniform(-510000, 510000, (7, 2))]
    shift = rng.normal(0, 15, sat.shape)
    tx = rng.normal(0, 25, (len(sat), 2))
    rx = rng.normal(0, 15, len(sites))
    rx[0] = 0.
    rows = []
    for j, name in enumerate(names):
        for i, sv in enumerate(sat):
            beam = ((j >> (i % 3)) & 1)
            y = np.linalg.norm(sv+shift[i]-sites[j])+rx[j]-tx[i, beam]
            rows.append(dict(station=name, satellite=str(i), beam=str(beam), gps_ns=123456789,
                             corrected_range_m=y+noise*rng.normal(), sigma_m=noise or .001,
                             tx_ecef_m=sv.tolist()))
    epoch = dict(gps_ns=123456789, observations=rows, test_station="test", anchor="R0",
                 references={name: v.tolist() for name, v in zip(names[:-1], sites[:-1])})
    truth = dict(gps_ns=epoch["gps_ns"], station="test", ecef_m=sites[-1].tolist())
    return epoch, truth, shift, tx, rx


def run(trials):
    panels = {}
    for name, noise, bias in [("mm", .001, 0.), ("cm", .01, 0.),
                              ("metre", 1., 0.), ("bias", .001, .10)]:
        errors, formal, orbit, clock = [], [], [], []
        for seed in range(trials):
            epoch, truth, shifts, beams, _ = fixture(seed, noise)
            # Unmodelled target-only propagation error on one beam.
            epoch["observations"][-1]["corrected_range_m"] += bias
            try:
                r = solve(epoch)
            except (ValueError, np.linalg.LinAlgError):
                continue
            errors.append(evaluate(r, truth)["error_3d_m"])
            formal.append(r["formal_3d_rms_m"])
            for i, shift in enumerate(shifts):
                orbit.append(np.linalg.norm(shift-r["orbit_delta_m"][str(i)]))
                for j in range(2):
                    clock.append(r["beam_clock_m"][str(i)][str(j)]-beams[i, j])

        def rms(values):
            return round(float(np.mean(np.square(values))**.5), 7) if values else None

        panels[name] = dict(attempts=trials, solved=len(errors), sigma_m=noise,
                            test_only_bias_m=bias, within_cm=sum(x <= .01 for x in errors),
                            rms_m=rms(errors), predicted_rms_m=rms(formal),
                            orbit_3d_rms_m=rms(orbit), beam_clock_rms_m=rms(clock),
                            p95_m=round(float(np.percentile(errors, 95)), 7) if errors else None)
    return dict(synthetic_only=True, absolute_cm_validated=False, reference_sites=14,
                test_sites=1, satellites=7, beams_per_satellite=2, first_seed=0, panels=panels)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--trials", type=int, default=100)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.trials < 1:
        cli.error("Need at least one trial")
    output = json.dumps(run(args.trials), indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(output+"\n", encoding="utf8")
    print(output)
