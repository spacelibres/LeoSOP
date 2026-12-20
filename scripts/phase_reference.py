"""Common-source chain reversal and temperature calibration in unwrapped cycles.

Only pre-arc ABBA blocks estimate receiver bias, splitter asymmetry and slope.
The pilot at the DUT input and post-arc reversal challenge can veto a fix.
"""
from math import hypot, isfinite

import numpy as np

MAX_AGE_NS = 600_000_000_000
MAX_DISAGREEMENT = .05
MAX_SPREAD = .05
ROUTES = ("AB", "BA", "BA", "AB")
CHALLENGES = (.90, -.90, .90, -.90)


def key(record):
    return tuple(record[k] for k in ("station", "satellite", "beam"))


def number(value):
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError("Invalid calibration number")
    return float(value)


def reversal(rows):
    if len(rows) % 4 or tuple(v["route"] for v in rows) != ROUTES*(len(rows)//4):
        raise ValueError("Missing ABBA receiver reversal")


def signed_delta(row):
    # No modulo or cycle rounding at any point, including for the challenge.
    return number(row["observed_cycles"])-number(row["reference_cycles"])


def channel(r, times, wavelength):
    start, stop = times[0], times[-1]
    bench = r.get("split_reference")
    if not bench:
        raise ValueError("Missing split-reference calibration")
    ids = [bench[k] for k in ("source_id", "reference_chain", "sensor_id")] + [r["chain"]]
    if (any(not isinstance(x, str) or not x.strip() for x in ids) or len(set(ids)) != len(ids)
            or number(r["wavelength_m"]) != wavelength or r.get("unwrapped") is not True):
        raise ValueError("Unverified chain, wavelength or integer reference")
    floor = number(r["reference_sigma_cycles"])
    sensor = number(bench["temperature_sigma_c"])
    if min(floor, sensor) < 0:
        raise ValueError("Invalid calibration uncertainty")
    # Stimuli are specified separately from the receiver's recorded responses.
    stimulus = [number(x) for x in bench["pilot_cycles"]]
    if len(stimulus) != len(times) or set(stimulus) != {-.9, .9}:
        raise ValueError("Invalid signed pilot schedule")
    rows = r["measurements"]
    if any(type(m["gps_ns"]) is not int or m["gps_ns"] < 0 for m in rows):
        raise ValueError("Invalid calibration time")
    if len({m["gps_ns"] for m in rows}) != len(rows):
        raise ValueError("Repeated calibration time")
    fit, after, monitor = [], [], {}
    for m in sorted(rows, key=lambda v: v["gps_ns"]):
        t = m["gps_ns"]
        if any(m[k] != bench[k] for k in ("source_id", "reference_chain", "sensor_id")):
            raise ValueError("Reference source, receiver or thermometer changed")
        if start-MAX_AGE_NS <= t < start:
            fit.append(m)
        elif stop < t <= stop+MAX_AGE_NS:
            after.append(m)
        elif t in times:
            if m["route"] != "AB":
                raise ValueError("Receiver route changed during arc")
            monitor[t] = m
        else:
            raise ValueError("Stale or off-schedule calibration")
    if len(fit) < 12 or len(after) != 4:
        raise ValueError("Need three training blocks and a withheld reversal")
    if len(monitor) != len(times):
        raise ValueError("Missing in-arc phase monitor")
    reversal(fit)
    reversal(after)
    temps = np.array([number(m["temperature_c"]) for m in fit])
    low, high = float(temps.min()), float(temps.max())
    center = float(temps.mean())
    levels = temps.reshape(-1, 4)
    if (high-low < 2. or np.ptp(levels, axis=1).max() > .25
            or len(set(levels.mean(axis=1).round(1))) < 3):
        raise ValueError("Insufficient temperature coverage or unstable reversal block")
    # DUT minus reference = bias + slope * (T-T0) + route_sign * fixture_delay.
    design = np.column_stack((np.ones(len(fit)), temps-center,
                              [1. if m["route"] == "AB" else -1. for m in fit]))
    y = np.array([signed_delta(m) for m in fit])
    beta, _, rank, singular = np.linalg.lstsq(design, y, rcond=None)
    if rank != 3 or singular[0] > 100*singular[-1] or not np.isfinite(beta).all():
        raise ValueError("Unobservable receiver calibration")
    bias, slope, splitter = map(float, beta)
    residual = y-design @ beta
    spread = float(np.max(abs(residual)))
    if spread > MAX_SPREAD:
        raise ValueError("Excessive receiver reversal residual")
    # The same two fitted parameters affect every epoch of this channel.
    # Keep their covariance. Never divide a systematic reference floor by N.
    std = float(np.linalg.norm(residual)/np.sqrt(len(fit)-3))
    inverse = np.linalg.inv(design.T @ design)
    factor = std*np.linalg.cholesky(inverse[:2, :2])
    sigma = hypot(floor, slope*sensor, spread)
    if not isfinite(sigma) or sigma > MAX_DISAGREEMENT:
        raise ValueError("Excessive calibration or thermometer uncertainty")

    def validate(m, pilot):
        temp = number(m["temperature_c"])
        if not low <= temp <= high:
            raise ValueError("Temperature outside calibrated interval")
        delta = temp-center
        correction = bias+slope*delta
        expected = correction + (splitter if m["route"] == "AB" else -splitter) + pilot
        error = abs(signed_delta(m)-expected)
        if not isfinite(error) or error > MAX_DISAGREEMENT:
            raise ValueError("Phase drift or missing injected challenge response")
        return error, dict(gps_ns=m["gps_ns"], temperature_c=temp, bias_cycles=correction,
                           fit_factors_cycles=([1., delta] @ factor).tolist())

    check = max(validate(m, p)[0] for m, p in zip(after, CHALLENGES, strict=True))
    observed = [validate(monitor[t], p) for t, p in zip(times, stimulus, strict=True)]
    return dict(station=r["station"], satellite=r["satellite"], beam=r["beam"], chain=r["chain"],
                source_id=ids[0], reference_chain=ids[1], sensor_id=ids[2],
                bias_cycles=bias, sigma_cycles=sigma, splitter_cycles=splitter,
                slope_cycles_per_c=slope, center_c=center, range_c=[low, high],
                samples=len(fit), checked=len(after), max_check_cycles=check,
                monitored=len(observed), max_monitor_cycles=max(pair[0] for pair in observed),
                epochs=[pair[1] for pair in observed])


def estimate(records, times, wavelength):
    result = {}
    for r in records:
        k = key(r)
        if k in result:
            raise ValueError("Repeated channel evidence")
        result[k] = channel(r, times, wavelength)
    return result


def checked_calibration(config, net, wavelength):
    """A bare calibration table may support a float fit, never integer fixing."""
    table = {}
    for item in config.get("calibration", []):
        k = key(item)
        if (k in table or k[0] not in (net.test, config["base"])
                or not isfinite(item["bias_cycles"])
                or not isfinite(item["sigma_cycles"]) or item["sigma_cycles"] < 0):
            raise ValueError("Invalid or repeated phase calibration")
        table[k] = dict(item)
    try:
        evidence = estimate(config.get("evidence", []), net.times, wavelength)
        if not evidence:
            return table, "missing independent calibration evidence"
        dut = {}
        for row in net.held + net.cal:
            if row["station"] not in (net.test, config["base"]) or "phase" not in row:
                continue
            k = key(row)
            if k not in evidence or evidence[k]["chain"] != row["phase"].get("chain"):
                raise ValueError("Missing channel evidence or receiver chain changed")
            name = evidence[k]["chain"]
            if dut.setdefault(name, k[0]) != k[0]:
                raise ValueError("Receiver chain reused by two stations")
        for k, item in evidence.items():
            if item["reference_chain"] in dut:
                raise ValueError("Receiver used as its own reference")
            if k[0] not in (net.test, config["base"]):
                raise ValueError("Unexpected station in calibration")
            if "calibration" in config:
                if k not in table or abs(table[k]["bias_cycles"]-item["bias_cycles"]) > MAX_DISAGREEMENT:
                    raise ValueError("Stored calibration and reference disagree")
                item["sigma_cycles"] = max(item["sigma_cycles"], table[k]["sigma_cycles"])
        return evidence, None
    except (ValueError, KeyError, TypeError, OverflowError, np.linalg.LinAlgError) as exc:
        # Do not apply a questionable point correction. Constant unknown
        # channel offsets remain nuisance parameters in the float solution.
        return {}, "calibration: "+str(exc)
