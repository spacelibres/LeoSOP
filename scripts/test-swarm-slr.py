"""Check the physical time convention and all laser validation partitions."""
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest

import numpy as np

from swarm_data import edc_block, station
from swarm_slr import C, observations, slant, summarize


class LaserTests(unittest.TestCase):
    def test_one_canonical_block(self):
        self.assertEqual(edc_block("<p class='code'>H1&nbsp;CRD<br>11  1<br>h9</p>"),
                         b"H1 CRD\n11 1\nh9\n")
        with self.assertRaises(ValueError):
            edc_block("<section>Page changed</section>")

    def test_two_way_clock_free(self):
        def inertial(t):
            z = np.zeros_like(t)
            return np.array([z+6871000., 7400.*t, z, z, z+7400., z])
        site = np.array([[6371000., 0., 0.]])
        args = [inertial, np.array([0.]), site, np.array([1000.]), np.array([532.])]
        r, elevation = slant(*args)
        self.assertAlmostEqual(elevation[0], 1., places=6)
        self.assertAlmostEqual(r[0], 500000.-.304+2.416, places=3)
        self.assertGreater(2*r[0]/C, .003)
        with self.assertRaises(ValueError):
            slant(inertial, args[1], -site, args[3], args[4])

    def test_sinex_active_station(self):
        snx = " 1234  A code L site 12345601\n 1234  A 2 C start 00:000:00000 mid\n"
        for k, v in zip("XYZ", (6371000., 0., 0.)):
            for tag, val, u in (("STA", v, "m"), ("VEL", .02, "m/y")):
                snx += f" 1 {tag}{k} 1234 A 2 15:001:00000 {u} 2 {val} .01\n"
        h2 = ["h2", "code", "1234", "56", "1"]
        a, flag = station(snx, h2, datetime(2016, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(flag)
        self.assertAlmostEqual(a[1], 365/365.25*.02)
        with self.assertRaises(ValueError):
            station(snx, h2[:3]+["77", "1"], None)

    def test_no_double_count(self):
        m = dict(tx=[1.], tof=[.002], site=[1., 0., 0.], pressure=[800.], wavelength_nm=532.,
                 station="A")
        with self.assertRaises(ValueError):
            observations([m, m])
        self.assertEqual(len(observations([m, dict(m, wavelength_nm=1064.)])[0]), 2)

    def test_frozen_holdouts(self):
        d = json.loads((Path(__file__).resolve().parents[1]/"docs/swarm-study.json").read_bytes())
        self.assertFalse(d["starlink"])
        self.assertEqual(len(d["sessions"]), 38)
        self.assertEqual(sum(s["count"] for s in d["sessions"]), 451)
        self.assertEqual(len(d["arcs"]), 22)
        for arc in d["arcs"].values():
            t = np.array(arc["tx_utc_s"])
            for r in arc["trials"]:
                self.assertEqual(len(t), r["training"]+r["withheld"])
                if "failure" in r:
                    self.assertLess(r["training"], 8)
                    continue
                condition = (t >= min(t)+.7*np.ptp(t) if r["holdout"] == "future"
                             else np.array(arc["station"]) == r["holdout"][8:])
                self.assertEqual(r["indices"], np.flatnonzero(condition).tolist())
                self.assertEqual(len(r["after_m"]), r["withheld"])
        for kind in ("future", "station"):
            a = summarize(d["arcs"], kind)
            self.assertAlmostEqual(d["summary"][kind]["after_m"]["rms"], a["after_m"]["rms"])


if __name__ == "__main__":
    unittest.main()
