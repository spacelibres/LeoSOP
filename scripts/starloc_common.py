"""Joint StarLoc IQ replay at exact sample epochs with multiple track labels."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from phase_reference import MAX_DISAGREEMENT
from starloc import FS, N, fetch, groups, power, tracks
from starloc_iq import read_at, source
from starloc_phase import change, split_phasors

DOCS = Path(__file__).resolve().parents[1]/"docs"
SNAPSHOT = DOCS/"starloc-long68.json"


def cohort(snapshot):
    receipts = {}
    for row in snapshot["raw_receipts"]:
        key = row["observation"], row["channel"]
        if key in receipts or key[1] not in (0, 1, 2):
            raise ValueError("Invalid or duplicate channel")
        receipts[key] = row["digest"]
    complete = {case for case, _ in receipts if all((case, i) in receipts for i in range(3))}
    if not complete or len(complete) != snapshot["complete_sessions"]:
        raise ValueError("Incomplete cohort")
    return {case: [receipts[case, i] for i in range(3)] for case in sorted(complete)}


def schedule(data):
    """Exact sample intersection. Freeze a non-overlapping subset before reading IQ."""
    by_time = defaultdict(dict)
    for label, (times, frequencies) in data.items():
        for tick, hz in zip(times, frequencies, strict=True):
            if type(tick) is not int and not isinstance(tick, np.integer):
                raise ValueError("Non-integer sample")
            if label in by_time[tick] or not np.isfinite(hz):
                raise ValueError("Repeated or invalid track sample")
            by_time[tick][label] = float(hz)
    next_tick = 0
    for tick, labels in sorted(by_time.items()):
        if len(labels) < 2:
            continue
        tones = dict(sorted(labels.items()))
        bins = [round(f*N/FS) for f in tones.values()]
        # The target and +40 control each search five bins. Never allow
        # two labels to claim the same searched frequency bin.
        if any(abs(a-b) <= 4 for a, b in combinations(bins+[k+40 for k in bins], 2)):
            raise ValueError("Overlapping search bins")
        keep = int(tick) >= next_tick
        if keep:
            next_tick = int(tick)+N
        yield int(tick), tones, keep


def dd_changes(steps):
    """Difference between labels after differencing the channel pairs in time."""
    values = np.array([a-b for a, b in combinations(steps, 2)])
    return (values+.5) % 1.-.5


def measure(samples, tones):
    # Reuse exactly the same IQ bytes for all labels in one epoch.
    if len(tones) < 2:
        raise ValueError("Need simultaneous labels")
    margins, original, controls = [], [], []
    for hz in tones.values():
        scores = np.array([power(x, hz) for x in samples])
        margins.append(scores[:, 0]-scores[:, 1])
        original.append(change(split_phasors(samples, hz)))
        controls.append(change(split_phasors(samples, hz+40*FS/N)))
    spans = dd_changes(original)
    displaced = dd_changes(controls)
    return dict(margin_db=np.round(margins, 6).tolist(),
                all_above=bool(np.all(np.array(margins) > 0.)),
                dd_cycles=spans.tolist(), control_dd_cycles=displaced.tolist())


def statistics(rows):
    def passes(key):
        return np.array([np.max(np.abs(r[key])) <= MAX_DISAGREEMENT for r in rows], dtype=bool)
    good = passes("dd_cycles")
    control = passes("control_dd_cycles")
    above = np.array([r["all_above"] for r in rows], dtype=bool)
    return dict(epochs=len(rows), three_labels=sum(len(r["tones"]) == 3 for r in rows),
                four_or_more=sum(len(r["tones"]) >= 4 for r in rows),
                all_above=int(above.sum()), phase_within=int(good.sum()),
                control_phase_within=int(control.sum()), both=int((above & good).sum()),
                control_both=int((above & control).sum()))


def summary(records):
    subset = [r for r in records if r["disjoint"]]
    return dict(all_epochs=statistics(records), disjoint=statistics(subset))


def coverage(root, snapshot):
    """Count exact matches even for sessions without a full three-channel capture."""
    ready = cohort(json.loads(snapshot.read_bytes()))
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    sessions = {}
    for case, rows, _ in groups(manifest):
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        planned = list(schedule(tracks(root, session)))
        sessions[case] = dict(complete=case in ready, epochs=len(planned),
                              disjoint=sum(keep for _, _, keep in planned),
                              three_labels=sum(len(t) == 3 for _, t, _ in planned),
                              four_or_more=sum(len(t) >= 4 for _, t, _ in planned))
    return dict(snapshot=snapshot.name, metadata_only=True, sessions=sessions,
                multi_epochs=sum(s["epochs"] for s in sessions.values()),
                complete_multi_epochs=sum(s["epochs"] for s in sessions.values() if s["complete"]))


def replay(root, snapshot=SNAPSHOT):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    selected = cohort(json.loads(snapshot.read_bytes()))
    records, sessions, verified, seen = [], {}, set(), set()
    digest = sha256()
    for case, rows, _ in groups(manifest):
        if case not in selected:
            continue
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        planned = list(schedule(tracks(root, session)))
        results = []
        with ExitStack() as stack:
            channels = [stack.enter_context(source(root, r, archive, verified)) for r in rows]
            if [entry[2] for entry in channels] != selected[case]:
                raise ValueError(f"Missing or changed StarLoc recording for {case}")
            for tick, tones, keep in planned:
                samples, hashes = [], []
                for stream, start, _ in channels:
                    raw = read_at(stream, tick, start)
                    stamp = sha256(raw).hexdigest()
                    if stamp in seen:
                        raise ValueError("Duplicate IQ window")
                    seen.add(stamp)
                    hashes.append(stamp)
                    samples.append(np.frombuffer(raw, "<c8"))
                key = [case, tick, tones, hashes]
                digest.update(json.dumps(key, separators=(",", ":")).encode()+b"\n")
                results.append(dict(observation=case, tick=tick, tones=tones, disjoint=keep,
                                    sha256=hashes, **measure(np.array(samples), tones)))
        sessions[case] = summary(results)
        records.extend(results)
    if sessions.keys() != selected.keys():
        raise ValueError("Missing a predeclared session")
    report = dict(single_station_per_session=True, independent_satellite_ids=False,
                  beam_identified=False, hardware_sync_verified=False, receiver_fix=None,
                  snapshot=snapshot.name, window_samples=N, sample_rate_hz=FS,
                  threshold_cycles=MAX_DISAGREEMENT, raw_windows=len(seen),
                  window_set_sha256=digest.hexdigest(), **summary(records), sessions=sessions)
    return report, records


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--out", type=Path)
    cli.add_argument("--windows", type=Path)
    selection = cli.add_mutually_exclusive_group()
    selection.add_argument("--snapshot", type=Path, default=SNAPSHOT,
                           help="Replay the complete triplets pinned by this long-recording snapshot")
    selection.add_argument("--coverage", type=Path, metavar="SNAPSHOT",
                     help="Inventory all track times against a long-recording snapshot without reading IQ")
    args = cli.parse_args()
    if args.coverage and args.windows:
        cli.error("The coverage inventory has no raw windows")
    if args.coverage:
        report, records = coverage(args.root, args.coverage), None
    else:
        report, records = replay(args.root, args.snapshot)
    for path, value in ((args.out, report), (args.windows, records)):
        if path:
            path.write_text(json.dumps(value, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report, indent=2, allow_nan=False))
