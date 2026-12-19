"""Regression checks independent of network availability or ESA files."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"

from pathlib import Path
import tempfile
import unittest

import numpy as np

import arc_orbit as orbit
from arc_study import fixture
from field_controls import verify
from network_arc import score, solve
from sentinel_orbit import reference, vectors


class ForceTests(unittest.TestCase):
    def test_rotating_gradient(self):
        p = np.array([6800123., 456456., -2002020.])
        def force(point):
            return orbit.force(point, 243., "egm2008_70")
        g, gradient = force(p)
        numeric = np.column_stack([(force(p+v)[0]-force(p-v)[0])/2 for v in np.eye(3)])
        np.testing.assert_allclose(gradient, numeric, atol=1e-12)
        self.assertGreater(np.linalg.norm(g-orbit.gravity(p)[0]), .00001)
        with self.assertRaises(ValueError):
            orbit.force(p, 0., "typo")

    def test_propagated_partials_include_transmit_time(self):
        y = np.array([6875000., 250000., -540000., 0., 6412., 3141.])
        sites = np.tile([6370000., -71000., 82000.], (2, 1))
        def observe(z):
            path = orbit.propagate(z, 171., "egm2008_70")
            return orbit.geometry(path, np.array([1., 170.]), sites)
        _, _, dp, dv = observe(y)
        for i in range(6):
            h = .005 if i >= 3 else .4
            diff = np.eye(6)[i]*h
            pp, vp, *_ = observe(y+diff)
            pm, vm, *_ = observe(y-diff)
            np.testing.assert_allclose((pp-pm)/(2*h), dp[:, i], atol=4e-6, rtol=1e-6)
            np.testing.assert_allclose((vp-vm)/(2*h), dv[:, i], atol=4e-8, rtol=2e-7)

    def test_ecef_generator_and_inertial_solver(self):
        data, truth = fixture(2, 0., model="egm2008_70")
        result = solve(data)
        self.assertEqual(result["gravity_model"], "egm2008_70")
        check = score(result, truth)
        for field in ("beam_rms_m", "orbit_3d_rms_m", "error_3d_m"):
            self.assertLess(check[field], .0001)
        with self.assertRaisesRegex(ValueError, "gravity"):
            solve(dict(data, gravity_model="unknown"))

    def test_hermite_and_extrapolation(self):
        t = np.arange(0., 100., 10.)
        x = np.column_stack((t**3, t**2, t, 3*t**2, 2*t, t*0+1))
        np.testing.assert_allclose(reference(t, x, 5.), [125., 25., 5.])
        with self.assertRaisesRegex(ValueError, "coverage"):
            reference(t, x, [-.0001, 30.])

    def test_product_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"orbit.EOF"
            path.write_bytes(b"<Mission/>")
            with self.assertRaisesRegex(ValueError, "pinned"):
                verify(path, dict(bytes=10, sha256="0"*64))
            with self.assertRaisesRegex(ValueError, "Mission"):
                vectors(path, "POEORB")


if __name__ == "__main__":
    unittest.main()
