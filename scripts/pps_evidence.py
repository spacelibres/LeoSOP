"""Check an independent PPS interval record against station counters and IQ."""
from hashlib import sha256
import json
import math

from waveform import SIZE

NS = 1_000_000_000


def load(folder, files):
    result = {}
    for station, item in files.items():
        raw = (folder/item["path"]).read_bytes()
        if sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Changed PPS evidence")
        result[station] = json.loads(raw)
    return result


def check(plan, series):
    """Require every pulse, from before startup to after the last recorded clip."""
    logs = plan["pps_evidence"]
    if logs.keys() != series.keys():
        raise ValueError("Missing or unexpected PPS log")
    cfg = plan.get("carrier", {})
    used = {next(iter(d.values()))["chain"] for d in series.values()}
    for group, fields in (("origin_receipts", ("controller_id",)),
                          ("startup_counters", ("recorder_id",)),
                          ("evidence", ("reference_chain", "sensor_id", "source_id"))):
        used.update(r[k] for r in cfg.get(group, []) for k in fields if k in r)
    used.add(plan.get("burst_schedule", {}).get("source_id"))
    out = {}
    for site, data in series.items():
        log = logs[site]
        first = next(iter(data.values()))
        rate = first["sample_rate_hz"]
        if (log["station"] != site or log["chain"] != first["chain"]
                or type(log["sample_rate_hz"]) is not int or log["sample_rate_hz"] != rate):
            raise ValueError("Wrong PPS station, chain or rate")
        for key in ("oscillator_id", "monitor_id"):
            device = log[key]
            if not isinstance(device, str) or not device.strip() or device in used:
                raise ValueError("Timing devices must be distinct")
            used.add(device)
        pulses, bounds = {}, {}
        for row in log["pulses"]:
            stamp, ticks = row["gps_ns"], row["counter"]
            error, uncertainty, wander = (row[k] for k in ("offset_ns", "uncertainty_ns", "wander_ns"))
            if (type(stamp) is not int or stamp < 0 or stamp % NS
                    or type(ticks) is not int or ticks < 0 or row["locked"] is not True
                    or any(type(x) not in (int, float) or not math.isfinite(x)
                           for x in (error, uncertainty, wander)) or uncertainty <= 0 or wander < 0):
                raise ValueError("Invalid measured timing or reference lock")
            if pulses and (stamp != prev+NS or ticks != pulses[prev]+rate):
                raise ValueError("Discontinuous PPS or lost samples")
            prev = stamp
            pulses[stamp] = ticks
            bounds[stamp] = abs(error)+uncertainty+wander
        start = min(data)//NS*NS-NS
        for taps in cfg.get("startup_counters", []):
            if taps["station"] == site:
                start = min(start, taps["samples"][0]["gps_ns"]//NS*NS)
        last = max(data)//NS*NS+NS
        if not pulses or min(pulses) > start or max(pulses) < last:
            raise ValueError("PPS does not bracket startup and capture")
        if max(bounds.values()) > min(p["time_bound_ns"] for p in data.values()):
            raise ValueError("Measured timing exceeds advertised bound")
        for p in data.values():
            if (p["sample_rate_hz"] != rate or type(p.get("sample_counter")) is not int
                    or p["sample_counter"] != pulses[p["pps_gps_ns"]]+p["sample_since_pps"]):
                raise ValueError("Mismatched station counter")
            for w in p.get("waveforms", []):
                t, raw = w["start_pps_gps_ns"], w.get("first_sample_counter")
                if (type(raw) is not int or t not in pulses
                        or raw != pulses[t]+w["start_sample_since_pps"]
                        or raw+SIZE > pulses[max(pulses)]):
                    raise ValueError("Unbracketed or mismatched IQ counter")
        out[site] = dict(oscillator_id=log["oscillator_id"], monitor_id=log["monitor_id"],
                         sha256=plan["pps_files"][site]["sha256"], pulses=len(pulses),
                         worst_bound_ns=max(bounds.values()))
    return dict(status="consistent", stations=out, hardware_independence_verified=False)
