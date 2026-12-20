"""Frozen holdouts, correct time and velocity units, and blind station recovery."""
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np
from scipy.interpolate import CubicHermiteSpline

from arc_orbit import C
from field_controls import ROOT
from swarm_orbit import elements, orbit, reference_path, summarize
from swarm_sites import locate, seed_xyz, slant


class SwarmOrbitTests(unittest.TestCase):
    def test_complete_gps_day(self):
        data = ["#dV2026 IGc20"]+[""]*21
        data[12] = "%c M cc GPS"
        data[19] = "/* Setup SWARMA.test"
        for i in range(8640):
            data += [f"* 2026 10 06 {i//360} {i//6%60} {i%6*10}.0",
                     "PL47  6800.0000000     0.0000000     0.0000000",
                     "VL47     0.0000000-75000.0000000     0.0000000"]
        with TemporaryDirectory() as tmp:
            path = tmp+"/test.zip"
            with ZipFile(path, "w") as z:
                z.writestr("data.sp3", "\n".join(data+["EOF"]))
            spline = orbit(path, "20261006", "39452")
            np.testing.assert_allclose(spline(-18.), [6800000., 0., 0.])
            np.testing.assert_allclose(spline(-18., 1), [0., -7500., 0.])
            with self.assertRaises(ValueError):
                orbit(path, "20261007", "39452")
            with self.assertRaises(ValueError):
                orbit(path, "20261006", "39453")
            with self.assertRaises(ValueError):
                reference_path(spline, 0.)(np.array([86400.]))
        with self.assertRaises(ValueError):
            elements(data[-1], "PL47")

    def test_ground_position_without_given_site(self):
        xyz = np.array([6371000., 0., 0.])
        blocks = []
        for k in range(3):
            times = np.arange(0., 76., 5.)
            t = np.arange(-10., 100., 5.)
            y = 7500.*(t-40.)
            z = np.full(len(t), (k-1)*270000.)
            p = np.column_stack((np.sqrt(6800000.**2-y*y-z*z), y, z))
            v = np.column_stack((-7500.*y/p[:, 0], np.full(len(t), 7500.), t*0.))
            path = CubicHermiteSpline(t, p, v, extrapolate=False)
            pressure = np.ones(len(times))*1000.
            pred = slant(reference_path(path, 0.), times, np.tile(xyz, (len(times), 1)), pressure, 532.)[0]
            self.assertTrue((pred/C < .01).all())
            blocks.append((path, times, pred, pressure, 532.))
        solution = locate(blocks)
        np.testing.assert_allclose(solution["ecef_m"], xyz, rtol=0., atol=1.e-4)
        self.assertAlmostEqual(solution["uniform_1mm_position_shift_m"], solution["refit_1mm_shift_m"], places=6)
        with self.assertRaises(ValueError):
            seed_xyz(np.ones((4, 3)), np.ones(4))

    def test_frozen_orbit_trials(self):
        reference = (ROOT/"docs/swarm-study.json").read_bytes().replace(b"\r\n", b"\n")
        original = json.loads(reference)["arcs"]
        report = json.loads((ROOT/"docs/swarm-orbit-study.json").read_bytes())
        self.assertEqual(sha256(reference).hexdigest(), report["frozen_study_sha256"])
        arcs, summary = report["arcs"], report["summary"]
        self.assertEqual(set(original)-set(arcs), set(summary["unavailable"]))
        self.assertEqual(len(arcs), 16)
        self.assertEqual(sum(len(a["laser_minus_sp3_m"]) for a in arcs.values()), 287)
        for key, row in arcs.items():
            for a, b in zip(original[key]["trials"], row["trials"], strict=True):
                self.assertEqual(a["holdout"], b["holdout"])
                self.assertEqual(a.get("failure"), b.get("failure"))
                if "failure" not in a:
                    self.assertEqual(len(b["after_m"]), len(a["indices"]))
                    self.assertEqual(len(b["before_m"]), len(a["indices"]))
        for field in ("future", "station"):
            actual = summarize(arcs, field)
            for key, expected in summary[field].items():
                if isinstance(expected, dict):
                    for metric, value in expected.items():
                        self.assertAlmostEqual(actual[key][metric], value, places=9)
                else:
                    self.assertEqual(actual[key], expected)

    def test_all_sites_and_missed_errors(self):
        report = json.loads((ROOT/"docs/swarm-sites.json").read_bytes())
        rows = list(report["sites"].values())
        self.assertEqual(sum(r["points"] for r in rows), 287)
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum("failure" in r for r in rows), 1)
        for row in rows:
            if "failure" in row:
                continue
            actual = np.linalg.norm(np.subtract(row["reference_ecef_m"], row["ecef_m"]))
            self.assertAlmostEqual(actual, row["error_3d_m"])
            self.assertGreater(actual, .01)
            self.assertLess(abs(row["uniform_1mm_position_shift_m"]-row["refit_1mm_shift_m"]), .0001)
        self.assertEqual(sum(r.get("residual_rms_m", np.inf) <= .01 for r in rows), 5)
        self.assertEqual(report["summary"]["position_over_cm_given_small_residual"], 5)


if __name__ == "__main__":
    unittest.main()
