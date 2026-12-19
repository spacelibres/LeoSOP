"""Forward evaluation of frame timing and held-out broadcast state consistency.

The slot number is assigned from a *detected* arrival relative to a fixed origin.
This measures local timing error, not detection yield or absolute pseudorange.
"""
from bisect import bisect_left

import numpy as np


def phase(elapsed):
    slot = np.rint(elapsed*750.)/750.
    return slot, (elapsed-slot)*1e9


def selected(residual_ns):
    # A fixed quarter-cycle guard shared by every model and every time block.
    return abs(residual_ns) < 1e9/(4*750)


def train(elapsed, block):
    # The full time series may be supplied. Only read the preceding second.
    t = elapsed[(elapsed >= block) & (elapsed < block+1)]
    slot, offset = phase(t)
    use = selected(offset)
    if len(np.unique(slot[use])) < 3:
        raise ValueError("Insufficient earlier slots for quadratic timing")
    return {arm: np.polyfit(slot[use]-block, offset[use], deg) for deg, arm in
            enumerate(("constant", "linear", "quadratic"))}


def stats(errors, use):
    def rms(x):
        return round(float(np.mean(x**2)**.5), 4)
    return dict(all_rms_ns=rms(errors), retained_rms_ns=rms(errors[use]),
                retained_p95_abs_ns=round(float(np.percentile(abs(errors[use]), 95)), 4))


def forward(toa, iq_times=None):
    t = np.asarray(toa, dtype=float)
    if (t.ndim != 1 or not np.isfinite(t).all() or len(t) < 4 or np.any(np.diff(t) <= 0)
            or t[-1]-t[0] < 1.):
        raise ValueError("Need increasing arrival times spanning at least one second")
    elapsed = t-t[0]
    slot, offset = phase(elapsed)
    use = selected(offset)
    test = elapsed >= 1.
    if not (use & test).any():
        raise ValueError("No retained test frames")
    scores = {arm: np.full(len(t), np.nan) for arm in ("constant", "linear", "quadratic")}
    folds = []
    for block in range(int(elapsed[-1])):
        coef = train(elapsed, block)
        held = (elapsed >= block+1) & (elapsed < block+2)
        folds.append(dict(train_second=block, tested=int(held.sum()), retained=int(sum(held & use))))
        for arm, model in coef.items():
            scores[arm][held] = np.polyval(model, slot[held]-block)-offset[held]
    report = dict(frames=len(t), warmup=int(sum(~test)), tested=int(sum(test)),
                  retained=int(sum(use & test)), folds=folds)
    for arm, errors in scores.items():
        report[arm] = stats(errors[test], use[test])
    if iq_times is not None:
        relative = np.asarray(iq_times)-t[0]
        if not len(relative) or not np.all((relative >= 1.) & (relative < 2.)):
            raise ValueError("IQ slice must fall within the first held-out second")
        slot, offset = phase(relative)
        iq = dict(accepted=len(slot), retained=int(sum(selected(offset))))
        for arm, model in train(elapsed, 0).items():
            iq[arm] = stats(np.polyval(model, slot)-offset, selected(offset))
        report["iq_slice"] = iq
    return report


def unique(rows):
    out = {}
    for r in rows:
        s = r.get("state")
        if s is None:
            continue
        if not 0 <= s["gps_nano"] < 10**9:
            raise ValueError("Invalid state time")
        epoch = (s["satellite_id"], s["gps_second"]*10**9+s["gps_nano"])
        state = tuple(s["ecef_m"])+tuple(s["velocity_mps"])
        if len(state) != 6 or not np.isfinite(state).all() or out.setdefault(epoch, state) != state:
            raise ValueError("Conflicting or invalid broadcast state")
    return out


def holdout(reference, sources):
    """Use only original neighbours for both IQ sources, including overlapping slices."""
    ref = unique(reference)
    combined = unique([*reference, *(row for rows in sources.values() for row in rows)])
    if len({s for s, _ in combined}) != 1:
        raise ValueError("Require exactly one common satellite")
    times = sorted(k[1] for k in ref)
    summary = {}
    for name, rows in sources.items():
        keys = unique(rows).keys()
        summary[name] = dict(unique=len(keys), shared_with_reference=len(keys & ref.keys()),
                             absent_from_reference=len(keys - ref.keys()))
    errors, gaps = [], []
    for sat, stamp in sorted(combined.keys() - ref.keys()):
        i = bisect_left(times, stamp)
        if not 0 < i < len(times) or times[i]-times[i-1] > 10**9:
            raise ValueError("Unbracketed IQ state or long gap")
        a, b = times[i-1:i+1]
        left, right = np.array(ref[sat, a]), np.array(ref[sat, b])
        h, u = (b-a)*1e-9, (stamp-a)/(b-a)
        # Hermite interpolation of position, with ECEF velocities in metres/s.
        delta = right[:3]-left[:3]
        interp = (left[:3] + u*u*(3-2*u)*delta
                  + h*u*(1-u)*((1-u)*left[3:] - u*right[3:]))
        errors.append(1e3*np.linalg.norm(interp-combined[sat, stamp][:3]))
        gaps.append(h)
    if not errors:
        raise ValueError("No distinct held-out states")
    return dict(reference_epochs=len(ref), sources=summary, new_epochs=len(errors),
                total_epochs=len(combined), largest_reference_gap_ms=round(max(gaps)*1e3, 6),
                rms_3d_mm=round(float(np.mean(np.square(errors))**.5), 6),
                max_3d_mm=round(float(max(errors)), 6))
