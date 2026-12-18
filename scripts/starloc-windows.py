"""Replay a preselected 32 ms synchronous three-channel window from each public Box observation."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

import numpy as np
import requests
from scipy.io import loadmat

ROOT = Path("data/field")
N = 64000


def fetch(row):
    dest = (ROOT / row["path"]).with_suffix(".dat.window")
    dest.parent.mkdir(exist_ok=True, parents=True)
    start = row["first_sample"] * 8
    end = start + N*8 - 1
    if not dest.exists():
        for attempt in range(4):
            try:
                with requests.get(row["url"], timeout=30, stream=True,
                                  headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}) as r:
                    r.raise_for_status()
                    if r.status_code != 206 or r.headers.get("Content-Range") != f"bytes {start}-{end}/{row['bytes']}":
                        raise ValueError("Unexpected Box range")
                    raw = r.content
                    if len(raw) != 8*N:
                        raise IOError("Short response")
                    dest.write_bytes(raw)
                    break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
    raw = dest.read_bytes()
    signal = np.frombuffer(raw, "<c8")
    if len(signal) != N or not np.isfinite(signal).all() or not np.any(signal):
        raise ValueError("Invalid window")
    return signal, hashlib.sha256(raw).hexdigest()


def main():
    manifest = Path(__file__).resolve().parents[1] / "docs/field-sources.json"
    rows = [r for r in json.loads(manifest.read_bytes()) if r["group"].startswith("box")]
    if len(rows) != 33:
        raise ValueError("Expected three channels per session")
    report = []
    with ThreadPoolExecutor(3) as pool:
        for i in range(0, len(rows), 3):
            group = rows[i:i+3]
            item = group[0]
            if any(r["session"] != item["session"] or r["first_sample"] != item["first_sample"]
                   or not r["path"].endswith(f"inrx{j}.dat") for j, r in enumerate(group)):
                raise ValueError("Mismatched receiver windows")
            stamp = (item["first_sample"]+N//2)/2e6
            d = loadmat(ROOT/"starloc/data"/item["session"]/"tracked_tones.mat", simplify_cells=True)
            labels = sorted({str(label) for label, measurements in zip(d["id_dict"], d["main_tone_dict"], strict=True)
                             if np.any(abs(measurements[:,0].real-stamp) < 1e-9)})
            if labels != item["labels"]:
                raise ValueError("Unexpected time label")
            signals, hashes = zip(*pool.map(fetch, group))
            if len(set(hashes)) != 3:
                raise ValueError("Repeated channel")
            # Raw, uncalibrated normalized cross-correlation, zero lag and
            # a circular 10 ms offset control. No satellite IDs inferred.
            x = np.asarray(signals, np.complex128)
            x -= x.mean(axis=1, keepdims=True)
            x /= np.linalg.norm(x, axis=1, keepdims=True)
            def corr(lag):
                return [float(abs(np.vdot(x[a], np.roll(x[b], lag)))) for a,b in ((0,1),(0,2),(1,2))]
            report.append(dict(session=item["session"], first_sample=item["first_sample"], labels=labels,
                               sha256=hashes, zero_lag=corr(0), control_10ms=corr(20000)))
            print(item["session"], len(labels), flush=True)
    Path("target").mkdir(exist_ok=True)
    Path("target/starloc-windows.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
