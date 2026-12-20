"""Fractional sensitivity on observed zero-baseline GPS L1 double differences."""
from statistics import median

import numpy as np

from startup_phase import GRID_LIMIT, grid_from_stats

SHIFTS = (0., .01, -.01, .05, -.05, .075, -.075, .10, -.10, .25, -.25,
          .50, -.50, .90, -.90, .95, -.95, .99, -.99, 1., -1.)
FLOORS = (0., .01, .02)


def panel(samples, systematic):
    # Add a constant to all training epochs. Only the mean moves. Centering
    # around the original nearest integer also preserves the rounding change.
    original = [grid_from_stats(x["offset_cycles"], x["sigma_cycles"], systematic)["passed"]
                for x in samples]
    rows = []
    for shift in SHIFTS:
        accepted = changed = survived = 0
        for clean, sample in zip(original, samples, strict=True):
            center = sample["offset_cycles"]+shift
            if grid_from_stats(center, sample["sigma_cycles"], systematic)["passed"]:
                accepted += 1
                changed += int(round(center) != 0)
                survived += int(clean)
        rows.append(dict(shift_cycles=shift, passed=accepted,
                         passed_with_changed_rounding=changed, passed_both=survived))
    return dict(systematic_floor_cycles=systematic, initial_passes=sum(original), cases=rows)


def grid_summary(blocks):
    samples = [b["startup"] for b in blocks if "startup" in b]
    offsets = [abs(x["offset_cycles"]) for x in samples]
    return dict(starlink=False, zero_baseline=True, receiver_counters=False,
                known_integers=False, integer_fixing=False, digital_injection=True,
                threshold_cycles=GRID_LIMIT, initial_epochs=30, attempted=len(blocks),
                usable=len(samples), excluded=len(blocks)-len(samples),
                abs_offset_median_cycles=median(offsets) if samples else None,
                abs_offset_p95_cycles=float(np.percentile(offsets, 95)) if samples else None,
                abs_offset_max_cycles=max(offsets, default=None),
                panels=[panel(samples, floor) for floor in FLOORS])
