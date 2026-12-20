"""Reversal metrology, holdout and end-to-end ambiguity regression."""
import copy
import unittest

import numpy as np

from arc_study import fixture
from network_arc import Network, User, solve, score
from phase_reference import estimate
from split_study import inject, reference


class ReversalTests(unittest.TestCase):
    def setUp(self):
        self.times = [1000000000000+i*1000000000 for i in range(5)]
        self.channel = reference(dict(station="A", satellite="1", beam="2"), .026, self.times,
                                 bias=.9, slope=-.042, splitter=.37)

    def calibrated(self, data):
        return estimate([data], self.times, .026)["A", "1", "2"]

    def test_identifiable_and_not_folded(self):
        result = self.calibrated(self.channel)
        self.assertAlmostEqual(result["bias_cycles"], .90)
        self.assertAlmostEqual(result["slope_cycles_per_c"], -.042)
        self.assertAlmostEqual(result["splitter_cycles"], .37)
        self.assertAlmostEqual(result["epochs"][0]["bias_cycles"], 1.11)
        self.assertAlmostEqual(result["epochs"][-1]["bias_cycles"], .69)
        self.assertAlmostEqual(result["sigma_cycles"], .042*.02)
        for m in self.channel["measurements"][12:]:
            m["observed_cycles"] += .03
        held = self.calibrated(self.channel)
        self.assertEqual(held["epochs"], result["epochs"])
        self.assertAlmostEqual(held["max_check_cycles"], .03)

    def test_reversal_identity_and_temperature_veto(self):
        for i, k, value in [(2, "route", "AB"), (19, "temperature_c", 34.),
                            (4, "temperature_c", 24.), (1, "temperature_c", float("nan")),
                            (13, "reference_chain", "another"), (17, "source_id", "other"),
                            (18, "route", "BA"), (19, "sensor_id", "spare")]:
            row = copy.deepcopy(self.channel)
            row["measurements"][i][k] = value
            with self.assertRaises(ValueError, msg=k):
                self.calibrated(row)
        for m in self.channel["measurements"][:12]:
            m["temperature_c"] = 25.
        with self.assertRaisesRegex(ValueError, "temperature"):
            self.calibrated(self.channel)

    def test_noise_propagation_is_joint(self):
        d, _ = fixture(0, .01, phase_sigma=.002)
        inject(d, "calibrated", 0)
        net = Network(d)
        user = User(net, net.calibrate(), d["carrier"])
        c = user.carrier
        channel = c.corrections["test", "1", "0"]
        f = np.array([e["fit_factors_cycles"] for e in channel["epochs"]])
        self.assertGreater(np.linalg.norm(f), 0.)
        q = c.wavelength**2*(channel["sigma_cycles"]**2+f @ f.T)
        self.assertAlmostEqual(c.noise[0, 6], q[0, 1], places=17)
        self.assertAlmostEqual(c.noise[0, 24], q[0, 4], places=17)
        self.assertNotEqual(q[0, 1], q[0, 4])

    def test_held_integers_and_monitor_bypass(self):
        doc, truth = fixture(0, .01, phase_sigma=.002)
        net = Network(doc)
        from network_arc import position
        cal = net.calibrate()
        for mode in ("calibrated", "no_swap", "legacy", "out_of_range", "sensor_shift",
                     "post_shift", "detected", "pilot_bypass", "downstream", "preexisting", "shared_whole", "shared_pair"):
            d = copy.deepcopy(doc)
            inject(d, mode, 0)
            result = position(Network(d), cal, d["carrier"], fix=True)
            checked = score(result, truth)
            if mode == "calibrated":
                self.assertEqual(checked["wrong_integer_arcs"], 0)
            elif mode == "shared_pair":
                # A common shift upstream of both receivers is invisible.
                self.assertGreater(checked["wrong_integer_arcs"], 0)
            else:
                self.assertNotEqual(result["carrier"]["status"], "fixed", mode)

    def test_no_missing_metadata_or_fake_reference(self):
        d, _ = fixture(0, .01, phase_sigma=.002)
        r = d["carrier"]["evidence"][0]
        del r["measurements"][17]["temperature_c"]
        self.assertNotEqual(solve(d, fix=True)["carrier"]["status"], "fixed")
        r["split_reference"]["reference_chain"] = r["chain"]
        with self.assertRaisesRegex(ValueError, "chain"):
            estimate([r], self.times, d["carrier"]["wavelength_m"])


if __name__ == "__main__":
    unittest.main()
