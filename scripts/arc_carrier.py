"""Same-beam, common-wavelength carrier double differences on static baselines."""
import numpy as np
from scipy.stats import chi2

from phase_lambda import candidates
from phase_reference import checked_calibration
from output_phase import validate_output
from startup_phase import validate_startup
from phase_origin import check_origins, check_reset


def check_phase(row, wavelength):
    value = row["phase"]
    if not isinstance(value.get("arc"), str) or not value["arc"].strip():
        raise ValueError("Missing continuous phase arc identifier")
    if (not np.isfinite(value["cycles"]) or not np.isfinite(value["sigma_m"])
            or value["sigma_m"] <= 0 or value["wavelength_m"] != wavelength):
        raise ValueError("Invalid phase, uncertainty or mixed wavelengths")
    return value


class Carrier:
    def __init__(self, config, net, state, paths):
        base = config["base"]
        self.pivot = config["pivot"]
        self.calibrated = config.get("integer_calibrated") is True
        self.wavelength = config["wavelength_m"]
        if (base not in net.refs or not np.isfinite(self.wavelength)
                or self.wavelength <= 0):
            raise ValueError("Invalid carrier base or wavelength")
        reference = {(r["gps_ns"], r["satellite"], r["beam"]): r
                     for r in net.cal if r["station"] == base and "phase" in r}
        # Each calibration belongs to one receiver, satellite and beam.
        # Its uncertainty is shared, not new white noise at each epoch.
        self.corrections, self.issue = checked_calibration(config, net, self.wavelength)
        self.calibrated = self.calibrated and self.issue is None
        calibration = {k: (v["bias_cycles"], v["sigma_cycles"], i)
                       for i, (k, v) in enumerate(self.corrections.items())}
        factors = []
        base_rows, pairs, single, variance, differences = [], [], [], [], []
        self.labels = []
        last = {}
        for k, t in enumerate(net.times):
            epoch = {}
            for i, row in enumerate(net.held):
                if row["gps_ns"] != t or "phase" not in row:
                    continue
                sv, beam = row["satellite"], row["beam"]
                other = reference.get((t, sv, beam))
                if other is None or sv in epoch:
                    raise ValueError("Need one simultaneous same-beam phase pair per satellite")
                user = check_phase(row, self.wavelength)
                ref = check_phase(other, self.wavelength)
                epoch[sv] = len(pairs), (beam, user["arc"], ref["arc"])
                pairs.append(i)
                base_rows.append(other)
                diff = user["cycles"] - ref["cycles"]
                weights = np.zeros(3*len(calibration))
                for site, sign in ((net.test, 1.), (base, -1.)):
                    correction = calibration.get((site, sv, beam))
                    if correction is None:
                        self.calibrated = False
                        continue
                    channel = self.corrections[site, sv, beam]
                    bias, sigma, column = correction
                    factors_t = [0., 0.]
                    if self.issue is None:
                        sample = channel["epochs"][k]
                        if sample["gps_ns"] != t:
                            raise ValueError("Mismatched thermal correction time")
                        bias, factors_t = sample["bias_cycles"], sample["fit_factors_cycles"]
                    diff -= sign*bias
                    start = 3*column
                    weights[start:start+3] = sign*self.wavelength*np.array([sigma, *factors_t])
                single.append(self.wavelength*diff)
                factors.append(weights)
                variance.append(user["sigma_m"]**2+ref["sigma_m"]**2)
            if not epoch:
                continue
            if self.pivot not in epoch or len(epoch) < 2:
                raise ValueError("Need pivot and another satellite for double differences")
            pivot_index, pivot_lock = epoch[self.pivot]
            for sv, (index, lock) in sorted(epoch.items()):
                if sv == self.pivot:
                    continue
                # Losing either endpoint, the pivot or an epoch starts a new integer.
                identity = lock, pivot_lock
                previous = last.get(sv)
                if previous is None or previous[:2] != (k-1, identity):
                    column = len(self.labels)
                    self.labels.append(dict(satellite=sv, start_gps_ns=t, count=0))
                else:
                    column = previous[2]
                self.labels[column]["count"] += 1
                last[sv] = k, identity, column
                differences.append((index, pivot_index, column))
        if not differences:
            raise ValueError("No usable double differences")
        self.output_checks = []
        self.startup_checks = []
        self.origin_checks = []
        self.reset_checks = []
        if self.calibrated:
            try:
                paired = base_rows+[net.held[i] for i in pairs]
                self.output_checks, history, channels = validate_output(
                    config, self.corrections, net.times, paired)
                if not all(r["passed"] for r in self.output_checks):
                    raise ValueError("Final receiver output disagrees with independent witness")
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                self.calibrated = False
                self.issue = "output check: "+str(exc)
        if self.calibrated:
            try:
                self.startup_checks = validate_startup(config, self.corrections, history, channels)
                if not all(r["passed"] for r in self.startup_checks):
                    raise ValueError("Independent cycle counter or integer grid mismatch")
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                self.calibrated = False
                self.issue = "startup check: "+str(exc)
        if self.calibrated:
            try:
                self.origin_checks = check_origins(config, self.corrections, history, self.startup_checks)
                if not self.origin_checks or not all(r["passed"] for r in self.origin_checks):
                    raise ValueError("Signed receiver-pair origin mismatch")
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                self.calibrated = False
                self.issue = "origin check: "+str(exc)
        if self.calibrated:
            try:
                self.reset_checks = check_reset(config, history)
                if not all(c["passed"] for c in self.reset_checks):
                    raise ValueError("First witness register disagrees with reset command")
                self.history = history
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                self.calibrated = False
                self.issue = "reset check: "+str(exc)
        self.pairs = np.array(pairs)
        self.dd = np.zeros((len(differences), len(pairs)))
        self.design = np.zeros((len(differences), len(self.labels)))
        for i, (sat, pivot, column) in enumerate(differences):
            self.dd[i, sat], self.dd[i, pivot] = 1., -1.
            self.design[i, column] = self.wavelength
        self.observed = self.dd @ single
        # The repeated pivot contributes covariance to every same-epoch pair.
        self.noise = (self.dd * variance) @ self.dd.T
        shared = self.dd @ np.array(factors)
        self.noise += shared @ shared.T
        sites = np.broadcast_to(net.refs[base], (len(pairs), 3))
        self.base_rows = base_rows
        self.base_p, _, self.base_h, _ = net.predict(base_rows, sites, state, paths)

    def linearize(self, x, p, hp):
        prediction = self.dd @ (p[self.pairs]-self.base_p) + self.design @ x
        geometry = self.dd @ hp[self.pairs, -3:]
        network = self.dd @ (hp[self.pairs, :-3]-self.base_h[:, :-3])
        return self.observed-prediction, geometry, network


