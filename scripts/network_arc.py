"""Multi-site short-arc adjustment and held-out static positioning."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag

from arc_carrier import Carrier, attempt_fix, consistent, witness_checks

from arc_orbit import C, MODELS, ecef_state, geometry, propagate
from network_pnt import check_epoch, fit, validate, vector
from radial import Radial
from beam_transfer import Transfer


def beam(row):
    return row["satellite"], row["beam"]


def seconds(ns, origin):
    return (ns-origin)*1e-9


def blocks(keys, start, width):
    return {k: slice(start+i*width, start+(i+1)*width)
            for i, k in enumerate(sorted(keys))}


class Network:
    """Only reference code and optional external radii calibrate orbit and clocks."""

    def __init__(self, document):
        self.gravity_model = document.get("gravity_model", "j2")
        if self.gravity_model not in MODELS:
            raise ValueError("Unknown gravity model")
        epochs = document["epochs"]
        if len(epochs) < 3:
            raise ValueError("Need at least three epochs")
        first = epochs[0]
        self.anchor, self.test = first["anchor"], first["test_station"]
        self.refs = {k: vector(v) for k, v in first["references"].items()}
        self.origin = document["orbit_gps_ns"]
        self.times = [check_epoch(e) for e in epochs]
        if (type(self.origin) is not int or not 0 <= self.origin < self.times[0]
                or any(b <= a for a, b in zip(self.times, self.times[1:]))):
            raise ValueError("Require increasing GPS times after integer orbit epoch")
        self.end = seconds(self.times[-1], self.origin)
        if self.end > 300:
            raise ValueError("Split into short arcs of at most 300 s")
        self.cal, self.held = [], []
        for e in epochs:
            validate(e, require_tx=False)
            if any(e[k] != first[k] for k in ("anchor", "test_station", "references")):
                raise ValueError("Changing sites or clock anchor within a static arc")
            reference_beams = set()
            satellites = set()
            for row in e["observations"]:
                if "tx_ecef_m" in row:
                    raise ValueError("Use orbit0 only, not per-row satellite positions")
                if row["station"] == self.test:
                    self.held.append(row)
                    satellites.add(row["satellite"])
                else:
                    self.cal.append(row)
                    reference_beams.add(beam(row))
            if len(satellites) < 4:
                raise ValueError("Need four distinct test satellites at every epoch")
            if any(beam(r) not in reference_beams for r in e["observations"]):
                raise ValueError("No simultaneous reference for test beam")
        orbit = document["orbit0"]
        labels = {r["satellite"] for r in self.cal}
        if set(orbit) != labels:
            raise ValueError("Orbit inventory mismatch")
        self.orbits = blocks(labels, 0, 6)
        self.initial = {k: np.r_[vector(o["ecef_m"]), vector(o["velocity_mps"])]
                        for k, o in orbit.items()}
        keys = {beam(r) for r in self.cal}
        if any(len({r["gps_ns"] for r in self.cal if beam(r) == key}) < 2 for key in keys):
            raise ValueError("Each beam arc needs two or more reference epochs")
        self.beams = blocks(keys, 6*len(labels), 2)
        offset = 6*len(labels)+2*len(keys)
        self.clocks = {(t, s): offset+i for i, (t, s) in enumerate(
            (t, s) for t in self.times for s in sorted(set(self.refs)-{self.anchor}))}
        self.size = offset+len(self.clocks)
        self.radial = Radial(document["radial_observations"], self) if "radial_observations" in document else None
        self.transfer = Transfer(document["clock_transfer"], self) if "clock_transfer" in document else None

    def paths(self, x):
        return {k: propagate(self.initial[k]+x[v], self.end, self.gravity_model) for k, v in self.orbits.items()}

    def predict(self, rows, sites, state, paths):
        """Range and receding rate minus equivalent transmit clock and drift.

        Columns are reference state followed by three local ECEF derivatives.
        Station clocks are added in the respective observation models.
        """
        n = len(rows)
        p, q = np.empty(n), np.empty(n)
        hp = np.zeros((n, self.size+3))
        hq = np.zeros_like(hp)
        times = np.array([seconds(r["gps_ns"], self.origin) for r in rows])
        for sv, sl in self.orbits.items():
            ii = np.array([i for i, r in enumerate(rows) if r["satellite"] == sv], dtype=int)
            if len(ii) == 0:
                continue
            dist, rate, dr, dq = geometry(paths[sv], times[ii], sites[ii])
            for j, i in enumerate(ii):
                clock = self.beams[beam(rows[i])]
                offset, drift = state[clock]
                emitted = times[i]-dist[j]/C
                p[i] = dist[j]-offset-drift*emitted
                q[i] = rate[j]-drift*(1-rate[j]/C)
                for h, jac in ((hp, dr), (hq, dq)):
                    h[i, sl] = (1+drift/C)*jac[j, :6]
                    h[i, -3:] = (1+drift/C)*jac[j, 6:]
                hp[i, clock] = [-1., -emitted]
                hq[i, clock] = [0., -(1-rate[j]/C)]
        return p, q, hp, hq

    def calibrate(self):
        sites = np.array([self.refs[r["station"]] for r in self.cal])
        measurements = np.array([r["corrected_range_m"] for r in self.cal])
        sigma = np.array([r["sigma_m"] for r in self.cal])
        if self.radial:
            sigma = np.r_[sigma, np.ones(len(self.radial.rows))]

        def model(x):
            paths = self.paths(x)
            p, _, hp, _ = self.predict(self.cal, sites, x, paths)
            for i, r in enumerate(self.cal):
                if r["station"] != self.anchor:
                    idx = self.clocks[r["gps_ns"], r["station"]]
                    p[i] += x[idx]
                    hp[i, idx] = 1.
            if self.radial:
                y, h = self.radial.linearize(paths)
                return np.r_[measurements-p, y], np.vstack([hp[:, :self.size], h])
            return measurements-p, hp[:, :self.size]

        x, cov, info = fit(np.zeros(self.size), model, sigma)
        if self.transfer:
            tie = self.transfer
            comparison = tie.compare(x, cov)
            if not consistent(info) or not comparison["passed"]:
                raise ValueError("Ground-only and independent frame clocks disagree")

            def coupled(state):
                residual, design = model(state)
                return np.r_[residual, tie.z-tie.design@state], np.vstack((design, tie.design))

            x, cov, info = fit(x, coupled, np.r_[sigma, np.ones(len(tie.z))])
            if not consistent(info):
                raise ValueError("Rejected joint orbit and frame-clock residual")
            info["clock_transfer"] = comparison
        paths = self.paths(x)
        if self.radial:
            info["radial"] = self.radial.report(paths, cov, self)
            if not consistent(info):
                raise ValueError("Inconsistent reference and external radius adjustment")
        return x, cov, info, paths

    def products(self, x, cov, paths):
        records = []
        for t in self.times:
            dt = seconds(t, self.origin)
            orbit, clocks, transitions = {}, [], {}
            for sv, sl in self.orbits.items():
                y, transition = ecef_state(paths[sv], dt)
                transitions[sv] = transition
                uncertainty = transition @ cov[sl, sl] @ transition.T
                orbit[sv] = dict(ecef_m=y[:3].tolist(), velocity_mps=y[3:].tolist(),
                                 covariance=uncertainty.tolist())
            for (sv, name), sl in self.beams.items():
                if not any(r["gps_ns"] == t and beam(r) == (sv, name) for r in self.cal):
                    continue
                h = np.array([1., dt])
                details = {}
                if self.transfer:
                    point = np.asarray(orbit[sv]["ecef_m"])
                    unit = point/np.linalg.norm(point)
                    radial_variance = unit @ np.asarray(orbit[sv]["covariance"])[:3, :3] @ unit
                    cross = unit @ transitions[sv][:3] @ cov[self.orbits[sv], sl] @ h
                    details.update(radial_clock_correlation=float(cross/np.sqrt(radial_variance*(h @ cov[sl, sl] @ h))))
                clocks.append(dict(satellite=sv, beam=name, clock_m=float(h @ x[sl]),
                                   drift_mps=float(x[sl][1]),
                                   sigma_m=float(np.sqrt(h @ cov[sl, sl] @ h)), **details))
            records.append(dict(gps_ns=t, orbits=orbit, beams=clocks,
                                receiver_clock_m={s: 0. if s == self.anchor else
                                                  float(x[self.clocks[t, s]]) for s in self.refs}))
        return records


class User:
    """Static station with independent local clock and range-rate bias per epoch."""

    def __init__(self, net, calibration, carrier=None):
        self.net = net
        self.state, self.cov, self.info, self.paths = calibration
        self.rows = net.held
        rates = []
        for i, r in enumerate(self.rows):
            if "range_rate_mps" in r or "rate_sigma_mps" in r:
                if (not np.isfinite(r.get("range_rate_mps", np.nan))
                        or not np.isfinite(r.get("rate_sigma_mps", np.nan))
                        or r["rate_sigma_mps"] <= 0):
                    raise ValueError("Invalid range rate or sigma")
                rates.append(i)
        self.rates = np.array(rates, dtype=int)
        epochs = sorted({self.rows[i]["gps_ns"] for i in rates})
        self.clock = {t: 3+i for i, t in enumerate(net.times)}
        self.drift = {t: 3+len(net.times)+i for i, t in enumerate(epochs)}
        self.size = 3+len(net.times)+len(epochs)
        self.observed = np.array([r["corrected_range_m"] for r in self.rows]
                                 + [self.rows[i]["range_rate_mps"] for i in rates])
        self.noise = np.diag([r["sigma_m"]**2 for r in self.rows]
                             + [self.rows[i]["rate_sigma_mps"]**2 for i in rates])
        self.free = self.size
        self.carrier = None
        if carrier is not None:
            self.carrier = Carrier(carrier, net, self.state, self.paths)
            self.noise = block_diag(self.noise, self.carrier.noise)
            self.size += len(self.carrier.labels)

    def initial(self):
        return np.r_[np.mean(list(self.net.refs.values()), axis=0), np.zeros(self.size-3)]

    def linearize(self, x):
        positions = np.broadcast_to(x[:3], (len(self.rows), 3))
        p, q, hp, hq = self.net.predict(self.rows, positions, self.state, self.paths)
        prediction = np.r_[p, q[self.rates]]
        h = np.vstack((hp, hq[self.rates]))
        local = np.zeros((len(h), self.size))
        local[:, :3] = h[:, -3:]
        for i, row in enumerate(self.rows):
            local[i, self.clock[row["gps_ns"]]] = 1.
        for i, j in enumerate(self.rates, start=len(p)):
            local[i, self.drift[self.rows[j]["gps_ns"]]] = 1.
        prediction += local[:, 3:] @ x[3:]
        residual, network = self.observed-prediction, h[:, :-3]
        if self.carrier is not None:
            dd, geometry, projected = self.carrier.linearize(x[self.free:], p, hp)
            columns = np.zeros((len(dd), self.size))
            columns[:, :3] = geometry
            columns[:, self.free:] = self.carrier.design
            residual = np.r_[residual, dd]
            local = np.vstack((local, columns))
            network = np.vstack((network, projected))
        return residual, local, network

    def uncertainty(self, g):
        # Same orbit/clock solution drives every user channel and every epoch.
        r = self.noise + g @ self.cov @ g.T
        return (r+r.T)*.5

    def estimate(self, *, ouca=True, fixed=None, start=None):
        def system(x):
            return self.linearize(x if fixed is None else np.r_[x, fixed])

        def model(x):
            residual, h, _ = system(x)
            return residual, h[:, :len(x)]

        x, cov, info = fit(self.initial() if start is None else start, model, self.noise)
        if not ouca:
            return x, cov, info
        for _ in range(8):
            _, _, g = system(x)
            updated, cov, info = fit(x, model, self.uncertainty(g))
            if np.linalg.norm(updated-x, np.inf) < 1e-5:
                return updated, cov, info
            x = updated
        raise ValueError("User covariance iteration did not converge")


def position(net, calibration, carrier=None, *, ouca=True, fix=False, integrity=False, antenna_tie=None):
    if integrity and not ouca:
        raise ValueError("Integrity requires full covariance")
    if antenna_tie is not None and not integrity:
        raise ValueError("Antenna tie requires integrity mode")
    if fix and (carrier is None or not ouca):
        raise ValueError("Integer fixing requires carrier configuration and full covariance")
    user = User(net, calibration, carrier)
    estimate = user.estimate(ouca=ouca)
    report = dict(status="code_only")
    if user.carrier is not None:
        x, cov, info = estimate
        report = dict(status="float", pivot=user.carrier.pivot, base=carrier["base"],
                      calibration_complete=user.carrier.calibrated,
                      calibration_issue=user.carrier.issue,
                      output_checks=user.carrier.output_checks,
                      startup_checks=user.carrier.startup_checks,
                      origin_checks=user.carrier.origin_checks,
                      reset_checks=user.carrier.reset_checks, reset_bridge=[],
                      continuity_checks=[], absolute_integer_origin_verified=False,
                      integer_datum="receiver-reported double differences within each arc",
                      channel_biases=list(user.carrier.corrections.values()),
                      fix_requested=fix, wavelength_m=user.carrier.wavelength,
                      arcs=user.carrier.labels, float_cycles=x[user.free:].tolist(),
                      float_sigma_cycles=np.sqrt(np.diag(cov)[user.free:]).tolist(),
                      float_test_ecef_m=x[:3].tolist(), float_fit=info)
        if user.carrier.calibrated:
            report["continuity_checks"] = witness_checks(user, x[:3], report)
        if not consistent(user.info) or not consistent(info):
            report.update(status="code_only", reason="reference or float residual rejected")
            estimate = User(net, calibration).estimate(ouca=ouca)
        elif any(not c["passed"] for c in report["continuity_checks"]):
            report.update(status="code_only", reason="witness continuity rejected")
            estimate = User(net, calibration).estimate(ouca=ouca)
        elif fix:
            estimate = attempt_fix(user, estimate, report)
    x, cov, info = estimate
    extra = {}
    point = x[:3]
    if integrity:
        from position_integrity import monitor
        active = User(net, calibration) if report["status"] == "code_only" and user.carrier else user
        valid = consistent(user.info) and consistent(info)
        diag = monitor(active, estimate, report, valid, antenna_tie)
        extra["integrity"] = diag
        point = point-diag["offset_m"]
    return dict(station=net.test, anchor=net.anchor, ouca=ouca, carrier=report, **extra,
                gravity_model=net.gravity_model,
                test_ecef_m=point.tolist(), covariance_m2=cov[:3, :3].tolist(),
                formal_3d_rms_m=float(np.sqrt(np.trace(cov[:3, :3]))),
                clock_m=[float(x[user.clock[t]]) for t in net.times],
                drift_mps=[float(x[user.drift[t]]) if t in user.drift else None for t in net.times],
                calibration=user.info, test_fit=info,
                products=net.products(user.state, user.cov, user.paths))


def solve(document, *, ouca=True, fix=False, integrity=False):
    net = Network(document)
    if document.get("carrier") is None and any("phase" in r for r in net.held):
        raise ValueError("Phase observations require a carrier configuration")
    return position(net, net.calibrate(), document.get("carrier"), ouca=ouca, fix=fix,
                    integrity=integrity, antenna_tie=document.get("antenna_tie"))


def score(result, truth):
    """Compare with an independent static site. Optional product checks are all-or-none."""
    if result["station"] != truth["station"] or check_epoch(truth) != result["products"][0]["gps_ns"]:
        raise ValueError("Truth station or first epoch mismatch")
    error = vector(result["test_ecef_m"])-vector(truth["ecef_m"])
    metrics = dict(error_3d_m=float(np.linalg.norm(error)))
    carrier = result.get("carrier", {})
    if carrier.get("status") == "fixed" and "phase_dd" in truth:
        expected = truth["phase_dd"]
        epochs = [r["gps_ns"] for r in result["products"]]
        if (any(expected[k] != carrier[k] for k in ("base", "pivot"))
                or [check_epoch(e) for e in expected["epochs"]] != epochs):
            raise ValueError("Truth phase datum or epoch mismatch")
        mismatches = 0
        for label, fixed in zip(carrier["arcs"], carrier["fixed_cycles"], strict=True):
            start = epochs.index(label["start_gps_ns"])
            reference = [e["cycles"][label["satellite"]]
                         for e in expected["epochs"][start:start+label["count"]]]
            if not all(type(n) is int for n in reference):
                raise ValueError("Require integer ambiguity truth")
            mismatches += int(any(n != fixed for n in reference))
        metrics["wrong_integer_arcs"] = mismatches
    if "products" in truth:
        if truth.get("anchor") != result["anchor"]:
            raise ValueError("Truth clock datum mismatch")
        expected = truth["products"]
        if [check_epoch(r) for r in expected] != [p["gps_ns"] for p in result["products"]]:
            raise ValueError("Truth product epoch mismatch")
        orbit_errors, velocity_errors, clock_errors = [], [], []
        for p, t in zip(result["products"], expected):
            if p["orbits"].keys() != t["orbits"].keys():
                raise ValueError("Truth satellite mismatch")
            for sv, sat in p["orbits"].items():
                for field, dest in (("ecef_m", orbit_errors), ("velocity_mps", velocity_errors)):
                    dest.append(np.linalg.norm(vector(sat[field])-vector(t["orbits"][sv][field])))
            clocks = {beam(b): b["clock_m"] for b in t["beams"]}
            if (len(clocks) != len(t["beams"]) or set(clocks) != {beam(b) for b in p["beams"]}
                    or not np.isfinite(list(clocks.values())).all()):
                raise ValueError("Truth beam mismatch")
            clock_errors.extend(b["clock_m"]-clocks[beam(b)] for b in p["beams"])
        metrics.update(orbit_3d_rms_m=rms(orbit_errors), velocity_3d_rms_mps=rms(velocity_errors),
                       beam_rms_m=rms(clock_errors))
    return metrics


def rms(errors):
    return float(np.sqrt(np.mean(np.square(errors)))) if errors else None


def batch(documents, truth_path=None, **options):
    results = {}
    for arc in documents:
        if not arc["epochs"]:
            raise ValueError("Empty observation arc")
        first = arc["epochs"][0]
        key = check_epoch(first), first["test_station"]
        if key in results:
            raise ValueError("Repeated arc key")
        try:
            results[key] = solve(arc, **options)
        except (ValueError, np.linalg.LinAlgError) as exc:
            results[key] = dict(station=key[1], failure=str(exc))
        results[key]["gps_ns"] = key[0]
    if not results:
        raise ValueError("No observation arcs")
    summary = dict(attempts=len(results), solved=sum("failure" not in r for r in results.values()))
    summary["fixed"] = sum(r.get("carrier", {}).get("status") == "fixed" for r in results.values())
    if options.get("integrity"):
        screened = [r for r in results.values() if "integrity" in r]
        for field in ("residual_passed", "conditional_pass", "position_screen_passed", "fixed_screen_passed"):
            summary[field] = sum(r["integrity"][field] for r in screened)
    if truth_path is not None:
        # All solutions and all failure flags have been frozen at this point.
        truth = json.loads(truth_path.read_bytes())
        keyed = {(check_epoch(t), t["station"]): t for t in truth}
        if len(keyed) != len(truth) or keyed.keys() != results.keys():
            raise ValueError("Need exactly one truth record for every attempted arc")
        errors = []
        for key, result in results.items():
            vector(keyed[key]["ecef_m"])
            if "failure" not in result:
                result["score"] = score(result, keyed[key])
                errors.append(result["score"]["error_3d_m"])
        checked = [r["score"]["wrong_integer_arcs"] for r in results.values()
                   if "wrong_integer_arcs" in r.get("score", {})]
        summary.update(fixed_checked=len(checked),
                       false_fixes=sum(n > 0 for n in checked) if checked else None)
        hits = sum(e <= .01 for e in errors)
        summary.update(within_1cm=hits, fraction_all=hits/len(results), rms_3d_m=rms(errors),
                       p95_3d_m=float(np.percentile(errors, 95)) if errors else None)
        if options.get("integrity"):
            for field in ("residual_passed", "conditional_pass", "position_screen_passed"):
                summary[field+"_over_cm"] = sum(r["integrity"][field] and r["score"]["error_3d_m"] > .01
                                                for r in screened)
            accepted = [r["score"]["wrong_integer_arcs"] for r in screened
                        if r["integrity"]["fixed_screen_passed"] and "wrong_integer_arcs" in r["score"]]
            summary.update(screened_fixed_checked=len(accepted),
                           screened_false_fixes=sum(n > 0 for n in accepted) if accepted else None)
    return dict(summary=summary, arcs=list(results.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--observations", type=Path, required=True)
    cli.add_argument("--truth", type=Path)
    cli.add_argument("--instrument-only", action="store_true", help="omit OUCA for comparison")
    cli.add_argument("--fix", action="store_true", help="attempt validated carrier integer fixing")
    cli.add_argument("--integrity", action="store_true", help="profile persistent faults and antenna tie")
    args = cli.parse_args()
    if (args.fix or args.integrity) and args.instrument_only:
        cli.error("--fix and --integrity require full covariance")
    output = batch(json.loads(args.observations.read_bytes()), args.truth,
                   ouca=not args.instrument_only, fix=args.fix, integrity=args.integrity)
    print(json.dumps(output, allow_nan=False, indent=2))
