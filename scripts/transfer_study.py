"""Paired simulations of independent frame clock metrology, including persistent faults."""
import argparse
import json
from pathlib import Path

import numpy as np

from arc_study import fixture
from beam_transfer import M_PER_PS
from network_arc import Network, position, rms, score
from radial_study import instrument

SCENARIOS = ("ground", "transfer", "radius_transfer", "single_beam", "shared", "shared_with_radius")


def simulator(truth, seed, fault=None):
    rng = np.random.default_rng([seed, 8921])
    samples = []
    receiver = {}
    for i, epoch in enumerate(truth["products"]):
        for item in epoch["beams"]:
            sv, beam = item["satellite"], item["beam"]
            # Two signals given different physical origins. Receiver time is
            # arbitrary and is measured again for each epoch on each satellite.
            if (i, sv) not in receiver:
                receiver[i, sv] = rng.normal()*1.e6
            rx = receiver[i, sv]
            path = 1200
            samples.append(dict(satellite=sv, beam=beam, tx_gps_ns=epoch["gps_ns"],
                                burst_id=f"sim-{len(samples)}", receiver_minus_anchor_ps=round(rx),
                                frame_minus_receiver_ps=round(item["clock_m"]/M_PER_PS-rx+path),
                                comparator_bias_ps=path))
    n = len(samples)
    # White comparator errors, one GNSS error per receiver epoch, one
    # calibration offset per receiver and a per-beam comparator bias.
    a = np.zeros((2*n, 5*n))
    columns = {}
    for j, tick in enumerate(samples):
        sv, beam = tick["satellite"], tick["beam"]
        def column(key):
            return columns.setdefault(key, len(columns))
        a[2*j, column(("epoch", sv, tick["tx_gps_ns"]))] = 12.
        a[2*j, column(("electronics", sv))] = 15.
        a[2*j+1, column(("beam", sv, beam))] = 8.
        a[2*j+1, column(("white", j))] = 10.
    noise = a@rng.normal(size=5*n)
    for j, tick in enumerate(samples):
        tick["receiver_minus_anchor_ps"] += round(noise[2*j])
        tick["frame_minus_receiver_ps"] += round(noise[2*j+1])
        if tick["satellite"] == "0":
            if fault == "single_beam" and tick["beam"] == "0":
                tick["frame_minus_receiver_ps"] += round(.1/M_PER_PS)
            if fault in ("shared", "shared_with_radius"):
                tick["receiver_minus_anchor_ps"] += round(.1/M_PER_PS)
    return dict(source_id="simulated-gnss", comparator_id="simulated-frame-monitor",
                time_scale="GPS", anchor=truth["anchor"], observable="frame_clock",
                samples=samples, joint_covariance_ps2=(a@a.T).tolist())


def trial(seed):
    doc, truth = fixture(seed, .01)
    radius = instrument(truth, seed)
    out = {}
    for name in SCENARIOS:
        current = dict(doc)
        if name != "ground":
            current["clock_transfer"] = simulator(truth, seed, name)
        if name in ("radius_transfer", "shared_with_radius"):
            current["radial_observations"] = radius
        try:
            net = Network(current)
            result = position(net, net.calibrate())
        except (ValueError, np.linalg.LinAlgError) as exc:
            out[name] = dict(failure=str(exc))
            continue
        out[name] = score(result, truth)
        if net.transfer:
            values = [abs(b["radial_clock_correlation"]) for p in result["products"] for b in p["beams"]]
            out[name]["max_abs_correlation"] = max(values)
    return out


def summarize(trials):
    stats = {}
    for k in SCENARIOS:
        solved = [t[k] for t in trials if "failure" not in t[k]]
        stats[k] = dict(attempts=len(trials), solved=len(solved),
                        disagreements=sum(t[k].get("failure") == "Ground-only and independent frame clocks disagree"
                                          for t in trials),
                        within_cm=sum(r["error_3d_m"] <= .01 for r in solved),
                        over_cm=sum(r["error_3d_m"] > .01 for r in solved),
                        position_rms_m=rms([r["error_3d_m"] for r in solved]),
                        orbit_rms_m=rms([r["orbit_3d_rms_m"] for r in solved]),
                        beam_rms_m=rms([r["beam_rms_m"] for r in solved]))
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Need positive trial count")
    rows = [trial(seed) for seed in range(args.trials)]
    result = dict(synthetic_only=True, absolute_cm_validated=False, first_seed=0,
                  injected_bias_m=.10, summary=summarize(rows), trials=rows)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(result["summary"], indent=2))
