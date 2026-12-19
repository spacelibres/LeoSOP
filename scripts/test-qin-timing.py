"""Offline timing controls, independent of the RF archives."""
import unittest
import numpy as np
import qin_timing as q


def row(t, x=None):
    state = dict(satellite_id=1, gps_second=1, gps_nano=t,
                 ecef_m=[t*1e-9 if x is None else x, 0, 0], velocity_mps=[1., 0., 0.])
    return dict(state=state)


class TimingTests(unittest.TestCase):
    def test_no_future_or_iq_state_enters_orbit_initialization(self):
        import qin_orbit
        from arc_study import trajectory
        # The independent simulator uses rotating ECEF and another integrator.
        path = trajectory(np.array([6800000., 80000., 500000.]),
                          np.array([0., 6400., 3200.]), 1.)

        def sample(nano):
            y = path(nano*1e-9)
            return dict(state=dict(satellite_id=1, gps_second=1400000000, gps_nano=nano,
                                   ecef_m=y[:3].tolist(), velocity_mps=y[3:].tolist()))

        first, later, last = [sample(n) for n in (1, 300000003, 900000009)]
        iq = sample(600000007)
        sources = {"first": [iq, later], "second": [iq]}
        before = qin_orbit.forward([last, first, first, later], sources)
        self.assertEqual(before["withheld"]["position_m"]["count"], 2)
        self.assertEqual(before["additional_iq"]["position_m"]["count"], 1)
        self.assertLess(before["withheld"]["position_m"]["maximum"], 1e-5)
        later["state"]["ecef_m"][0] += 10
        after = qin_orbit.forward([last, first, later], sources)
        self.assertAlmostEqual(after["withheld"]["position_m"]["maximum"], 10., places=5)
        self.assertEqual(after["additional_iq"], before["additional_iq"])
        self.assertEqual(after["withheld"]["position_m"]["last"],
                         before["withheld"]["position_m"]["last"])
        self.assertFalse(after["independent_orbit_truth"])
        self.assertIsNone(after["receiver_fix"])
        with self.assertRaises(ValueError):
            qin_orbit.forward([first, last], {"bad": [sample(0)]})
        with self.assertRaises(ValueError):
            qin_orbit.forward([first, last], {"bad": [sample(1.25)]})
        iq["state"]["satellite_id"] = 2
        with self.assertRaises(ValueError):
            qin_orbit.forward([first, last], sources)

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
