"""Check the wrapped-phase diagnostic against direct time-domain faults."""
import unittest

import numpy as np

from starloc_phase import FS, HALF, N, change, cohort, panels, split_phasors, summarize


class PhaseTests(unittest.TestCase):
    def setUp(self):
        self.hz = 46543.123
        t = np.arange(N)/FS
        self.x = np.exp(2j*np.pi*(self.hz*t+np.array([.9, .4, .03])[:, None]))

    def test_wrapping_and_common_phase(self):
        self.x[:, HALF:] *= np.exp(2j*np.pi*.316)
        result = panels(self.x, self.hz)
        np.testing.assert_allclose(result["original"], 0., atol=1e-12)
        np.testing.assert_allclose(result["channel1_constant"], 0., atol=1e-12)
        np.testing.assert_allclose(result["channel1_step"], [-.1, 0, .1], atol=1e-12)
        np.testing.assert_allclose(result["channel1_late"], [-.05, 0, .05], atol=1e-12)
        self.x[1, HALF:] *= np.exp(2j*np.pi)
        np.testing.assert_allclose(change(split_phasors(self.x, self.hz)), 0., atol=1e-12)

    def test_direct_injection_equivalence(self):
        self.x += np.random.default_rng(1).normal(size=self.x.shape)*.5
        result = panels(self.x, self.hz)
        for key, start in [("constant", 0), ("step", HALF), ("late", 3*N//4)]:
            data = self.x.copy()
            data[1, start:] *= np.exp(2j*np.pi*.90)
            expected = change(split_phasors(data, self.hz))
            np.testing.assert_allclose(result["channel1_"+key], expected, atol=1e-12)

    def test_count_only_originally_stable_affected_pairs(self):
        records = [{"panels": panels(self.x, self.hz)}]
        review = summarize(records)
        self.assertEqual(review["stats"]["original"]["pair_count"], 3)
        self.assertEqual(review["initially_within"], 2)
        self.assertEqual(review["still_within_constant"], 2)
        self.assertEqual(review["still_within_step"], 0)

    def test_holdout_does_not_reuse_previous_extension(self):
        ready = {("obs_2", i) for i in range(3)} | {("obs_9", 0)}
        self.assertEqual(cohort(ready, True, None), {"obs_2"})
        self.assertEqual(cohort(ready, False, "obs_8"), {"obs_8"})
        for name in ("obs_2", "obs_11"):
            with self.assertRaises(ValueError):
                cohort(ready, False, name)

    def test_invalid_inputs(self):
        for data in (self.x[:2], np.zeros_like(self.x), self.x*np.nan):
            with self.assertRaises(ValueError):
                split_phasors(data, self.hz)
        with self.assertRaises(ValueError):
            split_phasors(self.x, FS/2)


if __name__ == "__main__":
    unittest.main()
