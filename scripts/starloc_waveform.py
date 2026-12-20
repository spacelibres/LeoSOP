"""Same-array and wrong-time controls. Never treat channels as separate sites."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from starloc import FS, N, fetch, groups, tracks
from starloc_iq import read_at, source
from starloc_phase import PAIRS
from waveform import SIZE, FLOOR, RATIO, MAX_LAG, match


def rates(results):
    return dict(pairs=len(results), passed=sum(r["passed"] for r in results),
                zero_lag_passes=sum(r["passed"] and r["lag_samples"] == [0, 0] for r in results),
                median_weaker_peak=float(np.median([min(r["peaks"]) for r in results])))


def study(root):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    snapshot = json.loads((Path(__file__).resolve().parents[1]/"docs/starloc-long78.json").read_bytes())
    expected = {(r["observation"], r["channel"]): r["digest"] for r in snapshot["raw_receipts"]}
    digest, verified, sessions = sha256(), set(), {}
    same, shifted = [], []
    for case, rows, _ in groups(manifest):
        session = rows[0]["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        data = tracks(root, session)
        a, b = [], []
        with ExitStack() as stack:
            channels = [stack.enter_context(source(root, row, archive, verified)) for row in rows]
            for i, (_, _, value) in enumerate(channels):
                if value != expected.pop((case, i)):
                    raise ValueError("Missing or changed channel")
            for label, (ticks, _) in data.items():
                for q in (np.arange(9)+.5)/9:
                    tick = int(ticks[int(q*(len(ticks)-1))])
                    # Negative control one nominal window away, without overlap.
                    offset = N if tick+N+N//2 <= rows[0]["bytes"]//8 else -N
                    clips = []
                    digest.update(json.dumps([case, label, tick, offset]).encode()+b"\n")
                    for t in (tick, tick+offset):
                        samples = []
                        for f, start, _ in channels:
                            raw = read_at(f, t, start)
                            digest.update(raw)
                            samples.append(np.frombuffer(raw, "<c8", SIZE, 8*((N-SIZE)//2)).astype(complex))
                        clips.append(samples)
                    for i, j in PAIRS:
                        a.append(match(clips[0][i], clips[0][j]))
                        b.append(match(clips[0][i], clips[1][j]))
        sessions[case] = dict(same=rates(a), shifted=rates(b))
        same.extend(a)
        shifted.extend(b)
    if expected:
        raise ValueError("Incomplete replay")
    return dict(same=rates(same), shifted=rates(shifted), sessions=sessions,
                single_array=True, independent_sites=False, independent_beam_identity=False,
                sample_rate_hz=FS, snippet_samples=SIZE, offset_samples=N, max_lag=MAX_LAG,
                floor=FLOOR, minimum_ratio=RATIO, ordered_input_sha256=digest.hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = study(args.root)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["same"], result["shifted"])