def continuity(rows, modeled, times, wavelength):
    """Unwrapped witness increments before station or pivot differencing."""
    epochs = {t: {} for t in times}
    for r, prediction in zip(rows, modeled, strict=True):
        phase = r["phase"]
        w = phase["witness"]
        key = r["satellite"], r["beam"], phase["arc"], w["arc"]
        epoch = epochs[r["gps_ns"]]
        if key in epoch:
            raise ValueError("Duplicate continuity channel")
        epoch[key] = w["cycles"]-prediction/wavelength
    checks = []
    for a, b in zip(times, times[1:]):
        first, second = epochs[a], epochs[b]
        keys = sorted(first.keys() & second.keys())
        check = dict(station=rows[0]["station"], start_gps_ns=a, end_gps_ns=b,
                     common=len(keys), passed=False, jumps=[])
        checks.append(check)
        if len({k[0] for k in keys}) < 4:
            check["reason"] = "insufficient continuous satellites"
            continue
        change = np.array([second[k]-first[k] for k in keys])
        if not np.isfinite(change).all():
            raise ValueError("Nonfinite witness change")
        change -= np.median(change)
        check["max_abs_cycles"] = float(max(abs(change)))
        for k, value in zip(keys, change, strict=True):
            if abs(value) >= .5:
                check["jumps"].append(dict(satellite=k[0], beam=k[1], delta_cycles=float(value)))
        check["passed"] = not check["jumps"]
    return checks


