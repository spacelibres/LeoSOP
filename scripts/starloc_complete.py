"""Audit exact StarLoc multi-label coverage and continuity against all track tables."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from starloc import FS, N, fetch, groups, tracks
from starloc_common import MAX_DISAGREEMENT
from starloc_compare import check_windows, load_report


def inventory(data):
    # Group each exact tick independently of the replay's sampling scheduler.
    grouped = defaultdict(dict)
    for satellite, (times, tones) in data.items():
        for tick, hz in zip(times, tones, strict=True):
            if not isinstance(tick, (int, np.integer)) or satellite in grouped[tick]:
                raise ValueError("Ambiguous track timestamp")
            grouped[int(tick)][satellite] = float(hz)
    return {t: grouped[t] for t in sorted(grouped) if len(grouped[t]) >= 2}


def timeline(data, records):
    expected = inventory(data)
    if [row["tick"] for row in records] != list(expected):
        raise ValueError("Missing, duplicated or off-grid simultaneous epoch")
    counts = Counter()
    previous = None
    streak = longest = 0
    for row in records:
        tick = row["tick"]
        tones = row["tones"]
        if expected[tick] != tones:
            raise ValueError("Label or frequency does not match track table")
        k = len(tones)
        margins = np.asarray(row["margin_db"], dtype=float)
        if (margins.shape != (k, 3) or not np.isfinite(margins).all()
                or type(row["all_above"]) is not bool
                or (margins.min() < 0 and row["all_above"])
                or (margins.min() > 0 and not row["all_above"])):
            raise ValueError("Invalid spectral comparison")

        def passes(name):
            dd = np.asarray(row[name], dtype=float)
            if (dd.shape != (k*(k-1)//2, 3) or not np.isfinite(dd).all()
                    or np.max(abs(dd)) > .5):
                raise ValueError("Invalid circular phase differences")
            return np.max(abs(dd)) <= MAX_DISAGREEMENT

        signal, control = passes("dd_cycles"), passes("control_dd_cycles")
        if not row["disjoint"]:
            continue
        counts["disjoint"] += 1
        counts["phase_both" if signal and control else "phase_signal_only" if signal
               else "phase_control_only" if control else "phase_neither"] += 1
        # Gaps and identity changes interrupt the run even when both ends pass.
        if previous is None or tick-previous["tick"] != N or tones.keys() != previous["tones"].keys():
            streak = 0
        if signal and row["all_above"]:
            counts["joint"] += 1
            streak += 1
            longest = max(longest, streak)
            counts["adjacent_passing_pairs"] += int(streak >= 2)
        else:
            streak = 0
        previous = row
    fields = ("disjoint", "phase_both", "phase_signal_only", "phase_control_only",
              "phase_neither", "joint", "adjacent_passing_pairs")
    return dict(multi_epochs=len(expected), max_labels=max(map(len, expected.values()), default=0),
                longest_joint_run=longest, **{k: counts[k] for k in fields})


def audit(root, report, rows):
    check_windows(report, rows)
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    sessions = {}
    for case, files, _ in groups(manifest):
        session = files[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        result = timeline(tracks(root, session), [r for r in rows if r["observation"] == case])
        sessions[case] = dict(complete_triplet=case in report["sessions"], **result)
    values = list(sessions.values())
    total = {k: sum(r[k] for r in values) for k in values[0]
             if k not in ("longest_joint_run", "max_labels", "complete_triplet")}
    if (total["multi_epochs"] != report["all_epochs"]["epochs"]
            or total["disjoint"] != report["disjoint"]["epochs"]
            or total["joint"] != report["disjoint"]["both"]):
        raise ValueError("Coverage does not match the IQ replay")
    longest = max(r["longest_joint_run"] for r in values)
    return dict(snapshot=report["snapshot"], coverage="all exact multi-label ticks in track tables",
                full_sample_scan=False, independent_beam_ids=False, hardware_lock_verified=False,
                simultaneous_sites=1, receiver_fix=None, window_set_sha256=report["window_set_sha256"],
                raw_windows=report["raw_windows"], max_labels=max(r["max_labels"] for r in values),
                longest_joint_run=longest, longest_joint_ms=1000*N*longest/FS,
                **total, sessions=sessions)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--current", type=Path, required=True)
    cli.add_argument("--windows", type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = audit(args.root, load_report(args.current)[0], json.loads(args.windows.read_bytes()))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({k: v for k, v in result.items() if k != "sessions"}, indent=2))
