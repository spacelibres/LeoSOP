"""Score frozen laser orbit solutions against separate Swarm COM products."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.interpolate import CubicHermiteSpline

from arc_orbit import W, propagate, rotation
from field_controls import ROOT, products
from swarm_slr import observations, paths_for, rms, slant, unit

VEHICLES = {"39452": ("A", "L47"), "39453": ("C", "L49")}
DAYS = {"20261006", "20261007"}
GPS_MINUS_UTC = 18.  # seconds on these two dates only


def elements(line, label):
    if not line.startswith(label):
        raise ValueError("Unexpected SP3 record or satellite")
    return np.array([float(line[i:i+14]) for i in (4, 18, 32)])


def orbit(path, day, norad):
    letter, code = VEHICLES[norad]
    if day not in DAYS:
        raise ValueError("Unsupported GPS date")
    with ZipFile(path) as z:
        name, = [n for n in z.namelist() if n.endswith(".sp3")]
        data = z.read(name).decode("ascii").splitlines()
    stamp = date.fromisoformat(day)
    if (not data[0].startswith("#dV") or "IGc20" not in data[0]
            or data[12].split()[3] != "GPS" or f"SWARM{letter}." not in data[19]
            or data[-1].strip() != "EOF" or len(data) != 22+3*8640+1):
        raise ValueError("Require a full IGc20 GPS day of Swarm COM states")
    p, v = [], []
    for i in range(8640):
        t, pos, vel = data[22+i*3:25+i*3]
        if (not t.startswith("*") or list(map(float, t[1:].split())) !=
                [stamp.year, stamp.month, stamp.day, i//360, i//6 % 60, (i % 6)*10]):
            raise ValueError("Wrong or missing SP3 epoch")
        p.append(elements(pos, "P"+code)*1000.)
        v.append(elements(vel, "V"+code)*.1)
    for values, low, high in ((p, 6.6e6, 7.e6), (v, 6.e3, 9.e3)):
        size = np.linalg.norm(values, axis=1)
        if not ((size > low) & (size < high)).all():
            raise ValueError("Invalid COM orbit or velocity")
    return CubicHermiteSpline(np.arange(8640)*10.-GPS_MINUS_UTC, p, v, extrapolate=False)


def rotate(r, p):
    return np.einsum("ijk,ik->ij", r, p)


def reference_path(spline, start):
    def path(dt):
        p = spline(start+dt)
        v = spline(start+dt, 1)
        if not np.isfinite(p).all() or not np.isfinite(v).all():
            raise ValueError("SP3 extrapolation prohibited")
        r = rotation(dt)
        return np.column_stack((rotate(r, p), rotate(r, v+p@W.T))).T
    return path


def errors(state, times, truth):
    path = propagate(state, max(times)+1., "egm2008_70")
    delta = rotate(rotation(times).transpose(0, 2, 1), path(times)[:3].T)-truth
    radial = np.sum(delta*unit(truth), axis=1)
    return np.column_stack((np.linalg.norm(delta, axis=1), radial))


def score_arc(arc, data, spline):
    tx, sites, ranges, xyz, pressure, wavelength = observations(data)
    if tx.tolist() != arc["tx_utc_s"] or sites.tolist() != arc["station"]:
        raise ValueError("Unmatched laser epochs or stations")
    start = int(tx[0])
    dt = tx-start
    pred, _ = slant(reference_path(spline, start), dt, xyz, pressure, wavelength)
    truth = spline(tx)
    initial = np.array(arc["nominal_ecef"])
    before = errors(initial, dt, truth)
    scores = []
    for trial in arc["trials"]:
        row = dict(holdout=trial["holdout"])
        scores.append(row)
        if "failure" in trial:
            row["failure"] = trial["failure"]
            continue
        index = trial["indices"]
        after = errors(initial+trial["delta"], dt, truth)
        row.update(points=len(index), range_improved=rms(trial["after_m"]) < rms(trial["before_m"]),
                   orbit_improved=rms(after[index, 0]) < rms(before[index, 0]),
                   before_m=before[index].tolist(), after_m=after[index].tolist())
    return dict(trials=scores, laser_minus_sp3_m=(ranges-pred).tolist())


def summarize(arcs, kind):
    trials = [r for arc in arcs.values() for r in arc["trials"] if r["holdout"].startswith(kind)]
    valid = [r for r in trials if "failure" not in r]
    result = dict(attempted=len(trials), solved=len(valid), withheld=sum(r["points"] for r in valid),
                  improved=sum(r["orbit_improved"] for r in valid),
                  range_better_orbit_worse_or_equal=sum(r["range_improved"] and not r["orbit_improved"]
                                                       for r in valid))
    for field in ("before_m", "after_m"):
        values = np.array([v for row in valid for v in row[field]]).reshape(-1, 2)
        result[field] = dict(orbit_3d_rms=rms(values[:, 0]), radial_rms=rms(values[:, 1]))
    return result


def catalog(products_by_name):
    cache = {}
    for day in sorted(DAYS):
        for norad, (letter, _) in VEHICLES.items():
            path, = [p for name, p in products_by_name.items()
                     if f"SP3{letter}COM" in name and name.endswith(f"_{day}T235942_0203.ZIP")]
            cache[day, norad] = orbit(path, day, norad)
    return cache


def study(laser, products_by_name):
    raw = (ROOT/"docs"/"swarm-study.json").read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != "4fe72c03f1e2b9c3c0429c4cd868210276546cf4db40753fa0cca9e160472e30":
        raise ValueError("Laser results changed after the original holdouts were frozen")
    original = json.loads(raw)["arcs"]
    groups, _ = paths_for(laser)
    if groups.keys() != original.keys():
        raise ValueError("Unexpected arc inventory")
    arcs, cache = {}, catalog(products_by_name)
    for key, arc in original.items():
        day, norad, *_ = key.split("-")
        if day not in DAYS:
            continue
        arcs[key] = score_arc(arc, groups[key], cache[day, norad])
    closure = [r for arc in arcs.values() for r in arc["laser_minus_sp3_m"]]
    return dict(starlink=False, frozen_study_sha256=sha256(raw).hexdigest(),
                columns_m=["3d", "radial"], arcs=arcs,
                summary=dict(covered=len(arcs), unavailable=sorted(original.keys()-arcs.keys()),
                             points=len(closure), laser_minus_sp3_rms_m=rms(closure),
                             future=summarize(arcs, "future"), station=summarize(arcs, "station_")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = study(products("swarm", args.fetch), products("swarm-orbit", args.fetch))
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["summary"])
