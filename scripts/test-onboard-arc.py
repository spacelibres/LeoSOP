"""Lag safety, phase vetoes, jitter recovery and equal-support forecasts."""
from copy import deepcopy
import json
import unittest

import numpy as np

from arc_orbit import ecef_state, propagate
from cors_observations import light_geometry
from onboard_arc import (CYCLE_M, FIELDS, MS_M, ROOT, cross_frequency, difference, evaluate, live,
                         orbit_fit, paired_uncertainty)


class ArcTests(unittest.TestCase):
    def test_repeated_and_conflicting_slots(self):
        first = {}
        for i in range(8):
            for field, v in zip(FIELDS, [i+1, 35, 5, 21000000+i, i*10, 7], strict=True):
                first[f"gps_l5_{field}_{i}_1"] = str(v)
        second = dict(first, gps_l5_txid_1_1="1", gps_l5_txid_2_1="4",
                      gps_l5_channel_status_3_1="3")
        a, counts = live([first, second], "l5")
        self.assertEqual(len(a[0]), 8)
        self.assertEqual(set(a[1]), {1})
        self.assertEqual(counts["conflict_epochs"], 1)
        self.assertEqual(counts["repeated"], 5)
        self.assertEqual(live([first], "l5")[0], a[:1])

    def test_no_future_frequency_labels(self):
        a = [{1: dict(code=2.e7)}]*4
        b = [{1: dict(code=2.e7+v)} for v in (MS_M, MS_M, 0., 0.)]
        result = cross_frequency(a, b)
        self.assertEqual(result["shifts"]["1"], 2)
        self.assertEqual(result["after_m"]["over_100m"], 1)
        self.assertEqual(cross_frequency(a, [b[0], {}, b[2], b[3]])["before_m"]["n"], 1)

    def test_phase_consistency_is_not_integer_proof(self):
        a = dict(code=2.e7, phase=0., doppler=-100.)
        b = dict(a, code=a["code"]+6000*CYCLE_M, phase=6000.)
        self.assertAlmostEqual(difference(a, b, 60.), 6000*CYCLE_M)
        self.assertIsNone(difference(a, b, 120.))
        self.assertIsNone(difference(a, dict(b, doppler=200.), 60.))
        self.assertIsNone(difference(a, dict(b, phase=6900.), 60.))
        self.assertIsNotNone(difference(a, dict(b, phase=6001.), 60.))

    def test_physics_and_held_isolation(self):
        path = propagate(np.array([6930000., 0., 0., 0., 6950., 1950.]), 301.)
        times = np.arange(0., 300., 60.)
        rng = np.random.default_rng(67)
        sat = rng.normal(size=(10, 3))
        sat *= 26500000./np.linalg.norm(sat, axis=1, keepdims=True)
        records, data = [], []
        for j, t in enumerate(times):
            xyz = ecef_state(path, t)[0][:3]
            records.append(dict(ecef_m=xyz, receiver_clock_m=j))
            rho = light_geometry(sat, xyz)[0]
            data.append({k: dict(p=p, v=np.zeros(3), y=r+j) for k, (p, r) in enumerate(zip(sat, rho))})
        for timing in (False, True):
            output = orbit_fit(records, data, times, 300., timing=timing, phase=False, model="j2")
            np.testing.assert_allclose(output["predicted_ecef_m"], ecef_state(path, 300.)[0][:3],
                                       rtol=0., atol=.001)
        with self.assertRaises(ValueError):
            orbit_fit(records, data, times, 240., timing=True, phase=False)
        with self.assertRaises(ValueError):
            orbit_fit(records, [{}]*5, times, 300., timing=False, phase=False)

    def test_report(self):
        d = json.loads((ROOT/"docs/onboard-arc.json").read_bytes())
        s = d["summary"]
        self.assertFalse(d["independent_truth"] or d["cm_validated"])
        self.assertEqual(len(d["trials"]), 240)
        self.assertEqual(s["l1_solved"], 1438)
        stats = paired_uncertainty(d["trials"])
        np.testing.assert_allclose(stats["rms_reduction_percentiles_m"],
                                   s["hour_blocks"]["rms_reduction_percentiles_m"])
        self.assertEqual(s["l1"]["repeated"], 2804)
        self.assertEqual(s["dual_frequency"]["after_m"]["over_100m"], 2)
        self.assertEqual([r["index"] for r in d["trials"]], list(range(5, 1440, 6)))
        copy = deepcopy(d["trials"])
        copy[0].pop("target_ecef_m", None)
        for key, r in evaluate(d["trials"]).items():
            self.assertAlmostEqual(s["forecasts"][key]["paired_3d_m"]["rms"], r["paired_3d_m"]["rms"])
            self.assertEqual(r["paired_3d_m"]["n"], s["forecasts"]["previous"]["paired_3d_m"]["n"])
            self.assertLessEqual(evaluate(copy)[key]["paired_3d_m"]["n"], r["paired_3d_m"]["n"])


if __name__ == "__main__":
    unittest.main()
