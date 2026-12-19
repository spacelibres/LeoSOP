"""Independent forward check of two force models on frozen Sentinel-1A seeds."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from scipy.interpolate import CubicHermiteSpline

from arc_orbit import MODELS, ecef_state, propagate
from field_controls import ROOT, products

DAY = datetime(2026, 6, 19)
LEADS = (0, 30, 60, 120, 300)


def vectors(path, kind):
    root = ElementTree.parse(path)
    for field, value in (("Mission", "Sentinel-1A"), ("File_Type", "AUX_"+kind),
                         ("Ref_Frame", "EARTH_FIXED"), ("Time_Reference", "UTC")):
        if root.findtext(".//"+field) != value:
            raise ValueError(f"Invalid {field} in {path}")
    times, states = [], []
    for node in root.findall(".//OSV"):
        label = node.findtext("UTC")
        if not label.startswith("UTC=") or node.findtext("Quality") != "NOMINAL":
            raise ValueError("Invalid orbit vector")
        times.append((datetime.fromisoformat(label[4:])-DAY).total_seconds())
        row = []
        for tag in ("X", "Y", "Z", "VX", "VY", "VZ"):
            element = node.find(tag)
            if element.get("unit") != ("m/s" if tag.startswith("V") else "m"):
                raise ValueError("Wrong state units")
            row.append(float(element.text))
        states.append(row)
    if (len(times) < 31 or not np.isfinite(states).all()
            or not np.allclose(np.diff(times), 10., rtol=0, atol=1e-7)):
        raise ValueError("Invalid orbit sampling")
    return np.array(times), np.array(states)


def extract(paths):
    rows = []
    for path in paths:
        times, states = vectors(path, "RESORB")
        for i in range(0, len(times)-30, 60):
            rows.append([float(times[i]), *states[i].tolist()])
    return rows


def predict(rows):
    """Use only the initial state from each non-overlapping 300 s arc."""
    frozen = []
    for start, *state in rows:
        forecasts = {}
        for model in MODELS:
            path_fn = propagate(np.array(state), LEADS[-1], model)
            forecasts[model] = np.array([ecef_state(path_fn, t)[0][:3] for t in LEADS])
        frozen.append((start, forecasts))
    starts = np.sort([stamp for stamp, _ in frozen])
    if len(starts) == 0 or np.any(np.diff(starts) < LEADS[-1]):
        raise ValueError("Empty or overlapping orbit arcs")
    return frozen


def reference(times, states, query):
    if np.min(query) < times[0] or np.max(query) > times[-1]:
        raise ValueError("No precise ephemeris coverage")
    return CubicHermiteSpline(times, states[:, :3], states[:, 3:], extrapolate=False)(query)


def evaluate(frozen, path):
    """Only here is the precise product decoded."""
    times, states = vectors(path, "POEORB")
    query = np.array([start for start, _ in frozen])[:, None]+np.array(LEADS)
    truth = reference(times, states, query)
    # Check the interpolator independently at withheld alternate 10 s knots.
    skipped = reference(times[::2], states[::2], times[1:-1:2])
    interpolation = np.linalg.norm(skipped-states[1:-1:2, :3], axis=1)
    scores = {}
    errors = {}
    for model in MODELS:
        estimates = np.array([forecast[model] for _, forecast in frozen])
        errors[model] = np.linalg.norm(estimates-truth, axis=2)
        scores[model] = {str(lead): dict(rms_m=float(np.sqrt(np.mean(err**2))),
                                         p95_m=float(np.percentile(err, 95)), max_m=float(err.max()))
                         for lead, err in zip(LEADS, errors[model].T)}
    return dict(mission="Sentinel-1A", utc_day=DAY.date().isoformat(), seed="AUX_RESORB",
                reference="AUX_POEORB", starlink=False, independent_sensor_truth=False,
                arc_count=len(frozen), withheld_20s_interpolation_max_m=float(interpolation.max()),
                lead_seconds=scores,
                arcs=[dict(start_utc_seconds=start, **{m: errors[m][i].tolist() for m in MODELS})
                      for i, (start, _) in enumerate(frozen)])


def study(files, *, archived=False):
    rapid = sorted(p for k, p in files.items() if "_AUX_RESORB_" in k)
    precise, = [p for k, p in files.items() if "_AUX_POEORB_" in k]
    saved = json.loads((ROOT/"docs"/"sentinel-seeds.json").read_bytes())
    if len(saved) != 60 or (not archived and extract(rapid) != saved):
        raise ValueError("Unexpected or revised orbit seeds")
    return evaluate(predict(saved), precise)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--archived-seeds", action="store_true")
    args = parser.parse_args()
    subset = (lambda k: "_AUX_POEORB_" in k) if args.archived_seeds else None
    report = study(products("sentinel", args.fetch, include=subset), archived=args.archived_seeds)
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k != "arcs"}, indent=2))
