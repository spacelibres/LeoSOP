"""Offline checks of sample continuity, cross-power and real replay accounting."""
import json
import unittest

import numpy as np

from starloc_coherence import DOCS, FS, N, WIDTH, compare, inspect_block, phasors, runs, summarize


class CoherenceTests(unittest.TestCase):
    def test_sample_gaps_identity_and_nonoverlap(self):
        a, b = {"a": 1., "b": 2.}, {"b": 1., "c": 2.}
        source = [(N, a, True), (N+1, a, False), (2*N, dict(a, b=3.), True),
                  (3*N, b, True), (4*N+1, b, True), (5*N+1, b, True)]
        self.assertEqual([len(s) for s in runs(source)], [2, 1, 2])
        self.assertEqual(runs([]), [])

    def test_heterodyne_and_channel_scale(self):
        hz = np.array([50000., -75000.])
        t = np.arange(N)/FS
        carrier = np.exp(2j*np.pi*hz[:, None]*t)
        direction = np.exp(2j*np.pi*np.array([[.03, .07, .1], [.08, -.02, .42]]))
        samples = direction.T @ carrier
        z = phasors(samples, hz)
        np.testing.assert_allclose(2*z/(N-1), direction, atol=1.e-9)
        block = np.tile(z, (WIDTH, 1, 1))
        scaled = block*np.array([1., 2., 5.])
        _, differences, quality = compare(block, scaled)
        np.testing.assert_allclose(differences, 0., atol=1.e-9)
        self.assertAlmostEqual(quality, 1.)

    def test_shared_and_single_label_step(self):
        rng = np.random.default_rng(11)
        sky = np.exp(2j*np.pi*rng.uniform(size=(WIDTH, 2, 1)))
        tones = sky*np.ones((1, 2, 3))
        control = np.ones_like(tones)*.01
        phases = tones.copy()
        phases[WIDTH//2:, 0, 1] *= np.exp(2j*np.pi*.90)
        for item in inspect_block(phases, control).values():
            self.assertAlmostEqual(item["max_abs_cycles"], .10)
            self.assertTrue(item["all_above"])
            self.assertFalse(item["within"])
        phases[WIDTH//2:, 1, 1] *= np.exp(2j*np.pi*.90)
        for item in inspect_block(phases, control).values():
            self.assertTrue(item["within"])
        with self.assertRaises(ValueError):
            inspect_block(tones[:-1], control)
        with self.assertRaises(ValueError):
            inspect_block(tones*0, control)

    def test_frozen_center_and_opposite_phases(self):
        tones = np.ones((WIDTH, 2, 3), complex)
        tones[0, 1, 2] = -1
        results = inspect_block(tones, tones*.2)
        self.assertEqual(results["10"]["min_coherence"], 1.)
        self.assertAlmostEqual(results["30"]["min_coherence"], 28/30)
        summary = summarize([dict(panels=results)])
        self.assertIsNone(summary["1"]["coherent_both"])

    def test_archived_block_and_window_inventory(self):
        def read(name):
            return json.loads((DOCS/f"starloc-{name}.json").read_bytes())
        arc, group = read("coherence"), read("common71")
        self.assertEqual(arc["summary"], summarize(arc["blocks"]))
        self.assertEqual(arc["raw_windows"], 3*WIDTH*arc["block_count"])
        self.assertIsNone(arc["receiver_fix"])
        self.assertFalse(arc["hardware_lock_verified"])
        self.assertEqual(len(arc["sessions"]), 7)
        self.assertEqual(read("coverage71")["complete_multi_epochs"], group["all_epochs"]["epochs"])
        for k, r in read("common")["sessions"].items():
            self.assertEqual(r, group["sessions"][k])
        for k, r in arc["sessions"].items():
            self.assertEqual(r["disjoint"], group["sessions"][k]["disjoint"]["epochs"])
            self.assertEqual(WIDTH*r["blocks"]+r["unused"], r["disjoint"])
        for block in arc["blocks"]:
            self.assertEqual(block["last_tick"]-block["first_tick"], N*(WIDTH-1))
        self.assertEqual(read("phase71")["holdout_non_midpoints"], "obs_1")


if __name__ == "__main__":
    unittest.main()
