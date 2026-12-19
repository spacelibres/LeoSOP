"""Offline timing controls, independent of the RF archives."""
import unittest
import numpy as np
import qin_timing as q


def row(t, x=None):
    state = dict(satellite_id=1, gps_second=1, gps_nano=t,
                 ecef_m=[t*1e-9 if x is None else x, 0, 0], velocity_mps=[1., 0., 0.])
    return dict(state=state)


class TimingTests(unittest.TestCase):
    def test_forward_quadratic_and_common_mask(self):
        t = np.arange(0., 3., .02)
        toa = t + t**2*1e-6
        toa[60] += .00055
        out = q.forward(toa)
        self.assertEqual(out["tested"], 100)
        self.assertEqual(out["retained"], 99)
        self.assertLess(out["quadratic"]["retained_rms_ns"], .001)
        self.assertGreater(out["quadratic"]["all_rms_ns"], 10000)
        self.assertGreater(out["linear"]["retained_rms_ns"], 100)

    def test_future_does_not_change_fit(self):
        t = np.arange(0., 2., .02)
        out = q.train(t, 0)
        t[60:] += 1e-4
        for key, params in q.train(t, 0).items():
            np.testing.assert_array_equal(params, out[key])
        with self.assertRaises(ValueError):
            q.forward([0., .1, .05, 1.2])

    def test_state_holdout_and_conflicts(self):
        ref = [row(0), row(0), row(500000000)]
        a, b = row(125000000), row(250000000)
        stats = q.holdout(ref, {"a": [a, b], "b": [a, row(0)]})
        self.assertEqual(stats["new_epochs"], 2)
        self.assertEqual(stats["total_epochs"], 4)
        self.assertEqual(stats["rms_3d_mm"], 0.)
        for bad in [row(0, 3.), row(600000000)]:
            with self.assertRaises(ValueError):
                q.holdout(ref, {"a": [bad]})

    def test_reference_does_not_absorb_iq_points(self):
        ref = [row(0), row(500000000)]
        # Deliberate 10 mm error in one of two held-out states.
        stats = q.holdout(ref, {"a": [row(125000000, .135), row(250000000)]})
        self.assertAlmostEqual(stats["max_3d_mm"], 10., places=5)
        self.assertAlmostEqual(stats["rms_3d_mm"], 10./np.sqrt(2), places=5)


if __name__ == "__main__":
    unittest.main()
