"""Independent comparisons of clock projection, missing modes, and held product scores."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from cors_clock import DAYS, KNOTS, PANELS, compare, projected, summarize, zenith


class ClockTests(unittest.TestCase):
    @staticmethod
    def network(sigma=.05, aligned=False):
        rng = np.random.default_rng(17)
        rows, orbit = {}, {}
        for s in range(6):
            orbit[s] = [26000000., 0., 0., 0.]
            for i in range(12):
                u = np.array([1., 0., 0.]) if aligned else rng.normal(size=3)
                u /= np.linalg.norm(u)
                rows[i, s] = u, .01*i-.03*s+u[0]*.007, sigma
        return rows, orbit

    def test_indistinguishable_radial_and_clock(self):
        rows, orbit = self.network(aligned=True)
        r = projected(rows, orbit)
        self.assertEqual(r["updated_modes"], 0)
        for s, a in r["updates"].items():
            np.testing.assert_allclose(a, [0., 0., 0., .03*s-.007], atol=1.e-12)
            self.assertAlmostEqual(r["geometry"][s]["absolute_column_cosine"], 1.)
            self.assertIsNone(r["geometry"][s]["radial_sigma_floor_m"])

    def test_strong_orbit_and_station_clock_invariance(self):
        rows, orbit = self.network(.00001)
        a = projected(rows, orbit)
        b = projected({k: (u, y+7.-3*k[0], w) for k, (u, y, w) in rows.items()}, orbit)
        self.assertEqual(a["updated_modes"], 18)
        for s, x in a["updates"].items():
            np.testing.assert_allclose(x, [.007, 0., 0., .03*s], atol=1.e-7)
            np.testing.assert_allclose(np.subtract(x, b["updates"][s]), [0., 0., 0., 7.], atol=1.e-10)

    def test_missing_support_and_heights(self):
        rows, orbit = self.network()
        with self.assertRaises(ValueError):
            projected({k: v for k, v in rows.items() if k[0] < 4}, orbit)
        with self.assertRaises(ValueError):
            projected(rows, orbit, np.nan)
        self.assertAlmostEqual(zenith(0.), 2.41)
        self.assertLess(zenith(2300.), zenith(1000.))
        with self.assertRaises(ValueError):
            zenith(float("nan"))

    def test_final_clock_effect_is_only_in_scoring(self):
        rows, orbit = self.network()
        fit = projected(rows, orbit)
        data = dict(satellites=list(orbit), nominal=orbit, gps_s=900,
                    models={p: fit["updates"] for p in PANELS[1:]})
        copy = deepcopy(data)
        truth = {s: np.tile(np.array(x), (2, 1)) for s, x in orbit.items()}
        truth[1][1, 3] = np.nan
        compare([data], truth)
        self.assertEqual(data["models"], copy["models"])
        self.assertEqual(len(data["orbit_ids"]), 6)
        self.assertEqual(len(data["clock_ids"]), 5)
        old = deepcopy(data["errors"])
        for x in truth.values():
            x[:, 3] += 200.
        compare([data], truth)
        for p in PANELS:
            np.testing.assert_allclose(data["errors"][p]["clock_m"], old[p]["clock_m"], atol=1.e-10)

    def test_complete_holdout(self):
        artifact = Path(__file__).resolve().parents[1]/"docs/cors-clock-study.json"
        doc = json.loads(artifact.read_bytes())
        self.assertEqual(tuple(map(int, doc["days"])), DAYS)
        rows = []
        for day in doc["days"].values():
            self.assertEqual([r["gps_s"] for r in day["epochs"]], [k*900 for k in KNOTS])
            rows.extend(day["epochs"])
        self.assertEqual(len(rows), len(DAYS)*len(KNOTS))
        check = summarize(rows)
        self.assertEqual(check["solved"], doc["summary"]["solved"])
        for panel in PANELS:
            for field in ("clock_m", "orbit_m"):
                a, b = (r["panels"][panel][field] for r in (check, doc["summary"]))
                self.assertEqual(a["count"], b["count"])
                self.assertAlmostEqual(a["rms"], b["rms"])
                self.assertAlmostEqual(a["p95"], b["p95"])


if __name__ == "__main__":
    unittest.main()
