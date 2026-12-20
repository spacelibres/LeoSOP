"""Score the committed GPS solutions against separately fetched survey coordinates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

from cors_blind import DAYS, PAIRS, WINDOWS
from cors_observations import l1_reference
from field_controls import ROOT, products

FROZEN = "28f726a02c9041684aff6d3b2ebae34cab3973da8cd14fac15af4b8b8cd25e79"


def load(raw):
    if sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != FROZEN:
        raise ValueError("Predictions changed after freeze")
    return json.loads(raw)["records"]


def survey(path, station):
    text = path.read_text(encoding="ascii")
    weeks = [int(w) for w in re.findall(r"using data through gpswk (\d+)", text)]
    if f"({station})" not in text or not weeks or max(weeks) >= 2350:
        raise ValueError("Require a matching station and pre-test coordinate data cutoff")
    return max(weeks)


def stats(rows):
    diff = np.array([r["delta_ecef_m"] for r in rows if "delta_ecef_m" in r])
    if not len(diff):
        return dict(attempts=len(rows), solved=0, within_cm=0)
    errors = np.linalg.norm(diff, axis=1)
    if not np.isfinite(errors).all():
        raise ValueError("Nonfinite coordinate difference")
    mean = diff.mean(axis=0)
    return dict(attempts=len(rows), solved=len(diff), within_cm=int((errors <= .01).sum()),
                rms_m=float(np.sqrt(np.mean(errors**2))), p95_m=float(np.percentile(errors, 95)),
                max_m=float(max(errors)), mean_ecef_m=mean.tolist(),
                mean_norm_m=float(np.linalg.norm(mean)),
                scatter_rms_m=float(np.sqrt(np.mean(np.sum((diff-mean)**2, axis=1)))))


def score(records, files):
    if [(r["reference"], r["target"], r["day"], r["gps_hour"]) for r in records] != [
            (a, b, d, h) for d in DAYS for a, b in PAIRS for h in WINDOWS]:
        raise ValueError("Changed attempt inventory")
    checks = {s: survey(files[s.lower()+"_20.coord.txt"], s) for pair in PAIRS for s in pair}
    results, primary, groups = [], [], {}
    for ref, target in PAIRS:
        rows = []
        for r in records:
            if r["target"] != target:
                continue
            antenna, xyz = l1_reference(files[target.lower()+"_20.coord.txt"], day=r["day"])
            _, base = l1_reference(files[ref.lower()+"_20.coord.txt"], day=r["day"])
            out = dict(target=target, day=r["day"], gps_hour=r["gps_hour"],
                       reference_match=r["reference_match"], target_match=r["target_antenna"] == antenna,
                       baseline_m=float(np.linalg.norm(xyz-base)))
            if "failure" in r:
                out["failure"] = r["failure"]
            else:
                diff = np.subtract(r["ecef_m"], xyz)
                if diff.shape != (3,):
                    raise ValueError("Invalid ECEF")
                out.update(delta_ecef_m=diff.tolist(), error_3d_m=float(np.linalg.norm(diff)))
            rows.append(out)
        eligible = all(r["reference_match"] and r["target_match"] for r in rows)
        if eligible:
            primary.extend(rows)
        groups[ref+"-"+target] = dict(primary=eligible, baseline_m=rows[0]["baseline_m"], **stats(rows))
        results.extend(rows)
    total = stats(primary)
    # Never average ECEF bias vectors from geographically distinct experiments.
    for k in ("mean_ecef_m", "mean_norm_m", "scatter_rms_m"):
        total.pop(k, None)
    return dict(gps_only=True, predictions_sha256=FROZEN, survey_last_gps_week=checks,
                observation_gps_week=2350, primary=total, baselines=groups, windows=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    rows = load((ROOT/"docs/cors-blind-frozen.json").read_bytes())
    files = products("cors-blind", args.fetch, include=lambda key: key.endswith(".txt"))
    result = score(rows, {**files, **products("cors-truth", args.fetch)})
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["primary"])
    for name, group in result["baselines"].items():
        print(name, group)
