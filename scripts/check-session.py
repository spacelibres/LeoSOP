"""Generate a synthetic session with an independent inertial light-time model.

Python 3.10+. No network, numerical packages, Rust simulator or receiver truth in
the estimator inputs. The surveyed-point example is only for post-fit scoring.
"""
import argparse
import copy
import json
import math
import os
import random
import statistics
import subprocess
import tempfile
from pathlib import Path

C = 299792458.0
W = 7.2921159e-5
FREQ = 11.7e9
SITE = (6378137.0, 0.0, 0.0)
ORIGIN = 1450000000
R = 6921000.0
N = math.sqrt(3.986004418e14 / R**3)


def rotate(v, angle):
    c, s = math.cos(angle), math.sin(angle)
    return c*v[0] - s*v[1], s*v[0] + c*v[1], v[2]


def inertial(i, t):
    bearing = 2*math.pi*i/8
    tilt = 0.04 + 0.030*(i % 4)
    c, s = math.cos(tilt), math.sin(tilt)
    pos = (c, s, 0.)
    # Rotate the initial position and perpendicular tangent about the site axis.
    tangent_angle = 1.73*i
    k = math.cos(tangent_angle)
    tangent = (-s*k, c*k, math.sin(tangent_angle))
    def turn(v):
        y, z, x = rotate((v[1], v[2], v[0]), bearing)
        return x, y, z
    p, v = turn(pos), turn(tangent)
    a, b = math.cos(N*t), math.sin(N*t)
    return (tuple(R*(a*x + b*y) for x, y in zip(p, v)),
            tuple(R*N*(a*y - b*x) for x, y in zip(p, v)))


def clock(i, t):
    b = (i - 3)*1.4e-7
    d = (i % 3 - 1)*5e-11
    g = (i % 4 - 1.5)*1e-12
    return b + d*t + 0.5*g*t*t, d + g*t


def knot(i, ns):
    t = ns*1e-9
    pos, vel = inertial(i, t)
    p = rotate(pos, -W*t)
    v = rotate(vel, -W*t)
    b, d = clock(i, t)
    return dict(offset_ns=ns, ecef_m=p, velocity_m_s=(v[0]+W*p[1], v[1]-W*p[0], v[2]),
                clock_s=b, drift_s_s=d, segment=1)


def code(i, t):
    # In inertial space only the receiver turns during the transit. The
    # transmitter position is evaluated at emission. Include a common clock.
    station = rotate(SITE, W*t)
    tau = 0.004
    for _ in range(6):
        tx, _ = inertial(i, t-tau)
        tau = math.dist(tx, station)/C
    return C*(tau-clock(i, t-tau)[0]) + 250. + 0.09*t + 0.0001*t*t


def measure(i, ns):
    t = ns*1e-9
    h = 0.025
    a, b, r, d, e = [code(i, t + k*h) for k in (-2, -1, 0, 1, 2)]
    rate = (a-8*b+8*d-e)/(12*h)
    acc = (-a+16*b-30*r+16*d-e)/(12*h*h)
    # Different code/carrier delays and a varying common path term.
    phase = 0.2*i + 0.08*t
    extras = [3+i+0.1*math.sin(phase), 1+i+0.1*math.sin(phase),
              -0.008*math.cos(phase), 0.00064*math.sin(phase)]
    return dict(rx_ns=ns, code_m=r+extras[0], phase_cycles=(r+extras[1])*FREQ/C+211*i,
                doppler_hz=(-rate+extras[2])*FREQ/C, doppler_rate_hz_s=(-acc+extras[3])*FREQ/C,
                path_errors=extras, loss_of_lock=False)


