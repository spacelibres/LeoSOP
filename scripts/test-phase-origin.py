"""Paired counter origins constrain only the local integer difference."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
from arc_study import fixture
from network_arc import Network, position, score
from split_study import bias_counter, inject, sample
from station_capture import assemble, load_plan


class OriginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01, phase_sigma=.002)
        cls.cal = Network(cls.doc).calibrate()

    def result(self, document, fix=True):
        return position(Network(document), self.cal, document["carrier"], fix=fix)

    def test_whole_and_near_turns_stations_and_pivot(self):
        for site in ("R0", "test"):
            for satellite in ("0", "1"):
                for step in (-1., .99, 2.):
                    d = copy.deepcopy(self.doc)
                    cfg = d["carrier"]
                    bias_counter(cfg, site, satellite, step)
                    for row in cfg["output_history"]:
                        if row["station"] == site and row["satellite"] == satellite:
                            for value in row["samples"]:
                                value["cycles"] += step
                    for epoch in d["epochs"]:
                        for row in epoch["observations"]:
                            if row["station"] == site and row["satellite"] == satellite:
                                row["phase"]["cycles"] += step
                    report = self.result(d)["carrier"]
                    self.assertEqual(report["status"], "float")
                    self.assertIn("origin check", report["reason"])
                    self.assertTrue(all(x["passed"] for x in report["startup_checks"]))
                    rejected = [x for x in report["origin_checks"] if not x["passed"]]
                    self.assertEqual(len(rejected), 6 if satellite == "0" else 1)
                    for x in rejected:
                        self.assertEqual(x["station"], site)
                        signed = -step if satellite == "0" else step
                        self.assertAlmostEqual(x["error_cycles"], signed, delta=.02)

    def test_no_presets_inferred_from_readback(self):
        clean = self.result(self.doc)
        self.assertEqual(clean["carrier"]["status"], "fixed")
        ref = self.result(self.doc, fix=False)
        for change in ("missing", "short", "duplicate", "alias", "shared", "unconfirmed",
                       "wrong_preset", "late", "stamp", "wrong_arc", "wrong_beam", "bool"):
            doc = copy.deepcopy(self.doc)
            cfg = doc["carrier"]
            origins = cfg["origin_receipts"]
            first = origins[0]
            if change == "missing":
                del cfg["origin_receipts"]
            elif change == "short":
                origins.pop()
            elif change == "duplicate":
                origins.append(first)
            elif change == "alias":
                first["controller_id"] = cfg["startup_counters"][0]["recorder_id"]
            elif change == "shared":
                for row in origins:
                    row["controller_id"] = "only-one"
            elif change == "unconfirmed":
                first["paired_reset"] = False
            elif change == "wrong_preset":
                first["relative_turns"] *= -1
            elif change == "late":
                first["command_gps_ns"] = first["gps_ns"]
            elif change == "stamp":
                first["gps_ns"] += 1
            elif change == "wrong_arc":
                first["reference_arc"] = "new"
            elif change == "wrong_beam":
                first["beam"] = "other"
            elif change == "bool":
                first["relative_turns"] = True
            result = self.result(doc)
            report = result["carrier"]
            self.assertEqual(report["status"], "float", change)
            self.assertIn("origin check", report["reason"], change)
            self.assertEqual(result["products"], clean["products"])
            self.assertEqual(result["test_ecef_m"], ref["test_ecef_m"])
            self.assertEqual(report["float_cycles"], clean["carrier"]["float_cycles"])

    def test_shared_error_passes_relative_check_but_fails_zero(self):
        clean, upstream = copy.deepcopy(self.doc), copy.deepcopy(self.doc)
        inject(clean, "calibrated", 0)
        inject(upstream, "shared_pair", 0)
        a, b = map(self.result, (clean, upstream))
        self.assertEqual(a["carrier"]["status"], "fixed")
        self.assertTrue(all(c["passed"] for c in b["carrier"]["origin_checks"]))
        self.assertEqual(b["carrier"]["status"], "float")
        self.assertIn("reset check", b["carrier"]["reason"])
        self.assertEqual(score(a, self.truth)["wrong_integer_arcs"], 0)
        self.assertNotIn("wrong_integer_arcs", score(b, self.truth))
        for v, w in zip(a["carrier"]["float_test_ecef_m"], b["test_ecef_m"], strict=True):
            self.assertAlmostEqual(v, w, delta=1.e-6)

    def test_controller_files_are_separate_and_pinned(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)/"stations"
            sample(folder)
            path = folder/"plan.json"
            plan = load_plan(path)
            files = {k: folder/p for k, p in plan["captures"].items()}
            arc = assemble(plan, files)
            self.assertEqual(set(arc["origin_sha256"]), {"test", "R0"})
            self.assertNotEqual(arc["origin_sha256"], arc["counter_sha256"])
            receipt = folder/"test.origins.json"
            receipt.write_bytes(receipt.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "differs"):
                load_plan(path)
            legacy = json.loads(path.read_bytes())
            del legacy["origin_files"]
            path.write_text(json.dumps(legacy))
            self.assertNotIn("origin_receipts", load_plan(path)["carrier"])
            legacy["carrier"]["origin_receipts"] = []
            path.write_text(json.dumps(legacy))
            with self.assertRaisesRegex(ValueError, "separate"):
                load_plan(path)


if __name__ == "__main__":
    unittest.main()
