"""Withhold rapid SP3 knots, recover GPS orbit/clock corrections with real station phase."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import numpy as np

from cors_observations import C, L1, L2, l1_reference, light_geometry, read_site, seconds
from field_controls import products

DAYS = (9, 10, 11)
SITES = "GODN NLIB MDO1 PIE1 P001 P011 P015 P038 P041 P042 P047 P346 P602".split()
KNOTS = tuple(range(5, 92, 2))
ALPHA = 1/(1-(L1/L2)**2)
ORBIT_SIGMA = .05
PHASE_SIGMA = .03
TIGHT_ORBIT = .01
CLOCK_SIGMA = .05
MODELS = ("interpolated", "clock_only", "joint", "bounded")


def product_name(day, series):
    return f"IGS0OPS{series}_2025{day:03d}0000_01D_15M_ORB.SP3.gz"


def read_product(file, day):
    """Accept only complete unflagged GPS orbits. Missing clocks remain missing."""
    epochs, system = [], False
    with gzip.open(file, "rt", encoding="ascii") as f:
        if "ORBIT IGS20" not in next(f):
            raise ValueError("Unexpected terrestrial frame")
        for line in f:
            if line.startswith("%c G "):
                system = "GPS" in line.split()
            if line.startswith("* "):
                if seconds(line[1:].split(), 2025, day) != 900*len(epochs):
                    raise ValueError("Missing or duplicate product epoch")
                epochs.append({})
            if not line.startswith("PG"):
                continue
            key = line[1:4]
            if not epochs or key in epochs[-1]:
                raise ValueError("Repeated or undated satellite state")
            x, y, z, clock = map(float, line.split()[1:5])
            values = np.array([1000*x, 1000*y, 1000*z, clock*C*1.e-6])
            if not np.isfinite(values).all():
                raise ValueError("Nonfinite SP3 value")
            if abs(clock) >= 999999 or line[74:76].strip():
                values[3] = np.nan
            if line[78:80].strip():
                values[:3] = np.nan
            epochs[-1][key] = values
    if not system or len(epochs) != 96:
        raise ValueError("Require a GPS day on a 15 min grid")
    states, excluded = {}, []
    for sv in sorted(set.union(*(set(e) for e in epochs))):
        a = np.array([e.get(sv, np.full(4, np.nan)) for e in epochs])
        size = np.linalg.norm(a[:, :3], axis=1)
        if np.all((2.e7 < size) & (size < 3.e7)):
            states[sv] = a
        else:
            excluded.append(sv)
    if not states:
        raise ValueError("No valid orbit")
    return states, excluded


def polynomial(grid, k, count):
    """Evaluate a local polynomial in 900 s units, excluding the test knot."""
    if count not in (8, 12) or not 2 <= k < len(grid):
        raise ValueError("Invalid interpolation configuration")
    first = min(max(k-count//2, 0), len(grid)-count-1)
    indices = np.arange(first, first+count+1)
    nodes = indices[indices != k]-k
    return np.polynomial.polynomial.polyfit(nodes, grid[k+nodes, :3], count-1)


def value(coeff, x):
    pos = np.polynomial.polynomial.polyval(x, coeff)
    velocity = np.polynomial.polynomial.polyval(x, np.polynomial.polynomial.polyder(coeff))/900
    return pos, -2*(pos @ velocity)/C


def predict(coeff, site, epoch, code, prior, rate):
    """Clock and relativistic term in metres, rotation during flight, approximate dry/wet delay."""
    clock = prior+(epoch+1)*rate
    dt = -(code+clock)/C
    pos, relativistic = value(coeff, epoch+dt/900)
    clock += rate*dt/900+relativistic
    distance, los = light_geometry(pos[None, :], site)
    sine = los[0] @ site/np.linalg.norm(site)
    if sine < np.sin(np.deg2rad(20)):
        return None
    return distance[0]+2.4/sine-clock, los[0], sine


def phase_change(series):
    if any(row is None or row[2] is None or row[3] for row in series):
        return None
    values = np.array([v[:3] for v in series])
    if not np.isfinite(values).all() or (abs(np.diff(values[:, 1]-values[:, 2])) > .05).any():
        return None
    _, a, b = values[-1]-values[0]
    return ALPHA*a+(1-ALPHA)*b


def rows_for_epoch(stations, orbit, k, count, *, zenith_m=None):
    result, baseline = {}, {}
    for sv, grid in orbit.items():
        earlier, prior = grid[k-2:k, 3]
        if not np.isfinite([earlier, prior]).all():
            continue
        coeff = polynomial(grid, k, count)
        rate = prior-earlier
        baseline[sv] = np.r_[coeff[0], prior+rate]
        for station, (site, obs) in stations.items():
            series = [obs.get(t, {}).get(sv) for t in range(900*(k-1), 900*k+1, 30)]
            phase = phase_change(series)
            if phase is None:
                continue
            a = predict(coeff, site, -1, series[0][0], prior, rate)
            b = predict(coeff, site, 0, series[-1][0], prior, rate)
            if a is not None and b is not None:
                residual = phase-(b[0]-a[0])
                if zenith_m is not None:
                    residual -= (zenith_m[station]-2.4)*(1/b[2]-1/a[2])
                result[station, sv] = b[1], residual, PHASE_SIGMA/min(a[2], b[2])
    return prune(result), baseline


def prune(rows):
    """Keep a bipartite core before scoring. Priors cannot replace station visibility."""
    while rows:
        sites, sats = (Counter(key[j] for key in rows) for j in (0, 1))
        keep = {k: v for k, v in rows.items() if sites[k[0]] >= 4 and sats[k[1]] >= 5}
        if len(keep) == len(rows):
            return keep
        rows = keep
    return {}


def estimate(rows, orbit_sigma=ORBIT_SIGMA):
    """Station clock change, per-satellite XYZ and clock innovation, first station as datum."""
    sites, sats = (sorted({key[j] for key in rows}) for j in (0, 1))
    if not rows or prune(rows) != rows or not np.isfinite(orbit_sigma) or orbit_sigma <= 0:
        raise ValueError("Invalid station geometry or orbit prior")
    n = len(sats)
    design = np.zeros((len(rows), 4*n+len(sites)-1))
    y = np.empty(len(rows))
    for j, ((site, sv), (unit, residual, sigma)) in enumerate(rows.items()):
        if (not np.isfinite([residual, sigma]).all() or sigma <= 0
                or not np.isclose(np.linalg.norm(unit), 1.)):
            raise ValueError("Invalid line of sight or innovation")
        i = sats.index(sv)
        design[j, 3*i:3*i+3] = unit
        design[j, 3*n+i] = -1.
        if site != sites[0]:
            design[j, 4*n+sites.index(site)-1] = 1.
        design[j] /= sigma
        y[j] = residual/sigma
    bare = np.linalg.svd(design, compute_uv=False)
    rank = int(sum(bare > bare[0]*1.e-10))
    dimension = design.shape[1]
    result = dict(rows=len(rows), sites=sites, satellites=sats, rank=rank, parameters=dimension,
                  condition=float(bare[0]/bare[-1]) if rank == dimension else None,
                  datum=sites[0], updates={})
    for model in MODELS[1:]:
        if model == "clock_only":
            a, b = design[:, 3*n:], y
        elif model == "joint":
            a = np.vstack([design, np.eye(3*n, dimension)/orbit_sigma])
            b = np.r_[y, np.zeros(3*n)]
        else:
            # Penalize only relative satellite-clock innovations. A common
            # station-clock datum shift must not move the orbit corrections.
            contrast = np.zeros((n, dimension))
            contrast[:, 3*n:4*n] = np.eye(n)-1/n
            a = np.vstack([design, np.eye(3*n, dimension)/TIGHT_ORBIT, contrast/CLOCK_SIGMA])
            b = np.r_[y, np.zeros(4*n)]
        x, _, fitted_rank, _ = np.linalg.lstsq(a, b, rcond=1.e-10)
        if fitted_rank != a.shape[1]:
            raise ValueError("Disconnected clock datum")
        if model == "clock_only":
            x = np.r_[np.zeros(3*n), x]
        result["updates"][model] = {s: np.r_[x[3*i:3*i+3], x[3*n+i]].tolist()
                                    for i, s in enumerate(sats)}
    return result


def read_network(files, day):
    stations = {}
    for site in SITES:
        if day == 10 and site == "GODN":
            continue  # No daily file in the public archive.
        code = site.lower()
        expected, xyz = l1_reference(files[code+"_20.coord.txt"], day=day)
        antenna, data, _ = read_site(files[f"{code}{day:03d}0.25o.gz"], site, day=day, allow_gaps=True)
        if antenna != expected:
            raise ValueError("Station antenna mismatch")
        stations[site] = xyz, data
    return stations


def solve_network(stations, rapid, count):
    records = []
    for k in KNOTS:
        rows, baseline = rows_for_epoch(stations, rapid, k, count)
        item = dict(gps_s=900*k)
        records.append(item)
        if not rows:
            item["failure"] = "No common network"
            continue
        try:
            fit = estimate(rows)
        except ValueError as exc:
            item["failure"] = str(exc)
            continue
        item.update(fit, nominal={s: baseline[s].tolist() for s in fit["satellites"]})
    return records


def errors(record, final, k):
    satellites = record["satellites"]
    keys = [s for s in satellites if s in final]
    clocks = [s for s in keys if np.isfinite(final[s][k, 3])]
    result = {}
    for model in MODELS:
        def difference(s):
            delta = 0. if model == "interpolated" else record["updates"][model][s]
            return np.add(record["nominal"][s], delta)-final[s][k]
        pos = [float(np.linalg.norm(difference(s)[:3])) for s in keys]
        # A common clock shift is unobservable. Score only within-epoch contrasts.
        values = np.array([difference(s)[3] for s in clocks])
        relative = (values-values.mean()).tolist() if len(values) > 1 else []
        result[model] = dict(orbit_m=pos, relative_clock_m=relative)
    return dict(orbit_ids=keys, clock_ids=clocks if len(clocks) > 1 else [], errors=result)


def score(records, final):
    complete = [r for r in records if "failure" not in r]
    for r in complete:
        r.update(errors(r, final, r["gps_s"]//900))
    summary = {}
    for model in MODELS:
        summary[model] = {}
        for metric in ("orbit_m", "relative_clock_m"):
            a = np.array([x for r in complete for x in r["errors"][model][metric]])
            if not a.size:
                raise ValueError("No common product samples")
            summary[model][metric] = dict(count=len(a), rms=float(np.sqrt(np.mean(a*a))),
                                          p95=float(np.percentile(abs(a), 95)))
    return dict(attempts=len(records), solved=len(complete), rows=sum(r["rows"] for r in complete),
                unregularized_full_rank=sum(r["rank"] == r["parameters"] for r in complete),
                estimates=sum(len(r["satellites"]) for r in complete), panels=summary)


def study(files):
    days = {}
    for day in DAYS:
        stations = read_network(files, day)
        rapid, excluded = read_product(files[product_name(day, "RAP")], day)
        runs = {count: solve_network(stations, rapid, count) for count in (8, 12)}
        for left, right in zip(*runs.values(), strict=True):
            if any(left.get(k) != right.get(k) for k in ("sites", "satellites", "rows", "failure")):
                raise ValueError("Interpolation comparison requires matching network coverage")
        days[day] = dict(rapid_excluded=excluded, epochs=runs,
                         missing_epochs={s: 2880-len(stations[s][1]) if s in stations else 2880
                                         for s in SITES})
    for day, result in days.items():
        final, result["final_excluded"] = read_product(files[product_name(day, "FIN")], day)
        result["summary"] = {n: score(rows, final) for n, rows in result["epochs"].items()}
    return dict(gps_only=True, orbit_prior_m=ORBIT_SIGMA, phase_scale_m=PHASE_SIGMA,
                bounded_orbit_m=TIGHT_ORBIT, bounded_relative_clock_m=CLOCK_SIGMA,
                independent_truth=False, sites=SITES, days=days)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    output = study(products("cors-net", args.fetch))
    args.out.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps({day: r["summary"] for day, r in output["days"].items()}, indent=2))
