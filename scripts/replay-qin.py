"""Replay Qin et al. 2026, 1009 real equalized Starlink frames. Python 3.11+, h5py, numpy."""
import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import subprocess
import tempfile
import zipfile

import h5py
import numpy as np
import qin_timing

MAT = "decodedExemplarFrames_20251019T2214.mat"
MAT_SHA = "86ca4b20970e79d4ab5b6612262b1dc0a1335f4e6e54bf8b381aedcc6054c77b"
IQ_SHA = "c69e82022d45173cdcaf1a5fdc8a2b864e2d61e85ae819af54b16002044adae3"
COUNT = 1009


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def export(mat_path, path):
    if sha256(mat_path) != MAT_SHA:
        raise ValueError("Unexpected MAT SHA-256. Use the complete October 2025 exemplar file.")
    with h5py.File(mat_path) as h, path.open("wb") as out:
        ds = h["yDataSoft"]
        if ds.shape != (COUNT, 301, 1024) or ds.dtype.names != ("real", "imag"):
            raise ValueError("Unexpected soft symbol layout")
        out.write(b"LEOQIN01")
        for first in range(0, COUNT, 13):
            # MATLAB v7.3 axes are reversed. Bin order is native FFT order.
            # Skip SSS. No hard decisions, template flags or truth labels enter Rust.
            block = ds[first:first+13, 1:21, :]
            out.write(block.astype([("real", "<f8"), ("imag", "<f8")]).tobytes())
        toa = h["TOAs"][0]
        sinr = h["SINRs"][0]
        if not (len(toa) == len(sinr) == COUNT and np.all(np.diff(toa) > 0)
                and np.isfinite(toa).all() and np.isfinite(sinr).all()):
            raise ValueError("Invalid arrival time or SINR")
        return toa, sinr


def key(state):
    return (state["satellite_id"], state["gps_second"], state["gps_nano"],
            tuple(state["ecef_m"]), tuple(state["velocity_mps"]))


def states(trace):
    rows = trace["attempts"]
    if any((row.get("state") is None) == (row.get("rejected") is None) for row in rows):
        raise ValueError("Missing or ambiguous frame outcome")
    return {key(row["state"]) for row in rows if row.get("state") is not None}


def compare_iq(archive, run, work, out, rows, toa):
    with zipfile.ZipFile(archive) as z:
        meta = json.loads(z.read("exemplar250-257/sliceInfo.json"))
        raw = z.read("exemplar250-257/exemplar250-257.bin")
    if hashlib.sha256(raw).hexdigest() != IQ_SHA:
        raise ValueError("Unexpected 50 ms IQ payload")
    iq = work / "slice.bin"
    iq.write_bytes(raw)
    scan = run("capture-iq", iq, "--profile", "ut", "--scan", "--search-radius", "4")
    save(out / "iq-trace.json", scan)
    scan_keys = states(scan)
    matches = []
    subset = meta["frameSet"]
    for ordinal, relative in zip(subset["index"], subset["toa_s"], strict=True):
        i = ordinal - 1
        if not 0 <= i < len(rows) or abs(toa[i] - meta["tSeek_s"] - relative) > 1e-9:
            raise ValueError("Unexpected slice/TOA alignment")
        state = rows[i].get("state")
        if state is None or key(state) not in scan_keys:
            continue
        for row in scan["attempts"]:
            if (row.get("state") and key(row["state"]) == key(state)
                    and abs(row["receiver_elapsed_s"] - relative) < 1 / 250e6):
                matches.append(ordinal)
                break
    stats = dict(sha256=IQ_SHA, accepted=scan["accepted"], candidates=len(scan["attempts"]),
                 author_whole_frames=subset["nWhole"], matched_1_based=matches,
                 tolerance_s=1 / 250e6)
    return stats, scan, meta["tSeek_s"]


