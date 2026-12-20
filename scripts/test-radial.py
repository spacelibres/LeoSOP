"""Radius partials, joint covariance, held-station isolation and corrupted products."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from arc_study import fixture
from network_arc import Network, solve
from radial import Radial
from radial_study import instrument, summarize
from station_capture import load_plan


class RadiusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, truth = fixture(5, .01)
        cls.samples = instrument(truth, 5)

    def test_radius_derivatives_and_no_clock_partials(self):
        net = Network(dict(self.data, radial_observations=self.samples))
        x = np.zeros(net.size)
        y, a = net.radial.linearize(net.paths(x))
        self.assertFalse(np.any(a[:, 6*len(net.orbits):]))
        for j in (0, 2, 3, 4):
            h = .1 if j < 3 else .005
            dx = np.eye(net.size)[j]*h
            yp, _ = net.radial.linearize(net.paths(x+dx))
            ym, _ = net.radial.linearize(net.paths(x-dx))
            np.testing.assert_allclose((ym-yp)/(2*h), a[:, j], atol=2.e-4)
        self.assertTrue(np.isfinite(y).all())

    def test_shifted_held_station_and_covariance(self):
        data = deepcopy(self.data)
        data["radial_observations"] = self.samples
        a = solve(data)
        for e in data["epochs"]:
            for r in e["observations"]:
                if r["station"] == "test":
                    r["corrected_range_m"] += 15.
        b = solve(data)
        self.assertEqual(a["products"], b["products"])
        self.assertEqual(a["calibration"]["radial"]["samples"], 35)
        self.assertFalse(a["calibration"]["radial"]["physical_independence_verified"])
        net = Network(data)
        _, cov, _, _ = net.calibrate()
        corr = deepcopy(data)
        corr["radial_observations"]["covariance_m2"] = (.01**2*np.eye(35)).tolist()
        _, diagonal, _, _ = Network(corr).calibrate()
        self.assertGreater(cov[0, 0], diagonal[0, 0])

    def test_integrity(self):
        net = Network(self.data)
        for fault in ("repeat", "late", "unknown", "alias", "negative", "asymmetric", "nonfinite"):
            cfg = deepcopy(self.samples)
            rows, cov = cfg["samples"], cfg["covariance_m2"]
            if fault == "repeat":
                rows[1] = rows[0]
            elif fault == "late":
                rows[-1]["gps_ns"] += 1
            elif fault == "unknown":
                rows[0]["satellite"] = "X"
            elif fault == "alias":
                cfg["source_id"] = net.test
            elif fault == "negative":
                cov[0][0] = -.01
            elif fault == "asymmetric":
                cov[0][1] += .1
            else:
                cov[0][0] = float("nan")
            with self.assertRaises(ValueError, msg=fault):
                Radial(cfg, net)
        cfg = deepcopy(self.samples)
        cfg["samples"][14]["radius_m"] += 5.
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            solve(dict(self.data, radial_observations=cfg))

    def test_reported_sensitivity_matches_coherent_offset(self):
        data = dict(self.data, radial_observations=deepcopy(self.samples))
        original = solve(data)
        for r in data["radial_observations"]["samples"]:
            if r["satellite"] == "0":
                r["radius_m"] += .01
        changed = solve(data)
        def clocks(doc):
            return {(p["gps_ns"], b["satellite"], b["beam"]): b["clock_m"]
                    for p in doc["products"] for b in p["beams"]}
        a, b = clocks(original), clocks(changed)
        model = original["calibration"]["radial"]
        j = model["satellites"].index("0")
        for r in model["coherent_shift_response"]:
            key = r["gps_ns"], r["satellite"], r["beam"]
            self.assertAlmostEqual(b[key]-a[key], .01*r["clock_m_per_m"][j], delta=1.e-5)

    def test_pinned_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)/"radii"
            raw.write_text(json.dumps(self.samples))
            item = dict(path=raw.name, sha256=sha256(raw.read_bytes()).hexdigest())
            plan = Path(tmp)/"plan"
            plan.write_text(json.dumps(dict(radial_file=item)))
            self.assertEqual(load_plan(plan)["radial_observations"], self.samples)
            raw.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "Changed"):
                load_plan(plan)

    def test_paired_study(self):
        doc = json.loads((Path(__file__).resolve().parents[1]/"docs/radial-study.json").read_bytes())
        self.assertTrue(doc["synthetic_only"])
        self.assertEqual(len(doc["trials"]), 100)
        result = summarize(doc["trials"])
        for key in ("code", "independent", "biased"):
            self.assertEqual(result[key]["solved"], doc["summary"][key]["solved"])
            self.assertAlmostEqual(result[key]["beam_rms_m"], doc["summary"][key]["beam_rms_m"])


if __name__ == "__main__":
    unittest.main()
