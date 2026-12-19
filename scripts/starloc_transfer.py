"""One-shot StarLoc download queue. Run only one writer per data directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
import json
import os
from pathlib import Path
import time

import requests

fetch = import_module("fetch-field")
BLOCK = 4*1024*1024


def checked_prefix(path, remote, step=BLOCK):
    """After an unclean dismount the reported length may include unwritten pages."""
    with path.open("rb") as f:
        stop = path.stat().st_size//step*step
        n = min(step, 4096)
        empty = bytes(n)
        for start in range(0, stop, step):
            f.seek(start)
            if f.read(n) == empty:
                stop = start
                break
        while stop:
            f.seek(stop-step)
            if f.read(step) == remote(stop-step, stop):
                break
            stop -= step
        return stop


def resume(root, row, workers):
    path = root/row["path"]
    partial = Path(str(path)+".partial")

    def remote(a, b):
        headers = {"Range": f"bytes={a}-{b-1}", "Accept-Encoding": "identity"}
        with requests.get(row["url"], headers=headers, stream=True, timeout=(20, 90)) as r:
            r.raise_for_status()
            if r.status_code != 206 or r.headers.get("Content-Range") != f"bytes {a}-{b-1}/{row['bytes']}":
                raise ValueError("Wrong resume range")
            block = r.content
            if len(block) != b-a:
                raise OSError("Short resume block")
            return block

    if not path.exists() and partial.exists():
        if partial.stat().st_size > row["bytes"]:
            raise ValueError("Oversize partial")
        offset = checked_prefix(partial, remote)
        print("Checked prefix", row["path"], offset, "of", partial.stat().st_size, flush=True)
        # Only roll back an unverified working file. Never touch completed data.
        with partial.open("r+b") as f:
            f.truncate(offset)
            os.fsync(f.fileno())
    fetch.download(row, root, workers, False)
    print("Verified", row["path"], flush=True)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--files", type=int, choices=range(1, 7), default=3)
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = cli.parse_args()
    items = json.loads(fetch.MANIFEST.read_bytes())
    queue = [r for r in items if r["group"] in ("starloc-raw", "box")]
    if len(queue) != 32 or len({r["path"] for r in queue}) != len(queue):
        raise ValueError("Incomplete manifest")
    for r in queue:
        dest = (args.root/r["path"]).resolve()
        if not dest.is_relative_to(args.root.resolve()):
            raise ValueError("Invalid destination")
        if r["group"] == "box" and not Path(str(dest)+".window").is_file():
            raise SystemExit("Run scripts/starloc-windows.py first")
    queue.sort(key=lambda r: ((args.root/r["path"]).exists(), r["group"] == "box",
                              not Path(str(args.root/r["path"])+".partial").exists(), r["path"]))
    fetch.STEP = 16*1024*1024
    # Transient outages release the slot to the next file. A digest mismatch
    # on an already complete file requires review, never automatic replacement.
    rejected = []
    for attempt in range(12):
        retry = []
        with ThreadPoolExecutor(args.files) as pool:
            jobs = [(r, pool.submit(resume, args.root, r, args.workers)) for r in queue]
            for r, job in jobs:
                try:
                    job.result()
                except OSError as exc:
                    print("Interrupted", r["path"], type(exc).__name__, flush=True)
                    retry.append(r)
                except ValueError as exc:
                    print("Rejected", r["path"], str(exc)[:120], flush=True)
                    rejected.append(r)
        if not retry:
            if rejected:
                raise SystemExit(f"Rejected files: {len(rejected)}")
            return
        queue = retry
        time.sleep(min(900, 30*2**attempt))
    raise SystemExit(f"Unfinished transfers: {len(queue)}")


if __name__ == "__main__":
    main()
