"""Synthetic ABBA split-reference trials. The monitor has no access to truth."""
import argparse
import json
from hashlib import sha256
from math import atan2, cos, sin, tau
from pathlib import Path

import numpy as np


def latch(cycles):
    """Synthetic signed whole cycles and a unit-magnitude fractional phasor."""
    whole = int(round(cycles))
    angle = tau*(cycles-whole)
    return dict(turns=whole, i=cos(angle), q=sin(angle), locked=True)


def bias_counter(cfg, station, satellite, amount):
    record = next(r for r in cfg["startup_counters"]
                  if r["station"] == station and r["satellite"] == satellite)
    for sample in record["samples"]:
        raw = sample["dut"]
        sample["dut"] = latch(raw["turns"]+atan2(raw["q"], raw["i"])/tau+amount)


def reference(item, wavelength, times, bias=0., slope=0., splitter=0., noise=0., seed=0):
    """Generate independent unwrapped DUT and reference readings for one channel."""
    station = item["station"]
    rng = np.random.default_rng(seed)
    ids = dict(source_id=station+"-pilot", sensor_id=station+"-thermometer",
               reference_chain=station+"-reference")
    pilot = [(.9 if i % 2 == 0 else -.9) for i in range(len(times))]
    samples = []

    def add(t, temp, route, stimulus):
        common = float(rng.uniform(-15, 15)) if noise else 0.
        y = common+bias+slope*(temp-25.)+(splitter if route == "AB" else -splitter)+stimulus
        samples.append(dict(**ids, gps_ns=t, temperature_c=temp, route=route,
                            observed_cycles=y+float(rng.normal(0., noise)), reference_cycles=common))

    for i, temp in enumerate((18., 25., 32.)):
        for j, route in enumerate(("AB", "BA", "BA", "AB")):
            add(times[0]-(12-4*i-j)*1_000_000_000, temp, route, 0.)
    for i, route in enumerate(("AB", "BA", "BA", "AB")):
        add(times[-1]+(i+1)*1_000_000_000, 23., route, .90 if i % 2 == 0 else -.90)
    for i, t in enumerate(times):
        add(t, 20.+10.*i/(len(times)-1), "AB", pilot[i])
    return dict(station=station, satellite=item["satellite"], beam=item["beam"],
                chain=station+"-rx", unwrapped=True, wavelength_m=wavelength,
                reference_sigma_cycles=noise,
                split_reference=dict(**ids, pilot_cycles=pilot, temperature_sigma_c=.02),
                measurements=samples)


def inject(document, mode, seed):
    """Keep the same sky, receiver noise and integer truth across failure cases."""
    cfg = document["carrier"]
    cfg.pop("calibration", None)
    times = [e["gps_ns"] for e in document["epochs"]]
    i = next(j for j, c in enumerate(cfg["evidence"])
             if c["station"] == "test" and c["satellite"] == "1")
    r = reference(cfg["evidence"][i], cfg["wavelength_m"], times, bias=.9, slope=.04,
                  splitter=.23, noise=.001, seed=seed+125)
    cfg["evidence"][i] = r
    h = next(hist for hist in cfg["output_history"]
             if hist["station"] == "test" and hist["satellite"] == "1")
    # The calibrated delay reaches both paths. A fault downstream from
    # the tap changes only the exported history and the live observations.
    fault = {"preexisting": .90, "preexisting_full": 1., "shared_fractional": .90,
             "shared_whole": 1., "shared_negative": -1., "shared_near": .99,
             "shared_near_negative": -.99, "shared_two": 2., "shared_pair": 1.}.get(mode, 0.)
    bias_counter(cfg, "test", "1", .90+(fault if mode.startswith("shared_") else 0.))
    if mode == "missing_origin":
        del cfg["origin_receipts"]
    # Failure upstream of both co-located replicas on one satellite. This
    # leaves their local difference unchanged even with a known reset.
    if mode == "shared_pair":
        tap = next(row for row in cfg["startup_counters"]
                   if row["station"] == "test" and row["satellite"] == "1")
        for reading in tap["samples"]:
            reading["witness"]["turns"] += 1
        for sample in h["samples"]:
            sample["reference_cycles"] += 1.
    if mode == "missing_counter":
        del cfg["startup_counters"]
    for m in h["samples"]:
        m["cycles"] += .90+fault
    for j, e in enumerate(document["epochs"]):
        row = next(r for r in e["observations"] if r["station"] == "test" and r["satellite"] == "1")
        row["phase"]["cycles"] += .90+.04*(-5.+10.*j/(len(times)-1))
        if mode == "shared_pair":
            row["phase"]["witness"]["cycles"] += 1.
        m = r["measurements"][16+j]
        row["phase"]["cycles"] += .90 if mode in ("pilot_bypass", "downstream") else fault
        if mode == "pilot_bypass":
            m["observed_cycles"] -= r["split_reference"]["pilot_cycles"][j]
        elif mode == "out_of_range":
            m["temperature_c"] = 35.
        elif mode == "sensor_shift":
            m["temperature_c"] += 2.
        elif mode == "detected":
            row["phase"]["cycles"] += .90
            m["observed_cycles"] += .90
    if mode == "no_swap":
        for m in r["measurements"][:12]:
            m["route"] = "AB"
    if mode == "post_shift":
        r["measurements"][13]["observed_cycles"] += 1.
    if mode == "legacy":
        del r["split_reference"]


