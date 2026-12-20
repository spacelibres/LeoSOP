"""Time and station holdouts on measured Swarm two-way laser ranges."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
from sgp4.api import Satrec

from arc_orbit import C, dot, propagate, rotation
from field_controls import products
from starangle import geometry
from swarm_data import normal_points

PRIOR = np.array([1000.]*3+[1.]*3)
RANGE_SIGMA = .30


def unit(p):
    return p/np.linalg.norm(p, axis=1)[:, None]


def slant(path, tx, station, pressure, wavelength):
    """Forward model from transmit time only, in axes inertial at arc origin."""
    up = np.zeros(len(tx))
    down = np.zeros(len(tx))
    rx = np.einsum("ijk,ik->ij", rotation(tx), station)
    vertical = unit(rx*np.array([1., 1., 1.0067395]))
    for _ in range(5):
        a = path(tx+up).T
        p, v = a[:, :3], a[:, 3:6]
        # Nominal attitude and ILRS mid-mission LRA relative to centre of mass.
        z = -unit(p)
        y = unit(np.cross(z, v))
        x = np.cross(y, z)
        reflector = p-.450*x+.519*y+.304*z
        end = np.einsum("ijk,ik->ij", rotation(tx+up+down), station)
        outgoing, incoming = reflector-rx, reflector-end
        los = unit(outgoing)
        sine = dot(los, vertical)
        # Optical dry zenith delay approximation, truncated low-elevation mapping.
        delay = pressure*np.where(wavelength < 800, .002416, .002305)/np.maximum(.10, sine)
        up = (np.linalg.norm(outgoing, axis=1)+delay)/C
        down = (np.linalg.norm(incoming, axis=1)+delay)/C
    if (sine < .10).any():
        raise ValueError("Invalid pass elevation")
    return (up+down)*C*.5, sine


def paths_for(files):
    reference, = [p for name, p in files.items() if name.endswith(".snx")]
    frame = reference.read_text(encoding="latin1")
    passes = defaultdict(list)
    summary = []
    for name, f in sorted(files.items()):
        if not name.endswith(".np2"):
            continue
        m = normal_points(f.read_text(encoding="ascii"), frame)
        m["file"] = name
        key = f"{m['date']:%Y%m%d}-{m['satellite']}-{int(m['tx'][0])//3600}"
        passes[key].append(m)
        summary.append(dict(file=name, arc=key, station=m["station"], occupation_match=m["occupation_match"],
                            start_s=float(m["tx"][0]), end_s=float(m["tx"][-1]), count=len(m["tx"]),
                            pointing_records=m["pointing_records"], wavelength_nm=m["wavelength_nm"]))
    grouped, by_file = {}, {r["file"]: r for r in summary}
    for key, series in passes.items():
        for m in sorted(series, key=lambda x: x["tx"][0]):
            if key not in grouped or m["tx"][-1]-grouped[key][0]["tx"][0] > 600:
                if key in grouped:
                    key = key+"-next"
                grouped[key] = []
            grouped[key].append(m)
            by_file[m["file"]]["arc"] = key
    return grouped, summary


def observations(items):
    obs = sorted([(float(t), m["station"], float(tof)*C*.5, m["site"], float(pr), m["wavelength_nm"])
                  for m in items for t, tof, pr in zip(m["tx"], m["tof"], m["pressure"], strict=True)],
                 key=lambda x: (x[0], x[1], x[-1]))
    tx, ids, rho, xyz, pressure, wavelength = [np.array(x) for x in zip(*obs)]
    if len(set(zip(tx, ids, wavelength))) != len(tx) or np.ptp(tx) > 600.:
        raise ValueError("Repeated sample or excessive span")
    return tx, ids, rho, xyz, pressure, wavelength


def initial(path, item, time):
    line = json.loads(path.read_bytes())[0]["orbital_data"][0]
    tle = Satrec.twoline2rv(line["tle_line1"], line["tle_line2"])
    stamp = item["date"].timestamp()+time
    age = stamp-(tle.jdsatepoch+tle.jdsatepochF-2440587.5)*86400
    if str(tle.satnum) != item["satellite"] or not -1. <= age < 86400*3:
        raise ValueError("Wrong or stale TLE")
    p, v = geometry(tle, item["date"], np.array([float(time)]))
    return np.r_[p[0], v[0]], age


def fit_ranges(state, inputs, distances, train):
    """Finite-difference all six partials including light time and mapping."""
    from scipy.optimize import least_squares
    if train.sum() < 8:
        raise ValueError("Fewer than eight training normal points")
    end = max(inputs[0])+1.
    data = [a[train] for a in inputs]
    def residual(u):
        path = propagate(state+u*PRIOR, end, "egm2008_70")
        return np.r_[(slant(path, *data)[0]-distances[train])/RANGE_SIGMA, u]
    def jac(u):
        step = np.array([2.e-5]*3+[1.e-4]*3)
        return np.column_stack([(residual(u+h)-residual(u-h))/(2*s)
                                for h, s in zip(np.diag(step), step, strict=True)])
    result = least_squares(residual, np.zeros(6), jac=jac, max_nfev=15, ftol=1.e-8, xtol=1.e-7)
    if not result.success:
        raise ValueError("No convergence")
    return result.x*PRIOR


def rms(errors):
    return float(np.sqrt(np.mean(np.square(errors)))) if len(errors) else None


def run_arc(items, tle):
    t, sites, measured, xyz, pressure, wavelength = observations(items)
    start = int(t[0])
    inputs = [t-start, xyz, pressure, wavelength]
    state, age = initial(tle, items[0], start)
    def model(y):
        return slant(propagate(y, max(t)-start+1., "egm2008_70"), *inputs)[0]
    baseline = measured-model(state)
    # No interpolation or fabricated simultaneous returns.
    out = dict(points=len(t), station=sites.tolist(), tx_utc_s=t.tolist(), tle_age_s=age,
               nominal_ecef=state.tolist(), nominal_residual_m=baseline.tolist(), trials=[])
    panels = [("future", t < t[0]+.7*np.ptp(t))]
    if len(set(sites)) > 1:
        panels.extend(("station_"+s, sites != s) for s in sorted(set(sites)))
    for label, train in panels:
        trial = dict(holdout=label, training=int(train.sum()), withheld=int((~train).sum()))
        out["trials"].append(trial)
        try:
            if not (~train).any():
                raise ValueError("Empty holdout")
            delta = fit_ranges(state, inputs, measured, train)
            error = measured-model(state+delta)
            trial.update(delta=delta.tolist(), training_rms_m=rms(error[train]),
                         indices=np.flatnonzero(~train).tolist(), before_m=baseline[~train].tolist(),
                         after_m=error[~train].tolist())
        except (ValueError, np.linalg.LinAlgError) as exc:
            trial["failure"] = str(exc)
    return out


def summarize(arcs, kind):
    trials = [r for a in arcs.values() for r in a["trials"] if r["holdout"].startswith(kind)]
    valid = [r for r in trials if "failure" not in r]
    result = dict(attempted=len(trials), solved=len(valid), withheld=sum(r["withheld"] for r in valid),
                  improved=sum(rms(r["after_m"]) < rms(r["before_m"]) for r in valid))
    for key in ("before_m", "after_m"):
        values = np.array([v for r in valid for v in r[key]])
        result[key] = dict(rms=rms(values), median_absolute=float(np.median(abs(values))) if values.size else None,
                           p95=float(np.percentile(abs(values), 95)) if values.size else None)
    return result


def study(files):
    groups, sessions = paths_for(files)
    arcs = {k: run_arc(items, files[k.split("-next")[0]+".json"]) for k, items in groups.items()}
    return dict(starlink=False, sessions=sessions, arcs=arcs,
                summary=dict(points=sum(a["points"] for a in arcs.values()),
                             stations=len({s["station"] for s in sessions}),
                             future=summarize(arcs, "future"), station=summarize(arcs, "station_")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = study(products("swarm", args.fetch))
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["summary"])