def generate():
    epochs = [k*100000000 for k in range(160)]
    session = dict(kind="synthetic", receiver_id="demo", timebase="sim-gpst", origin_gps_s=ORIGIN,
                   carrier_hz=FREQ, epoch_ns=epochs, sigma=[0.05, 0.002, 0.01, 0.01],
                   clock=dict(bias_psd_m2_s=1e-6, drift_psd_m2_s3=2.5e-7), robust=True, tracks=[])
    products = dict(source="analytic-synthetic-circular", origin_gps_s=ORIGIN, tracks=[])
    for i in range(8):
        keys = dict(satellite_id=i+101, signal_id=f"beam-{i}")
        rows = [measure(i, ns) for ns in epochs]
        if i == 0:
            rows.pop(42)
        if i == 1:
            rows[80]["loss_of_lock"] = True
            for row in rows[80:]:
                row["phase_cycles"] += 30
        session["tracks"].append(dict(**keys, receiver_id="demo", timebase="sim-gpst",
                                     observations=rows[::-1]))
        products["tracks"].insert(0, dict(**keys, knots=[
            knot(i, j*250000000) for j in range(-1, 66)]))
    survey = dict(receiver_id="demo", origin_gps_s=ORIGIN, source="synthetic",
                  ecef_m=SITE, sigma_3d_m=0.0)
    return session, products, survey


