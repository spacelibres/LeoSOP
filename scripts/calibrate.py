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
    assert sum(r["covered"] for r in rows) == stats["covered"]
    assert stats["coverage"] == stats["covered"] / n


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=10000)
    parser.add_argument("--binary", type=Path, default=Path("target/release/leosop"))
    parser.add_argument("--out", type=Path, default=Path("target/calibration"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    for scenario in ("nominal", "spike", "noise", "bias"):
        for wls in (False, True):
            cmd = [str(args.binary.resolve()), "experiment", "--scenario", scenario,
                   "--seed", str(args.seed), "--trials", str(args.trials)]
            if wls:
                cmd.append("--wls")
            raw = subprocess.check_output(cmd)
            report = json.loads(raw)
            check(report)
            name = scenario + ("-wls" if wls else "-huber")
            (args.out / f"{name}.json").write_bytes(raw)
            del report["samples"]
            summary.append(report)
            print(name, report["solved"], report["statistics"], flush=True)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
