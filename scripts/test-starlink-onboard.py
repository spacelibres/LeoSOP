"""Starlink onboard GPS selection, timing, position, physics and holdout tests."""
from copy import deepcopy
import json
import unittest

import numpy as np

from arc_orbit import ecef_state, propagate
from cors_observations import light_geometry
from field_controls import ROOT
from starlink_onboard import accepted, channels, compare, fit_code, gps_at, transfer


class OnboardTests(unittest.TestCase):
    def test_channel_identity_and_quality(self):
        row = {}
        for i in range(8):
            row[f"gps_l5_txid_{i}_1"] = str(max(1, i))
            row[f"gps_l5_channel_status_{i}_1"] = "7" if i != 4 else "3"
            row[f"gps_l5_pseudorange_{i}_1"] = "20000002" if i != 3 else ""
        self.assertEqual(set(channels(row, "l5")), {2, 5, 6, 7})
        row["gps_l5_pseudorange_6_1"] = "nan"
        with self.assertRaises(ValueError):
            channels(row, "l5")

    def test_missing_clock_and_midnight(self):
        grid = np.zeros((33, 288, 4))
        grid[:, :, 0] = np.arange(288)*900.-86400.
        grid[1, :, 3] = np.arange(288)*1.e-6
        grid[2, 95, 3] = np.nan
        p, clk = gps_at(grid, np.array([1, 1, 2]), np.array([450., 86410., 5.]))
        np.testing.assert_allclose(p[:, 0], [450., 86410., 5.])
        self.assertAlmostEqual(clk[0], 96.5e-6, places=12)
        grid[2, 96, 3] = np.nan
        self.assertTrue(np.isnan(gps_at(grid, np.array([2]), np.array([5.]))[1][0]))
        with self.assertRaises(ValueError):
            gps_at(grid, np.array([1]), np.array([-100.]))

    def test_joint_clock_and_position(self):
        site = np.array([6920000., 10000., -40000.])
        p = np.random.default_rng(3).normal(size=(9, 3))
        p *= 26500000./np.linalg.norm(p, axis=1)[:, None]
        rho, _ = light_geometry(p, site)
        group = {i+1: (x, r+1234.) for i, (x, r) in enumerate(zip(p, rho))}
        np.testing.assert_allclose(fit_code(group)[0], np.r_[site, 1234.], atol=1.e-5, rtol=0)
        group[3] = (p[2], rho[2]+1.e6)
        x, rms, used = accepted(group)
        self.assertNotIn(3, used)
        self.assertLess(rms, .001)
        np.testing.assert_allclose(x, np.r_[site, 1234.], atol=1.e-5, rtol=0.)
        with self.assertRaises(ValueError):
            accepted({k: group[k] for k in range(1, 6)})

    def test_two_boundary_forecast(self):
        p = np.array([6930000., 0., 0.])
        path = propagate(np.r_[p, 0., 6900., 1800.], 181.)
        q = ecef_state(path, 120.)[0][:3]
        for target in (60., 180.):
            actual = transfer(p, q, target, 120., "j2")
            np.testing.assert_allclose(actual, ecef_state(path, target)[0][:3], rtol=0., atol=.0002)
        with self.assertRaises(ValueError):
            transfer(p, q, 300., 120., "j2")

    def test_held_state_not_used_for_prediction(self):
        doc = json.loads((ROOT/"docs/ut-30178-study.json").read_bytes())
        records = doc["observations"][:5]
        t = np.array(doc["inferred_utc_s"][:5])
        other = deepcopy(records)
        other[3]["ecef_m"][1] += 100000.
        for mode in (True, False):
            a, b = [compare(rows, t, np.zeros((5, 3)), forward=mode)["trials"][1]
                    for rows in (records, other)]
            self.assertEqual(a["predicted_ecef_m"], b["predicted_ecef_m"])
            self.assertNotEqual(a["difference_m"], b["difference_m"])

    def test_failure_accounting(self):
        data = json.loads((ROOT/"docs/ut-30178-study.json").read_bytes())
        s = data["summary"]
        self.assertFalse(data["independent_truth"] or data["ku_downlink"] or data["absolute_cm_validated"])
        self.assertEqual(len(data["observations"]), 1440)
        self.assertEqual(sum("failure" in r for r in data["observations"]), 84)
        self.assertEqual(sum(s["exclusions"].values()), 1356)
        self.assertEqual(s["withheld_l5"]["over_100m"], 550)
        self.assertGreater(s["integer_time_control"]["code_fit_m"]["rms"], s["code_fit_m"]["rms"])
        for key in ("bracket", "forecast"):
            trials = data["tests"][key]
            self.assertEqual([r["index"] for r in trials], list(range(1, 1440, 2)))
            values = [r["difference_m"] for r in trials if "failure" not in r]
            self.assertEqual(len(values), s[key]["tle_3d_m"]["n"])
            self.assertAlmostEqual(np.sqrt(np.mean(np.square(values))), s[key]["orbit_3d_m"]["rms"])


if __name__ == "__main__":
    unittest.main()
