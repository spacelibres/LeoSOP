"""Record time-tagged observables from receiver stdout and join short static arcs.

Each site runs the recorder locally. Never align stations with PC arrival times.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from network_arc import Network
import pps_evidence
import radial
from beam_transfer import bind_events, load_transfer
from waveform import audit, capture_clips, load_schedule

NS = 1_000_000_000


def epoch(packet, station, limit):
    if packet["station"] != station or not isinstance(packet["chain"], str) or not packet["chain"].strip():
        raise ValueError("Wrong station or hardware chain")
    if packet["pps_locked"] is not True or packet["frequency_locked"] is not True:
        raise ValueError("Missing PPS or frequency lock")
    pps, sample, rate, bound = (packet[k] for k in (
        "pps_gps_ns", "sample_since_pps", "sample_rate_hz", "time_bound_ns"))
    if (any(type(x) is not int for x in (pps, sample, rate, bound))
            or pps < 0 or pps % NS or not 0 <= sample < rate or not 0 <= bound <= limit):
        raise ValueError("Invalid PPS/sample time or clock uncertainty")
    offset, remainder = divmod(sample*NS, rate)
    if remainder:
        raise ValueError("Fractional nanosecond epoch needs receiver-side resampling")
    if not packet["observations"]:
        raise ValueError("Empty station observation set")
    for r in packet["observations"]:
        if "station" in r or "gps_ns" in r:
            raise ValueError("Ambiguous station or time")
        if "phase" in r and r["phase"].get("chain") != packet["chain"]:
            raise ValueError("Phase chain does not match acquisition")
    return pps+offset


def record(source, output, station, limit):
    """Write an exclusive journal. No completion record after any invalid packet."""
    digest = sha256()
    count, previous, chain = 0, -1, None
    with output.open("xb") as f:
        for line in source:
            packet = json.loads(line)
            time = epoch(packet, station, limit)
            if time <= previous or (chain and chain != packet["chain"]):
                raise ValueError("Non-monotone series or receiver change")
            previous, chain = time, packet["chain"]
            capture_clips(packet, output, count)
            body = (json.dumps(packet, sort_keys=True, allow_nan=False)+"\n").encode()
            digest.update(body)
            f.write(body)
            f.flush()
            count += 1
        if not count:
            raise ValueError("No samples")
        f.write((json.dumps(dict(count=count, sha256=digest.hexdigest()))+"\n").encode())
    return digest.hexdigest()


def read_station(path, station, limit):
    lines = path.read_bytes().splitlines(keepends=True)
    if len(lines) < 2:
        raise ValueError("Incomplete station capture")
    digest = sha256(b"".join(lines[:-1])).hexdigest()
    if json.loads(lines[-1]) != dict(count=len(lines)-1, sha256=digest):
        raise ValueError("Incomplete or altered station capture")
    packets = [json.loads(line) for line in lines[:-1]]
    stamps = [epoch(p, station, limit) for p in packets]
    if stamps != sorted(set(stamps)) or len({p["chain"] for p in packets}) != 1:
        raise ValueError("Station clock reversal or equipment change")
    return dict(zip(stamps, packets)), digest


def load_plan(path):
    """Read station-specific counter files, pinned before the arc is assembled."""
    plan = json.loads(path.read_bytes())
    if "clock_transfer" in plan:
        raise ValueError("Require a separately pinned frame-clock transfer file")
    if "clock_transfer_file" in plan:
        plan["clock_transfer"] = load_transfer(path.parent, plan["clock_transfer_file"])
    if "antenna_tie" in plan:
        raise ValueError("Use a separate pinned antenna tie")
    if "antenna_tie_files" in plan:
        plan["antenna_tie"] = []
        for item in plan["antenna_tie_files"]:
            raw = (path.parent/item["path"]).read_bytes()
            if sha256(raw).hexdigest() != item["sha256"]:
                raise ValueError("Antenna tie differs from plan")
            plan["antenna_tie"].append(json.loads(raw))
    if "radial_observations" in plan:
        raise ValueError("Use a separate pinned radius file")
    if "radial_file" in plan:
        plan["radial_observations"] = radial.read(path.parent, plan["radial_file"])
    if "pps_evidence" in plan:
        raise ValueError("Supply separate PPS logs")
    if "pps_files" in plan:
        plan["pps_evidence"] = pps_evidence.load(path.parent, plan["pps_files"])
    if "burst_schedule" in plan:
        raise ValueError("Require a separate burst assignment file")
    if "burst_file" in plan:
        plan["burst_schedule"] = load_schedule(path.parent, plan["burst_file"])
    cfg = plan.get("carrier", {})
    for field, name in (("startup_counters", "counter_files"), ("origin_receipts", "origin_files")):
        if field in cfg:
            raise ValueError(f"Use separate {name} for station capture")
        if name in plan:
            cfg[field] = read_evidence(path.parent, plan[name], {plan["test_station"], cfg["base"]})
    return plan


def read_evidence(folder, files, stations):
    if not isinstance(files, dict) or files.keys() != stations:
        raise ValueError("Missing or unexpected evidence station")
    counters = []
    for station, item in files.items():
        raw = (folder/item["path"]).read_bytes()
        if sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Receiver evidence file differs from plan")
        rows = json.loads(raw)
        if not isinstance(rows, list) or not rows or any(r["station"] != station for r in rows):
            raise ValueError("Evidence belongs to a different station")
        counters.extend(rows)
    return counters


def assemble(plan, captures, *, require_waveform=False, require_pps=False):
    # The predeclared schedule prevents a missing station or an entire missing
    # epoch being hidden by a set intersection.
    schedule = plan["schedule_gps_ns"]
    if (not schedule or not all(type(t) is int for t in schedule)
            or schedule != sorted(set(schedule))):
        raise ValueError("Invalid capture schedule")
    stations = set(plan["references"]) | {plan["test_station"]}
    if captures.keys() != stations:
        raise ValueError("Station inventory mismatch")
    limit = plan["max_time_bound_ns"]
    if type(limit) is not int or limit < 0:
        raise ValueError("Invalid hardware time bound")
    series, checks = {}, {}
    for station, path in captures.items():
        series[station], checks[station] = read_station(path, station, limit)
        if list(series[station]) != schedule:
            raise ValueError("Station times differ from scheduled common epochs")
    if len({s[schedule[0]]["chain"] for s in series.values()}) != len(series):
        raise ValueError("Duplicate receiver chain")
    arc = {k: deepcopy(plan[k]) for k in ("orbit0", "orbit_gps_ns", "carrier", "gravity_model") if k in plan}
    arc.update(epochs=[], station_sha256=checks)
    if "antenna_tie_files" in plan or "clock_transfer_file" in plan:
        devices = stations | {s[schedule[0]]["chain"] for s in series.values()}
        for item in plan.get("pps_evidence", {}).values():
            devices.update([item["oscillator_id"], item["monitor_id"]])
        for field, label in (("startup_counters", "recorder_id"), ("origin_receipts", "controller_id")):
            devices.update(r[label] for r in plan.get("carrier", {}).get(field, []))
        for channel in plan.get("carrier", {}).get("evidence", []):
            for sample in channel["measurements"]:
                devices.update(sample[k] for k in ("reference_chain", "source_id", "sensor_id") if k in sample)
    if "antenna_tie_files" in plan:
        from position_integrity import check_ties
        check_ties(plan["antenna_tie"], plan["test_station"], schedule[0], devices)
        arc["antenna_tie"] = deepcopy(plan["antenna_tie"])
        arc["antenna_tie_sha256"] = [item["sha256"] for item in plan["antenna_tie_files"]]
        devices.update(item["source_id"] for item in plan["antenna_tie"])
    if "clock_transfer_file" in plan:
        devices.add(plan.get("burst_schedule", {}).get("source_id"))
        bind_events(plan["clock_transfer"], plan, devices, series)
        arc["clock_transfer"] = deepcopy(plan["clock_transfer"])
        arc["clock_transfer_sha256"] = plan["clock_transfer_file"]["sha256"]
    if "radial_file" in plan:
        arc["radial_observations"] = deepcopy(plan["radial_observations"])
        arc["radial_sha256"] = plan["radial_file"]["sha256"]
    for kind in ("counter", "origin"):
        name = kind+"_files"
        if name in plan:
            arc[kind+"_sha256"] = {site: v["sha256"] for site, v in plan[name].items()}
    evidence = arc.get("carrier", {}).get("evidence", [])
    channels = {(c["station"], c["satellite"], c["beam"]): c for c in evidence}
    if any(schedule[0] <= m["gps_ns"] <= schedule[-1] for c in evidence for m in c["measurements"]):
        raise ValueError("In-arc monitor must come from recorded packets")
    bounds = []
    for t in schedule:
        rows = []
        for station in sorted(series):
            packet = series[station][t]
            bounds.append(packet["time_bound_ns"])
            for check in packet.get("phase_monitor", []):
                channel = channels.get((station, check["satellite"], check["beam"]))
                if not channel or channel["chain"] != packet["chain"]:
                    raise ValueError("Unmatched phase monitor")
                if any(k in check for k in ("gps_ns", "station", "chain")):
                    raise ValueError("Monitor must inherit time, site and chain from packet")
                sample = {k: v for k, v in check.items() if k not in ("beam", "satellite")}
                channel["measurements"].append(dict(sample, gps_ns=t))
            rows.extend(dict(r, station=station, gps_ns=t) for r in packet["observations"])
        e = {k: plan[k] for k in ("anchor", "test_station", "references")}
        arc["epochs"].append(dict(e, gps_ns=t, observations=rows))
    arc["worst_station_time_bound_ns"] = max(bounds)
    Network(arc)  # structural and common-beam checks, no solution or truth access
    supplied = any("waveforms" in p for d in series.values() for p in d.values())
    if "burst_file" in plan:
        arc["waveform_audit"] = audit(plan, series, captures)
    elif require_waveform or supplied:
        raise ValueError("Missing independent burst schedule")
    else:
        arc["waveform_audit"] = dict(status="not_provided", physical_beam_verified=False)
    if "pps_files" in plan:
        arc["timing_audit"] = pps_evidence.check(plan, series)
    elif require_pps or any("sample_counter" in p or any("first_sample_counter" in m
                            for m in p.get("waveforms", [])) for d in series.values() for p in d.values()):
        raise ValueError("Missing per-station PPS logs")
    else:
        arc["timing_audit"] = dict(status="not_provided", hardware_independence_verified=False)
    return arc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--station")
    mode.add_argument("--plan", type=Path)
    parser.add_argument("--max-time-bound-ns", type=int)
    parser.add_argument("--require-common-waveform", action="store_true",
                        help="Reject assembly without pinned burst assignments and independent IQ")
    parser.add_argument("--require-pps-log", action="store_true",
                        help="Require measured per-second timing bounds and continuous sample counts")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.station:
        if args.require_common_waveform or args.require_pps_log:
            parser.error("Evidence requirements apply to --plan")
        if args.max_time_bound_ns is None:
            parser.error("Set a time uncertainty limit")
        print(record(sys.stdin, args.out, args.station, args.max_time_bound_ns))
    else:
        plan = load_plan(args.plan)
        paths = {k: args.plan.parent/v for k, v in plan["captures"].items()}
        result = assemble(plan, paths, require_waveform=args.require_common_waveform,
                          require_pps=args.require_pps_log)
        with args.out.open("x", encoding="utf8") as stream:
            json.dump([result], stream, allow_nan=False)