def timing_test(course, run, out, rows, toa, scan, seek, orbit_check, compare_gravity):
    manifest = Path(__file__).resolve().parents[1] / "docs/field-sources.json"
    entry, = [r for r in json.loads(manifest.read_bytes()) if r["path"] == "ut/starlink_ku.bin"]
    if "sha256:"+sha256(course) != entry["checksum"]:
        raise ValueError("Unexpected course IQ checksum")
    extra = run("capture-iq", course, "--profile", "ut", "--scan", "--search-radius", "4")
    save(out / "course-trace.json", extra)
    sources = {"slice": scan["attempts"], "course": extra["attempts"]}
    times = [seek+r["receiver_elapsed_s"] for r in sources["slice"] if r.get("state")]
    result = dict(course_checksum=entry["checksum"], timing=qin_timing.forward(toa, times),
                  broadcast=qin_timing.holdout(rows, sources), receiver_fix=None)
    save(out / "timing.json", result)
    print(json.dumps(result, indent=2))
    if compare_gravity:
        import qin_orbit
        report = qin_orbit.compare(rows, sources)
        report.update(mat_sha256=MAT_SHA, slice_sha256=IQ_SHA, course_checksum=entry["checksum"])
        save(out / "gravity-comparison.json", report)
        print(json.dumps(report, indent=2))
    if orbit_check:
        import qin_orbit
        diagnostic = qin_orbit.forward(rows, sources)
        diagnostic.update(mat_sha256=MAT_SHA, slice_sha256=IQ_SHA, course_checksum=entry["checksum"])
        save(out / "orbit-forward.json", diagnostic)
        print(json.dumps(diagnostic, indent=2))


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mat", type=Path, default=Path("data/field/qin") / MAT)
    parser.add_argument("--iq-zip", type=Path, default=Path("data/field/qin/exemplar250-257.zip"))
    parser.add_argument("--out", type=Path, default=Path("target/qin-replay"))
    parser.add_argument("--course", type=Path, help="Also score timing and IQ-only broadcast states")
    parser.add_argument("--check-orbit-forward", action="store_true",
                        help="Compare first-state J2 prediction to later broadcasts (requires SciPy)")
    parser.add_argument("--compare-gravity", action="store_true",
                        help="Compare J2 and EGM2008 on identical holdouts (requires satkit==0.25.0)")
    parser.add_argument("--binary", type=Path, default=Path("target/release/leosop" + (".exe" if os.name == "nt" else "")))
    args = parser.parse_args()
    if (args.check_orbit_forward or args.compare_gravity) and not args.course:
        parser.error("Orbit checks require --course for the IQ holdout")
    args.out.mkdir(parents=True, exist_ok=True)

    def run(*cmd):
        return json.loads(subprocess.check_output([args.binary.resolve(), *cmd]))

    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        path = Path(tmp) / "bins.dat"
        toa, sinr = export(args.mat, path)
        trace = run("replay-qin", path)
        rows = trace["attempts"]
        if [r["index"] for r in rows] != list(range(COUNT)):
            raise ValueError("Incomplete replay")
        for row in rows:
            row.update(toa_s=float(toa[row["index"]]), sinr_db=float(sinr[row["index"]]))
        trace_path = args.out / "trace.json"
        save(trace_path, trace)
        valid = states(trace)
        rejected = Counter(r["rejected"] for r in rows if r.get("rejected") is not None)
        iq, scan, seek = compare_iq(args.iq_zip, run, Path(tmp), args.out, rows, toa)
        summary = dict(source="Qin et al., doi:10.1038/s44459-026-00075-6",
                       mat_sha256=MAT_SHA, frames=len(rows), rejected=dict(rejected),
                       accepted=len(rows)-sum(rejected.values()), distinct_states=len(valid),
                       satellite_ids=sorted({k[0] for k in valid}),
                       toa_span_s=float(toa[-1]-toa[0]),
                       sinr_range_db=[float(sinr.min()), float(sinr.max())],
                       interpolation=run("check-orbit", "--trace", trace_path),
                       iq_slice=iq, receiver_fix=None)
        save(args.out / "summary.json", summary)
        print(json.dumps(summary, indent=2))
        if rejected or summary["satellite_ids"] != [31848] or len(valid) != 993 or (
                iq["matched_1_based"] != list(range(250, 257))):
            raise SystemExit("Exemplar regression. Inspect trace.json and iq-trace.json.")
        if args.course:
            timing_test(args.course, run, args.out, rows, toa, scan, seek, args.check_orbit_forward,
                        args.compare_gravity)


if __name__ == "__main__":
    main()
