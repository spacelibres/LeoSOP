"""Compare short-arc dynamics with later messages, never with receiver truth."""
import numpy as np

from arc_orbit import MODELS, ecef_state, propagate
from qin_timing import unique


def statistics(norms):
    return dict(count=len(norms), rms=round(float(np.sqrt(np.mean(norms**2))), 9),
                p95=round(float(np.percentile(norms, 95)), 9),
                maximum=round(float(np.max(norms)), 9), last=round(float(norms[-1]), 9))


def forward(reference, sources, *, model="j2"):
    rows = [*reference, *(r for trace in sources.values() for r in trace)]
    for row in rows:
        state = row.get("state")
        if state is not None and (
                type(state["gps_second"]) is not int or type(state["gps_nano"]) is not int
                or state["gps_second"] < 0):
            raise ValueError("Need integer GPS time")
    originals = unique(reference)
    all_states = unique(rows)
    if len(originals) < 2 or len({sv for sv, _ in all_states}) != 1:
        raise ValueError("Need distinct broadcast states of a single satellite")
    first, *held = sorted(originals)
    additional = sorted(all_states.keys()-originals.keys())
    if any(not first < key <= held[-1] for key in additional):
        raise ValueError("IQ states outside forward validation interval")
    span = (held[-1][1]-first[1])*1e-9
    if span > 300:
        raise ValueError("Exceeds short-arc interval")
    # No fitting, interpolation between broadcasts or state resets.
    trajectory = propagate(np.array(originals[first]), span, model)

    def check(keys):
        dt = np.array([(key[1]-first[1])*1e-9 for key in keys])
        y = np.array([ecef_state(trajectory, t)[0] for t in dt])
        residuals = y-np.array([all_states[k] for k in keys])
        distance = np.linalg.norm(residuals[:, :3], axis=1)
        velocity = np.linalg.norm(residuals[:, 3:], axis=1)
        bins = {}
        for low, high in ((0, 1), (1, 2), (2, 4), (4, 8), (8, 300)):
            use = (dt > low) & (dt <= high)
            if use.any():
                bins[f"({low},{high}]"] = statistics(distance[use])
        return dict(position_m=statistics(distance), velocity_mps=statistics(velocity),
                    position_m_by_elapsed_seconds=bins)

    # A data-only consistency diagnostic independent of the chosen force model.
    times = np.array([k[1]-first[1] for k in (first, *held)], dtype=np.int64)
    state = np.array([originals[k] for k in (first, *held)])
    integral = np.diff(times)[:, None]*1e-9*(state[1:, 3:]+state[:-1, 3:])*.5
    closure = np.diff(state[:, :3], axis=0)-integral
    return dict(source="Qin et al., doi:10.1038/s44459-026-00075-6",
                same_source_only=True, receiver_fix=None, independent_orbit_truth=False,
                satellite=first[0], initial_gps_ns=first[1], span_s=round(span, 9),
                distinct_reference_states=len(originals), withheld=check(held),
                additional_iq=check(additional) if additional else None,
                step_closure_m=statistics(np.linalg.norm(closure, axis=1)),
                total_closure_m=round(float(np.linalg.norm(closure.sum(axis=0))), 9))


def compare(reference, sources):
    """Keep the seed, arc limits, all time tags and both holdouts paired."""
    diagnostics = {model: forward(reference, sources, model=model) for model in MODELS}
    shared = ("source", "satellite", "same_source_only", "independent_orbit_truth",
              "receiver_fix", "initial_gps_ns", "span_s", "distinct_reference_states",
              "step_closure_m", "total_closure_m")
    report = {k: diagnostics["j2"][k] for k in shared}
    report["input_frames"] = len(reference)
    report["models"] = {model: {k: d[k] for k in ("withheld", "additional_iq")}
                        for model, d in diagnostics.items()}
    return report
