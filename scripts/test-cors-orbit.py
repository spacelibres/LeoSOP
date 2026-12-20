"""Test confounding, separate orbit information, clock datum and provenance."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from cors_orbit import DAYS, KNOTS, PANELS, evaluate, probe, solve, summarize


class OrbitControl(unittest.TestCase):
    def setUp(self):
        self.nom = {s: np.array([26000000., 0., 0., 0.]) for s in range(5)}
        self.rows = {(i, s): (np.array([1., 0., 0.]), i-.03*s, .03)
                     for s in self.nom for i in range(7)}
        self.obs = {s: 0. for s in self.nom}

    def test_aligned_injections(self):
        for name, fraction in zip(PANELS, (0., .5, 1.), strict=True):
            fit = solve(self.rows, self.nom, self.obs, name)
            np.testing.assert_allclose(fit[:, 3], np.arange(5)*.03, atol=1.e-10)
            m = probe(self.rows, self.nom, self.obs, name, fit)
            self.assertAlmostEqual(m["signal_only"], -.1)
            self.assertAlmostEqual(m["both"], -.1*(1-fraction))
            self.assertAlmostEqual(m["external_only"], .1*fraction)

    def test_missing_and_disconnected(self):
        for obs in ({}, {**self.obs, 3: float("nan")}):
            with self.assertRaises(ValueError):
                solve(self.rows, self.nom, obs, "equal")
        with self.assertRaisesRegex(ValueError, "Disconnected"):
            solve({k: v for k, v in self.rows.items() if (k[0] < 4) == (k[1] < 2)},
                  self.nom, self.obs, "external")

    def test_score_only(self):
        product = {s: np.array([v]) for s, v in self.nom.items()}
        predictions = {p: list(self.nom.values()) for p in PANELS}
        rec = dict(gps_s=0, satellites=list(self.nom), estimates=deepcopy(predictions))
        product[1][0, 3] = np.nan
        product[2][0, 0] += .01
        evaluate([rec], product)
        for p in PANELS:
            np.testing.assert_array_equal(rec["estimates"][p], predictions[p])
            self.assertEqual(len(rec["errors"][p]["clock_m"]), 4)
            self.assertAlmostEqual(rec["errors"][p]["radial_m"][2], -.01)

    def test_all_knots(self):
        path = Path(__file__).resolve().parents[1]/"docs/cors-orbit-study.json"
        data = json.loads(path.read_bytes())
        self.assertFalse(data["independent_sensor_truth"])
        self.assertEqual([(r["day"], r["gps_s"]) for r in data["records"]],
                         [(d, 900*k) for d in DAYS for k in KNOTS])
        result = summarize(data["records"])
        for p in PANELS:
            for key in ("radial_m", "clock_m"):
                actual = result["panels"][p][key]
                expected = data["summary"]["panels"][p][key]
                self.assertEqual(actual["count"], expected["count"])
                self.assertAlmostEqual(actual["rms"], expected["rms"])


if __name__ == "__main__":
    unittest.main()
