"""Regression tests of the GNSS ambiguity and double-difference path."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"

import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import network_arc as arc
from carrier_study import case
from phase_lambda import candidates, reduce_ambiguities


class IntegerTests(unittest.TestCase):
    def test_correlated_ranking_in_original_units(self):
        q = np.array([[1., .98], [.98, 1.]])
        result = candidates([1.2, 1.5], q)
        self.assertEqual(result["candidates"], [[1, 1], [2, 2]])
        np.testing.assert_allclose(result["distances"], [2.37373737, 2.67676768])
        z, l, d = reduce_ambiguities(q)
        self.assertAlmostEqual(abs(np.linalg.det(z)), 1.)
        np.testing.assert_allclose(z.T @ q @ z, l.T @ np.diag(d) @ l)

    def test_exhaustive_top_two_with_integer_offsets(self):
        shifts = np.array([-123456, 20000, 0, 7777])
        grid = np.indices((9,)*4).reshape(4, -1).T-4+shifts
        for seed in range(60):
            rng = np.random.default_rng(seed)
            a = rng.normal(size=(4, 4))
            q = a @ a.T + .22*np.eye(4)
            y = shifts + rng.uniform(-.5, .5, 4)
            result = candidates(y, q)
            e = grid-y
            distances = np.einsum("ij,ij->i", e @ np.linalg.inv(q), e)
            best = np.argsort(distances)[:2]
            np.testing.assert_array_equal(result["candidates"], grid[best])
            np.testing.assert_allclose(result["distances"], distances[best], atol=1e-9)

    def test_ties_and_limits(self):
        self.assertEqual(candidates([.5], [[1.]])["distances"], [.25, .25])
        with self.assertRaisesRegex(ValueError, "budget"):
            candidates([0., 0.], np.eye(2), max_nodes=1)
        with self.assertRaises(np.linalg.LinAlgError):
            candidates([0., 0.], np.ones((2, 2)))


def satellite_rows(doc):
    return [next(r for r in epoch["observations"] if r["station"] == "test"
                 and r["satellite"] == "1") for epoch in doc["epochs"]]


class PhaseTests(unittest.TestCase):
    def test_double_difference_covariance(self):
        d, _ = case(0, .0002)
        net = arc.Network(d)
        user = arc.User(net, net.calibrate(), d["carrier"])
        factor = .0002**2
        noise = user.carrier.noise
        self.assertAlmostEqual(noise[0, 0]/factor, 4.)
        self.assertAlmostEqual(noise[0, 1]/factor, 2.)
        self.assertEqual(noise[0, 6], 0.)
        _, h, g = user.linearize(user.initial())
        self.assertTrue(np.all(h[-30:, 3:user.free] == 0.))
        r = user.uncertainty(g)
        self.assertGreater(np.linalg.norm(r[:35, -30:]), 0.)
        self.assertGreater(np.linalg.norm(r[35:70, -30:]), 0.)
        np.linalg.cholesky(r)

    def test_integer_fix_and_frozen_truth(self):
        d, t = case(0, .0002)
        fixed = arc.solve(d, fix=True)
        self.assertEqual(fixed["carrier"]["status"], "fixed")
        check = arc.score(fixed, t)
        self.assertEqual(check["wrong_integer_arcs"], 0)
        self.assertLess(check["error_3d_m"], .001)
        t["phase_dd"]["epochs"][-1]["cycles"]["1"] += 1
        self.assertEqual(arc.score(fixed, t)["wrong_integer_arcs"], 1)
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp)/"truth.json"
            f.write_text(json.dumps([t]))
            result = arc.batch([d], f, fix=True)
            self.assertEqual(result["summary"]["fixed_checked"], 1)
            self.assertEqual(result["summary"]["false_fixes"], 1)
            self.assertEqual(result["arcs"][0]["test_ecef_m"], fixed["test_ecef_m"])

    def test_float_only_and_calibration_gate(self):
        d, _ = case(0, .0002)
        floating = arc.solve(d)
        self.assertEqual(floating["carrier"]["status"], "float")
        d["carrier"]["integer_calibrated"] = False
        unavailable = arc.solve(d, fix=True)
        self.assertEqual(unavailable["test_ecef_m"], floating["test_ecef_m"])
        self.assertNotIn("fixed_cycles", unavailable["carrier"])
        with self.assertRaises(ValueError):
            arc.solve(d, fix=True, ouca=False)
        weak, _ = case(0, .005)
        self.assertEqual(arc.solve(weak, fix=True)["carrier"]["status"], "float")

    def test_phase_rejection_and_new_lock(self):
        d, t = case(0, .0002, "slip")
        rejected = arc.solve(d, fix=True)
        self.assertEqual(rejected["carrier"]["status"], "code_only")
        self.assertNotIn("fixed_cycles", rejected["carrier"])
        for row, truth in zip(satellite_rows(d)[2:], t["phase_dd"]["epochs"][2:]):
            row["phase"]["arc"] = "lock2"
            truth["cycles"]["1"] += 1
        recovered = arc.solve(d, fix=True)
        self.assertEqual(len(recovered["carrier"]["arcs"]), 7)
        self.assertEqual(recovered["carrier"]["status"], "float")
        self.assertIn("lock", recovered["carrier"]["calibration_issue"])

    def test_invalid_pairs_and_wavelength(self):
        clean, _ = case(0, .0002)
        for fault in ("base", "pivot", "arc", "wavelength", "beam"):
            d = copy.deepcopy(clean)
            row = satellite_rows(d)[0]
            if fault == "base":
                d["carrier"]["base"] = "test"
            elif fault == "pivot":
                d["carrier"]["pivot"] = "unavailable"
            elif fault == "arc":
                row["phase"]["arc"] = ""
            elif fault == "wavelength":
                row["phase"]["wavelength_m"] *= 1.01
            else:
                row["beam"] = "1"
            with self.assertRaises(ValueError, msg=fault):
                arc.solve(d, fix=True)

    def test_phase_only_bias_does_not_touch_network(self):
        d, _ = case(0, .002)
        biased, truth = case(0, .002, "bias")
        first = arc.solve(d, fix=True)
        second = arc.solve(biased, fix=True)
        self.assertEqual(first["products"], second["products"])
        self.assertEqual(second["carrier"]["status"], "float")
        self.assertIn("disagree", second["carrier"]["reason"])
        self.assertNotIn("wrong_integer_arcs", arc.score(second, truth))

    def test_unavailable_or_uncertain_channel_calibration_prevents_fix(self):
        d, _ = case(0, .002, "uncertain")
        net = arc.Network(d)
        user = arc.User(net, net.calibrate(), d["carrier"])
        # The same channel contributes half a cycle of systematic uncertainty
        # at every epoch, including the covariance between disjoint samples.
        self.assertAlmostEqual(user.carrier.noise[0, 6], (.5*user.carrier.wavelength)**2)
        self.assertEqual(arc.solve(d, fix=True)["carrier"]["status"], "float")
        d["carrier"]["calibration"].pop()
        rejected = arc.solve(d, fix=True)["carrier"]
        self.assertEqual(rejected["status"], "float")
        self.assertIn("calibration", rejected["reason"])

    def test_apply_independent_phase_calibration(self):
        d, truth = case(0, .002, "calibrated")
        result = arc.solve(d, fix=True)
        self.assertEqual(result["carrier"]["status"], "fixed")
        self.assertEqual(arc.score(result, truth)["wrong_integer_arcs"], 0)
        d["carrier"]["calibration"].append(d["carrier"]["calibration"][0])
        with self.assertRaisesRegex(ValueError, "calibration"):
            arc.solve(d, fix=True)


if __name__ == "__main__":
    unittest.main()
