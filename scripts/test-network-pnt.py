"""Analytic network checks only. No simulation enters the StarLoc dataset."""
import copy
import json
from pathlib import Path
import unittest

import numpy as np
import network_pnt as pnt


from network_study import fixture


class Network(unittest.TestCase):
    def test_recover_orbit_and_clocks_and_held_station(self):
        epoch, truth, shift, tx, rx = fixture()
        result = pnt.solve(epoch)
        self.assertLess(pnt.evaluate(result, truth)["error_3d_m"], .0001)
        for i, d in enumerate(shift):
            np.testing.assert_allclose(result["orbit_delta_m"][str(i)], d, atol=.0001)
            for j in range(2):
                self.assertAlmostEqual(result["beam_clock_m"][str(i)][str(j)], tx[i, j], places=4)
        self.assertAlmostEqual(result["test_clock_m"], rx[-1], places=4)
        self.assertGreater(result["formal_3d_rms_m"], 0)
        self.assertGreater(result["reference_dof"], 0)

    def test_no_truth_or_test_receiver_in_calibration(self):
        d, t, *_ = fixture()
        first = pnt.solve(d)
        for row in d["observations"]:
            if row["station"] == "test":
                row["corrected_range_m"] += 400
        second = pnt.solve(d)
        self.assertEqual(first["orbit_delta_m"], second["orbit_delta_m"])
        self.assertEqual(first["beam_clock_m"], second["beam_clock_m"])
        self.assertAlmostEqual(second["test_clock_m"] - first["test_clock_m"], 400, places=4)
        d["references"]["test"] = t["ecef_m"]
        with self.assertRaises(ValueError):
            pnt.solve(d)

    def test_invalid_and_duplicate_inputs(self):
        d, t, *_ = fixture()
        for k, v in (("gps_ns", 123456790), ("gps_ns", 123456789.), ("beam", ""),
                     ("sigma_m", 0), ("corrected_range_m", float("nan"))):
            a = copy.deepcopy(d)
            a["observations"][0][k] = v
            with self.assertRaises(ValueError):
                pnt.solve(a)
        result = pnt.solve(d)
        with self.assertRaises(ValueError):
            pnt.evaluate(result, dict(t, gps_ns=0))
        d["observations"].append(d["observations"][0])
        with self.assertRaises(ValueError):
            pnt.solve(d)

    def test_rank_deficient_and_unseen_beam(self):
        for mode in ["single", "clock_gauge", "unseen", "few"]:
            d, *_ = fixture()
            obs = d["observations"]
            if mode == "single":
                d["observations"] = [r for r in obs if r["station"] in ("R0", "test")]
                d["references"] = {"R0": d["references"]["R0"]}
            elif mode == "clock_gauge":
                for r in obs:
                    r["beam"] = "local" if r["station"] == "R0" else "other"
            elif mode == "unseen":
                obs[-1]["beam"] = "new"
            else:
                d["observations"] = obs[:-4]
            with self.assertRaises(ValueError, msg=mode):
                pnt.solve(d)

    def test_covariance_scales(self):
        d, *_ = fixture(noise=.01)
        one = pnt.solve(d)
        for row in d["observations"]:
            row["sigma_m"] *= 10
        two = pnt.solve(d)
        self.assertAlmostEqual(two["formal_3d_rms_m"]/one["formal_3d_rms_m"], 10, places=4)

    def test_real_array_cannot_substitute_for_stations(self):
        src = Path(__file__).resolve().parents[1]/"docs/starloc.json"
        a = pnt.screen(json.loads(src.read_bytes()))
        self.assertEqual(a["usable_epochs"], 0)
        self.assertEqual(a["screened_epochs"], 156663)
        self.assertEqual(a["max_labels"], 3)

    def test_failed_epochs_remain_in_the_denominator(self):
        import tempfile
        epoch, truth, *_ = fixture()
        bad = copy.deepcopy(epoch)
        bad["gps_ns"] += 1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"truth.json"
            path.write_text(json.dumps([truth]))
            with self.assertRaises(ValueError):
                pnt.batch([epoch, bad], path)
            path.write_text(json.dumps([truth, dict(truth, gps_ns=bad["gps_ns"])]))
            check = pnt.batch([epoch, bad], path)
            self.assertEqual(check["summary"]["attempts"], 2)
            self.assertEqual(check["summary"]["solved"], 1)
            self.assertEqual(check["summary"]["within_1cm"], 1)
            self.assertIn("failure", check["epochs"][1])

    def test_calibration_study_keeps_controls_separate(self):
        from network_study import run
        out = run(8)
        self.assertTrue(out["synthetic_only"])
        self.assertFalse(out["absolute_cm_validated"])
        self.assertEqual(out["panels"]["mm"]["attempts"], 8)
        self.assertGreater(out["panels"]["bias"]["rms_m"], out["panels"]["mm"]["rms_m"])


if __name__ == "__main__":
    unittest.main()
