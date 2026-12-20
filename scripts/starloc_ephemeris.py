"""Look up operator ephemerides at the midpoint of each StarLoc RF track."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from itertools import chain
from pathlib import Path
import time
from zipfile import ZipFile

from starloc import FS, fetch, groups, orbits, tracks

URL = "https://satchecker.cps.iau.org/tools/ephemeris-data-for-satellite-at-epoch/"


def queries(root):
    manifest = json.loads(fetch.MANIFEST.read_bytes())
    for case, rows, start in groups(manifest):
        session = rows[0]["session"]
        data = tracks(root, session)
        tle = root/"starloc/data"/session/"Starlink.tle"
        elements, _ = orbits(tle, data, start)
        for label, (ticks, _) in data.items():
            t = start+float(ticks[len(ticks)//2])/FS
            yield dict(session=case, satellite=label, catalog=elements[label].satnum,
                       utc=datetime.fromtimestamp(t, timezone.utc).isoformat(),
                       epoch=t/86400+2440587.5)


def inspect(raw):
    with ZipFile(BytesIO(raw)) as archive:
        if archive.testzip() is not None:
            raise ValueError("Bad ephemeris archive")
        return [r.filename for r in archive.infolist() if not r.is_dir() and r.file_size]


def lookup(root):
    import requests
    folder = root/"satchecker"
    folder.mkdir(exist_ok=True, parents=True)
    rows = []
    with requests.Session() as http:
        control = dict(session="control", catalog=55467, epoch=2461380.5,
                       utc="2026-12-06T00:00:00+00:00")
        for row in chain(queries(root), [control]):
            path = folder/f"{row['session']}-{row['catalog']}-{row['epoch']}.zip"
            if not path.exists():
                time.sleep(1.5)
                params = dict(id=row["catalog"], id_type="catalog", epoch=row["epoch"],
                              ephemeris_format="zip")
                r = http.get(URL, params=params, timeout=(15, 70))
                r.raise_for_status()
                inspect(r.content)
                path.write_bytes(r.content)
            raw = path.read_bytes()
            rows.append(dict(row, files=inspect(raw), sha256=sha256(raw).hexdigest()))
    positive = rows.pop()
    return dict(endpoint=URL, queries=len(rows), nonempty=sum(bool(r["files"]) for r in rows),
                records=rows, control=positive)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("data/field"))
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = lookup(args.root)
    args.out.write_text(json.dumps(result, indent=2)+"\n", encoding="utf8")
    print(result["queries"], result["nonempty"])
