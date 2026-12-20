"""Separate GPS range-clock information from weak orbital modes on held CORS days."""
import argparse
import json
from pathlib import Path
import re

import numpy as np

from cors_net import (KNOTS, SITES, TIGHT_ORBIT, estimate, product_name, prune, read_network,
                      read_product, rows_for_epoch)
from field_controls import products

DAYS = (13, 14, 15, 16, 17)
PANELS = ("extrapolated", "previous_bounded", "height_bounded", "height_joint",
          "height_clock_only", "projected")


def zenith(height):
    """Standard atmosphere pressure scaling and a nominal wet term. No weather fit."""
    if not np.isfinite(height) or not -500 <= height <= 6000:
        raise ValueError("Invalid station height")
    return float(2.31*(1-2.2557e-5*height)**5.257+.10*np.exp(-height/2000.))


def heights(files, stations):
    result = {}
    for site in stations:
        text = files[site.lower()+"_20.coord.txt"].read_text(encoding="ascii")
        arp = text.split("ITRF2020 POSITION (EPOCH 2020.0)")[1].split("ITRF2020 VELOCITY")[0]
        match, = re.findall(r"ellipsoid height\s*=\s*([-0-9.]+)\s*m", arp)
        result[site] = float(match)
    return result


def projected(rows, nominal, scale=TIGHT_ORBIT):
    """Estimate only orbital directions resolved more precisely than the orbit prior.

    Whiten first. Remove both receiver and satellite clock column spaces before
    computing the information in each orbit mode. Restore the clocks afterwards.
    """
    if not rows or len(prune(rows)) != len(rows) or not np.isfinite(scale) or scale <= 0:
        raise ValueError("Insufficient network or invalid orbit scale")
    sites, sats = (sorted({key[j] for key in rows}) for j in (0, 1))
    n = len(sats)
    h = np.zeros((len(rows), 3*n))
    z = np.zeros((len(rows), n+len(sites)-1))
    y = np.empty(len(rows))
    for i, ((site, sv), (u, residual, sigma)) in enumerate(rows.items()):
        if (not np.isfinite([sigma, residual]).all() or sigma <= 0
                or not np.isclose(np.linalg.norm(u), 1.)):
            raise ValueError("Invalid range partial or uncertainty")
        j = sats.index(sv)
        h[i, 3*j:3*j+3] = np.asarray(u)/sigma
        z[i, j] = -1/sigma
        if site != sites[0]:
            z[i, n+sites.index(site)-1] = 1/sigma
        y[i] = residual/sigma
    if np.linalg.matrix_rank(z) != z.shape[1]:
        raise ValueError("Disconnected clock datum")
    q, r = np.linalg.qr(z, mode="reduced")
    residual_h = h-q@(q.T@h)
    residual_y = y-q@(q.T@y)
    left, s, right = np.linalg.svd(residual_h, full_matrices=False)
    use = s*scale > 1.
    # Truncated prior-weighted update. Weak directions stay at the independent
    # interpolated orbit, not at an unconstrained regional network solution.
    gains = s[use]/(s[use]**2+scale**-2)
    orbital = right[use].T@(gains*(left[:, use].T@residual_y))
    clock = np.linalg.solve(r, q.T@(y-h@orbital))
    updates, diagnostics = {}, {}
    for j, sv in enumerate(sats):
        sl = slice(3*j, 3*j+3)
        p = np.asarray(nominal[sv][:3], dtype=float)
        size = np.linalg.norm(p)
        if not np.isfinite(size) or size == 0:
            raise ValueError("Invalid nominal orbit")
        radial = p/size
        a, b = h[:, sl]@radial, z[:, j]
        norm = np.linalg.norm(a)*np.linalg.norm(b)
        info = np.linalg.norm(residual_h[:, sl]@radial)
        diagnostics[sv] = dict(
            absolute_column_cosine=float(abs(a@b)/norm) if norm else None,
            radial_sigma_floor_m=float(1/info) if info > 1.e-10 else None,
            radial_update_m=float(radial@orbital[sl]))
        updates[sv] = np.r_[orbital[sl], clock[j]].tolist()
    return dict(updated_modes=int(use.sum()), orbit_dimensions=3*n, max_information=float(s[0]),
                datum=sites[0], updates=updates, geometry=diagnostics)


