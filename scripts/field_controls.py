"""Download immutable experiment inputs and reject missing or revised products."""
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def verify(path, metadata):
    with path.open("rb") as stream:
        if (path.stat().st_size != metadata["bytes"]
                or file_digest(stream, "sha256").hexdigest() != metadata["sha256"]):
            raise ValueError(f"Product differs from the pinned experiment: {path.name}")


def products(group, fetch=False, directory=None, *, include=None):
    manifest = json.loads((ROOT/"docs"/f"{group}-sources.json").read_bytes())
    folder = (directory or ROOT/"data"/"field"/"controls") / group
    folder.mkdir(exist_ok=True, parents=True)
    files = {}
    for name, metadata in manifest.items():
        if include and not include(name):
            continue
        path = folder/name
        if not path.exists():
            if not fetch:
                raise FileNotFoundError(f"Missing {name}. Use --fetch or supply the pinned original")
            import requests
            with requests.get(metadata["url"], stream=True, timeout=(15, 90)) as response:
                response.raise_for_status()
                with TemporaryDirectory(dir=folder) as tmp:
                    part = Path(tmp)/name
                    if metadata.get("format") == "EDC-CRDv2":
                        from swarm_data import edc_block
                        part.write_bytes(edc_block(response.text))
                    else:
                        with part.open("wb") as f:
                            for chunk in response.iter_content(chunk_size=262144):
                                f.write(chunk)
                    verify(part, metadata)
                    part.replace(path)
        verify(path, metadata)
        files[name] = path
    return files
