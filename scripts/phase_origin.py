"""Signed receiver-pair offsets and a commanded zero on the witness register.

The zero is a local hardware convention, never an absolute range measurement.
No station-to-station ambiguity, position or observed mean sets the command.
"""
from math import isfinite

from phase_reference import key
from startup_phase import GRID_LIMIT


def check_reset(cfg, history):
    """Inspect the very first hardware register, independently of both phase exports.

    Run only after validate_startup and check_origins have bound the controllers,
    latches and times to the exact same channel inventory.
    """
    receipts = {key(r): r for r in cfg["origin_receipts"]}
    taps = {key(r): r for r in cfg["startup_counters"]}
    if not history or receipts.keys() != history.keys() or taps.keys() != history.keys():
        raise ValueError("Incomplete reset inventory")
    checks = []
    for k in sorted(history):
        command, tap = receipts[k], taps[k]
        count = command.get("witness_preset_turns")
        if type(count) is not int or count != 0:
            raise ValueError("Missing independent witness zero command")
        first = tap["samples"][0]
        actual = first["witness"]["turns"]
        if (first["gps_ns"] != command["gps_ns"] or type(actual) is not int
                or tap["recorder_id"] == command["controller_id"]):
            raise ValueError("Unbound first witness register")
        checks.append(dict(station=k[0], satellite=k[1], beam=k[2], gps_ns=first["gps_ns"],
                           recorder_id=tap["recorder_id"], controller_id=command["controller_id"],
                           commanded_turns=count, first_turns=actual, passed=actual == count))
    return checks


def presets(keys):
    """Station-local command pattern, fixed before collecting counter data."""
    return {k: (1 if i % 2 == 0 else -1) for i, k in enumerate(sorted(keys))}


def check_origins(cfg, corrections, history, startup):
    devices = {c[k] for c in corrections.values()
               for k in ("chain", "reference_chain", "source_id", "sensor_id")}
    devices.update(r["recorder_id"] for r in cfg["startup_counters"])
    stations = {k[0] for k in history}
    expected = {site: presets(k for k in history if k[0] == site) for site in stations}
    controllers, seen = {}, set()
    for item in cfg.get("origin_receipts", []):
        k = key(item)
        site = k[0]
        if k not in history or k in seen:
            raise ValueError("Unknown or repeated origin channel")
        h, ticks, _ = history[k]
        if (any(item[f] != h[f] for f in
                ("chain", "reference_chain", "arc", "reference_arc", "wavelength_m"))
                or item["paired_reset"] is not True
                or type(item["gps_ns"]) is not int or item["gps_ns"] != ticks[0]
                or type(item["command_gps_ns"]) is not int
                or not 0 <= item["command_gps_ns"] < ticks[0]
                or type(item["relative_turns"]) is not int
                or item["relative_turns"] != expected[site][k]):
            raise ValueError("Mismatched origin preset, chain, time or lock")
        identity = item["controller_id"]
        if (not isinstance(identity, str) or not identity.strip() or identity in devices
                or controllers.setdefault(site, identity) != identity):
            raise ValueError("Invalid or aliased origin controller")
        seen.add(k)
    if seen != set(history) or len(set(controllers.values())) != len(stations):
        raise ValueError("Missing independent receiver-pair origin receipts")
    checks = []
    for baseline in startup:
        site = baseline["station"]
        k = key(baseline)
        pivot = site, baseline["pivot"], baseline["pivot_beam"]
        predicted = expected[site][k]-expected[site][pivot]
        # This residual must never be reduced modulo one.
        residual = baseline["mean_dd_cycles"]-predicted
        upper = abs(residual)+3*baseline["grid"]["sigma_cycles"]
        checks.append(dict(station=site, satellite=k[1], beam=k[2], pivot=pivot[1],
                           pivot_beam=pivot[2], controller_id=controllers[site],
                           expected_cycles=predicted, error_cycles=residual,
                           guard_cycles=upper, passed=isfinite(upper) and upper <= GRID_LIMIT))
    return checks
