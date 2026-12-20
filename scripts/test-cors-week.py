"""Offline checks of three-receiver carrier discontinuity isolation."""
import copy
import json
from pathlib import Path
import unittest

import numpy as np

from cors_observations import L1, L2, light_geometry, seconds
from cors_week import (BASE, CHECK, DAYS, TARGET, WINDOWS, annotate, challenge, detect,
                       experiment, links, score, split)

DOCS = Path(__file__).resolve().parents[1]/"docs"


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.times = np.repeat([0, 30, 60], 6)
        self.arcs = np.tile(np.arange(6), 3)
        self.groups = links(self.times, self.arcs)
        # Epoch receiver clock offsets are far larger than a cycle.
        self.res = self.times[:, None]*np.array([13., -7.])+self.arcs[:, None]*L1

    def test_single_station_reversal_and_unresolved(self):
        for site, change in ((TARGET, (1., 0.)), (CHECK, (0., -1.)), (BASE, (-1., -1.)),
                             ("unresolved", (-2., 2.))):
            r = self.res.copy()
            r[[7, 13]] += np.array(change)*.99*L1
            events, unknown, _ = detect(self.groups, r)
            self.assertEqual(events, {7: site})
            self.assertFalse(unknown)
        # The same simultaneous shift at target and check is indistinguishable
        # from the opposite shift at the base under the single-fault assumption.
        r = self.res.copy()
        r[[7, 13]] += L1
        self.assertEqual(detect(self.groups, r)[0], {7: BASE})
        r[1] += L1
        self.assertFalse(detect(self.groups, r)[0])

    def test_geometry_free_blind_spot_and_missing_l2(self):
        a, b = self.res.copy(), self.res.copy()
        a[[7, 13]] += 4*L1
        b[[7, 13]] += 3*L2
        events, _, triples = detect(self.groups, a)
        self.assertEqual(events, {7: BASE})
        def flag():
            return annotate(self.groups, a, b, events, triples, self.times, self.arcs)[0]
        f = flag()
        self.assertAlmostEqual(f["l2_centered_cycles"][0], 3.)
        self.assertLess(abs(f["geometry_free_steps_m"][0]), .05)
        b[7] = np.nan
        self.assertIsNone(flag()["l2_centered_cycles"])
        self.assertIsNone(flag()["geometry_free_steps_m"][0])

    def test_gaps_and_weak_overlap(self):
        self.assertEqual(seconds([25, 1, 6, 0, 1, 0], 25, 6), 60)
        with self.assertRaises(ValueError):
            seconds([25, 1, 6, 0, 1, 0], 25, 5)
        with self.assertRaises(ValueError):
            links([0, 60], [1, 1])
        groups = links([0, 0, 30, 30], [4, 9, 4, 9])
        events, unsupported, _ = detect(groups, self.res[:4])
        self.assertEqual(unsupported, [2, 3])
        self.assertFalse(events)
        self.assertEqual(split([4, 9, 4, 9, 4], {2}).tolist(), [0, 1, 2, 1, 2])
        with self.assertRaises(ValueError):
            challenge(self.arcs)

    def test_displaced_site_no_survey_truth_in_estimator(self):
        rng = np.random.default_rng(74)
        times = np.repeat(np.arange(20)*30, 7)
        labels = np.tile(np.arange(7), 20)
        base = np.array([6200000., 1000000., 0.])
        xyz = rng.normal(size=(len(times), 3))*2.e7
        reference, _ = light_geometry(xyz, base)

        def synthetic(point):
            ranges, _ = light_geometry(xyz, point)
            code = ranges-reference+np.sin(times)*600
            phase = code+labels*L1*173
            return times, labels, phase, reference, xyz, xyz, code, labels, phase

        truth = base+[3., 11., 20.]
        r = experiment(base, synthetic(truth), synthetic(base+[8., 19., 35.]))
        for key in ("original", "guarded", "guarded_step", "base_step", "check_step", "constant"):
            np.testing.assert_allclose(r["panels"][key]["ecef_m"], truth, rtol=0., atol=1.e-6)
        self.assertNotIn("error_3d_m", r["panels"]["guarded"])
        row = dict(r, target_antenna="antenna", day=2)
        a = score([copy.deepcopy(row)], {2: ("antenna", truth)})
        b = score([copy.deepcopy(row)], {2: ("antenna", truth+[1., 0., 0.])})
        self.assertEqual(a["panels"]["guarded"]["within_1cm"], 1)
        self.assertEqual(b["panels"]["guarded"]["within_1cm"], 0)
        self.assertEqual(a["windows"][0]["panels"]["guarded"]["ecef_m"],
                         b["windows"][0]["panels"]["guarded"]["ecef_m"])

    def test_archived_denominators(self):
        r = json.loads((DOCS/"cors-week-study.json").read_bytes())
        self.assertFalse(r["starlink"] or r["integer_fixing"])
        self.assertEqual([(x["day"], x["hour"]) for x in r["windows"]],
                         [(d, h) for d in DAYS for h in WINDOWS])
        solved = [x for x in r["windows"] if "failure" not in x]
        self.assertEqual((r["attempted"], len(solved), r["solved"]), (49, 48, 48))
        self.assertEqual(sum(len(w["original_flags"]) for w in solved), r["original_events"])
        self.assertEqual(r["correct_injected_site"], {k: 48 for k in (BASE, TARGET, CHECK)})
        for key, panel in r["panels"].items():
            self.assertEqual(panel["attempted"], 49)
            self.assertEqual(panel["within_1cm"], sum(w["panels"][key]["error_3d_m"] <= .01 for w in solved))


if __name__ == "__main__":
    unittest.main()
