"""Independent checks of short-arc geometry, covariance and truth isolation."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"

import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import arc_orbit as orbit
from arc_study import fixture
import network_arc as arc


class ArcTests(unittest.TestCase):
    def test_j2_variational_rotation_and_retarded_jacobian(self):
        y = np.array([6875000., 250000., -540000., 0., 6412., 3141.])
        site = np.array([6370000., -71000., 82000.])
        time = np.array([1., 32., 170.])

        def obs(z):
            path = orbit.propagate(z[:6], 171.)
            return orbit.geometry(path, time, np.tile(z[6:], (3, 1)))

        z = np.r_[y, site]
        p, v, dp, dv = obs(z)
        for i in range(9):
            h = .001 if 3 <= i < 6 else .4
            diff = np.eye(9)[i]*h
            pp, vp, *_ = obs(z+diff)
            pm, vm, *_ = obs(z-diff)
            np.testing.assert_allclose((pp-pm)/(2*h), dp[:, i], atol=4e-6, rtol=1e-6)
            np.testing.assert_allclose((vp-vm)/(2*h), dv[:, i], atol=4e-8, rtol=2e-7)
        self.assertTrue((p > 500000).all())
        self.assertTrue(np.isfinite(v).all())

    def test_independent_rotating_simulator_and_clock_datum(self):
        for rate in [True, False]:
            data, truth = fixture(2, 0., rate=rate)
            result = arc.solve(data)
            metrics = arc.score(result, truth)
            for k in ("orbit_3d_rms_m", "beam_rms_m", "velocity_3d_rms_mps", "error_3d_m"):
                self.assertLess(metrics[k], .0001)
            self.assertEqual(result["calibration"]["dof"], 355)
            self.assertTrue(all(r["receiver_clock_m"]["R0"] == 0 for r in result["products"]))
            self.assertTrue(all((d is not None) == rate for d in result["drift_mps"]))
            with self.assertRaisesRegex(ValueError, "datum"):
                arc.score(result, dict(truth, anchor="wrong"))

    def test_no_test_data_in_the_reference_adjustment(self):
        data, _ = fixture()
        a = arc.solve(data)
        for e in data["epochs"]:
            for r in e["observations"]:
                if r["station"] == "test":
                    r["corrected_range_m"] += 500.
                    r["range_rate_mps"] -= 2.
        b = arc.solve(data)
        self.assertEqual(a["products"], b["products"])
        np.testing.assert_allclose(a["test_ecef_m"], b["test_ecef_m"], atol=2e-6, rtol=0)
        np.testing.assert_allclose(np.subtract(b["clock_m"], a["clock_m"]), 500., atol=1e-6)

    def test_time_and_range_rate_cross_covariance(self):
        data, _ = fixture(10)
        net = arc.Network(data)
        user = arc.User(net, net.calibrate())
        _, _, g = user.linearize(user.initial())
        r = user.uncertainty(g)
        n = len(net.held)
        self.assertGreater(np.linalg.norm(r[:n, n:]), 1e-12)
        self.assertGreater(abs(r[0, 7]), 1e-12)
        np.linalg.cholesky(r)
        # Direct whitening by the square-root factor of the reference covariance.
        root = g @ np.linalg.cholesky(user.cov)
        np.testing.assert_allclose(r, user.noise+root @ root.T, atol=1e-14)
        x, cov, _ = user.estimate()
        self.assertTrue(np.isfinite(x).all())
        self.assertGreater(np.trace(cov), np.trace(user.estimate(ouca=False)[1]))

    def test_reject_bad_arcs(self):
        original, _ = fixture()
        for case in ("reordered", "start", "station", "beam", "orbit", "rate", "rank"):
            d = copy.deepcopy(original)
            epochs = d["epochs"]
            if case == "reordered":
                epochs.reverse()
            elif case == "start":
                d["orbit_gps_ns"] = epochs[0]["gps_ns"]
            elif case == "station":
                epochs[-1]["references"]["R0"] = [1, 2, 3]
            elif case == "beam":
                epochs[1]["observations"][-1]["beam"] = "unseen"
            elif case == "orbit":
                d["orbit0"].pop("2")
            elif case == "rate":
                epochs[0]["observations"][-1]["rate_sigma_mps"] = -1
            else:
                for e in epochs:
                    for row in e["observations"]:
                        row["beam"] = "anchor" if row["station"] == "R0" else "other"
            with self.assertRaises(ValueError, msg=case):
                arc.solve(d)

    def test_arc_failures_and_truth_validation(self):
        d, t = fixture(2, 0.)
        bad = copy.deepcopy(d)
        bad["epochs"][0]["gps_ns"] += 1
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"truth.json"
            f.write_text(json.dumps([t]))
            with self.assertRaisesRegex(ValueError, "exactly one"):
                arc.batch([bad], f)
            f.write_text(json.dumps([t, dict(t, gps_ns=t["gps_ns"]+1)]))
            result = arc.batch([d, bad], f)
            self.assertEqual(result["summary"]["fraction_all"], .5)
            self.assertIn("failure", result["arcs"][1])
            with self.assertRaisesRegex(ValueError, "Repeated"):
                arc.batch([bad, bad])


if __name__ == "__main__":
    unittest.main()
