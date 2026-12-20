"""Fault controls for whole-turn and fractional startup checks."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
from arc_study import fixture
from network_arc import Network, position, score
from split_study import inject, latch, sample
from startup_phase import grid_check, phase
from station_capture import assemble, load_plan


class StartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01, phase_sigma=.002)
        cls.cal = Network(cls.doc).calibrate()

    def solution(self, doc):
        return position(Network(doc), self.cal, doc["carrier"], fix=True)

    def test_signed_wrap_and_integer_grid_blindness(self):
        for x in (-2000.501, -1.5, -.501, -.499, 0., .499, .5, .501, 12000.90):
            self.assertAlmostEqual(phase(latch(x)), x, places=10)
        for changes in (dict(turns=True), dict(turns=12.5), dict(locked=False),
                        dict(i=0., q=0.), dict(i=float("nan")), dict(turns=2**40)):
            with self.assertRaises(ValueError):
                phase(dict(latch(1.), **changes))
        self.assertTrue(grid_check([0.]*30, 0.)["passed"])
        self.assertFalse(grid_check([.9]*30, 0.)["passed"])
        self.assertTrue(grid_check([1.]*30, 0.)["passed"])
        self.assertFalse(grid_check([1.]*30, .03)["passed"])

    def test_identity_missing_stale_and_repeated(self):
        for mode in ("missing", "duplicate", "chain", "arc", "alias", "clock", "station",
                     "short", "lock", "slip", "reused_logger", "witness", "sensor"):
            doc = copy.deepcopy(self.doc)
            rows = doc["carrier"]["startup_counters"]
            row = rows[0]
            first = row["samples"][0]
            if mode == "missing":
                del doc["carrier"]["startup_counters"]
            if mode == "duplicate":
                rows.append(row)
            if mode in ("chain", "arc", "station"):
                row[mode] = "wrong"
            if mode == "alias":
                row["recorder_id"] = row["chain"]
            if mode == "sensor":
                row["recorder_id"] = doc["carrier"]["evidence"][0]["split_reference"]["sensor_id"]
            if mode == "clock":
                first["gps_ns"] += 1
            if mode == "short":
                row["samples"].pop()
            if mode == "lock":
                row["continuous_from_lock"] = False
            if mode == "slip":
                first["dut"]["turns"] += 1
            if mode == "witness":
                first["witness"]["turns"] -= 1
            if mode == "reused_logger":
                for x in rows:
                    x["recorder_id"] = "duplicate"
            result = self.solution(doc)["carrier"]
            self.assertEqual(result["status"], "float", mode)
            self.assertIn("startup check", result["reason"], mode)

    def test_fault_location_and_rejection_only(self):
        for fault in ("calibrated", "preexisting", "preexisting_full", "shared_fractional", "shared_whole"):
            doc = copy.deepcopy(self.doc)
            inject(doc, fault, 0)
            result = self.solution(doc)
            c = result["carrier"]
            self.assertEqual(len(c["startup_checks"]), 12)
            check = next(x for x in c["startup_checks"] if x["station"] == "test" and x["satellite"] == "1")
            if fault == "calibrated":
                self.assertEqual(score(result, self.truth)["wrong_integer_arcs"], 0)
                doc["carrier"]["startup_counters"][0]["samples"][2]["dut"] = latch(10.)
                changed = self.solution(doc)
                self.assertEqual(result["products"], changed["products"])
                self.assertEqual(c["float_cycles"], changed["carrier"]["float_cycles"])
                self.assertEqual(changed["carrier"]["status"], "float")
            elif fault == "shared_whole":
                self.assertTrue(all(r["passed"] for r in c["startup_checks"]))
                self.assertEqual(c["status"], "float")
                self.assertIn("origin check", c["reason"])
            else:
                self.assertEqual(c["status"], "float")
                self.assertEqual(check["dut"]["passed"], fault == "shared_fractional")
                self.assertEqual(check["grid"]["passed"], fault != "shared_fractional")

    def test_separate_station_files_and_old_plan(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)/"session"
            sample(folder)
            path = folder/"plan.json"
            plan = load_plan(path)
            captures = {site: folder/p for site, p in plan["captures"].items()}
            self.assertEqual(len(assemble(plan, captures)["counter_sha256"]), 2)
            pc = folder/"test.counters.json"
            pc.write_bytes(pc.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "differs"):
                load_plan(path)
            legacy = json.loads(path.read_bytes())
            del legacy["counter_files"]
            path.write_text(json.dumps(legacy))
            self.assertNotIn("startup_counters", load_plan(path)["carrier"])
            path.write_text(json.dumps(plan))
            with self.assertRaisesRegex(ValueError, "separate"):
                load_plan(path)


if __name__ == "__main__":
    unittest.main()
