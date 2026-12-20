"""Local solution separation for persistent faults. No truth or safety certification."""
import numpy as np
from scipy.linalg import solve_triangular
from scipy.stats import chi2, norm

LIMIT_M = .01
MAX_BIAS_M = .10
ALPHA = .001


def signatures(user, g, fixed):
    """Measurement changes per metre, or per cycle for discrete alternatives."""
    rows = user.rows
    phase = user.carrier
    for satellite in sorted({r["satellite"] for r in rows}):
        v = np.zeros(len(g))
        v[:len(rows)] = [r["satellite"] == satellite for r in rows]
        yield "code", satellite, v.copy()
        if phase is not None:
            v[-len(phase.dd):] = phase.dd @ v[phase.pairs]
            yield "code_phase", satellite, v
    if user.net.radial:
        satellites, gains = user.net.radial.response(user.paths, user.cov)
        for satellite, gain in zip(satellites, gains.T, strict=True):
            yield "radius", satellite, -g @ gain
    if user.net.transfer:
        for kind, key, gain in user.net.transfer.response(user.cov):
            yield "clock_"+kind, key, -g @ gain
    if fixed:
        for i, column in enumerate(phase.design.T):
            v = np.zeros(len(g))
            v[-len(column):] = column
            yield "integer", str(i), v
        # One persistent pivot error moves every simultaneous DD together.
        v = np.zeros(len(g))
        v[-len(phase.dd):] = -phase.wavelength
        yield "integer", "pivot", v


def profile(design, residual, covariance, faults):
    """Profile the free state out of every hypothesis with the same GLS weights."""
    labels, keys, columns = zip(*faults)
    root = np.linalg.cholesky(covariance)
    whitened = solve_triangular(root, np.column_stack((design, residual, *columns)), lower=True)
    n = design.shape[1]
    a, rhs = whitened[:, :n], whitened[:, n:]
    gain, _, rank, _ = np.linalg.lstsq(a, rhs, rcond=1.e-10)
    if rank < n:
        raise ValueError("Rank deficient integrity model")
    projected = rhs-a@gain
    threshold = float(norm.isf(ALPHA/(2*len(labels))))
    responses = []
    for i, (kind, key) in enumerate(zip(labels, keys, strict=True), 1):
        z = projected[:, i]
        sensitivity = float(np.linalg.norm(gain[:3, i]))
        scale = float(np.linalg.norm(z))
        visible = scale > 1.e-9*max(1., np.linalg.norm(rhs[:, i]))
        cross = float(z @ projected[:, 0])
        row = dict(kind=kind, key=key, position_gain_m=sensitivity, observable=bool(visible),
                   residual_gain=scale, z=cross/scale if visible else None)
        if kind == "integer":
            delta = scale**2-2*abs(cross)
            row.update(neighbor_delta_chi2=delta, plausible=not visible or delta <= threshold**2)
            amplitude = float(row["plausible"])
        else:
            amplitude = min(MAX_BIAS_M, (abs(cross)/scale+threshold)/scale) if visible else MAX_BIAS_M
        row["shift_m"] = sensitivity*amplitude
        responses.append(row)
    return responses, threshold


def local_tie(tie, station, epoch, devices):
    if not isinstance(tie, dict) or set(tie) != {
            "station", "gps_ns", "source_id", "antenna_minus_mark_ecef_m", "bound_3d_m"}:
        raise ValueError("Require only a local offset, uncertainty and identifiers")
    source = tie.get("source_id")
    bound = tie.get("bound_3d_m")
    offset = tie["antenna_minus_mark_ecef_m"]
    if (not isinstance(source, str) or not source.strip() or source in devices or source == station
            or tie.get("station") != station or type(tie.get("gps_ns")) is not int
            or tie["gps_ns"] != epoch or type(bound) not in (float, int)
            or not np.isfinite(bound) or bound <= 0 or not isinstance(offset, list) or len(offset) != 3
            or any(type(v) not in (int, float) or not np.isfinite(v) for v in offset)):
        raise ValueError("Require a station- and epoch-bound antenna tie with positive 3D bound")
    return np.asarray(offset), bound


def check_ties(ties, station, epoch, devices):
    if ties is None:
        return np.zeros(3), None, None
    if not isinstance(ties, list) or len(ties) not in (1, 2):
        raise ValueError("Supply one primary antenna tie and optionally a second check")
    offset, bound = local_tie(ties[0], station, epoch, devices)
    if len(ties) == 1:
        return offset, bound, None
    other, limit = local_tie(ties[1], station, epoch, set(devices) | {ties[0]["source_id"]})
    separation = float(np.linalg.norm(offset-other))
    return offset, bound, dict(separation_m=separation, limit_m=bound+limit, passed=separation <= bound+limit)


def monitor(user, estimate, report, residual_ok, tie):
    x, covariance, _ = estimate
    fixed = report["status"] == "fixed"
    r, h, g = user.linearize(np.r_[x, report["fixed_cycles"]] if fixed else x)
    responses, threshold = profile(h[:, :len(x)], r, user.uncertainty(g), signatures(user, g, fixed))
    worst = max(responses, key=lambda row: row["shift_m"])
    formal = float(np.sqrt(chi2.ppf(.95, 3)*np.linalg.eigvalsh(covariance[:3, :3])[-1]))
    bound_model = formal+worst["shift_m"]
    offset, bound, check = check_ties(tie, user.net.test, user.net.times[0], user.net.refs)
    alerts = []
    if not residual_ok:
        alerts.append("residual")
    if any(row["z"] is not None and abs(row["z"]) > threshold for row in responses):
        alerts.append("persistent_bias")
    if bound_model > LIMIT_M:
        alerts.append("position_envelope")
    conditional = not alerts
    if bound is None:
        alerts.append("unknown_reference_offset")
    elif conditional and bound_model+bound > LIMIT_M:
        alerts.append("reference_uncertainty")
    single_pass = not alerts
    if bound is not None and check is None:
        alerts.append("missing_reference_check")
    elif check is not None and not check["passed"]:
        alerts.append("reference_disagreement")
    risks = []
    if fixed:
        if any(r["kind"] == "integer" and r["plausible"] for r in responses):
            risks.append("plausible_neighbor")
        if not report.get("absolute_integer_origin_verified"):
            risks.append("unverified_absolute_origin")
    return dict(certified=False, physical_independence_verified=False,
                residual_passed=bool(residual_ok), conditional_pass=conditional,
                position_screen_passed=not alerts, position_alerts=alerts, integer_alerts=risks,
                fixed_screen_passed=fixed and not alerts and not risks,
                limit_m=LIMIT_M, assumed_single_bias_limit_m=MAX_BIAS_M,
                nominal_95_m=formal, conditional_envelope_m=bound_model,
                mark_envelope_m=None if bound is None else bound_model+bound,
                primary_pass=single_pass, antenna_tie=tie, tie_check=check,
                antenna_ecef_m=x[:3].tolist(), offset_m=offset.tolist(),
                max_shift_m=worst["shift_m"], z_threshold=threshold, responses=responses)
