"""Coordinate-free initialization and withheld SLRF2020 scoring of laser stations."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from arc_orbit import C
from field_controls import products
from swarm_data import normal_points
from swarm_orbit import DAYS, catalog, reference_path
from swarm_slr import rms, slant


def seed_xyz(sat, ranges):
    # Eliminate the unknown squared length of the site by centering.
    # Satellite and site coordinates here both refer to the midpoint ECEF axes.
    y = (np.sum(sat*sat, axis=1)-ranges**2)*.5
    initial, _, rank, _ = np.linalg.lstsq(sat-sat.mean(axis=0), y-y.mean(), rcond=1.e-10)
    if rank < 3 or abs(np.linalg.norm(initial)-6371000.) > 200000.:
        raise ValueError("No reliable ground-level algebraic start")
    return initial


def locate(blocks):
    sat = np.vstack([spline(tx+r/C) for spline, tx, r, _, _ in blocks])
    measured = np.concatenate([r for _, _, r, _, _ in blocks])
    if len(measured) < 4 or not np.isfinite(sat).all():
        raise ValueError("Missing range or orbit support")
    initial = seed_xyz(sat, measured)

    def residual(p):
        return np.concatenate([
            slant(reference_path(spline, 0.), tx, np.broadcast_to(p, (len(tx), 3)), pressure, wl)[0]-r
            for spline, tx, r, pressure, wl in blocks])

    def jac(p):
        return np.column_stack([(residual(p+d)-residual(p-d))/.2 for d in np.eye(3)*.1])
    result = least_squares(residual, initial, jac=jac, max_nfev=25, xtol=1.e-13)
    singular = np.linalg.svd(result.jac, compute_uv=False)
    if (not result.success or singular[-1] <= 1.e-10*singular[0]
            or not 6.3e6 < np.linalg.norm(result.x) < 6.5e6):
        raise ValueError("Invalid or unobservable static solution")
    # Only the geometry and the ranges enter this sensitivity calculation.
    # A perturbation in the column space moves the site without leaving a
    # first-order residual. Separately test a constant offset across all returns.
    bias = np.full(len(measured), .001)
    delta = np.linalg.lstsq(result.jac, bias, rcond=1.e-10)[0]
    shifted = least_squares(lambda x: residual(x)-bias, result.x, jac=jac, max_nfev=25, xtol=1.e-13)
    return dict(ecef_m=result.x.tolist(), residual_rms_m=rms(result.fun),
                condition=float(singular[0]/singular[-1]),
                weak_axis_rms_for_1cm_m=float(.01*singular[-1]/np.sqrt(len(measured))),
                uniform_1mm_position_shift_m=float(np.linalg.norm(delta)),
                refit_1mm_shift_m=float(np.linalg.norm(shifted.x-result.x)) if shifted.success else None,
                uniform_1mm_residual_rms_m=rms(bias-result.jac@delta))


def solve_sites(files, splines):
    grouped = defaultdict(list)
    names = defaultdict(list)
    for name, path in sorted(files.items()):
        m = normal_points(path.read_text(encoding="ascii"))
        day = m["date"].strftime("%Y%m%d")
        if day in DAYS:
            site = m["station"]
            grouped[site].append((splines[day, m["satellite"]], m["tx"], m["tof"]*C*.5,
                                  m["pressure"], m["wavelength_nm"]))
            names[site].append(name)
    solutions = {}
    for site, blocks in grouped.items():
        row = dict(files=names[site], points=sum(len(b[1]) for b in blocks))
        try:
            row.update(locate(blocks))
        except (ValueError, np.linalg.LinAlgError) as exc:
            row["failure"] = str(exc)
        solutions[site] = row
    return solutions


def score_sites(solutions, files, frame):
    errors = []
    scored = {}
    for site, row in solutions.items():
        result = scored[site] = dict(row)
        if "failure" in row:
            continue
        samples = [normal_points(files[n].read_text(encoding="ascii"), frame) for n in row["files"]]
        if any(m["station"] != site for m in samples):
            raise ValueError("Unexpected station in truth files")
        ref = np.average([m["site"] for m in samples], axis=0, weights=[len(m["tx"]) for m in samples])
        error = np.linalg.norm(row["ecef_m"]-ref)
        result.update(reference_ecef_m=ref.tolist(), error_3d_m=float(error),
                      occupation_match=all(m["occupation_match"] for m in samples))
        errors.append(float(error))
    small = [row for row in scored.values() if row.get("residual_rms_m", np.inf) <= .01]
    return dict(starlink=False, sites=scored, summary=dict(
        attempted=len(solutions), solved=len(errors), points=sum(r["points"] for r in solutions.values()),
        within_cm=sum(e <= .01 for e in errors), rms_3d_m=rms(errors),
        residual_within_cm=len(small), position_over_cm_given_small_residual=sum(r["error_3d_m"] > .01 for r in small),
        median_3d_m=float(np.median(errors)) if errors else None))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    laser = products("swarm", args.fetch, include=lambda n: n.endswith(".np2"))
    estimates = solve_sites(laser, catalog(products("swarm-orbit", args.fetch)))
    # No coordinate file, reference solution or station-specific seed in the solver.
    frame, = products("swarm", args.fetch, include=lambda n: n.endswith(".snx")).values()
    report = score_sites(estimates, laser, frame.read_text(encoding="latin1"))
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(report["summary"])
