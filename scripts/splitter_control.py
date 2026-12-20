"""One-hertz GPS L1 zero-baseline control on the WUT0/WUT1 common antenna."""
import argparse
from contextlib import ExitStack
from datetime import date
import gzip
from itertools import zip_longest
import json
from pathlib import Path
import re
from zipfile import ZipFile

import numpy as np

from cors_control import fit, projector
from cors_observations import C, L1, light_geometry, transmit_position
from field_controls import products
from startup_phase import grid_check
from startup_grid import grid_summary

DAY = date(2024, 3, 8)
SERIALS = ("3069597", "4100503")
PANELS = ("equal_epoch", "code_timed")
DUT_START_OFFSET = np.array([100., -200., 50.])


def epochs(stream, receiver, hour):
    """Read only the pinned RINEX 3.04 C1C/L1C layout. Ignore header XYZ."""
    checks = set()
    for line in stream:
        tag = line[60:].strip()
        if tag == b"RINEX VERSION / TYPE" and line[:9].strip() == b"3.04":
            checks.add("format")
        if tag == b"REC # / TYPE / VERS" and line[:20].strip().decode() == SERIALS[receiver]:
            checks.add("serial")
        if tag == b"MARKER NAME" and line[:60].strip().decode() == f"WUT{receiver}":
            checks.add("marker")
        if tag == b"TIME OF FIRST OBS" and line[48:51] == b"GPS":
            checks.add("time")
        if tag == b"SYS / # / OBS TYPES" and line.startswith(b"G"):
            if line[:60].split()[2:4] == [b"C1C", b"L1C"]:
                checks.add("signals")
        if tag == b"RCV CLOCK OFFS APPL" and int(line[:6]):
            raise ValueError("Unexpected clock adjustment")
        if tag == b"END OF HEADER":
            break
    if len(checks) != 5:
        raise ValueError("RINEX layout, receiver or time system mismatch")
    for line in stream:
        fields = line.split()
        if (not line.startswith(b">") or date(*map(int, fields[1:4])) != DAY
                or int(fields[4]) != hour or int(fields[7]) not in (0, 1)):
            raise ValueError("Unexpected epoch, event or date")
        second = float(fields[6])
        if not second.is_integer() or not 0 <= second < 60 or not 0 <= int(fields[5]) < 60:
            raise ValueError("Off-grid observation")
        t = hour*3600+int(fields[5])*60+int(second)
        rows = {}
        for _ in range(int(fields[8])):
            raw = next(stream)
            if not raw.startswith(b"G"):
                continue
            sv = raw[:3].decode()
            code, phase = raw[3:17].strip(), raw[19:33].strip()
            if code and phase:
                if sv in rows or not 1e7 < float(code) < 4e7 or not np.isfinite(float(phase)):
                    raise ValueError("Invalid GPS measurement")
                rows[sv] = float(code), float(phase), int(fields[7]) or raw[33:34] not in (b"0", b" ")
        yield t, rows


def orbits(files):
    grid = {}
    stamps = []
    for name in sorted(k for k in files if k.endswith(".SP3.gz")):
        with gzip.open(files[name], "rt", encoding="ascii") as f:
            gps = False
            for line in f:
                if line.startswith("%c G "):
                    gps = "GPS" in line.split()
                if line.startswith("* "):
                    parts = line.split()
                    stamp = (date(*map(int, parts[1:4]))-DAY).days*86400
                    stamps.append(stamp+int(parts[4])*3600+int(parts[5])*60+float(parts[6]))
                elif line.startswith("PG"):
                    grid.setdefault(line[1:4], []).append(list(map(float, line.split()[1:5])))
            if not gps:
                raise ValueError("Wrong SP3 time system")
    if stamps != list(range(-86400, 172800, 900)):
        raise ValueError("SP3 time gap")
    result = {}
    for sv, values in grid.items():
        v = np.asarray(values)
        norms = np.linalg.norm(v[:, :3], axis=1)
        if (len(v) == len(stamps) and np.all((norms > 20000) & (norms < 30000))
                and np.all(abs(v[:, 3]) < 999999)):
            result[sv] = v*np.array([1e3, 1e3, 1e3, 1e-6])
    return result


def transmit(grid, t, code):
    # Follow the two receiver clock readings independently. SP3 epochs start
    # 24 hours before the observation day to avoid edge extrapolation.
    tau = t+86400.-code/C
    stamps = np.arange(len(grid))*900.
    clock = np.interp(tau, stamps, grid[:, 3])
    tx = tau-clock
    return transmit_position(grid[:, :3], tx), np.interp(tx, stamps, grid[:, 3])


