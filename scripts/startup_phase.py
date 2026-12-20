"""Independent lock-counter readback before accepting a frozen phase history."""
from math import atan2, hypot, isfinite, sqrt, tau
from statistics import mean, stdev

from phase_reference import key, number

# Research limits, in cycles. These are not integrity protection levels.
GRID_LIMIT = .075
READBACK_LIMIT = .20
PEAK_LIMIT = .55


def phase(reading):
    """Counter at nearest whole turn plus signed coherent I/Q residual."""
    turns = reading["turns"]
    i, q = number(reading["i"]), number(reading["q"])
    if (type(turns) is not int or abs(turns) >= 2**40 or reading["locked"] is not True
            or not .99 <= hypot(i, q) <= 1.01):
        raise ValueError("Invalid whole-cycle latch, lock state or normalized phasor")
    return turns + atan2(q, i)/tau


def compare(errors):
    # A whole turn is a discrepancy here. Never reduce this residual modulo 1.
    offset, peak = mean(errors), max(map(abs, errors))
    limit = min(READBACK_LIMIT, .05+4*stdev(errors)/sqrt(len(errors)))
    return dict(mean_cycles=offset, peak_cycles=peak, limit_cycles=limit,
                passed=abs(offset) <= limit and peak <= PEAK_LIMIT)


def grid_check(values, systematic):
    """Fractional check only. An integer shift shared with the tap is invisible."""
    return grid_from_stats(mean(values), stdev(values)/sqrt(len(values)), systematic)


def grid_from_stats(center, sampling_se, systematic):
    fraction = center-round(center)
    uncertainty = hypot(sampling_se, systematic)
    return dict(offset_cycles=fraction, sigma_cycles=uncertainty,
                passed=abs(fraction)+3*uncertainty <= GRID_LIMIT)


def validate_startup(cfg, corrections, history, pairs):
    records, owners, station_loggers = {}, {}, {}
    devices = {c[k] for c in corrections.values()
               for k in ("chain", "reference_chain", "source_id", "sensor_id")}
    for record in cfg.get("startup_counters", []):
        k = key(record)
        logger = record["recorder_id"]
        if (k in records or k not in history or not isinstance(logger, str)
                or not logger.strip() or logger in devices
                or owners.setdefault(logger, k[0]) != k[0]
                or station_loggers.setdefault(k[0], logger) != logger):
            raise ValueError("Repeated, unknown or aliased startup recorder")
        h, times, _ = history[k]
        if (any(record[name] != h[name] for name in
                ("chain", "reference_chain", "arc", "reference_arc", "wavelength_m"))
                or record["continuous_from_lock"] is not True):
            raise ValueError("Mismatched startup receiver, wavelength or lock")
        c = corrections[k]
        primary, witness, single = [], [], []
        for t, sample, latch in zip(times, h["samples"], record["samples"], strict=True):
            if type(latch["gps_ns"]) is not int or latch["gps_ns"] != t:
                raise ValueError("Startup counters must match the frozen timestamps")
            first = phase(latch["dut"])
            second = phase(latch["witness"])
            primary.append(number(sample["cycles"])-first)
            witness.append(number(sample["reference_cycles"])-second)
            calibrated = c["bias_cycles"]+c["slope_cycles_per_c"]*(sample["temperature_c"]-c["center_c"])
            single.append(first-second-calibrated)
        if not all(isfinite(x) for x in primary+witness+single):
            raise ValueError("Nonfinite counter residual")
        records[k] = single, compare(primary), compare(witness)

    if records.keys() != history.keys():
        raise ValueError("Incomplete independent startup counters")
    reports = []
    for k, pivot in pairs:
        values, primary, witness = records[k]
        fixed, pprimary, pwitness = records[pivot]
        dd = [v-p for v, p in zip(values, fixed, strict=True)]
        # A common reference floor is not independent noise per epoch.
        systematic = hypot(corrections[k]["sigma_cycles"], corrections[pivot]["sigma_cycles"])
        grid = grid_check(dd, systematic)
        reports.append(dict(station=k[0], satellite=k[1], beam=k[2], pivot=pivot[1],
                            pivot_beam=pivot[2], mean_dd_cycles=mean(dd),
                            recorder_id=station_loggers[k[0]], samples=len(dd),
                            dut=primary, witness=witness, pivot_dut=pprimary, pivot_witness=pwitness,
                            grid=grid, passed=all(x["passed"] for x in
                                                  (primary, witness, pprimary, pwitness, grid))))
    if not reports:
        raise ValueError("Missing startup comparisons")
    return reports
