"""Zero command, first register and unwrapped phase bridge must all agree."""
from copy import deepcopy
import os
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
from arc_study import fixture
from network_arc import Network, position
from witness_study import modify


class ResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, _ = fixture(0, .01, phase_sigma=.002)
        cls.cal = Network(cls.doc).calibrate()

    def check(self, doc):
        return position(Network(doc), self.cal, doc["carrier"], fix=True)["carrier"]

    def test_reset_for_every_beam(self):
        clean = self.check(self.doc)
        self.assertEqual(clean["status"], "fixed")
        self.assertEqual(len(clean["reset_checks"]), 14)
        self.assertEqual(len(clean["reset_bridge"]), 14)
        self.assertTrue(all(r["passed"] and r["samples"] == 30 for r in clean["reset_bridge"]))
        self.assertFalse(clean["absolute_integer_origin_verified"])
        for value in (None, 1, -1, True, 0., "0"):
            bad = deepcopy(self.doc)
            bad["carrier"]["origin_receipts"][-1]["witness_preset_turns"] = value
            report = self.check(bad)
            self.assertEqual(report["status"], "float")
            self.assertIn("reset check", report["reason"])
            self.assertEqual(report["float_cycles"], clean["float_cycles"])

    def test_bridge_and_register(self):
        for mode in ("missing_reset", "from_start", "after_reset", "ramp", "first_live"):
            doc = deepcopy(self.doc)
            modify(doc, mode, 0)
            report = self.check(doc)
            self.assertTrue(all(c["passed"] for c in report["origin_checks"]))
            self.assertNotIn("fixed_cycles", report)
            self.assertEqual(report["status"], "float")
            if mode in ("missing_reset", "from_start"):
                self.assertIn("reset check", report["reason"])
            else:
                self.assertIn("reset bridge", report["reason"])
                failed, = [r for r in report["reset_bridge"] if not r["passed"]]
                self.assertEqual((failed["station"], failed["satellite"]), ("test", "1"))
                self.assertAlmostEqual(failed["signed_peak_cycles"], 1., delta=.1)

    def test_negative_and_reference_satellite(self):
        for site in ("test", "R0"):
            for sat in ("0", "1"):
                for shift in (-2, -1, 1):
                    doc = deepcopy(self.doc)
                    cfg = doc["carrier"]
                    for field in ("output_history", "startup_counters"):
                        row = next(r for r in cfg[field] if r["station"] == site and r["satellite"] == sat)
                        for sample in row["samples"]:
                            if field == "output_history":
                                sample["cycles"] += shift
                                sample["reference_cycles"] += shift
                            else:
                                for side in ("dut", "witness"):
                                    sample[side]["turns"] += shift
                    for e in doc["epochs"]:
                        p = next(r["phase"] for r in e["observations"]
                                 if r["station"] == site and r["satellite"] == sat)
                        p["cycles"] += shift
                        p["witness"]["cycles"] += shift
                    report = self.check(doc)
                    failed, = [r for r in report["reset_checks"] if not r["passed"]]
                    self.assertEqual((failed["station"], failed["satellite"], failed["first_turns"]),
                                     (site, sat, shift))
                    self.assertEqual(report["status"], "float")


if __name__ == "__main__":
    unittest.main()
