"""Estimate differential channel delays from unwrapped reference measurements.

No station position or integer solution is used to estimate these biases.
"""
from math import hypot, isfinite
from statistics import median

# Receiver research thresholds, in cycles unless specified otherwise.
MAX_AGE_NS = 600_000_000_000
MAX_DISAGREEMENT = .05
MAX_SPREAD = .05


def key(record):
    return tuple(record[k] for k in ("station", "satellite", "beam"))


def estimate(records, times, wavelength):
    """Use pre-observation data for calibration and subsequent data for rejection only."""
    start, stop = times[0], times[-1]
    result = {}
    for r in records:
        k = key(r)
        if k in result:
            raise ValueError("Repeated channel evidence")
        if (not isinstance(r.get("chain"), str) or not r["chain"].strip()
                or r["wavelength_m"] != wavelength or r.get("unwrapped") is not True):
            raise ValueError("Unverified chain, wavelength or integer reference")
        floor = r["reference_sigma_cycles"]
        if not isfinite(floor) or floor < 0:
            raise ValueError("Invalid reference uncertainty")
        fit, holdout, monitor = [], [], []
        seen = set()
        for row in r["measurements"]:
            t = row["gps_ns"]
            if type(t) is not int or t < 0 or t in seen:
                raise ValueError("Repeated or invalid calibration time")
            seen.add(t)
            delta = row["observed_cycles"]-row["reference_cycles"]
            if not isfinite(delta):
                raise ValueError("Invalid calibration measurement")
            if start-MAX_AGE_NS <= t < start:
                fit.append(delta)
            elif stop < t <= stop+MAX_AGE_NS:
                holdout.append(delta)
            elif t in times:
                monitor.append(delta)
            else:
                raise ValueError("Stale or off-schedule calibration")
        if min(len(fit), len(holdout)) < 4:
            raise ValueError("Insufficient calibration or check samples")
        if len(monitor) != len(times):
            raise ValueError("Missing in-arc phase monitor")
        bias = median(fit)
        spread = max(abs(z-bias) for z in fit)
        # Never fold the residual modulo one cycle. A near-integer hardware
        # change would otherwise masquerade as a legitimate integer solution.
        check = max(abs(z-bias) for z in holdout)
        peak = max(abs(z-bias) for z in monitor)
        if spread > MAX_SPREAD or max(check, peak) > MAX_DISAGREEMENT:
            raise ValueError("Phase channel drift or inconsistent validation")
        result[k] = dict(station=k[0], satellite=k[1], beam=k[2], chain=r["chain"],
                         bias_cycles=bias, sigma_cycles=hypot(floor, spread),
                         samples=len(fit), checked=len(holdout), max_check_cycles=check,
                         monitored=len(monitor), max_monitor_cycles=peak)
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
        for k, item in evidence.items():
            if k[0] not in (net.test, config["base"]):
                raise ValueError("Unexpected station in calibration")
            if "calibration" in config:
                if k not in table or abs(table[k]["bias_cycles"]-item["bias_cycles"]) > MAX_DISAGREEMENT:
                    raise ValueError("Stored calibration and reference disagree")
                item["sigma_cycles"] = max(item["sigma_cycles"], table[k]["sigma_cycles"])
        return evidence, None
    except ValueError as exc:
        # Do not apply a questionable point correction. Constant unknown
        # channel offsets remain nuisance parameters in the float solution.
        return {}, str(exc)
