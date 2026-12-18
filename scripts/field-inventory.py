"""Measure overlap and timing coverage, with no cross-session pooling or position claim."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from scipy.io import loadmat


def starloc(folder):
    ids = set()
    sessions = []
    for path in sorted(folder.glob("*/tracked_tones.mat")):
        mat = loadmat(path, simplify_cells=True)
        names = mat["id_dict"]
        ids.update(names)
        capture = dict(folder=path.parent.name, labelled_tracks=len(names))
        for key in ("tones_dict", "main_tone_dict"):
            epochs = defaultdict(set)
            count = 0
            for label, rows in zip(names, mat[key], strict=True):
                rows = np.atleast_2d(rows)
                if rows.shape[1] != 5 or not np.isfinite(rows).all():
                    raise ValueError("Bad StarLoc tone record")
                count += len(rows)
                for sec in np.unique(rows[:, 0].real):
                    epochs[sec].add(label)
            capture[key] = dict(rows=count, epochs=len(epochs),
                                by_distinct_ids=dict(sorted(Counter(map(len, epochs.values())).items())))
        sessions.append(capture)
    if len(sessions) != 11:
        raise ValueError("Expected eleven StarLoc sessions")
    return dict(unique_labels=len(ids), records=sessions)


def state_keys(data):
    keys = set()
    for row in data["attempts"]:
        if row.get("state"):
            s = row["state"]
            keys.add((s["satellite_id"], s["gps_second"], s["gps_nano"],
                      tuple(s["ecef_m"]), tuple(s["velocity_mps"])))
    return keys


def scan(binary, path, reference):
    trace = json.loads(subprocess.check_output(
        [binary, "capture-iq", path, "--profile", "ut", "--scan", "--search-radius", "4"]))
    states = state_keys(trace)
    return dict(candidates=len(trace["attempts"]), accepted=trace["accepted"],
                ids=sorted({s[0] for s in states}), unique=len(states),
                identical_qin_states=len(states & reference))


def voltage(path):
    # Independent spectral sanity check, 1 ms every 20 ms. No packet/ID inference.
    data = np.memmap(path, mode="r", dtype="<i2")
    if len(data) != 4096000000:
        raise ValueError("Incomplete 21CMA voltage")
    n = 480000
    hann = np.hanning(n)
    power = []
    for start in range(0, len(data)-n+1, 20*n):
        spectrum = np.abs(np.fft.rfft(data[start:start+n]*hann))**2
        power.append(float(spectrum[137000:137110].sum()))
    return dict(file=path.name, windows=len(power),
                peak_window_s=int(np.argmax(power))*.020,
                peak_over_median_db=float(10*np.log10(max(power)/np.median(power))))


def detections(path):
    # Grigg et al. fields 0-3 are UTC seconds, image, coarse frequency and NORAD ID.
    # Multiple fine channels and polarisations of the same ID count once.
    images = defaultdict(set)
    labels = set()
    count = 0
    with path.open("rb") as stream:
        for line in stream:
            ts, index, freq, label, _ = line.split(None, 4)
            sat = int(float(label))
            images[ts, index, freq].add(sat)
            labels.add(sat)
            count += 1
    return dict(rows=count, images=len(images), unique_ids=len(labels),
                images_with_four_or_more=sum(len(s) >= 4 for s in images.values()),
                max_ids=max(map(len, images.values())))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--binary", type=Path, default=Path("target/release/leosop" + (".exe" if os.name == "nt" else "")))
    cli.add_argument("--trace", type=Path, default=Path("target/qin-replay/trace.json"))
    cli.add_argument("--out", type=Path, default=Path("target/field-audit.json"))
    args = cli.parse_args()
    root = args.root
    ref = state_keys(json.loads(args.trace.read_bytes()))
    if len(ref) != 993:
        raise ValueError("Replay the full Qin archive first")
    snippet = next((root/"starlink-passive-detection/data/snippets").glob("*.cfile"))
    iq = np.fromfile(snippet, dtype="<c8")
    if len(iq) != 5000000 or not np.isfinite(iq).all():
        raise ValueError("Invalid UCSD recording")
    chunks = np.mean(abs(iq.reshape(100,-1))**2, axis=1, dtype=np.float64)
    result = dict(starloc=starloc(root/"starloc/data"),
                  course=scan(args.binary.resolve(), root/"ut/starlink_ku.bin", ref),
                  ucsd=dict(samples=len(iq), duration_s=len(iq)/50e6,
                            peak_ms_over_median_db=float(10*np.log10(max(chunks)/np.median(chunks)))),
                  vhf=[voltage(root/"21cma"/f"20250415-2200-{i}.dat") for i in [0,12]],
                  grigg=detections(root/"grigg/identifications_test_v5_starlink_3_min_final_export.csv"),
                  receiver_fix=None)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, allow_nan=False, indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k != "starloc"}))


if __name__ == "__main__":
    main()
