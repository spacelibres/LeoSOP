"""Independent common-waveform evidence for synchronized receiver journals."""
import base64
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
from scipy.signal import correlate

SIZE = 16384
HALF = SIZE//2
MAX_LAG = 32
FLOOR = .10
RATIO = 2.
C = 299792458.


def correlation(a, b):
    """Linear normalized correlation. Positive lag means the second input is late."""
    x, y = a-a.mean(), b-b.mean()
    scale = math.sqrt(float(np.vdot(x, x).real*np.vdot(y, y).real))
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Invalid signal power")
    return abs(correlate(y, x, method="fft")[HALF-1-MAX_LAG:HALF+MAX_LAG])/scale


def match(a, b):
    """Check two independent halves, sidelobes and displaced-time comparisons."""
    if a.shape != (SIZE,) or b.shape != (SIZE,) or not np.isfinite([a, b]).all():
        raise ValueError("Expected finite, equal-length complex snippets")
    x, y = a.reshape(2, HALF), b.reshape(2, HALF)
    lags, peaks, sides = [], [], []
    for i in range(2):
        c = correlation(x[i], y[i])
        j = int(c.argmax())
        lags.append(j-MAX_LAG)
        peaks.append(float(c[j]))
        sides.append(float(c[abs(np.arange(len(c))-j) > 2].max()))
    wrong = float(max(correlation(x[0], y[1]).max(), correlation(x[1], y[0]).max()))
    ok = (lags[0] == lags[1] and abs(lags[0]) < MAX_LAG and min(peaks) >= FLOOR
          and min(peaks) >= RATIO*max(wrong, *sides))
    return dict(passed=ok, lag_samples=lags, peaks=peaks, sidelobe=max(sides), wrong_time=wrong)


def load_schedule(folder, item):
    raw = (folder/item["path"]).read_bytes()
    if sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Changed independent burst schedule")
    return json.loads(raw)


def identity(r):
    values = r["satellite"], r["beam"], r["burst_id"], r["center_hz"]
    if (not all(isinstance(x, str) and x.strip() for x in values[:3])
            or type(values[-1]) is not int or values[-1] <= 0):
        raise ValueError("Invalid burst assignment")
    return values


def offset_samples(meta, packet):
    """Relative start sample on one uninterrupted, PPS-referenced station clock."""
    pps = meta["start_pps_gps_ns"]
    sample = meta["start_sample_since_pps"]
    rate = packet["sample_rate_hz"]
    if (type(pps) is not int or pps < 0 or pps % 1_000_000_000
            or type(sample) is not int or not 0 <= sample < rate
            or meta["continuous_lock"] is not True or "offset_samples" in meta):
        raise ValueError("Invalid hardware snippet timestamp or interrupted lock")
    shift = (pps-packet["pps_gps_ns"])//1_000_000_000*rate + sample-packet["sample_since_pps"]
    if abs(shift) > rate//100:
        raise ValueError("Snippet starts outside the capture window")
    return shift


def capture_clips(packet, output, index):
    """Store streamed little-endian complex64 payloads next to the station journal."""
    for i, item in enumerate(packet.get("waveforms", [])):
        identity(item)
        offset_samples(item, packet)
        if "samples_b64" not in item:
            if "path" not in item or "sha256" not in item:
                raise ValueError("Missing waveform data")
            continue
        if "path" in item or "sha256" in item:
            raise ValueError("Ambiguous raw waveform source")
        raw = base64.b64decode(item.pop("samples_b64"), validate=True)
        if len(raw) != 8*SIZE or not np.isfinite(np.frombuffer(raw, "<c8")).all():
            raise ValueError("Invalid streamed IQ")
        path = output.with_name(f"{output.name}.{index}-{i}.c8")
        with path.open("xb") as stream:
            stream.write(raw)
        item.update(path=path.name, sha256=sha256(raw).hexdigest())


