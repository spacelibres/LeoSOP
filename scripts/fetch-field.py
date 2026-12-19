"""Resume and verify public RF archives in data/field, outside Git. Python 3.11+, requests."""
import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

MANIFEST = Path(__file__).resolve().parents[1] / "docs/field-sources.json"
MISKO = MANIFEST.with_name("misko-sources.json")
STEP = 4 * 1024 * 1024


def verify(path, row):
    if path.stat().st_size != row["bytes"]:
        raise ValueError(f"Wrong length for {path}")
    if row["checksum"] is None:
        # Box publishes lengths but no whole-file digest. Require the
        # independently fetched window and record our own full SHA-256.
        with path.open("rb") as f:
            f.seek(row["first_sample"] * 8)
            if f.read(512000) != path.with_name(row["path"].split("/")[-1]+".window").read_bytes():
                raise ValueError(f"Window mismatch: {path}")
            f.seek(0)
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        sidecar = path.with_name(row["path"].split("/")[-1]+".sha256")
        if sidecar.exists() and sidecar.read_text().strip() != digest:
            raise ValueError(f"Local digest mismatch: {path}")
        sidecar.write_text(digest + "\n")
        return
    algorithm, expected = row["checksum"].split(":")
    if algorithm == "git":
        h = hashlib.sha1(b"blob " + str(row["bytes"]).encode() + b"\0")
    else:
        h = hashlib.new(algorithm)
    with path.open("rb") as f:
        while block := f.read(STEP):
            h.update(block)
    if h.hexdigest() != expected:
        raise ValueError(f"Wrong digest for {path}")


def download(row, root, workers, offline):
    dest = (root / row["path"]).resolve()
    if not dest.is_relative_to(root.resolve()):
        raise ValueError("Invalid destination")
    if offline or dest.exists():
        verify(dest, row)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.name + ".partial")
    start = temp.stat().st_size if temp.exists() else 0
    total = row["bytes"]

    def block(begin):
        end = min(begin+STEP, total)
        for attempt in range(7):
            try:
                headers = {"Accept-Encoding": "identity", "Range": f"bytes={begin}-{end-1}"}
                with requests.get(row["url"], headers=headers, stream=True, timeout=(20, 75)) as r:
                    r.raise_for_status()
                    if r.status_code == 206:
                        if r.headers.get("Content-Range") != f"bytes {begin}-{end-1}/{total}":
                            raise ValueError("Unexpected Content-Range")
                    elif r.status_code != 200 or begin != 0 or end != total:
                        raise ValueError("Server did not return the requested range")
                    data = r.content
                    if len(data) != end-begin:
                        raise IOError("Short block")
                    return data
            except (requests.RequestException, IOError) as exc:
                if attempt == 6:
                    raise
                delay = 2**attempt
                response = getattr(exc, "response", None)
                if response is not None:
                    retry = response.headers.get("Retry-After", "")
                    if retry.isdigit():
                        delay = max(delay, int(retry))
                time.sleep(delay)

    with temp.open("ab") as f, ThreadPoolExecutor(workers) as pool:
        # Bound both memory and speculative requests on long archives.
        for i in range(start, total, workers*STEP):
            for data in pool.map(block, range(i, min(total, i+workers*STEP), STEP)):
                f.write(data)
            f.flush()
            if row["group"] in ("box", "box-duplicate", "starloc-raw"):
                os.fsync(f.fileno())
            if i // 100000000 != f.tell() // 100000000:
                print(row["path"], f.tell(), "/", total, flush=True)
    verify(temp, row)
    temp.replace(dest)


def main():
    rows = json.loads(MANIFEST.read_bytes())
    rows.extend(json.loads(MISKO.read_bytes())["files"])
    parser = argparse.ArgumentParser()
    parser.add_argument("groups", choices=sorted({r["group"] for r in rows}), nargs="+")
    parser.add_argument("--root", type=Path, default=Path("data/field"))
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    failed = []
    for name in dict.fromkeys(args.groups):
        for row in sorted((r for r in rows if r["group"] == name), key=lambda r: r["bytes"]):
            try:
                download(row, args.root, args.workers, args.verify_only)
                print("Verified" if row["checksum"] else "Checked length, window and local hash",
                      row["path"], flush=True)
            except (OSError, ValueError) as error:
                print(row["path"], str(error)[:160], flush=True)
                failed.append(row["path"])
    if failed:
        raise SystemExit(f"{len(failed)} incomplete files")


if __name__ == "__main__":
    main()
