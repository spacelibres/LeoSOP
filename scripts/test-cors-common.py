"""Clock, gap, and common-mode controls for station curvature tests."""
import json
from pathlib import Path
import unittest

import numpy as np

from cors_common import DAYS, REMOTE, SITES, jumps, reference_median, support


class CommonTests(unittest.TestCase):
    def setUp(self):
        self.t = np.repeat(np.arange(4)*30, 6)
        self.ids = np.tile(np.arange(6), 4)
        self.g = support(self.t, self.ids, 30)
        self.r = self.t[:, None]*np.array([1., 2., 3.])+self.ids[:, None]*.25
        self.hit = (self.ids == 1) & (self.t >= 60)

    def test_signed_and_constant_steps(self):
        for delta in (np.array([0., 1., 1.]), np.array([-1., -1., -1.])):
            hit = jumps(self.g, self.r+self.hit[:, None]*delta)
            self.assertEqual(hit, {13: {i: v for i, v in enumerate(delta) if v}})
        self.assertFalse(jumps(self.g, self.r+(self.ids[:, None] == 1)))
        self.assertFalse(jumps(self.g, self.r+(self.t[:, None] >= 60)*[12., 2., -17.]))

    def test_satellite_event_and_remote_support(self):
        changed = self.r+self.hit[:, None]
        remote = np.zeros(24)
        remote[7], remote[13] = 1., -1.
        self.assertFalse(jumps(self.g, changed, remote))
        remote[7] = np.nan
        self.assertEqual(jumps(self.g, changed, remote), jumps(self.g, changed))
        m = reference_median(np.array([[1., 99., 2., np.nan], [0., 1., np.nan, np.nan]]), 3)
        self.assertEqual(m[0], 2.)
        self.assertTrue(np.isnan(m[1]))

    def test_support(self):
        self.assertFalse(support(self.t+(self.t >= 60)*30, self.ids, 30))
        use = self.ids < 3
        self.assertFalse(support(self.t[use], self.ids[use], 30))
        with self.assertRaises(ValueError):
            support(np.zeros_like(self.t), self.ids, 30)
        with self.assertRaises(ValueError):
            jumps(self.g, self.r*np.nan)

    def test_results(self):
        self.assertFalse(set(REMOTE) & set(SITES))
        doc = json.loads((Path(__file__).resolve().parents[1]/"docs/cors-common-study.json").read_bytes())
        rows, stats = doc["windows"], doc["summary"]
        self.assertEqual(len({(r["day"], r["hour"]) for r in rows}), 7*len(DAYS))
        self.assertEqual(stats["solved"], len(rows))
        for scenario in ("original", "pair", "negative_pair", "all", "constant_pair"):
            a = [r["panels"][scenario]["error_3d_m"] for r in rows]
            self.assertAlmostEqual(np.sqrt(np.mean(np.square(a))), stats["panels"][scenario]["rms_m"])
        for row in rows:
            self.assertTrue(row["supported"])
            self.assertTrue(row["remote_at_boundary"])
            p = row["panels"]
            self.assertEqual(p["all"]["prior_at_boundary"], None)
            self.assertEqual(set(p["all"]["detected_at_boundary"]), set(SITES))
            self.assertFalse(p["constant_pair"]["detected_at_boundary"])
            self.assertEqual(set(p["pair"]["detected_at_boundary"]), set(SITES[1:]))
            self.assertEqual(set(p["negative_pair"]["detected_at_boundary"]), {SITES[0], SITES[2]})


if __name__ == "__main__":
    unittest.main()