def join(left, right, hour, valid):
    i = -1
    paired, excluded = [], {}
    for i, (a, b) in enumerate(zip_longest(left, right)):
        if a is None or b is None or a[0] != b[0] or a[0] != hour*3600+i:
            raise ValueError("Incomplete or misaligned station epochs")
        for sv in sorted(a[1].keys() & b[1].keys()):
            if sv not in valid:
                excluded[sv] = excluded.get(sv, 0)+1
                continue
            u, v = a[1][sv], b[1][sv]
            paired.append((a[0], int(sv[1:]), u[0], v[0], v[1]-u[1], u[2] or v[2]))
    if i != 3599 or not paired:
        raise ValueError("Incomplete hour")
    return np.array(paired), excluded

def phase_blocks(times, satellites, arcs, elevation, differences):
    """First two highest satellites at block start. No selection on later residuals."""
    blocks = []
    for start in range(int(times[0]//3600)*3600, int(times[0]//3600)*3600+3600, 300):
        row = dict(start_s=start)
        blocks.append(row)
        first = np.flatnonzero(times == start)
        if len(first) < 2:
            row["excluded"] = "missing initial pair"
            continue
        pair = first[np.argsort(-elevation[first], kind="stable")[:2]]
        row["satellites"] = [f"G{j:02d}" for j in satellites[pair]]
        window = (times >= start) & (times < start+300)
        left, right = [np.flatnonzero(window & (arcs == arc)) for arc in arcs[pair]]
        # Freeze the startup decision before checking the remaining 270 s.
        if all(np.array_equal(times[side[:30]], np.arange(start, start+30))
               for side in (left, right)):
            initial = differences[left[:30]]-differences[right[:30]]
            row["startup"] = grid_check(initial.tolist(), 0.)
        if any(len(side) != 300 or not np.array_equal(times[side], np.arange(start, start+300))
               for side in (left, right)):
            row["excluded"] = "interruption or loss of shared view"
            continue
        dd = differences[left]-differences[right]
        offset = float(np.median(dd[:30]))
        residual = dd[30:]-offset
        # Known step downstream of all corrections. No new integer is
        # inferred here. The unwrapped 30 s reference remains frozen.
        row.update(held_max_cycles=float(max(abs(residual))),
                   held_rms_cycles=float(np.sqrt(np.mean(residual**2))),
                   injected_min_cycles=float(min(abs(residual+.90))),
                   rounded_shift=int(np.rint(offset+.90)-np.rint(offset)))
    return blocks


def phase_summary(records):
    blocks = [b for entry in records for b in entry["phase_blocks"]]
    complete = [b for b in blocks if "excluded" not in b]
    eligible = [b for b in complete if b["held_max_cycles"] <= .05]
    return dict(attempted=len(blocks), complete=len(complete), stable=len(eligible),
                stable_with_changed_rounding=sum(b["rounded_shift"] != 0 for b in eligible),
                stable_with_step_visible_throughout=sum(b["injected_min_cycles"] > .05 for b in eligible),
                held_max_p95_cycles=(float(np.percentile([b["held_max_cycles"] for b in complete], 95))
                                     if complete else None))


def hour_solution(base, data, grid):
    t, ids, c0, c1, cycles, lost = data.T
    p0 = np.empty((len(t), 3))
    p1 = np.empty_like(p0)
    clock_diff = np.empty(len(t))
    for n in np.unique(ids):
        mask = ids == n
        orbit = grid[f"G{int(n):02d}"]
        p0[mask], a = transmit(orbit, t[mask], c0[mask])
        p1[mask], b = transmit(orbit, t[mask], c1[mask])
        clock_diff[mask] = b-a
    r0, los = light_geometry(p0, base)
    up = base/np.linalg.norm(base)
    mask = los @ up >= np.sin(np.deg2rad(15.))
    _, indices, counts = np.unique(t[mask], return_inverse=True, return_counts=True)
    mask[mask] = counts[indices] >= 4
    if not mask.any():
        raise ValueError("No common geometry")
    times = t[mask].astype(int)
    sv = ids[mask].astype(int)
    phase = L1*cycles[mask]
    arcs = np.empty(len(times), dtype=int)
    count = 0
    for n in np.unique(sv):
        take = sv == n
        starts = np.r_[True, np.diff(times[take]) != 1] | lost[mask][take].astype(bool)
        arcs[take] = count+np.cumsum(starts)-1
        count += int(starts.sum())
    projection = projector(times, arcs)
    result = dict(common_rows=len(t), used_rows=len(times), epochs=len(np.unique(times)), arcs=count,
                  median_abs_code_difference_us=float(np.median(abs(c1-c0))/C*1e6))
    for panel, sats, obs in (("equal_epoch", p0[mask], phase),
                             ("code_timed", p1[mask], phase+C*clock_diff[mask])):
        try:
            result[panel] = fit(base+DUT_START_OFFSET, sats, r0[mask], obs, projection)
        except ValueError as exc:
            result[panel] = dict(failure=str(exc))
    # A constant per-satellite receiver offset is in the null space of
    # this float fit. Deliberately corrupt one channel without changing the sky.
    selected = int(np.bincount(sv).argmax())
    injected = phase+C*clock_diff[mask]+(sv == selected)*(.9*L1)
    result["injected_satellite"] = f"G{selected:02d}"
    try:
        result["injected"] = fit(base+DUT_START_OFFSET, p1[mask], r0[mask], injected, projection)
    except ValueError as exc:
        result["injected"] = dict(failure=str(exc))
    # Separate known-zero diagnostic. Only here do we evaluate both paths
    # at one antenna, after the three unconstrained float fits are frozen.
    zero, _ = light_geometry(p1[mask], base)
    difference = (phase+C*clock_diff[mask]-(zero-r0[mask]))/L1
    result["phase_blocks"] = phase_blocks(times, sv, arcs, los[mask] @ up, difference)
    return result


def evaluate(results, truth):
    summary = {}
    for key in (*PANELS, "injected"):
        errors = []
        for hour in results:
            result = hour[key]
            if "failure" in result:
                continue
            error = float(np.linalg.norm(np.subtract(result["ecef_m"], truth)))
            result["error_3d_m"] = error
            errors.append(error)
        stats = dict(attempts=len(results), solved=len(errors), within_1cm=sum(x <= .01 for x in errors))
        if errors:
            stats.update(rms_m=float(np.sqrt(np.mean(np.square(errors)))),
                         p95_m=float(np.percentile(errors, 95)), max_m=max(errors))
        summary[key] = stats
    deltas = [float(np.linalg.norm(np.subtract(row["code_timed"]["ecef_m"], row["injected"]["ecef_m"])))
              for row in results if all("ecef_m" in row[k] for k in ("code_timed", "injected"))]
    return dict(gps_date=DAY.isoformat(), reference="WUT0", test="WUT1", starlink=False,
                zero_baseline=True, integer_fixing=False, temperature_observed=False,
                hourly_initial_offset_m=DUT_START_OFFSET.tolist(), receiver_epochs=86400,
                excluded_orbit_rows=sum(sum(h["excluded"].values()) for h in results),
                matched_rows_with_orbits=sum(h["common_rows"] for h in results),
                used_rows=sum(h["used_rows"] for h in results), used_epochs=sum(h["epochs"] for h in results),
                panels=summary, max_injected_position_change_m=max(deltas) if deltas else None,
                phase_check=phase_summary(results), hourly=results)


def study(files):
    # One antenna reference is known. WUT1 always starts displaced, with no
    # zero-length constraint, velocity prior or integer labels.
    text = files["readme.txt"].read_text(encoding="utf8")
    base = np.array([float(re.search(axis+r" coordinate \(m\)\s*:\s*([0-9.]+)", text).group(1))
                     for axis in "XYZ"])
    grid = orbits(files)
    records = []
    with ExitStack() as opened:
        receivers = [opened.enter_context(ZipFile(files[f"WUT{i}00POL_R_2024068.zip"])) for i in (0, 1)]
        for h in range(24):
            with ExitStack() as stack:
                streams = []
                for i, z in enumerate(receivers):
                    prefix = f"WUT{i}00POL_R_2024068"
                    name = f"{prefix}/{prefix}{h:02d}00_01H_01S_MO.rnx"
                    if z.namelist().count(name) != 1:
                        raise ValueError("Missing or repeated station file")
                    streams.append(epochs(stack.enter_context(z.open(name)), i, h))
                pairs, excluded = join(*streams, h, grid)
            result = hour_solution(base, pairs, grid)
            records.append(dict(hour=h, excluded=excluded, **result))
    return evaluate(records, base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--blocks", type=Path)
    parser.add_argument("--grid-out", type=Path, help="Startup fractional sensitivity on GPS L1")
    args = parser.parse_args()
    report = study(products("splitter", args.fetch))
    details = [h.pop("phase_blocks") for h in report["hourly"]]
    if args.grid_out:
        grid = grid_summary([block for hour in details for block in hour])
        grid.update(gps_date=report["gps_date"], reference=report["reference"], test=report["test"])
        args.grid_out.write_text(json.dumps(grid, indent=2, allow_nan=False)+"\n", encoding="utf8")
    if args.blocks:
        args.blocks.write_text(json.dumps(details, indent=2, allow_nan=False)+"\n", encoding="utf8")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k != "hourly"}, indent=2))
