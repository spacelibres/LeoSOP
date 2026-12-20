"""Check position separation, invisible errors and independent integer scoring."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from arc_study import fixture
from integrity_study import SHIFT, tie_for
from network_arc import Network, User, batch, position, score, solve
from position_integrity import profile
from radial_study import instrument


class IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01, phase_sigma=.0002)
        cls.net = Network(cls.doc)
        cls.cal = cls.net.calibrate()
        cls.tie = tie_for(cls.doc, 0, 0.)
        cls.clean = position(cls.net, cls.cal, cls.doc["carrier"], fix=True, integrity=True)

    def test_invisible_displacement_saturates_assumed_bound(self):
        rng = np.random.default_rng(7)
        h = rng.normal(size=(16, 5))
        r = rng.normal(size=16)
        cov = np.eye(16)+.2
        controls = [("code", "x", h[:, 0]), ("code", "clock", h[:, 4])]
        (x, clock), _ = profile(h, r, cov, controls)
        self.assertIsNone(x["z"])
        self.assertFalse(x["observable"])
        self.assertAlmostEqual(x["shift_m"], .1)
        self.assertAlmostEqual(clock["shift_m"], 0.)

    def test_neighbor_matches_refit(self):
        report = self.clean["carrier"]
        self.assertEqual(report["status"], "fixed")
        u = User(self.net, self.cal, self.doc["carrier"])
        integer = np.array(report["fixed_cycles"])
        row = next(r for r in self.clean["integrity"]["responses"]
                   if r["kind"] == "integer" and r["key"] == "0")
        integer[0] += 1
        x, _, _ = u.estimate(fixed=integer, start=u.initial()[:u.free])
        self.assertAlmostEqual(row["position_gain_m"], np.linalg.norm(x[:3]-self.clean["test_ecef_m"]), places=5)

    def test_unobservable_integer_changes_label_with_same_position(self):
        doc, target = fixture(0, .01, phase_sigma=.0002, pre_latch_cycles=1.)
        shifted = position(Network(doc), self.cal, doc["carrier"], fix=True, integrity=True)
        self.assertEqual(score(shifted, target)["wrong_integer_arcs"], 1)
        self.assertEqual(score(self.clean, self.truth)["wrong_integer_arcs"], 0)
        np.testing.assert_allclose(shifted["test_ecef_m"], self.clean["test_ecef_m"], atol=1.e-6, rtol=0.)
        for sol in (shifted, self.clean):
            self.assertIn("unverified_absolute_origin", sol["integrity"]["integer_alerts"])
            self.assertFalse(sol["integrity"]["fixed_screen_passed"])

    def test_reference_offset_and_blind_scoring(self):
        doc, target = fixture(0, .01, phase_sigma=.0002, antenna_offset_m=SHIFT)
        before = position(Network(doc), self.cal, doc["carrier"], fix=True, integrity=True)
        self.assertGreater(score(before, target)["error_3d_m"], .025)
        self.assertTrue(before["integrity"]["residual_passed"])
        self.assertIn("unknown_reference_offset", before["integrity"]["position_alerts"])
        doc["antenna_tie"] = tie_for(doc, 0, SHIFT)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"truth.json"
            path.write_text(json.dumps([target]))
            report = batch([doc], path, fix=True, integrity=True)
        self.assertEqual(report["summary"]["position_screen_passed"], 1)
        self.assertIsNone(report["summary"]["screened_false_fixes"])
        self.assertLess(report["arcs"][0]["score"]["error_3d_m"], .002)
        self.assertFalse(report["arcs"][0]["integrity"]["certified"])
        json.dumps(report, allow_nan=False)

    def test_bad_tie_and_missing_covariance(self):
        for key, value in (("station", "R0"), ("bound_3d_m", 0.), ("gps_ns", 0),
                           ("antenna_minus_mark_ecef_m", [0, np.nan, 0])):
            with self.assertRaises(ValueError):
                position(self.net, self.cal, integrity=True, antenna_tie=[dict(self.tie[0], **{key: value})])
        with self.assertRaises(ValueError):
            position(self.net, self.cal, integrity=True, ouca=False)

    def test_tie_independence_and_disagreement(self):
        with self.assertRaises(ValueError):
            position(self.net, self.cal, integrity=True, antenna_tie=[self.tie[0]]*2)
        for ties, expected in ((self.tie[:1], "missing_reference_check"),
                               (tie_for(self.doc, 0, 0., SHIFT), "reference_disagreement")):
            diag = position(self.net, self.cal, self.doc["carrier"], fix=True, integrity=True,
                            antenna_tie=ties)["integrity"]
            self.assertTrue(diag["primary_pass"])
            self.assertIn(expected, diag["position_alerts"])
            self.assertFalse(diag["position_screen_passed"])

    def test_code_float_and_correlated_radius(self):
        free = position(self.net, self.cal, self.doc["carrier"], integrity=True)
        self.assertEqual(free["carrier"]["status"], "float")
        self.assertFalse(any(r["kind"] == "integer" for r in free["integrity"]["responses"]))
        doc, target = fixture(0, .01)
        doc["radial_observations"] = instrument(target, 0)
        diag = solve(doc, integrity=True)["integrity"]
        self.assertEqual(len([r for r in diag["responses"] if r["kind"] == "radius"]), 7)

    def test_persistent_code_fault(self):
        doc, _ = fixture(0, .01, phase_sigma=.0002)
        for epoch in doc["epochs"]:
            row = next(r for r in epoch["observations"] if r["station"] == "test" and r["satellite"] == "1")
            row["corrected_range_m"] += .025
        diag = position(Network(doc), self.cal, doc["carrier"], fix=True, integrity=True)["integrity"]
        self.assertIn("persistent_bias", diag["position_alerts"])
        self.assertFalse(diag["position_screen_passed"])


if __name__ == "__main__":
    unittest.main()