def solve_day(files, day):
    rapid, excluded = read_product(files[product_name(day, "RAP")], day)
    stations = read_network(files, day)
    height = heights(files, stations)
    delays = {s: zenith(h) for s, h in height.items()}
    records = []
    for k in KNOTS:
        record = dict(gps_s=k*900)
        records.append(record)
        old, _ = rows_for_epoch(stations, rapid, k, 12)
        rows, nominal = rows_for_epoch(stations, rapid, k, 12, zenith_m=delays)
        if old.keys() != rows.keys():
            raise ValueError("Changed observation set")
        if not rows:
            record["failure"] = "No common network"
            continue
        try:
            prior = estimate(old)
            corrected = estimate(rows)
            result = projected(rows, nominal)
        except (ValueError, np.linalg.LinAlgError) as exc:
            record["failure"] = str(exc)
            continue
        corrections = result.pop("updates")
        satellites = sorted(corrections)
        # A wrong external prior can still be absorbed by the clock. Probe a
        # single 10 cm terminal radial perturbation with exactly the same rows.
        sv = satellites[0]
        radial = nominal[sv][:3]/np.linalg.norm(nominal[sv][:3])
        probe = {key: (u, y+(.10*(radial@u) if key[1] == sv else 0.), sigma)
                 for key, (u, y, sigma) in rows.items()}
        trial = projected(probe, nominal)["updates"]
        clock_changes = np.array([trial[s][3]-corrections[s][3] for s in satellites])
        contrast = float(clock_changes[0]-clock_changes[1:].mean())
        record["injected_radial"] = dict(satellite=sv, offset_m=.10, relative_clock_shift_m=contrast)
        record.update(**result, sites=prior["sites"], satellites=satellites, rows=len(rows),
                      nominal={s: nominal[s].tolist() for s in satellites},
                      models=dict(previous_bounded=prior["updates"]["bounded"],
                                  height_bounded=corrected["updates"]["bounded"],
                                  height_joint=corrected["updates"]["joint"],
                                  height_clock_only=corrected["updates"]["clock_only"],
                                  projected=corrections))
    return dict(excluded_orbits=excluded, height_m=height, zenith_m=delays,
                missing_epochs={s: 2880-len(d) for s, (_, d) in stations.items()}, epochs=records)


def compare(records, final):
    for row in records:
        if "failure" in row:
            continue
        k = row["gps_s"]//900
        orbits = [s for s in row["satellites"] if s in final]
        clocks = [s for s in orbits if np.isfinite(final[s][k, 3])]
        row["orbit_ids"] = orbits
        row["clock_ids"] = clocks if len(clocks) > 1 else []
        row["errors"] = {}
        for panel in PANELS:
            residual = {}
            for sv in orbits:
                dx = 0. if panel == "extrapolated" else row["models"][panel][sv]
                residual[sv] = np.add(row["nominal"][sv], dx)-final[sv][k]
            clock = np.array([residual[s][3] for s in row["clock_ids"]])
            xyz = [float(np.linalg.norm(residual[s][:3])) for s in orbits]
            row["errors"][panel] = dict(orbit_m=xyz,
                                        clock_m=(clock-clock.mean()).tolist() if clock.size else [])


def summarize(records):
    keep = [r for r in records if "failure" not in r]
    panels = {}
    for name in PANELS:
        panels[name] = {}
        for field in ("orbit_m", "clock_m"):
            a = np.array([v for r in keep for v in r["errors"][name][field]])
            if not a.size or not np.isfinite(a).all():
                raise ValueError("No comparable finite products")
            panels[name][field] = dict(count=len(a), rms=float(np.sqrt(np.mean(a*a))),
                                       p95=float(np.percentile(abs(a), 95)))
    diagnostics = [g for r in keep for g in r["geometry"].values()]
    floors = [g["radial_sigma_floor_m"] for g in diagnostics if g["radial_sigma_floor_m"] is not None]
    cosines = [g["absolute_column_cosine"] for g in diagnostics if g["absolute_column_cosine"] is not None]
    return dict(attempted=len(records), solved=len(keep), rows=sum(r["rows"] for r in keep),
                median_probe_shift_m=float(np.median([r["injected_radial"]["relative_clock_shift_m"]
                                                     for r in keep])),
                orbit_dimensions=sum(r["orbit_dimensions"] for r in keep),
                updated_modes=sum(r["updated_modes"] for r in keep),
                median_absolute_cosine=float(np.median(cosines)) if cosines else None,
                min_radial_sigma_floor_m=min(floors, default=None),
                median_radial_sigma_floor_m=float(np.median(floors)) if floors else None,
                panels=panels)


def study(files):
    days = {d: solve_day(files, d) for d in DAYS}
    for d, day in days.items():
        final, day["excluded_final"] = read_product(files[product_name(d, "FIN")], d)
        compare(day["epochs"], final)
        day["summary"] = summarize(day["epochs"])
    return dict(gps_only=True, independent_truth=False, interpolation_nodes=12, sites=SITES,
                orbit_prior_m=TIGHT_ORBIT, days=days,
                summary=summarize([r for day in days.values() for r in day["epochs"]]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = study(products("cors-clock", args.fetch))
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
