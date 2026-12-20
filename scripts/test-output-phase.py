"""End-to-end tests of the veto on final carrier measurements."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"

import copy
import unittest

from arc_study import fixture
from network_arc import Network, position, score
from split_study import inject


class WitnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01, phase_sigma=.002)
        cls.calibration = Network(cls.doc).calibrate()

    def obtain(self, doc):
        return position(Network(doc), self.calibration, doc["carrier"], fix=True)

    @staticmethod
    def target(doc, station="test", sv="1", i=0):
        return next(r["phase"] for r in doc["epochs"][i]["observations"]
                    if r["station"] == station and r["satellite"] == sv)

    def test_late_fault_both_stations_and_pivot(self):
        for station in ("R0", "test"):
            for satellite in ("0", "1"):
                d = copy.deepcopy(self.doc)
                for i in range(len(d["epochs"])):
                    self.target(d, station, satellite, i)["cycles"] += .90
                r = self.obtain(d)
                self.assertNotEqual(r["carrier"]["status"], "fixed")
                self.assertTrue(any(not x["passed"] for x in r["carrier"]["output_checks"]))

    def test_stale_missing_and_relocked_streams(self):
        for mode in ("relock", "timestamp", "missing", "alias", "short", "in_arc", "old", "noise"):
            d = copy.deepcopy(self.doc)
            w = self.target(d)["witness"]
            h = d["carrier"]["output_history"][0]
            if mode == "relock":
                w["arc"] = "relocked"
            if mode == "timestamp":
                w["gps_ns"] += 1
            if mode == "missing":
                del self.target(d)["witness"]
            if mode == "alias":
                w["chain"] = self.target(d)["chain"]
            if mode == "short":
                h["samples"].pop()
            if mode == "in_arc":
                h["samples"][-1]["gps_ns"] = w["gps_ns"]
            if mode == "old":
                del d["carrier"]["output_history"]
            if mode == "noise":
                w["sigma_m"] = float("nan")
            carrier = self.obtain(d)["carrier"]
            self.assertEqual(carrier["status"], "float", mode)
            self.assertIn("output check", carrier["reason"])

    def test_only_vetoes_never_adjusts_position(self):
        clean = self.obtain(self.doc)
        self.assertEqual(len(clean["carrier"]["output_checks"]), 12)
        d = copy.deepcopy(self.doc)
        for epoch in d["epochs"]:
            for row in epoch["observations"]:
                if row["station"] == "test":
                    row["phase"]["witness"]["cycles"] += 300.75
        self.target(d)["witness"]["cycles"] += .01
        changed = self.obtain(d)
        self.assertEqual(changed["test_ecef_m"], clean["test_ecef_m"])
        self.assertEqual(changed["products"], clean["products"])
        self.assertEqual(changed["carrier"]["fixed_cycles"], clean["carrier"]["fixed_cycles"])
        self.assertNotEqual(changed["carrier"]["output_checks"], clean["carrier"]["output_checks"])

    def test_fault_before_and_after_history_freeze(self):
        for mode in ("downstream", "preexisting", "shared_whole"):
            d = copy.deepcopy(self.doc)
            inject(d, mode, 0)
            result = self.obtain(d)
            if mode != "shared_whole":
                self.assertEqual(result["carrier"]["status"], "float")
            else:
                # Explicit negative control. A full turn shared by the
                # counter and output cannot be detected from their difference.
                self.assertGreater(score(result, self.truth)["wrong_integer_arcs"], 0)


if __name__ == "__main__":
    unittest.main()
