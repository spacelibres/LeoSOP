"""Independent synthetic generator in rotating ECEF, never field observations."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

from network_arc import Network, User, rms, score

C = 299792458.
W = 7.292115e-5
MU = 3.986004418e14


def trajectory(x, v, end, model="j2"):
    """ECEF integration including centrifugal and Coriolis terms."""
    def fun(t, state):
        p = state[:3]
        r = np.linalg.norm(p)
        s = 1.5*1.08262668e-3*(6378137./r)**2
        factor = 1+s*(np.array([1, 1, 3])-5*(p[2]/r)**2)
        if model == "j2":
            force = -MU/r**3*p*factor
        elif model == "egm2008_70":
            import satkit as sk
            force = sk.gravity_and_partials(p, degree=70, order=70, model=sk.gravmodel.egm2008)[0]
        else:
            raise ValueError("Unknown gravity model")
        force[:2] += W**2*p[:2]+2*W*np.array([state[4], -state[3]])
        return np.r_[state[3:], force]

    result = solve_ivp(fun, [0., end], np.r_[x, v], method="RK45",
                       dense_output=True, max_step=2., rtol=1e-13, atol=1e-11)
    if not result.success:
        raise RuntimeError(result.message)
    return result.sol


def code(path, t, rx, bias, drift):
    tau = np.zeros(len(rx))
    for _ in range(6):
        tx = path(t-tau)[:3].T
        c, s = np.cos(tau*W), np.sin(tau*W)
        x, y, z = tx.T
        delta = np.column_stack((c*x+s*y, -s*x+c*y, z))-rx
        rho = np.linalg.norm(delta, axis=1)
        tau = rho/C
    return rho-bias-drift*(t-tau)


def fixture(seed=0, noise=.001, *, epochs=(1., 6., 14., 23., 33.), rate=True, phase_sigma=None,
            model="j2", antenna_offset_m=None, pre_latch_cycles=0., layout_seed=None,
            start_gps_ns=1400000000000000000):
    rng = np.random.default_rng(seed)
    start = start_gps_ns
    names = [f"R{i}" for i in range(14)] + ["test"]
    xy = rng.uniform(-195000., 195000., (len(names), 2))
    if layout_seed is not None:
        # A repeated occupation keeps all sites while changing sky and noise.
        xy = np.random.default_rng(layout_seed).uniform(-195000., 195000., (len(names), 2))
    xy[-1] = xy[0]+[3000., 4000.]
    sites = np.c_[np.sqrt(6371000.**2-np.sum(xy**2, axis=1)), xy]
    yz = rng.uniform(-460000, 460000, (7, 2))
    pos = np.c_[np.sqrt(6971000.**2-np.sum(yz**2, axis=1)), yz]
    heading = rng.normal(size=pos.shape)
    tangent = np.cross(pos, heading)
    vel = np.sqrt(MU/6971000.)*tangent/np.linalg.norm(tangent, axis=1)[:, None]
    vel -= np.cross([0, 0, W], pos)
    trajectories = [trajectory(x, v, epochs[-1]+1, model) for x, v in zip(pos, vel)]
    orbit = {str(i): dict(ecef_m=(x+rng.normal(0, 60., 3)).tolist(),
                          velocity_mps=(v+rng.normal(0, .3, 3)).tolist())
             for i, (x, v) in enumerate(zip(pos, vel))}
    bias = rng.normal(0., 30., (7, 2))
    drift = rng.normal(0., .5, (7, 2))
    refs = {name: site.tolist() for name, site in zip(names[:-1], sites[:-1])}
    data = dict(orbit_gps_ns=start, orbit0=orbit, epochs=[], gravity_model=model)
    truth = dict(station="test", gps_ns=start+round(epochs[0]*1e9), ecef_m=sites[-1].tolist(),
                 anchor="R0", products=[])
    # Keep the monument fixed. Move the physical antenna before generating
    # any code, Doppler, reset register or carrier sample.
    if antenna_offset_m is not None:
        sites[-1] += antenna_offset_m
    if phase_sigma is not None:
        phase_rng = np.random.default_rng([seed, 991])
        witness_rng = np.random.default_rng([seed, 1781])
        receiver_origins = witness_rng.integers(-50000, 50000, (2, len(pos)))
        wavelength = C/11.325e9
        data["carrier"] = dict(base="R0", pivot="0", wavelength_m=wavelength,
                               integer_calibrated=True,
                               calibration=[dict(station=name, satellite=str(i), beam="0",
                                                 bias_cycles=0., sigma_cycles=0.)
                                            for name in ("R0", "test") for i in range(len(pos))])
        # Simulate hardware initialization before generating either receiver's
        # outputs. The witness register starts at zero on the first sampled
        # wavefront. The geometric integer is unknown to the receiver.
        commanded = np.where(np.arange(len(pos)) % 2 == 0, 1, -1)
        # Consume the former ambiguity draw so the measurement noise in the
        # paired v0.1.77 experiments stays identical at every seed.
        phase_rng.integers(-50000, 50000, (2, len(pos)))
        tx_phase = phase_rng.uniform(-.5, .5, len(pos))
        start_times = epochs[0] + np.arange(-30, 0)*.01
        if start_times[0] < .1:
            raise ValueError("Require pre-lock orbit support")
        lock_phase = np.empty((2, len(pos), 30))
        reset_rng = np.random.default_rng([seed, 7901])
        reset_noise = reset_rng.normal(0., .0002/wavelength, (2, len(pos)))
        local = reset_rng.uniform(-.5, .5, (2, 2, 30))
        for i, path in enumerate(trajectories):
            for j, tick in enumerate(start_times):
                rho = code(path, tick, sites[[0, -1]], bias[i, 0], drift[i, 0])
                lock_phase[:, i, j] = rho/wavelength + tx_phase[i]
        # Satellite 1 phase-only delay upstream of both receiver branches.
        # The actual witness still starts with a zero integer register.
        lock_phase[1, 1] += pre_latch_cycles
        witness_integer = -np.rint(lock_phase[:, :, 0]+local[:, 1, :1]+reset_noise).astype(np.int64)
        ambiguity = witness_integer - receiver_origins[:, :1] + commanded
        single = ambiguity[1]-ambiguity[0]
        truth["phase_dd"] = dict(base="R0", pivot="0", epochs=[])
        # Common transmitter offsets cancel on the baseline. Common receiver
        # phase biases cancel between satellites of this single wavelength.
    for t in epochs:
        time = start+round(t*1e9)
        rx_clock = rng.normal(0., 15., len(sites))
        rx_clock[0] = 0.
        test_drift = rng.normal()
        if phase_sigma is not None:
            receiver_phase = phase_rng.uniform(-.5, .5, 2)
            witness_phase = witness_rng.uniform(-.5, .5, 2)
            truth["phase_dd"]["epochs"].append(dict(
                gps_ns=time, cycles={str(j): int(single[j]-single[0]) for j in range(1, len(pos))}))
        rows, beams, orbits = [], [], {}
        for i, path in enumerate(trajectories):
            state = path(t)
            orbits[str(i)] = dict(ecef_m=state[:3].tolist(), velocity_mps=state[3:].tolist())
            for b in (0, 1):
                beams.append(dict(satellite=str(i), beam=str(b),
                                  clock_m=float(bias[i, b]+t*drift[i, b])))
            group = (np.arange(len(sites)) >> (i % 3)) & 1
            group[-1] = 0  # same beam as R0 for the short test baseline
            args = (sites, bias[i, group], drift[i, group])
            p = code(path, t, *args)
            # Derivative from an independent symmetric range difference.
            q = (code(path, t+.002, *args)-code(path, t-.002, *args))/.004
            for j, name in enumerate(names):
                measurement = p[j]+rx_clock[j]+noise*rng.normal()
                row = dict(station=name, satellite=str(i), beam=str(group[j]), gps_ns=time,
                           corrected_range_m=float(measurement), sigma_m=noise or .001)
                if rate and name == "test":
                    row.update(range_rate_mps=float(q[j]+test_drift+noise*.1*rng.normal()),
                               rate_sigma_mps=(noise or .001)*.1)
                if phase_sigma is not None and name in ("R0", "test"):
                    side = int(name == "test")
                    continuous = p[j]+rx_clock[j]+phase_sigma*phase_rng.normal()
                    cycles = continuous/wavelength+ambiguity[side, i]+receiver_phase[side]+tx_phase[i]
                    # Separate receiver with independent noise, phase and ambiguities.
                    ref = (p[j]+rx_clock[j]+witness_rng.normal(0., .0002))/wavelength
                    ref += witness_integer[side, i]+witness_phase[side]+tx_phase[i]
                    if side and i == 1:
                        cycles += pre_latch_cycles
                        ref += pre_latch_cycles
                    witness = dict(chain=name+"-reference", gps_ns=time, arc="ref1",
                                   wavelength_m=wavelength, cycles=float(ref), sigma_m=.0002)
                    row["phase"] = dict(witness=witness, wavelength_m=wavelength, sigma_m=phase_sigma or .0002,
                                        cycles=float(cycles), arc="lock1", chain=name+"-rx")
                rows.append(row)
        data["epochs"].append(dict(gps_ns=time, anchor="R0", test_station="test",
                                    references=refs.copy(), observations=rows))
        truth["products"].append(dict(gps_ns=time, orbits=orbits, beams=beams))
    if phase_sigma is not None:
        from split_study import reference, latch
        data["carrier"]["evidence"] = [
            reference(item, wavelength, [e["gps_ns"] for e in data["epochs"]])
            for item in data["carrier"]["calibration"]]
        histories, counters, origins = [], [], []
        # Raw tap samples use a separate noise realization from the same
        # oscillator state. Neither solved ambiguity nor scoring truth enters them.
        taps = np.random.default_rng([seed, 7031])
        for side, site in enumerate(("R0", "test")):
            common = local[side]
            for i in range(len(pos)):
                samples, reads = [], []
                for j in range(30):
                    sky = lock_phase[side, i, j]
                    x = sky+ambiguity[side, i]+common[0, j]+witness_rng.normal(0., phase_sigma/wavelength)
                    y = sky+witness_integer[side, i]+common[1, j]+witness_rng.normal(0., .0002/wavelength)
                    stamp = start+round(float(start_times[j])*1e9)
                    first = sky+ambiguity[side, i]+common[0, j]+taps.normal(0., .0002/wavelength)
                    noise = reset_noise[side, i] if j == 0 else taps.normal(0., .0002/wavelength)
                    second = sky+witness_integer[side, i]+common[1, j]+noise
                    reads.append(dict(gps_ns=stamp, dut=latch(first), witness=latch(second)))
                    samples.append(dict(gps_ns=stamp, temperature_c=25.,
                                        cycles=float(x), reference_cycles=float(y)))
                histories.append(dict(station=site, satellite=str(i), beam="0", chain=site+"-rx",
                                      reference_chain=site+"-reference", arc="lock1", reference_arc="ref1",
                                      wavelength_m=wavelength, samples=samples))
                counters.append(dict(histories[-1], recorder_id=site+"-tap", continuous_from_lock=True,
                                     samples=reads))
                origins.append(dict(station=site, satellite=str(i), beam="0", chain=site+"-rx",
                                    reference_chain=site+"-reference", arc="lock1", reference_arc="ref1",
                                    controller_id=site+"-controller", paired_reset=True,
                                    command_gps_ns=reads[0]["gps_ns"]-200000000, gps_ns=reads[0]["gps_ns"],
                                    witness_preset_turns=0,
                                    wavelength_m=wavelength, relative_turns=int(commanded[i])))
        data["carrier"]["origin_receipts"] = origins
        data["carrier"]["startup_counters"] = counters
        data["carrier"]["output_history"] = histories
    return data, truth


def run(trials):
    panels = {}
    for noise in (.001, .01):
        pairs = {False: [], True: []}
        products = []
        for seed in range(trials):
            data, truth = fixture(seed, noise)
            try:
                net = Network(data)
                user = User(net, net.calibrate())
                estimated = net.products(user.state, user.cov, user.paths)
            except (ValueError, np.linalg.LinAlgError):
                continue
            for ouca in pairs:
                try:
                    x, cov, _ = user.estimate(ouca=ouca)
                except (ValueError, np.linalg.LinAlgError):
                    continue
                result = dict(station=net.test, test_ecef_m=x[:3], anchor=net.anchor,
                              products=estimated)
                check = score(result, truth)
                pairs[ouca].append((check["error_3d_m"], np.sqrt(np.trace(cov[:3, :3]))))
                if ouca:
                    products.append(check)
        report = {}
        for ouca, values in pairs.items():
            errors = [e for e, _ in values]
            report["ouca" if ouca else "instrument_only"] = dict(
                attempts=trials, solved=len(errors), within_1cm=sum(e <= .01 for e in errors),
                rms_m=rms(errors), formal_rms_m=rms([s for _, s in values]),
                p95_m=float(np.percentile(errors, 95)) if errors else None)
        for metric in ("orbit_3d_rms_m", "velocity_3d_rms_mps", "beam_rms_m"):
            report[metric] = rms([p[metric] for p in products])
        panels[str(noise)] = report
    return dict(synthetic_only=True, absolute_cm_validated=False, seed_start=0,
                reference_stations=14, satellites=7, beam_arcs=14, epochs_s=[1, 6, 14, 23, 33],
                by_code_sigma_m=panels)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--trials", type=int, default=30)
    cli.add_argument("--sample", type=Path, help="directory for a separate observation and truth file")
    args = cli.parse_args()
    if args.sample:
        args.sample.mkdir(parents=True, exist_ok=True)
        for filename, d in zip(("observations", "truth"), fixture()):
            (args.sample/f"{filename}.json").write_text(json.dumps([d]), encoding="utf8")
    else:
        if args.trials < 1:
            cli.error("Need at least one trial")
        print(json.dumps(run(args.trials), indent=2, allow_nan=False))
