"""Independent FFT replay of all selected windows from the last two StarLoc sessions."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
import json
from pathlib import Path

import numpy as np

from starloc import FS, N, fetch, groups, tracks
from starloc_iq import source

CASES = ("obs_4", "obs_6")


def transform(x, frequency):
    """Shift only the fractional bin. Read both integer bins from the full FFT."""
    k = int(round(frequency*N/FS))
    rotation = np.exp((-2j*np.pi/N)*(frequency*N/FS-k)*np.arange(N))
    spectrum = np.fft.fft(x*rotation*np.hanning(N), axis=1)
    return spectrum[:, [k % N, (k+40) % N]].T


def verify_channel(rows, ticks, freq, channels, expected):
    selected = []
    for t, f in zip(ticks, freq, strict=True):
        if not selected or t-selected[-1][0] >= N:
            selected.append((int(t), float(f)))
    if [(r["tick"], r["hz"]) for r in rows] != selected:
        raise ValueError("Wrong track labels or sampling grid")
    signals = []
    for tick, hz in selected:
        buffers = []
        for f, offset, _ in channels:
            f.seek(offset+8*(tick-N//2))
            buffers.append(np.frombuffer(f.read(N*8), dtype="<c8"))
        signals.append(transform(np.stack(buffers), hz))
    z = np.stack(signals)
    if not np.isfinite(z).all():
        raise ValueError("Invalid FFT")
    above = np.all(abs(z[:, 0]) > abs(z[:, 1]), axis=1)
    if not np.array_equal(above, [r["phase"] is not None for r in rows]):
        raise ValueError("Strength selection mismatch")
    # Compare unwrapped cross-phase using a batch method, independently
    # partitioning runs wherever the time, power or phase criterion fails.
    v = z[:, 0, [1, 2, 2]]*z[:, 0, [0, 0, 1]].conj()
    phases = np.unwrap(np.angle(v), axis=0)/(2*np.pi)
    delta = np.diff(phases, axis=0)
    connected = ((np.diff([t for t, _ in selected]) == N) & above[1:] & above[:-1]
                 & (np.max(abs(delta), axis=1) <= .05))
    if int(connected.sum()) != expected["linked_pairs"]:
        raise ValueError("Inconsistent link count")
    longest, span, peak, arc = 0, 0., 0., 0
    start = None
    for i, r in enumerate(rows):
        if not above[i]:
            continue
        if i == 0 or not connected[i-1]:
            start = i
            arc += 1
        event = r["phase"]
        if event["length"] != i-start+1 or event["arc"] != arc:
            raise ValueError("Incorrect break or arc length")
        reference = phases[i]-phases[start]+np.angle(v[start])/(2*np.pi)
        if not np.allclose(reference, event["differential_cycles"], rtol=0., atol=1.e-8):
            raise ValueError("Unwrapped phase mismatch")
        if i > start and i-start+1 > longest:
            longest = i-start+1
            peak = float(np.max(abs(delta[start:i])))
            span = float(np.max(np.ptp(phases[start:i+1], axis=0)))
            centers = selected[start][0], selected[i][0]
    if (longest != expected["longest_linked_windows"] or arc != expected["arcs"]
            or len(rows) != expected["windows"] or int(above.sum()) != expected["above"]
            or (longest and centers != (expected["first_center"], expected["last_center"]))):
        raise ValueError("Incorrect per-label summary")
    return dict(windows=len(rows), longest=longest, max_step_cycles=peak, span_cycles=span)


def verify(root, series, report):
    labels = defaultdict(list)
    with series.open(encoding="utf8") as stream:
        for line in stream:
            r = json.loads(line)
            if r["observation"] in CASES:
                labels[r["observation"], r["satellite_label"]].append(r)
    expected = {(r["observation"], r["label"]): r["signal"] for r in report["records"]
                if r["observation"] in CASES}
    if labels.keys() != expected.keys():
        raise ValueError("Missing or repeated labels")
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    results = []
    for case, rows, _ in groups(manifest):
        if case not in CASES:
            continue
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        with ExitStack() as stack:
            streams = [stack.enter_context(source(root, r, None, set())) for r in rows]
            if [f[2] for f in streams] != report["channels"][case]:
                raise ValueError("Changed input recordings")
            for label, (ticks, freq) in tracks(root, session).items():
                key = case, label
                result = verify_channel(labels[key], ticks, freq, streams, expected.pop(key))
                results.append(dict(observation=case, label=label, **result))
    if expected or not results:
        raise ValueError("Missing track")
    return dict(windows=sum(r["windows"] for r in results), records=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--series", type=Path, required=True)
    cli.add_argument("--report", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = verify(args.root, args.series, json.loads(args.report.read_bytes()))
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["windows"], max(result["records"], key=lambda r: r["longest"]))