def packets_for_plan(document, truth):
    """Export a synthetic short arc as receiver packets and a separate plan."""
    from copy import deepcopy
    doc = deepcopy(document)
    epochs = doc.pop("epochs")
    schedule = [e["gps_ns"] for e in epochs]
    doc.update({k: epochs[0][k] for k in ("references", "test_station", "anchor")})
    doc.update(max_time_bound_ns=100, schedule_gps_ns=schedule)
    series = {}
    doc["carrier"].pop("calibration", None)
    for name in list(doc["references"])+["test"]:
        packets = []
        for e in epochs:
            t = e["gps_ns"]
            rows = [{k: v for k, v in r.items() if k not in ("gps_ns", "station")}
                    for r in e["observations"] if r["station"] == name]
            monitor = [dict(satellite=c["satellite"], beam=c["beam"],
                            **{k: v for k, v in m.items() if k != "gps_ns"})
                       for c in doc["carrier"]["evidence"] if name == c["station"]
                       for m in c["measurements"] if m["gps_ns"] == t]
            packets.append(dict(station=name, chain=name+"-rx", pps_locked=True,
                                frequency_locked=True, pps_gps_ns=t, sample_since_pps=0,
                                sample_rate_hz=2000000, time_bound_ns=50,
                                observations=rows, phase_monitor=monitor))
        series[name] = packets
    for c in doc["carrier"]["evidence"]:
        c["measurements"] = [m for m in c["measurements"] if m["gps_ns"] not in schedule]
    return doc, truth, series


def sample(directory):
    from arc_study import fixture
    from station_capture import record
    doc, truth = fixture(0, .01, phase_sigma=.002)
    inject(doc, "calibrated", 0)
    plan, _, data = packets_for_plan(doc, truth)
    directory.mkdir(exist_ok=False, parents=True)
    plan["captures"] = {}
    for kind, field in (("counter", "startup_counters"), ("origin", "origin_receipts")):
        files = plan[kind+"_files"] = {}
        evidence = plan["carrier"].pop(field)
        for site in (plan["carrier"]["base"], plan["test_station"]):
            path = directory/(site+"."+kind+"s.json")
            records = [row for row in evidence if row["station"] == site]
            path.write_text(json.dumps(records, indent=2)+"\n", encoding="utf8")
            files[site] = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    for site, packets in data.items():
        source = directory/(site+".input.ndjson")
        source.write_text("".join(json.dumps(p)+"\n" for p in packets), encoding="utf8")
        dest = directory/(site+".ndjson")
        with source.open(encoding="utf8") as f:
            record(f, dest, site, plan["max_time_bound_ns"])
        plan["captures"][site] = dest.name
    for name, value in (("plan", plan), ("truth", [truth])):
        (directory/(name+".json")).write_text(json.dumps(value, indent=2)+"\n", encoding="utf8")


def study(trials):
    from copy import deepcopy
    from arc_study import fixture
    from network_arc import Network, position, score
    modes = ("calibrated", "no_swap", "legacy", "out_of_range", "sensor_shift",
             "post_shift", "detected", "pilot_bypass", "downstream", "preexisting",
             "preexisting_full", "shared_fractional", "shared_whole", "missing_counter",
             "shared_negative", "shared_near", "shared_near_negative", "shared_two",
             "missing_origin", "shared_pair")
    panels = {m: dict(attempts=trials, fixed=0, false_fixes=0, float_only=0, code_only=0,
                      failed=0, startup_veto=0, origin_veto=0, within_1cm=0, fixed_over_1cm=0) for m in modes}
    for seed in range(trials):
        doc, truth = fixture(seed, .01, phase_sigma=.002)
        calibration = Network(doc).calibrate()
        for mode, counter in panels.items():
            d = deepcopy(doc)
            inject(d, mode, seed)
            try:
                result = position(Network(d), calibration, d["carrier"], fix=True)
            except (ValueError, np.linalg.LinAlgError):
                counter["failed"] += 1
                continue
            check = score(result, truth)
            status = result["carrier"]["status"]
            counter["float_only" if status == "float" else status] += 1
            issue = result["carrier"].get("calibration_issue") or ""
            counter["startup_veto"] += int(issue.startswith("startup check:"))
            counter["origin_veto"] += int(issue.startswith("origin check:"))
            counter["fixed_over_1cm"] += int(status == "fixed" and check["error_3d_m"] > .01)
            counter["false_fixes"] += int(check.get("wrong_integer_arcs", 0) > 0)
            counter["within_1cm"] += int(check["error_3d_m"] <= .01)
    return dict(synthetic_only=True, seed_start=0, phase_sigma_m=.002, bias_cycles=.90,
                slope_cycles_per_c=.04, fixture_asymmetry_cycles=.23,
                monitor_sigma_cycles=.001, counter_sigma_m=.0002, panels=panels)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trials", type=int, default=100)
    cli.add_argument("--sample", type=Path, help="Export a synthetic site set instead of a study")
    args = cli.parse_args()
    if args.trials < 1:
        cli.error("Require a positive trial count")
    if args.sample:
        sample(args.sample)
    else:
        print(json.dumps(study(args.trials), indent=2, allow_nan=False))
