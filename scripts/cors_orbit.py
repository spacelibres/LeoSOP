"""Test a separate ESA radial observation in the real CORS clock experiment."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np

from cors_clock import DAYS, KNOTS, heights, projected, zenith
from cors_net import product_name, read_network, read_product, rows_for_epoch
from cors_observations import seconds
from field_controls import products

SIGMA = .01
PANELS = ("rapid", "equal", "external")
REPLICATION = tuple(range(24, 29))


def read_esa(path, day):
    """Use only position columns, all 289 epochs from midnight to midnight."""
    epochs = []
    with gzip.open(path, "rt", encoding="ascii") as f:
        expected = "IGS20" if day >= 26 else "ITRF"
        if next(f).split()[-5:] != ["289", "ORBIT", expected, "BHN", "ESOC"]:
            raise ValueError("Unexpected ESOC product")
        system = False
        for line in f:
            if line.startswith("%c M "):
                system = "GPS" in line.split()
            if line.startswith("* "):
                i = len(epochs)
                if seconds(line[1:].split(), 2025, day+i//288) != (i % 288)*300:
                    raise ValueError("Irregular five-minute grid")
                epochs.append({})
            if line.startswith("PG"):
                sv = line[1:4]
                if not epochs or sv in epochs[-1] or line[78:80].strip():
                    raise ValueError("Flagged or duplicate ESOC state")
                xyz = np.array([float(line[j:j+14])*1000 for j in (4, 18, 32)])
                if not 2.e7 < np.linalg.norm(xyz) < 3.e7:
                    raise ValueError("Invalid ESOC position")
                epochs[-1][sv] = xyz
    if not system or len(epochs) != 289 or not all(epochs):
        raise ValueError("Require one complete GPS day")
    return epochs


def solve(rows, nominal, displacements, panel):
    """Jointly fit per-satellite radius and relative clocks, holding transverse orbit fixed."""
    if panel not in PANELS:
        raise ValueError("Unknown radial constraint")
    sites, sats = (sorted({k[i] for k in rows}) for i in range(2))
    n = len(sats)
    if not rows or set(sats) != displacements.keys():
        raise ValueError("Incomplete radial information")
    radial = np.array([nominal[s][:3] for s in sats], dtype=float)
    radial /= np.linalg.norm(radial, axis=1)[:, None]
    a = np.zeros((len(rows), 2*n+len(sites)-1))
    y = np.empty(len(rows))
    for i, ((site, sv), (unit, residual, sigma)) in enumerate(rows.items()):
        j = sats.index(sv)
        if not np.isfinite([sigma, residual]).all() or sigma <= 0 or not np.isclose(np.linalg.norm(unit), 1.):
            raise ValueError("Invalid GPS row")
        a[i, j] = unit@radial[j]
        a[i, n+j] = -1.
        if site != sites[0]:
            a[i, 2*n+sites.index(site)-1] = 1.
        a[i] /= sigma
        y[i] = residual/sigma
    ext = np.array([displacements[s] for s in sats])
    if ext.shape != (n,) or not np.isfinite(ext).all():
        raise ValueError("Invalid radial observation")
    if panel == "rapid":
        a = a[:, n:]
    else:
        prior = np.eye(n, a.shape[1])/SIGMA
        a, y = np.vstack([a, prior]), np.r_[y, ext/SIGMA]
        if panel == "equal":
            a, y = np.vstack([a, prior]), np.r_[y, np.zeros(n)]
    x, _, rank, _ = np.linalg.lstsq(a, y, rcond=1.e-10)
    if rank != a.shape[1] or not np.isfinite(x).all():
        raise ValueError("Disconnected clock system")
    if panel == "rapid":
        x = np.r_[np.zeros(n), x]
    return np.column_stack((radial*x[:n, None], x[n:2*n]))


def probe(rows, nominal, offsets, name, original):
    first = min(offsets)
    unit = nominal[first][:3]/np.linalg.norm(nominal[first][:3])
    changed = {k: (u, r+(.1*(u@unit) if k[1] == first else 0.), sig)
               for k, (u, r, sig) in rows.items()}
    bumped = dict(offsets)
    bumped[first] += .1

    def shift(obs, ext):
        delta = (solve(obs, nominal, ext, name)-original)[:, 3]
        return float(delta[0]-np.mean(delta[1:]))

    return dict(signal_only=shift(changed, offsets), both=shift(changed, bumped),
                external_only=shift(rows, bumped))


def day_predictions(files, day):
    nominal_grid, _ = read_product(files[product_name(day, "RAP")], day)
    external = read_esa(files[f"ESA0MGNFIN_2025{day:03d}0000_01D_05M_ORB.SP3.gz"], day)
    stations = read_network(files, day)
    z = {s: zenith(h) for s, h in heights(files, stations).items()}
    result = []
    for k in KNOTS:
        row = dict(day=day, gps_s=k*900)
        result.append(row)
        data, nominal = rows_for_epoch(stations, nominal_grid, k, 12, zenith_m=z)
        if not data:
            row["failure"] = "No common network"
            continue
        sats = sorted({s for _, s in data})
        if not set(sats) <= external[3*k].keys():
            row["failure"] = "No matched external position"
            continue
        corrections = {}
        for sv in sats:
            pos = nominal[sv][:3]
            corrections[sv] = float((external[3*k][sv]-pos)@(pos/np.linalg.norm(pos)))
        try:
            predictions = {name: solve(data, nominal, corrections, name) for name in PANELS}
        except ValueError as exc:
            row["failure"] = str(exc)
            continue
        legacy = projected(data, nominal)
        if legacy["updated_modes"] or not np.allclose(predictions["rapid"],
                [legacy["updates"][s] for s in sats], rtol=0, atol=1.e-8):
            raise ValueError("Unmatched baseline")
        initial = np.array([nominal[s] for s in sats])
        row.update(satellites=sats, rows=len(data), radial_m=corrections,
                   estimates={name: (initial+x).tolist() for name, x in predictions.items()},
                   probe={name: probe(data, nominal, corrections, name, x) for name, x in predictions.items()})
    return result


def evaluate(records, truth):
    for r in records:
        if "failure" in r:
            continue
        k = r["gps_s"]//900
        idx = [j for j, sv in enumerate(r["satellites"]) if sv in truth]
        ref = np.array([truth[r["satellites"][j]][k] for j in idx])
        valid = np.isfinite(ref[:, 3])
        if valid.sum() < 2:
            valid[:] = False
        r["errors"] = {}
        for name, outputs in r["estimates"].items():
            d = np.array(outputs)[idx]-ref
            clock = d[valid, 3]
            u = ref[:, :3]/np.linalg.norm(ref[:, :3], axis=1)[:, None]
            r["errors"][name] = dict(radial_m=np.sum(d[:, :3]*u, axis=1).tolist(),
                                     clock_m=(clock-clock.mean()).tolist() if clock.size else [])


def summarize(records):
    keep = [r for r in records if "errors" in r]
    panels = {}
    for name in PANELS:
        p = panels[name] = {}
        for field in ("radial_m", "clock_m"):
            x = np.array([v for r in keep for v in r["errors"][name][field]])
            if not len(x) or not np.isfinite(x).all():
                raise ValueError("No comparison")
            p[field] = dict(count=len(x), rms=float(np.sqrt(np.mean(x*x))),
                            p95=float(np.percentile(abs(x), 95)))
        p["probe_median_m"] = {key: float(np.median([r["probe"][name][key] for r in keep]))
                               for key in ("signal_only", "both", "external_only")}
    return dict(attempted=len(records), solved=len(keep), panels=panels,
                observations=sum(r["rows"] for r in keep))


def study(fetch, replication=False):
    days = REPLICATION if replication else DAYS
    group = "cors-replication" if replication else "cors-clock"
    files = products(group, fetch, include=lambda s: "OPSFIN" not in s)
    if replication:
        files.update(products("cors-clock", fetch, include=lambda s: s.endswith(".coord.txt")))
    else:
        files.update(products("cors-orbit", fetch))
    runs = {d: day_predictions(files, d) for d in days}
    held = products(group, fetch, include=lambda s: "OPSFIN" in s)
    for d in days:
        truth, _ = read_product(held[product_name(d, "FIN")], d)
        evaluate(runs[d], truth)
    records = sum(runs.values(), [])
    return dict(gps_only=True, independent_sensor_truth=False, assumed_sigma_m=SIGMA,
                summary=summarize(records), daily={d: summarize(r) for d, r in runs.items()}, records=records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--replication", action="store_true", help="Use the frozen second date block")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    report = study(args.fetch, args.replication)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(report["summary"], indent=2))
