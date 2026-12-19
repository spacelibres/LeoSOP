"""Deterministic checks of the real GPS control. Network access is unnecessary."""
import gzip
import unittest
import tempfile
from pathlib import Path

import numpy as np

from cors_control import BASE, PANELS, TARGETS, common, fit, projector, score
from cors_observations import L1, L2, light_geometry, read_site, transmit_position


class CorsTests(unittest.TestCase):
    def test_polynomial_orbit_and_no_extrapolation(self):
        grid = np.arange(12.)
        def xyz(t):
            return np.column_stack((t**4, 2*t**2, 1-t))
        query = np.array([.001, 4.234, 6.995, 10.999])
        np.testing.assert_allclose(transmit_position(xyz(grid), query*900), xyz(query), atol=1e-10)
        with self.assertRaisesRegex(ValueError, "coverage"):
            transmit_position(xyz(grid), np.array([-.1]))

    def test_three_station_common_view(self):
        grid = {k: {0: {"G01": 1, "G02": 2}} for k in (BASE, *TARGETS)}
        del grid[TARGETS[0]][0]["G01"]
        self.assertEqual(common(grid), {0: ["G02"]})
        grid[BASE][30] = {}
        with self.assertRaisesRegex(ValueError, "misaligned"):
            common(grid)

    def test_mixed_rinex_and_ignored_header_position(self):
        def header(text, field):
            return text.ljust(60)+field+"\n"
        lines = [header(BASE, "MARKER NAME"), header(" "*20+"test", "ANT # / TYPE"),
                 header("INVALID", "APPROX POSITION XYZ"),
                 header(" "*48+"GPS", "TIME OF FIRST OBS"),
                 header("     3    C1    L1    L2", "# / TYPES OF OBSERV"), header("", "END OF HEADER")]
        for t in range(0, 86400, 30):
            time = f" 25 01 01 {t//3600:02d} {t//60%60:02d} {t%60:10.7f}  0 13"
            lines.append(time+"E01"*12+" 0.000123456\n"+" "*32+"G01\n")
            lines.append("\n"*12+f"{23000000.:14.3f}  {110000000.:14.3f}1 {86000000.:14.3f}  \n")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"site.gz"
            with gzip.open(path, "wt") as f:
                f.writelines(lines)
            antenna, rows, clocks = read_site(path, BASE)
            self.assertEqual(antenna, "test")
            self.assertEqual(rows[30]["G01"], (23000000., 110000000.*L1, 86000000.*L2, True))
            self.assertAlmostEqual(clocks[0], .000123456)

    def test_clock_and_float_arc_elimination(self):
        rng = np.random.default_rng(3)
        t = np.repeat(np.arange(15), 7)
        labels = np.arange(len(t)) % 7
        labels[(t >= 7) & (labels == 0)] = 7
        proj = projector(t, labels)
        nuisance = rng.normal(size=15)[t]*50000+rng.normal(size=8)[labels]*1000
        np.testing.assert_allclose(proj(nuisance[:, None]), 0., atol=1e-8)
        sat = rng.normal(size=(len(t), 3))*20000000
        base = np.array([6100000., 1400000., 500000.])
        true = base + [30., -24., 80.]
        r0, _ = light_geometry(sat, base)
        r1, _ = light_geometry(sat, true)
        result = fit(base, sat, r0, r1-r0+nuisance, proj)
        np.testing.assert_allclose(result["ecef_m"], true, rtol=0, atol=1e-6)
        with self.assertRaisesRegex(ValueError, "Unobservable"):
            fit(base, sat, r0, r1-r0, np.zeros_like)

    def test_frozen_solution_does_not_read_references(self):
        records = [dict(target=site, **{k: dict(ecef_m=[1., 2., 3.]) for k in PANELS}) for site in TARGETS]
        refs = {k: ("type", np.array([1., 2., 3.])) for k in TARGETS}
        antennas = {k: "type" for k in TARGETS}
        a, _ = score(records, refs, antennas, np.zeros(3))
        refs["GODS"][1][0] += 10
        b, _ = score(records, refs, antennas, np.zeros(3))
        self.assertEqual(a["GODS"]["code_timed"]["rms_m"], 0.)
        self.assertEqual(b["GODS"]["code_timed"]["rms_m"], 10.)
        self.assertNotIn("error_3d_m", records[0]["code_timed"])


if __name__ == "__main__":
    unittest.main()
