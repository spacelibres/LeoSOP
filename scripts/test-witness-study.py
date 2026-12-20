"""Per-site phase checks cannot certify an absolute integer origin."""
from copy import deepcopy
import os
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from arc_carrier import continuity
from arc_study import fixture
from network_arc import Network, position, score
from witness_study import modify


class WitnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01, phase_sigma=.002)
        cls.cal = Network(cls.doc).calibrate()

    def trial(self, mode):
        d = deepcopy(self.doc)
        modify(d, mode, 0)
        return position(Network(d), self.cal, d["carrier"], fix=True)

    def test_invisible_double_difference(self):
        expected = position(Network(self.doc), self.cal)
        for mode, name, sign in (("both_sites", "1", 1), ("pivot", "0", -1)):
            sol = self.trial(mode)
            report = sol["carrier"]
            self.assertEqual(report["status"], "code_only")
            self.assertNotIn("fixed_cycles", report)
            self.assertEqual(report["reason"], "witness continuity rejected")
            self.assertTrue(all(c["passed"] for c in report["output_checks"]))
            bad = [c for c in report["continuity_checks"] if not c["passed"]]
            self.assertEqual({c["station"] for c in bad}, {"test", "R0"})
            for event in bad:
                self.assertEqual(event["end_gps_ns"], self.doc["epochs"][2]["gps_ns"])
                self.assertEqual(event["jumps"][0]["satellite"], name)
                self.assertAlmostEqual(event["jumps"][0]["delta_cycles"], sign, delta=.5)
            np.testing.assert_allclose(sol["test_ecef_m"], expected["test_ecef_m"], rtol=0, atol=1.e-6)

    def test_invariant_datum(self):
        clean = self.trial("clean")
        for sol in (clean, self.trial("all_satellites")):
            self.assertFalse(sol["carrier"]["absolute_integer_origin_verified"])
            self.assertEqual(sol["carrier"]["status"], "fixed")
            self.assertTrue(all(c["passed"] for c in sol["carrier"]["continuity_checks"]))
            np.testing.assert_allclose(sol["test_ecef_m"], clean["test_ecef_m"], rtol=0, atol=1.e-6)
        shifted = self.trial("from_start")
        self.assertEqual(shifted["carrier"]["status"], "float")
        self.assertNotIn("wrong_integer_arcs", score(shifted, self.truth))

    def test_beam_change_and_missing_support(self):
        times = [1, 2]
        rows = [dict(station="a", satellite=str(i), beam="b", gps_ns=t,
                     phase=dict(arc="lock", witness=dict(arc="w", cycles=0.)))
                for t in times for i in range(4)]
        def result():
            return continuity(rows, np.zeros(8), times, .03)[0]
        self.assertTrue(result()["passed"])
        rows[-1]["beam"] = "other"
        self.assertFalse(result()["passed"])
        self.assertEqual(result()["common"], 3)
        rows[-1]["beam"] = "b"
        rows[-1]["phase"]["witness"]["arc"] = "different"
        self.assertFalse(result()["passed"])
        rows[-1]["phase"]["witness"]["arc"] = "w"
        rows[-1]["phase"]["witness"]["cycles"] = .5
        self.assertFalse(result()["passed"])


if __name__ == "__main__":
    unittest.main()
