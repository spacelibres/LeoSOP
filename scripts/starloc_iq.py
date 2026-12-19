"""Replay predeclared spectral windows. A channel is not a receiver station."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from statistics import median
import struct
import time
import zipfile

import numpy as np
import requests

from starloc import N, fetch, groups, power, tracks


def read_at(stream, tick, offset=0):
    if tick < N//2:
        raise ValueError("Negative sample offset")
    stream.seek(offset+(tick-N//2)*8)
    raw = stream.read(N*8)
    if len(raw) != N*8:
        raise ValueError("Incomplete IQ window")
    return raw


def probe_path(root, row, tick):
    return root/"starloc/probes"/Path(row["path"]).parent.name/f'{tick}-{row["path"][-5]}.c8'


def probe(root, row, tick, online):
    dest = probe_path(root, row, tick)
    if dest.is_file():
        return dest.read_bytes()
    if not online:
        raise ValueError(f"Missing {dest}. Use --fetch-probes for ranged downloads")
    start = (tick-N//2)*8
    end = start+N*8-1
    for attempt in range(5):
        try:
            headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
            with requests.get(row["url"], headers=headers, stream=True, timeout=(20, 75)) as r:
                r.raise_for_status()
                if r.status_code != 206 or r.headers.get("Content-Range") != f"bytes {start}-{end}/{row['bytes']}":
                    raise ValueError("Unexpected byte range")
                raw = r.content
                if len(raw) != N*8:
                    raise IOError("Incomplete probe")
                break
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)
    dest.parent.mkdir(exist_ok=True, parents=True)
    tmp = dest.with_suffix(".partial")
    tmp.write_bytes(raw)
    tmp.replace(dest)
    return raw


@contextmanager
def source(root, row, archive, verified):
    """Only open completed files. For the ZIP, seek into its stored IQ members."""
    path = root/row["path"]
    if path.is_file() and Path(str(path)+".sha256").is_file():
        if path.stat().st_size != row["bytes"]:
            raise ValueError(f"Length mismatch for {path}")
        digest = Path(str(path)+".sha256").read_text().strip()
        if len(digest) != 64:
            raise ValueError("Missing local receipt")
        with path.open("rb") as f:
            f.seek(row["first_sample"]*8)
            if f.read(512000) != Path(str(path)+".window").read_bytes():
                raise ValueError("Independent range probe mismatch")
            yield f, 0, "sha256:"+digest
    elif row["group"] == "box-duplicate" and (root/archive["path"]).exists():
        z = root/archive["path"]
        if z not in verified:
            fetch.verify(z, archive)
            verified.add(z)
        with zipfile.ZipFile(z) as packed:
            member = packed.getinfo("obs_0/"+path.name)
            if member.compress_type != zipfile.ZIP_STORED or member.file_size != row["bytes"]:
                raise ValueError("Unexpected obs_0 layout")
        with z.open("rb") as f:
            f.seek(member.header_offset)
            header = f.read(30)
            if not header.startswith(b"PK\x03\x04"):
                raise ValueError("Missing ZIP local header")
            offset = f.tell()+sum(struct.unpack_from("<HH", header, 26))
            f.seek(offset+row["first_sample"]*8)
            if f.read(512000) != Path(str(path)+".window").read_bytes():
                raise ValueError("Box and Zenodo disagree")
            yield f, offset, archive["checksum"]
    else:
        yield None, 0, None


def summary(results):
    if not results or len({r["sha256"] for r in results}) != len(results):
        raise ValueError("Repeated or missing IQ window")
    signal = [r["signal_db"] for r in results]
    control = [r["control_db"] for r in results]
    return dict(windows=len(results), signal_median_db=round(median(signal), 3),
                control_median_db=round(median(control), 3),
                above_control=sum(x > y for x, y in zip(signal, control)))


def measure(raw, hz):
    signal, control = power(np.frombuffer(raw, "<c8"), hz)
    return dict(sha256=hashlib.sha256(raw).hexdigest(),
                signal_db=round(signal, 5), control_db=round(control, 5))


def replay(root, full, online=False):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    archive, = [r for r in manifest if r["group"] == "starloc-raw" and r["path"].endswith(".zip")]
    verified, results, receipts = set(), [], []
    missing = []
    complete = 0
    for case, rows, _ in groups(manifest):
        row = rows[0]
        session = row["session"]
        mat, = [r for r in manifest if r["path"] == f"starloc/data/{session}/tracked_tones.mat"]
        fetch.verify(root/mat["path"], mat)
        data = tracks(root, session)
        ready = 0
        for i, row in enumerate(rows):
            with source(root, row, archive, verified) as (stream, offset, receipt):
                if stream is not None:
                    ready += 1
                    if full:
                        receipts.append(dict(observation=case, channel=i, digest=receipt))
                elif full:
                    missing.append(row["path"])
                    continue
                # Choose the midpoint of each track by ordered unique timestamps,
                # or the centers of nine equal-count bins on the full recording.
                n = 9 if full else 1
                for label, (ticks, hz) in data.items():
                    for q in (np.arange(n)+.5)/n:
                        j = int(q*(len(ticks)-1))
                        tick = int(ticks[j])
                        if stream is None:
                            raw = probe(root, row, tick, online)
                        else:
                            raw = read_at(stream, tick, offset)
                            check = probe_path(root, row, tick)
                            if check.exists() and check.read_bytes() != raw:
                                raise ValueError("Downloaded probe and long recording disagree")
                        results.append(dict(observation=case, channel=i, label=label,
                                            tick=tick, **measure(raw, hz[j])))
        complete += ready == 3
    out = dict(mode="long" if full else "midpoints", summary=summary(results) if results else {},
               raw_receipts=receipts, missing=missing)
    if full:
        out.update(complete_sessions=complete, complete_channels=len(receipts))
        out["summary"]["per_observation"] = {
            c: summary([r for r in results if r["observation"] == c])
            for c in sorted({r["observation"] for r in results})}
    # Deterministic digest covers the ordered observation, satellite, channel and
    # sample identities as well as raw bytes. No private coordinates exported.
    out["window_set_sha256"] = hashlib.sha256(json.dumps(
        [[r[k] for k in ("observation", "label", "channel", "tick", "sha256")] for r in results],
        separators=(",", ":")).encode()).hexdigest()
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--out", type=Path, default=Path("target/starloc-iq.json"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch-probes", action="store_true")
    mode.add_argument("--long", action="store_true")
    mode.add_argument("--follow", action="store_true", help="Recheck when another file completes")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    previous = None
    while True:
        base = args.root/"starloc"
        state = (sum(p.with_suffix("").is_file() for p in base.glob("obs_*/*.dat.sha256")),
                 (base/"starloc_dataset_obs_0.zip").is_file())
        if state != previous:
            result = replay(args.root, args.long or args.follow, args.fetch_probes)
            tmp = args.out.with_suffix(".tmp")
            tmp.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
            tmp.replace(args.out)
            print("Windows", result["summary"].get("windows", 0), flush=True)
            if args.long or args.follow:
                print("Pending long channels", len(result["missing"]), flush=True)
            if not args.follow or not result["missing"]:
                break
            previous = state
        time.sleep(120)
