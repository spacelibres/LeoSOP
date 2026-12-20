"""Reproducible checks of held-out knots, clock datum and network accounting."""
import json
from pathlib import Path
import unittest

import numpy as np

from cors_net import DAYS, KNOTS, MODELS, errors, estimate, phase_change, polynomial, prune


class NetworkTests(unittest.TestCase):
    def test_blind_knots_including_edges(self):
        x = np.arange(96, dtype=float)
        grid = np.column_stack([x, x**2, x**3, x**4])
        for i in (5, 37, 91):
            for count in (8, 12):
                expected = polynomial(grid, i, count)
                hidden = grid.copy()
                hidden[i] = np.nan
                np.testing.assert_array_equal(polynomial(hidden, i, count), expected)
                np.testing.assert_allclose(expected[0], grid[i, :3], atol=1.e-6)

    def test_datum_and_sign(self):
        obs = {}
        rng = np.random.default_rng(4)
        for i in range(8):
            for j in range(5):
                u = rng.normal(size=3)
                obs[i, j] = (u/np.linalg.norm(u), i*.012-j*.1, .03)
        solution = estimate(obs)
        self.assertEqual(solution["rank"], solution["parameters"])
        shifted = estimate({k: (u, y+20., s) for k, (u, y, s) in obs.items()})
        for j in range(5):
            for mode in MODELS[1:]:
                a, b = [np.array(sol["updates"][mode][j]) for sol in (solution, shifted)]
                np.testing.assert_allclose(a-b, [0, 0, 0, 20], atol=1.e-9)
                if mode != "bounded":
                    np.testing.assert_allclose(a, [0, 0, 0, j*.1], atol=1.e-9)

    def test_network_and_phase_exclusions(self):
        edges = {(i, j): (np.array([1., 0., 0.]), 0., .03) for i in range(5) for j in range(4)}
        disconnected = dict(edges)
        disconnected.update({(i+5, j+4): v for (i, j), v in edges.items()})
        with self.assertRaisesRegex(ValueError, "Disconnected"):
            estimate(disconnected)
        del edges[0, 0]
        self.assertFalse(prune(edges))
        a = (1., 2., 3., False)
        self.assertAlmostEqual(phase_change([a, (0., 3., 4., False)]), 1.)
        for b in (None, (1., 2., None, False), (1., 2., 3., True), (1., 3., 3., False)):
            self.assertIsNone(phase_change([a, b]))

    def test_missing_clock_and_datum(self):
        record = dict(satellites=["a", "b", "c"],
                      nominal={s: [0., 0., 0., 12.] for s in "abc"},
                      updates={m: {s: [0.]*4 for s in "abc"} for m in MODELS[1:]})
        final = {s: np.zeros((1, 4)) for s in "abc"}
        final["a"][0, 3] = np.nan
        r = errors(record, final, 0)
        self.assertEqual(r["clock_ids"], ["b", "c"])
        self.assertEqual(r["errors"]["joint"]["relative_clock_m"], [0., 0.])

    def test_artifact(self):
        data = json.loads((Path(__file__).resolve().parents[1]/"docs/cors-net-study.json").read_bytes())
        self.assertEqual(set(map(int, data["days"])), set(DAYS))
        for day in data["days"].values():
            for n, records in day["epochs"].items():
                self.assertEqual([i["gps_s"] for i in records], [k*900 for k in KNOTS])
                original = day["summary"][n]
                rows = [r for r in records if "failure" not in r]
                self.assertEqual(sum(i["rows"] for i in rows), original["rows"])
                self.assertEqual(len(rows), original["solved"])
                for model in MODELS:
                    for field, ids in (("orbit_m", "orbit_ids"), ("relative_clock_m", "clock_ids")):
                        a = [x for r in rows for x in r["errors"][model][field]]
                        self.assertEqual(len(a), sum(len(i[ids]) for i in rows))
                        stats = original["panels"][model][field]
                        self.assertEqual(len(a), stats["count"])
                        self.assertAlmostEqual(np.sqrt(np.mean(np.square(a))), stats["rms"])


if __name__ == "__main__":
    unittest.main()
