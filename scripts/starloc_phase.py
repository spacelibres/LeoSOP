"""Paired phase-fault diagnostics on real, co-located StarLoc receiver channels."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from phase_reference import MAX_DISAGREEMENT
from starloc import FS, N, fetch, groups, tracks
from starloc_iq import probe, read_at, source

DOCS = Path(__file__).resolve().parents[1]/"docs"
HALF = N//2
PAIRS = ((0, 1), (0, 2), (1, 2))


def split_phasors(samples, hz):
    """Coherent tone sums on two disjoint 7 ms intervals, with no peak fitting."""
    if (samples.shape != (3, N) or not np.isfinite(samples).all() or not np.isfinite(hz)
            or abs(hz) >= FS/2 or np.any(np.max(abs(samples), axis=1) == 0)):
        raise ValueError("Invalid three-channel data")
    mixed = samples*np.exp(-2j*np.pi*hz*np.arange(N)/FS)
    sums = (mixed.reshape(3, 2, HALF)*np.hanning(HALF)).sum(axis=2)
    if np.any(abs(sums) == 0):
        raise ValueError("Undefined phase")
    return sums


def change(z):
    """Signed channel-pair phase changes in cycles, necessarily modulo one."""
    step = z[:, 1]*z[:, 0].conj()
    return np.angle(np.array([step[a].conj()*step[b] for a, b in PAIRS]))/(2*np.pi)


def panels(samples, hz):
    z = split_phasors(samples, hz)
    # Multiplying a coherent sum by a constant phasor is exactly equivalent
    # to rotating every sample in that half before demodulation.
    persistent, transient = z.copy(), z.copy()
    persistent[1] *= np.exp(2j*np.pi*.90)
    transient[1, 1] *= np.exp(2j*np.pi*.90)
    late = samples.astype(np.complex128)
    late[1, 3*N//4:] *= np.exp(2j*np.pi*.90)
    return dict(original=change(z), channel1_late=change(split_phasors(late, hz)),
                control=change(split_phasors(samples, hz+40*FS/N)),
                channel1_constant=change(persistent), channel1_step=change(transient))


def summarize(records):
    result = {}
    for name in records[0]["panels"]:
        data = np.abs(np.array([r["panels"][name] for r in records]))
        small = data <= MAX_DISAGREEMENT
        result[name] = dict(pair_count=int(data.size), median_cycles=float(np.median(data)),
                            p95_cycles=float(np.percentile(data, 95)),
                            pairs_within=int(small.sum()), all_pairs_within=int(small.all(axis=1).sum()))
    # Channel 1 participates in pairs 01 and 12 only. Condition on each
    # pair being inside the limit before the injected change.
    def selected(name):
        return np.abs(np.array([r["panels"][name] for r in records])[:, [0, 2]]) <= MAX_DISAGREEMENT
    base = selected("original")
    return dict(groups=len(records), stats=result, initially_within=int(base.sum()),
                still_within_constant=int((base & selected("channel1_constant")).sum()),
                still_within_step=int((base & selected("channel1_step")).sum()),
                still_within_late=int((base & selected("channel1_late")).sum()))


def cohort(ready, extra, holdout):
    original = {name for name, _ in ready if all((name, i) in ready for i in range(3))}
    if holdout is None:
        return original if extra else set()
    if extra or holdout in original or holdout not in {f"obs_{i}" for i in range(11)}:
        raise ValueError("Holdout must be outside the original extended triplets")
    return {holdout}


def replay(root, *, online=False, extra=False, holdout=None):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    # The extended cohort is frozen at the complete triplets in the earlier
    # long-file snapshot. Never change the population based on phase quality.
    previous = json.loads((DOCS/"starloc-long.json").read_bytes())["raw_receipts"]
    ready = {(r["observation"], r["channel"]) for r in previous}
    selected = cohort(ready, extra, holdout)
    verified, hashes, midpoints, records = set(), set(), [], []
    digest = sha256()
    for case, rows, _ in groups(manifest):
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        data = tracks(root, session)
        extend = case in selected
        with ExitStack() as stack:
            channels = [stack.enter_context(source(root, row, archive, verified)) for row in rows]
            ordered = [[], [], []]
            for label, (ticks, hz) in data.items():
                for j in (range(9) if extend else [4]):
                    ix = int((j+.5)/9*(len(ticks)-1))
                    tick = int(ticks[ix])
                    samples = []
                    for i, (stream, offset, _) in enumerate(channels):
                        raw = (probe(root, rows[i], tick, online) if stream is None
                               else read_at(stream, tick, offset))
                        h = sha256(raw).hexdigest()
                        if h in hashes:
                            raise ValueError("Duplicate window or channel")
                        hashes.add(h)
                        identity = [case, label, i, tick, h]
                        if j == 4:
                            ordered[i].append(identity)
                        digest.update(json.dumps(identity, separators=(",", ":")).encode())
                        samples.append(np.frombuffer(raw, "<c8"))
                    changes = panels(np.array(samples), float(hz[ix]))
                    records.append(dict(observation=case, label=label, tick=tick, midpoint=j == 4,
                                        panels={k: v.tolist() for k, v in changes.items()}))
            for group in ordered:
                midpoints.extend(group)
    check = sha256(json.dumps(midpoints, separators=(",", ":")).encode()).hexdigest()
    if check != json.loads((DOCS/"starloc-mid.json").read_bytes())["window_set_sha256"]:
        raise ValueError("Midpoint set differs from the archived replay")
    report = dict(single_station_per_session=True, beam_identified=False, integer_calibration=False,
                  threshold_cycles=MAX_DISAGREEMENT, midpoint_window_set_sha256=check,
                  input_sha256=digest.hexdigest(), raw_windows=len(hashes),
                  midpoints=summarize([r for r in records if r["midpoint"]]))
    if holdout is not None:
        report["holdout_non_midpoints"] = holdout
    if selected:
        report["additional"] = summarize([r for r in records if not r["midpoint"]])
    return report, records


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--fetch-probes", action="store_true")
    select = cli.add_mutually_exclusive_group()
    select.add_argument("--extra", action="store_true")
    select.add_argument("--holdout", help="Non-midpoints of one new triplet such as obs_8")
    cli.add_argument("--windows", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    report, records = replay(args.root, online=args.fetch_probes, extra=args.extra, holdout=args.holdout)
    for path, obj in ((args.out, report), (args.windows, records)):
        if path:
            path.write_text(json.dumps(obj, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report, indent=2, allow_nan=False))