def paired_trials(n, command, survey, obs, products, version, output):
    """Perturb the published orbit only. Hold the receiver and RF data fixed."""
    shift = 0.02
    displaced = copy.deepcopy(products)
    for track in displaced["tracks"]:
        for k in track["knots"]:
            x, y, z = k["ecef_m"]
            k["ecef_m"] = (x, y, z + shift)

    keys = ("code_m", "phase_cycles", "doppler_hz", "doppler_rate_hz_s")
    scales = (1., FREQ/C, FREQ/C, FREQ/C)
    samples = []
    failures = []
    with tempfile.TemporaryDirectory() as folder:
        alt = Path(folder) / "shifted.json"
        alt.write_text(json.dumps(displaced, allow_nan=False), encoding="utf-8")
        path = Path(folder) / "noisy.json"
        for seed in range(n):
            rng = random.Random(seed)
            noisy = copy.deepcopy(obs)
            for track in noisy["tracks"]:
                for row in track["observations"]:
                    for key, scale, sigma in zip(keys, scales, obs["sigma"]):
                        row[key] += rng.gauss(0., sigma) * scale
            path.write_text(json.dumps(noisy, allow_nan=False), encoding="utf-8")
            sample = {"seed": seed}
            positions = []
            for case, product_path in (("nominal", command[3]), ("shifted", alt)):
                proc = subprocess.run(command[:2] + [path, product_path, "--survey", survey],
                                      capture_output=True, text=True)
                if proc.returncode:
                    failures.append(dict(seed=seed, case=case, error=proc.stderr.strip()[:300]))
                    sample[case] = None
                    continue
                result = json.loads(proc.stdout)
                assert result["version"] == version and result["kind"] == "synthetic"
                sample[case] = result["score"]["error_3d_m"]
                positions.append(result["fit"]["position_ecef_m"])
            if len(positions) == 2:
                delta = [b-a for a, b in zip(*positions)]
                sample["translation_residual_m"] = math.dist(delta, (0., 0., shift))
            samples.append(sample)

    def summarize(case):
        errors = sorted(row[case] for row in samples if row[case] is not None)
        return dict(attempts=n, solved=len(errors), within_1cm=sum(e <= 0.01 for e in errors),
                    median_3d_m=statistics.median(errors) if errors else None,
                    p95_3d_m=errors[math.ceil(0.95*len(errors))-1] if errors else None)

    summary = dict(version=version, kind="synthetic", common_z_shift_m=shift,
                   sigma=obs["sigma"], nominal=summarize("nominal"),
                   shifted=summarize("shifted"), failures=failures)
    report = dict(summary=summary, samples=samples)
    output.write_text(json.dumps(report, allow_nan=False, indent=2)+"\n", encoding="utf-8")
    print("Paired orbit sensitivity (3D errors in m):", summary)
    # A common z translation is invisible to the relative measurements.
    # Check the signed vector, independent of the hit rates for these seeds.
    assert not failures and all(row["translation_residual_m"] < 1e-5 for row in samples)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, default=Path("target/release/leosop" + (".exe" if os.name == "nt" else "")))
    parser.add_argument("--out", type=Path, default=Path("target/session-demo"))
    parser.add_argument("--paired-trials", type=int, default=0,
                        help="Test common orbit error with N paired noise seeds (default: skip)")
    args = parser.parse_args()
    if args.paired_trials < 0:
        parser.error("--paired-trials must be nonnegative")
    args.out.mkdir(parents=True, exist_ok=True)
    def save(name, data, root=args.out):
        path = root / (name + ".json")
        path.write_text(json.dumps(data, allow_nan=False)+"\n", encoding="utf-8")
        return path
    obs, product, truth = generate()
    command = [str(args.binary.resolve()), "solve-session", save("observations", obs), save("products", product)]
    survey = save("survey", truth)
    plain = json.loads(subprocess.check_output(command))
    scored = json.loads(subprocess.check_output(command + ["--survey", survey]))
    save("result", scored)
    assert plain["score"] is None and plain["fit"] == scored["fit"]
    assert scored["observations_per_epoch"][42] == 7
    assert scored["fit"]["diagnostics"]["arcs"] == 10
    assert scored["fit"]["diagnostics"]["automatic_splits"] == 0
    assert scored["fit"]["diagnostics"]["observations"] == 1279
    # Includes the second derivative, independently differenced in measure().
    assert max(scored["fit"]["diagnostics"]["rms"]) < 1e-4
    assert scored["max_rotation_range_change_m"] > 0.3
    assert scored["score"]["error_3d_m"] < 0.001, scored["score"]
    print("Noiseless inertial round trip, 3D difference (m):", scored["score"]["error_3d_m"])
    print("Max Earth rotation range correction (m):", scored["max_rotation_range_change_m"])

    checked = 0
    def reject(dataset, key, val, reason):
        nonlocal checked
        bad = copy.deepcopy([obs, product, truth])
        where = bad[dataset]
        for k in key[:-1]:
            where = where[k]
        where[key[-1]] = val
        with tempfile.TemporaryDirectory() as folder:
            files = [save(f"invalid-{i}", data, Path(folder)) for i, data in enumerate(bad)]
            r = subprocess.run(command[:2]+files[:2]+["--survey", files[2]], capture_output=True, text=True)
        assert r.returncode and not r.stdout and reason in r.stderr, (key, r.stderr[:300])
        checked += 1
    reject(0, ["tracks", 0, "receiver_id"], "other", "receiver")
    reject(0, ["tracks", 0, "timebase"], "other", "timebase")
    reject(0, ["tracks", 0, "observations", 0, "rx_ns"], 1, "grid")
    reject(0, ["tracks", 0, "observations", 0, "rx_ns"], 0, "duplicate")
    reject(0, ["tracks"], obs["tracks"][:4], "need four")
    reject(0, ["tracks", 1, "satellite_id"], 101, "duplicate")
    reject(0, ["truth"], SITE, "unknown field")
    reject(1, ["origin_gps_s"], ORIGIN + 1, "origin")
    reject(1, ["tracks", 0, "signal_id"], "wrong-beam", "matching")
    reject(1, ["tracks", 0, "knots", 0, "offset_ns"], 0, "order")
    reject(1, ["tracks", 0, "knots"], product["tracks"][0]["knots"][1:], "extrapolation")
    reject(1, ["tracks", 0, "knots", 2, "segment"], 3, "discontinuity")
    reject(2, ["receiver_id"], "other", "survey")
    # A short reset lies entirely between observations. No interpolation query
    # lands in the affected interval, but it still breaks the product arc.
    knots = product["tracks"][0]["knots"]
    reset = knots[:2] + [dict(knot(7, 30000000), segment=2), knot(7, 50000000)] + knots[2:]
    reject(1, ["tracks", 0, "knots"], reset, "discontinuity")
    reject(0, ["kind"], "recorded", "survey")
    print(checked, "invalid-input checks passed")
    if args.paired_trials:
        paired_trials(args.paired_trials, command, survey, obs, product, scored["version"],
                      args.out / "paired.json")


if __name__ == "__main__":
    main()
