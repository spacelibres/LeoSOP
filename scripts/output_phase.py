"""Check the final, unrounded carrier against a second co-located receiver.

Input streams must already be aligned in receive time and corrected for
differential clock-rate effects on the satellite geometry. Per-epoch common
receiver phase is removed with the same satellite pivot on both receivers.
"""
from math import hypot, sqrt
from statistics import mean, stdev

from phase_reference import MAX_AGE_NS, MAX_DISAGREEMENT, key, number


def histories(cfg, corrections, start):
    result = {}
    for h in cfg.get("output_history", []):
        k = key(h)
        c = corrections[k]
        if (k in result or h["chain"] != c["chain"] or h["reference_chain"] != c["reference_chain"]
                or h["wavelength_m"] != cfg["wavelength_m"]
                or any(not isinstance(h[x], str) or not h[x].strip() for x in ("arc", "reference_arc"))):
            raise ValueError("Mismatched or duplicate output reference")
        ts, differences = [], []
        for sample in h["samples"]:
            t = sample["gps_ns"]
            temp = number(sample["temperature_c"])
            if (type(t) is not int or not max(0, start-MAX_AGE_NS) <= t < start
                    or (ts and t <= ts[-1]) or not c["range_c"][0] <= temp <= c["range_c"][1]):
                raise ValueError("Output history time or temperature outside calibration")
            ts.append(t)
            bias = c["bias_cycles"] + c["slope_cycles_per_c"]*(temp-c["center_c"])
            differences.append(number(sample["cycles"])-number(sample["reference_cycles"])-bias)
        if len(ts) < 30:
            raise ValueError("Need 30 pre-arc output samples")
        result[k] = h, ts, differences
    if not result:
        raise ValueError("Missing independent final output history")
    return result


def observation(row, h, bias):
    raw = row["phase"]
    other = raw.get("witness")
    if not other:
        raise ValueError("Missing final output witness")
    if (other["chain"] != h["reference_chain"] or raw["arc"] != h["arc"]
            or other["arc"] != h["reference_arc"] or other["wavelength_m"] != h["wavelength_m"]
            or type(other["gps_ns"]) is not int or other["gps_ns"] != row["gps_ns"]):
        raise ValueError("Output lock, chain, wavelength or time changed")
    sigma = number(other["sigma_m"])
    if sigma <= 0:
        raise ValueError("Invalid witness uncertainty")
    return (number(raw["cycles"])-number(other["cycles"])-bias,
            hypot(number(raw["sigma_m"]), sigma)/h["wavelength_m"])


def validate_output(cfg, corrections, times, paired):
    """Universal veto. Neither the witness nor the history enters the fit."""
    history = histories(cfg, corrections, times[0])
    index = {t: i for i, t in enumerate(times)}
    live = {}
    for row in paired:
        k = key(row)
        t = row["gps_ns"]
        if k not in history:
            raise ValueError("Missing output channel history")
        h = history[k][0]
        bias = corrections[k]["epochs"][index[t]]["bias_cycles"]
        value, sigma = observation(row, h, bias)
        live.setdefault((k[0], t), {})[k[1]] = k, value, sigma
    checks = {}
    for channels in live.values():
        pivot, p, sp = channels[cfg["pivot"]]
        for k, x, sx in channels.values():
            if k == pivot:
                continue
            pair = k, pivot
            if pair not in checks:
                h, t1, a = history[k]
                hp, t2, b = history[pivot]
                if (t1 != t2 or h["chain"] != hp["chain"]
                        or h["reference_chain"] != hp["reference_chain"]):
                    raise ValueError("Unpaired output history")
                training = [u-v for u, v in zip(a, b, strict=True)]
                center, scatter = mean(training), stdev(training)
                if scatter > .15 or max(abs(y-center) for y in training) > .70:
                    raise ValueError("Unstable final output history")
                checks[pair] = (center, scatter/sqrt(len(training)), [], [])
            center, _, errors, sigmas = checks[pair]
            errors.append(x-p-center)
            sigmas.append(hypot(sx, sp))
    report = []
    for (k, pivot), (center, se, errors, sigmas) in checks.items():
        # Fixed ceilings keep an inflated noise declaration from licensing
        # near-integer excursions. These research limits are not protection levels.
        n = len(errors)
        limit = min(.40, MAX_DISAGREEMENT+4*hypot(se, hypot(*sigmas)/n))
        peak = max(map(abs, errors))
        passed = (abs(mean(errors)) <= limit and all(
            abs(e) <= min(.70, MAX_DISAGREEMENT+5*hypot(s, se)) for e, s in zip(errors, sigmas)))
        report.append(dict(station=k[0], satellite=k[1], beam=k[2], pivot=pivot[1],
                           count=n, reference_dd_cycles=center, mean_error_cycles=mean(errors),
                           max_abs_cycles=peak, mean_limit_cycles=limit, passed=passed))
    if not report:
        raise ValueError("No independent output comparisons")
    return report, history, tuple(checks)
