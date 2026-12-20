"""Held-out multi-tone phase changes on contiguous, non-overlapping StarLoc IQ."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from starloc import FS, HANN, N, fetch, groups, tracks
from starloc_common import DOCS, cohort, schedule
from starloc_iq import read_at, source
from starloc_phase import MAX_DISAGREEMENT, PAIRS

LENGTHS = (1, 4, 10, 30)
WIDTH = 2*max(LENGTHS)
MIN_COHERENCE = .5


def runs(planned):
    """Partition by sample continuity AND label identity, before measuring phase."""
    segments = []
    for tick, labels, keep in planned:
        if not keep:
            continue
        if (not segments or tick != segments[-1][-1][0]+N
                or labels.keys() != segments[-1][-1][1].keys()):
            segments.append([])
        segments[-1].append((tick, labels))
    return segments


def phasors(samples, hz):
    """One complex tone sum per frequency and receiver, without peak search."""
    if (samples.shape != (3, N) or not np.isfinite(samples).all()
            or not np.isfinite(hz).all() or np.max(abs(hz)) >= FS/2):
        raise ValueError("Invalid tone or IQ")
    oscillator = np.exp((-2j*np.pi/FS)*hz[:, None]*np.arange(N))
    return (oscillator*HANN) @ samples.T


def visibility(z):
    """Cross-power normalized by the two channel powers over one interval."""
    power = np.sum(abs(z)**2, axis=0)
    if np.any(power <= 0) or not np.isfinite(power).all():
        raise ValueError("Invalid coherent power")
    vis = np.stack([np.sum(z[:, :, i].conj()*z[:, :, j], axis=0)
                    /np.sqrt(power[:, i]*power[:, j]) for i, j in PAIRS], axis=1)
    if not np.isfinite(vis).all() or np.any(abs(vis) == 0):
        raise ValueError("Undefined cross-channel phase")
    return power, vis


def compare(before, after):
    """Difference time, channel and label phases on the circle."""
    p0, v0 = visibility(before)
    p1, v1 = visibility(after)
    steps = v1*v0.conj()
    changes = [np.angle(x*y.conj())/(2*np.pi) for x, y in combinations(steps, 2)]
    return np.stack((p0, p1)), np.array(changes), float(min(abs(v0).min(), abs(v1).min()))


def inspect_block(original, control):
    if (original.shape != control.shape or original.ndim != 3 or original.shape[0] != WIDTH
            or original.shape[1] < 2 or original.shape[2] != 3):
        raise ValueError("Expected a complete multi-label block")
    result = {}
    mid = WIDTH//2
    for n in LENGTHS:
        # Same boundary for all lengths. Never shift it to improve coherence.
        left, right = original[mid-n:mid], original[mid:mid+n]
        p, dd, quality = compare(left, right)
        q, displaced, q_quality = compare(control[mid-n:mid], control[mid:mid+n])
        peak = float(np.max(abs(dd)))
        reference = float(np.max(abs(displaced)))
        result[str(n)] = dict(max_abs_cycles=peak, min_coherence=quality,
                              control_max_abs_cycles=reference, control_min_coherence=q_quality,
                              all_above=bool(np.all(p > q)), within=peak <= MAX_DISAGREEMENT,
                              control_within=reference <= MAX_DISAGREEMENT)
    return result


def summarize(blocks):
    if not blocks:
        raise ValueError("No complete contiguous blocks")
    panels = {}
    for n in LENGTHS:
        records = [b["panels"][str(n)] for b in blocks]
        panels[str(n)] = dict(
            samples_per_side=n, epochs=len(records), duration_per_side_ms=1000*N*n/FS,
            median_max_abs_cycles=float(np.median([r["max_abs_cycles"] for r in records])),
            median_control_max_abs_cycles=float(np.median([r["control_max_abs_cycles"] for r in records])),
            all_above=sum(r["all_above"] for r in records), within=sum(r["within"] for r in records),
            control_within=sum(r["control_within"] for r in records),
            both=sum(r["within"] and r["all_above"] for r in records),
            coherent_both=(sum(r["within"] and r["all_above"] and r["min_coherence"] >= MIN_COHERENCE
                               for r in records) if n > 1 else None))
    return panels


def replay(root, snapshot):
    selected = cohort(json.loads(snapshot.read_bytes()))
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    sessions, blocks, verified, hashes = {}, [], set(), set()
    digest = sha256()
    for case, rows, _ in groups(manifest):
        if case not in selected:
            continue
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        segments = runs(schedule(tracks(root, session)))
        lengths = [len(s) for s in segments]
        sessions[case] = dict(disjoint=sum(lengths), segments=len(lengths), longest=max(lengths, default=0),
                              blocks=sum(n//WIDTH for n in lengths), unused=sum(n % WIDTH for n in lengths))
        with ExitStack() as stack:
            channels = [stack.enter_context(source(root, row, archive, verified)) for row in rows]
            if [entry[2] for entry in channels] != selected[case]:
                raise ValueError(f"Changed or missing recording for {case}")
            for run in segments:
                for start in range(0, len(run)-WIDTH+1, WIDTH):
                    signal, control = [], []
                    for tick, labels in run[start:start+WIDTH]:
                        samples, fingerprints = [], []
                        for stream, offset, _ in channels:
                            raw = read_at(stream, tick, offset)
                            h = sha256(raw).hexdigest()
                            if h in hashes:
                                raise ValueError("Repeated IQ interval")
                            hashes.add(h)
                            fingerprints.append(h)
                            samples.append(np.frombuffer(raw, "<c8"))
                        key = [case, tick, labels, fingerprints]
                        digest.update(json.dumps(key, separators=(",", ":")).encode()+b"\n")
                        hz = np.array(list(labels.values()))
                        x = np.array(samples)
                        signal.append(phasors(x, hz))
                        control.append(phasors(x, hz+40*FS/N))
                    records = inspect_block(np.stack(signal), np.stack(control))
                    blocks.append(dict(observation=case, labels=list(run[start][1]),
                                       first_tick=run[start][0], last_tick=tick, panels=records))
    if sessions.keys() != selected.keys():
        raise ValueError("Missing session")
    return dict(snapshot=snapshot.name, single_array=True, hardware_lock_verified=False,
                receiver_fix=None, threshold_cycles=MAX_DISAGREEMENT, min_coherence=MIN_COHERENCE,
                block_windows=WIDTH, block_count=len(blocks), raw_windows=len(hashes),
                window_set_sha256=digest.hexdigest(), sessions=sessions,
                summary=summarize(blocks), blocks=blocks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=DOCS/"starloc-long71.json")
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = replay(args.root, args.snapshot)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(result["summary"], indent=2, allow_nan=False))