def read_clip(folder, meta, rate, seen):
    name = Path(meta["path"])
    path = (folder/name).resolve()
    if name.is_absolute() or not path.is_relative_to(folder.resolve()) or path.stat().st_size != 8*SIZE:
        raise ValueError("Invalid IQ evidence path or length")
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    if digest != meta["sha256"] or digest in seen:
        raise ValueError("Changed or reused IQ evidence")
    seen.add(digest)
    frequency = meta["frequency_offset_hz"]
    if (type(frequency) not in (float, int) or not math.isfinite(frequency)
            or abs(frequency) >= rate/2):
        raise ValueError("Invalid sample offset or carrier correction")
    x = np.frombuffer(content, dtype="<c8")
    return x*np.exp((-2j*np.pi*frequency/rate)*np.arange(SIZE))


def audit(plan, series, captures):
    """Compare a recorded event against every participating receiver and competing label."""
    mapping = plan["burst_schedule"]
    source = mapping["source_id"]
    chains = {p["chain"] for data in series.values() for p in data.values()}
    if not isinstance(source, str) or not source.strip() or source in chains:
        raise ValueError("Require an independent assignment source")
    bound = plan["max_baseline_m"]
    if type(bound) not in (int, float) or not math.isfinite(bound) or bound <= 0:
        raise ValueError("Invalid baseline bound")
    schedule, seen_events = {}, set()
    for r in mapping["events"]:
        t = r["gps_ns"]
        key = identity(r)
        group = r["stations"]
        if (type(t) is not int or t not in plan["schedule_gps_ns"] or key[2] in seen_events
                or not isinstance(group, list) or len(group) < 2 or len(set(group)) != len(group)
                or not set(group) <= series.keys()):
            raise ValueError("Unknown or repeated event or station")
        seen_events.add(key[2])
        schedule[t, key] = set(group)
    seen, links = set(), []
    for t in plan["schedule_gps_ns"]:
        members, inventory, rates = {}, {}, set()
        for station, packets in series.items():
            packet = packets[t]
            rate = packet["sample_rate_hz"]
            rates.add(rate)
            snippets = packet.get("waveforms", [])
            labels = sorted((r["satellite"], r["beam"]) for r in packet["observations"])
            claimed = [identity(m) for m in snippets]
            if (not labels or len(set(labels)) != len(labels)
                    or sorted(k[:2] for k in claimed) != labels):
                raise ValueError("Require one waveform for each observation")
            inventory[station] = {}
            for k, m in zip(claimed, snippets, strict=True):
                members.setdefault(k, set()).add(station)
                x = read_clip(captures[station].parent, m, rate, seen)
                inventory[station][k] = x, offset_samples(m, packet), packet["time_bound_ns"]
        if len(rates) != 1 or members != {k: v for (stamp, k), v in schedule.items() if stamp == t}:
            raise ValueError("Rate, burst assignment or station coverage mismatch")
        rate, = rates
        for k, group in sorted(members.items()):
            base = plan.get("carrier", {}).get("base")
            ref = base if base in group else min(group-{plan["test_station"]})
            first, offset, uncertainty = inventory[ref][k]
            for site in sorted(group-{ref}):
                second, other, error = inventory[site][k]
                result = match(first, second)
                if not result["passed"]:
                    raise ValueError(f"Common waveform rejected at {t} for {k} on {ref}/{site}")
                lag = other-offset+result["lag_samples"][0]
                limit = bound
                if plan["test_station"] not in (ref, site):
                    limit = float(np.linalg.norm(np.subtract(plan["references"][ref], plan["references"][site])))
                    if limit > bound:
                        raise ValueError("Reference pair exceeds planned baseline")
                if abs(lag)/rate > limit/C+(uncertainty+error)*1.e-9+1/rate:
                    raise ValueError("Delay exceeds geometric and hardware bounds")
                # Reject a shared signal assigned to two different labels.
                for origin, target in ((first, site), (second, ref)):
                    for alternative, (other_clip, _, _) in inventory[target].items():
                        if alternative != k and alternative[3] == k[3] and match(origin, other_clip)["passed"]:
                            raise ValueError("Competing label has the same waveform")
                links.append(dict(gps_ns=t, satellite=k[0], beam=k[1], burst_id=k[2],
                                  center_hz=k[3], reference=ref, station=site,
                                  delay_samples=lag, sample_rate_hz=rate, **result))
    return dict(status="matched", source_id=source, schedule_sha256=plan["burst_file"]["sha256"],
                snippets=len(seen), events=len(schedule), links=links,
                physical_beam_verified=False, sub_sample_delay_verified=False)
