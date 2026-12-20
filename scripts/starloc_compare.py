"""Verify old common-window cohorts inside a larger StarLoc IQ replay."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from starloc_common import MAX_DISAGREEMENT, N, FS, cohort, summary


def load_report(path):
    report = json.loads(path.read_bytes())
    snapshot = path.with_name(report["snapshot"])
    inventory = json.loads(snapshot.read_bytes())
    if set(cohort(inventory)) != set(report["sessions"]):
        raise ValueError("Complete sessions differ from the archived snapshot")
    return report, inventory


def receipts(inventory):
    rows = inventory["raw_receipts"]
    by_key = {(r["observation"], r["channel"]): r["digest"] for r in rows}
    if len(by_key) != len(rows) or len(rows) != inventory["complete_channels"]:
        raise ValueError("Inconsistent recording receipts")
    return by_key


def check_windows(report, rows):
    """Recompute each stored digest in acquisition order, including label frequencies."""
    digest = sha256()
    by_session = {k: [] for k in report["sessions"]}
    seen = set()
    for r in rows:
        case, tick, tones, hashes = (r[k] for k in ("observation", "tick", "tones", "sha256"))
        session = by_session[case]
        if (type(tick) is not int or tick < N//2 or len(tones) < 2 or len(hashes) != 3
                or any(not re.fullmatch("[0-9a-f]{64}", h) for h in hashes)
                or (session and tick <= session[-1]["tick"])):
            raise ValueError("Invalid IQ window, timestamp or identity")
        seen.update(hashes)
        session.append(r)
        key = [case, tick, tones, hashes]
        digest.update(json.dumps(key, separators=(",", ":"), allow_nan=False).encode()+b"\n")
    if (len(seen) != len(rows)*3 or len(seen) != report["raw_windows"]
            or digest.hexdigest() != report["window_set_sha256"]):
        raise ValueError("Changed, duplicated or missing raw IQ windows")
    for case, records in by_session.items():
        next_tick = 0
        for row in records:
            keep = row["tick"] >= next_tick
            if row["disjoint"] is not keep:
                raise ValueError("Disjoint selection changed")
            if keep:
                next_tick = row["tick"]+N
        if summary(records) != report["sessions"][case]:
            raise ValueError("Archived session statistics changed")
    if any(report[k] != v for k, v in summary(rows).items()):
        raise ValueError("Aggregate statistics changed")


def compare(previous, current, rows):
    prior, old = previous
    latest, new = current
    for report in (prior, latest):
        if (report["sample_rate_hz"] != FS or report["window_samples"] != N
                or report["threshold_cycles"] != MAX_DISAGREEMENT):
            raise ValueError("Incompatible replay settings")
    original, updated = receipts(old), receipts(new)
    if any(updated.get(k) != v for k, v in original.items()):
        raise ValueError("Previously completed recording changed")
    before, after = set(prior["sessions"]), set(latest["sessions"])
    if not before < after:
        raise ValueError("Expected additional complete sessions")
    kept = [r for r in rows if r["observation"] in before]
    added = [r for r in rows if r["observation"] not in before]
    check_windows(latest, rows)
    check_windows(prior, kept)
    return dict(previous_snapshot=prior["snapshot"], current_snapshot=latest["snapshot"],
                retained_channels=len(original), complete_channels=len(updated),
                verified_previous_iq_windows=len(kept)*3, new_iq_windows=len(added)*3,
                previous_window_set_sha256=prior["window_set_sha256"],
                current_window_set_sha256=latest["window_set_sha256"],
                added_sessions=sorted(after-before), **summary(added))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("previous", "current", "windows"):
        cli.add_argument("--"+arg, type=Path, required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = compare(load_report(args.previous), load_report(args.current),
                     json.loads(args.windows.read_bytes()))
    text = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(text+"\n", encoding="utf8")
    print(text)