def reset_bridge(user, rows, modeled, xyz):
    """Check the path from the first latch through all history to the first live epoch."""
    net, carrier = user.net, user.carrier
    site = rows[0]["station"]
    indices = [i for i, r in enumerate(rows) if r["gps_ns"] == net.times[0]]
    keys = [(site, rows[i]["satellite"], rows[i]["beam"]) for i in indices]
    if set(keys) != {k for k in carrier.history if k[0] == site} or len(keys) < 4:
        raise ValueError("Require a complete common first epoch")
    epochs = carrier.history[keys[0]][1]
    if epochs[0] <= net.origin or any(carrier.history[k][1] != epochs for k in keys):
        raise ValueError("Unmodeled or asynchronous startup history")
    samples = [dict(gps_ns=t, station=site, satellite=s, beam=b)
               for _, s, b in keys for t in epochs]
    prediction, _, _, _ = net.predict(samples, np.broadcast_to(xyz, (len(samples), 3)),
                                      user.state, user.paths)
    z = np.array([[m["reference_cycles"] for m in carrier.history[k][0]["samples"]] for k in keys])
    residual = z-prediction.reshape(z.shape)/carrier.wavelength
    first = [rows[i]["phase"]["witness"]["cycles"]-modeled[i]/carrier.wavelength for i in indices]
    # Reference every sample to reset so a sub-threshold ramp cannot accumulate
    # unnoticed. Remove station-common phase independently at each timestamp.
    delta = np.column_stack((residual[:, 1:], first))-residual[:, :1]
    delta -= np.median(delta, axis=0)
    if not np.isfinite(delta).all():
        raise ValueError("Invalid reset residual")
    stamps = epochs[1:]+[net.times[0]]
    checks = []
    for k, values in zip(keys, delta, strict=True):
        peak = int(np.argmax(abs(values)))
        checks.append(dict(station=site, satellite=k[1], beam=k[2], samples=len(stamps),
                           peak_gps_ns=stamps[peak], signed_peak_cycles=float(values[peak]),
                           passed=bool(abs(values[peak]) < .5)))
    return checks


def witness_checks(user, xyz, report):
    """Use the float state and code-calibrated transmitter predictions only as a veto."""
    phase = user.carrier
    held = [user.rows[i] for i in phase.pairs]
    sites = np.broadcast_to(xyz, (len(held), 3))
    p, _, _, _ = user.net.predict(held, sites, user.state, user.paths)
    try:
        report["reset_bridge"] = (
            reset_bridge(user, phase.base_rows, phase.base_p, user.net.refs[phase.base_rows[0]["station"]])
            + reset_bridge(user, held, p, xyz))
        if not all(c["passed"] for c in report["reset_bridge"]):
            raise ValueError("Witness moved by half a cycle since reset")
    except ValueError as exc:
        phase.calibrated = False
        phase.issue = "reset bridge: "+str(exc)
        report.update(calibration_complete=False, calibration_issue=phase.issue)
    return (continuity(phase.base_rows, phase.base_p, user.net.times, phase.wavelength)
            + continuity(held, p, user.net.times, phase.wavelength))


def consistent(info):
    return info["dof"] > 0 and info["chi2"] <= chi2.ppf(.999, info["dof"])


def attempt_fix(user, estimate, report):
    """Only accept a complete, calibrated and validated integer set."""
    x, cov, _ = estimate
    phase = user.carrier
    if not phase.calibrated:
        report["reason"] = phase.issue or "missing or unconfirmed phase calibration"
        return estimate
    if any(label["count"] < 2 for label in phase.labels):
        report["reason"] = "insufficient repeated phase observations"
        return estimate
    try:
        search = candidates(x[user.free:], cov[user.free:, user.free:])
        best, second = search["distances"]
        report.update(search)
        report["ratio"] = second/best if best > 0 else None
        if search["bootstrap_success"] < .999:
            report["reason"] = "low bootstrap probability"
        elif second <= 3*best:
            report["reason"] = "ambiguous integer ratio"
        elif best > chi2.ppf(.999, len(phase.labels)):
            report["reason"] = "inconsistent integer residual"
        else:
            fixed = search["candidates"][0]
            final = user.estimate(fixed=np.asarray(fixed), start=x[:user.free])
            if consistent(final[2]):
                report.update(status="fixed", fixed_cycles=fixed)
                return final
            report["reason"] = "fixed residual rejected"
    except (ValueError, np.linalg.LinAlgError) as exc:
        report["reason"] = str(exc)
    return estimate
