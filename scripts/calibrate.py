"""Run paired simulations and independently check each JSON report (Python 3.10+)."""
import argparse
import json
import math
import statistics
import subprocess
from pathlib import Path


def check(report):
    rows, failed = report["samples"], report["failures"]
    cfg, stats = report["config"], report["statistics"]
    n = len(rows)
    assert n == report["solved"] and n > 0
    seeds = sorted(r["seed"] for r in rows + failed)
    assert seeds == list(range(cfg["seed"], cfg["seed"] + cfg["trials"]))
    distances, nees = [], []
    for row in rows:
        e, north, up = row["error_enu_m"]
        distances.append(math.hypot(e, north))
        assert math.isclose(math.hypot(e, north, up), row["error_3d_m"])
        ellipse = row["ellipse"]
        angle = math.radians(ellipse["angle_deg"])
        c, s = math.cos(angle), math.sin(angle)
        d2 = ((e*c + north*s) / ellipse["major95_m"])**2 + ((north*c - e*s) / ellipse["minor95_m"])**2
        nees.append(-2 * math.log(0.05) * d2)
        assert math.isclose(nees[-1], row["horizontal_nees"], rel_tol=1e-7)
        assert (d2 <= 1) == row["covered"]
    assert math.isclose(statistics.median(distances), stats["median_h_m"])
    assert math.isclose(sorted(distances)[math.ceil(0.95*n)-1], stats["p95_h_m"])
    assert math.isclose(math.sqrt(statistics.mean(d*d for d in distances)), stats["rmse_h_m"])
    assert math.isclose(statistics.mean(nees), stats["mean_nees"], rel_tol=1e-7)
    spatial = sorted(math.hypot(*r["error_enu_m"]) for r in rows)
    assert math.isclose(spatial[math.ceil(0.95*n)-1], stats["p95_3d_m"])
    assert sum(e <= 0.01 for e in spatial) == stats["within_1cm_3d"]
    assert sum(r["diagnostics"]["drift_warning"] for r in rows) == stats["drift_warnings"]
    assert sum(r["covered"] for r in rows) == stats["covered"]
    assert stats["coverage"] == stats["covered"] / n


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=10000)
    parser.add_argument("--binary", type=Path, default=Path("target/release/leosop"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--precision", action="store_true", help="Use the clock-batch schedule including new long-window seeds")
    args = parser.parse_args()
    args.out = args.out or Path("target/precision" if args.precision else "target/calibration")
    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    if args.precision:
        cases = [(scenario, 80, False, False, 8) for scenario in
                 ("nominal", "bias", "wander", "noise", "spike", "jump", "drift")]
        cases += [(scenario, 320, False, False, 8) for scenario in
                  ("bias", "wander", "jump", "noise", "drift")]
        cases += [("drift", 320, False, True, 8), ("combined", 320, False, True, 8),
                  ("combined", 320, False, True, 12), ("combined", 800, False, True, 12)]
    else:
        cases = [(scenario, 80, wls, False, 8) for scenario in ("nominal", "spike", "noise", "bias")
                 for wls in (False, True)]
    for scenario, epochs, wls, slopes, sats in cases:
        seed = args.seed + (36000 if sats == 12 else 22000 if epochs == 320 else 0)
        cmd = [str(args.binary.resolve()), "experiment", "--scenario", scenario,
               "--seed", str(seed), "--trials", str(args.trials), "--n-epochs", str(epochs)]
        if wls:
            cmd.append("--wls")
        if args.precision:
            cmd.append("--wnbls")
        if slopes:
            cmd.append("--arc-drift")
        cmd.extend(["--n-sats", str(sats)])
        raw = subprocess.check_output(cmd)
        report = json.loads(raw)
        check(report)
        name = scenario + ("-wls" if wls else "-huber")
        if args.precision:
            name += f"-wnbls-{epochs}-{sats}sat"
        if slopes:
            name += "-slopes"
        (args.out / f"{name}.json").write_bytes(raw)
        del report["samples"]
        summary.append(report)
        print(name, report["solved"], report["statistics"], flush=True)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
