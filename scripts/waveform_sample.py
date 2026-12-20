"""Generate a synthetic, disk-backed capture exercise, never field evidence."""
import argparse
from collections import defaultdict
from hashlib import sha256
from base64 import b64encode
import json
from pathlib import Path

import numpy as np

from split_study import sample
from station_capture import record
from waveform import C, SIZE


def generate(folder, *, with_transfer=False):
    sample(folder)
    plan = json.loads((folder/"plan.json").read_bytes())
    stations = list(plan["captures"])
    signals, members, packets = {}, defaultdict(list), {}
    for name in stations:
        packets[name] = [json.loads(line) for line in (folder/(name+".input.ndjson")).read_bytes().splitlines()]
        for t, packet in zip(plan["schedule_gps_ns"], packets[name], strict=True):
            for r in packet["observations"]:
                members[t, r["satellite"], r["beam"]].append(name)
    events = []
    rng = np.random.default_rng(812)
    for n, ((t, sv, beam), sites) in enumerate(sorted(members.items())):
        events.append(dict(gps_ns=t, satellite=sv, beam=beam, burst_id=f"sim-{n}", center_hz=11325000000,
                           stations=sites))
        signals[t, sv, beam] = n, rng.normal(size=SIZE)+1j*rng.normal(size=SIZE)
    if with_transfer:
        from transfer_study import simulator
        # Only this fixture producer can use the simulated clock states.
        transfer = simulator(json.loads((folder/"truth.json").read_bytes())[0], 0)
        transmitted = {(r["tx_gps_ns"], r["satellite"], r["beam"]): r for r in transfer["samples"]}
        for event in events:
            event["tx_gps_ns"] = event["gps_ns"]
            tick = transmitted[event["gps_ns"], event["satellite"], event["beam"]]
            tick["burst_id"] = event["burst_id"]
        path = folder/"sim-clock-transfer.json"
        path.write_text(json.dumps(transfer), encoding="utf8")
        plan["clock_transfer_file"] = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    mapping = folder/"assignments.json"
    mapping.write_text(json.dumps(dict(source_id="synthetic-schedule", events=events)), encoding="utf8")
    plan["burst_file"] = dict(path=mapping.name, sha256=sha256(mapping.read_bytes()).hexdigest())
    plan["max_baseline_m"] = 600000.
    plan["pps_files"] = {}
    for i, name in enumerate(stations):
        lines = []
        rate = packets[name][0]["sample_rate_hz"]
        start = plan["schedule_gps_ns"][0]//10**9-1
        stop = plan["schedule_gps_ns"][-1]//10**9+1
        pulses = [dict(gps_ns=s*10**9, counter=(s-start)*rate, locked=True,
                       offset_ns=i-7, uncertainty_ns=10., wander_ns=5.)
                  for s in range(start, stop+1)]
        log = dict(station=name, chain=packets[name][0]["chain"], sample_rate_hz=rate,
                   oscillator_id="sim-clock-"+name, monitor_id="sim-tic-"+name, pulses=pulses)
        path = folder/(name+".pps.json")
        with path.open("x", encoding="utf8") as stream:
            json.dump(log, stream)
        plan["pps_files"][name] = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
        for t, p in zip(plan["schedule_gps_ns"], packets[name], strict=True):
            p["waveforms"] = []
            p["sample_counter"] = (p["pps_gps_ns"]//10**9-start)*rate+p["sample_since_pps"]
            for r in p["observations"]:
                n, x = signals[t, r["satellite"], r["beam"]]
                f = 750.*i
                carrier = np.exp(2j*np.pi*(f*np.arange(SIZE)/rate+.123*i))
                y = x*carrier+.3*(rng.normal(size=SIZE)+1j*rng.normal(size=SIZE))
                raw = y.astype("<c8").tobytes()
                count = round(rate*r["corrected_range_m"]/C)
                p["waveforms"].append(dict(satellite=r["satellite"], beam=r["beam"], burst_id=f"sim-{n}",
                                           center_hz=11325000000, frequency_offset_hz=f,
                                           start_pps_gps_ns=t, continuous_lock=True,
                                           first_sample_counter=p["sample_counter"]+count,
                                           start_sample_since_pps=count,
                                           samples_b64=b64encode(raw).decode("ascii")))
            lines.append(json.dumps(p))
        dest = folder/(name+".wave.ndjson")
        record(lines, dest, name, plan["max_time_bound_ns"])
        plan["captures"][name] = dest.name
    (folder/"wave-plan.json").write_text(json.dumps(plan, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--with-transfer", action="store_true", help="simulate paired receiver and frame tags")
    args = parser.parse_args()
    generate(args.directory, with_transfer=args.with_transfer)
