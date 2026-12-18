"""Offline numerical controls. No measurement archive or network required."""
import math
import unittest
from unittest.mock import patch

import numpy as np
import starangle as sa


def orbit(index, _, seconds):
    # Independent analytic circular trajectories in a rotating frame.
    a = index * 1.17
    tilt = 0.042 + 0.015 * index
    p = np.array([math.cos(tilt), math.sin(tilt)*math.cos(a), math.sin(tilt)*math.sin(a)])
    v = np.cross(p, [0., math.sin(2*a), math.cos(2*a)])
    v /= np.linalg.norm(v)
    n = 0.0011
    s, c = np.sin(n*seconds[:, None]), np.cos(n*seconds[:, None])
    return 6921000.*(p*c+v*s), 6921000.*n*(v*c-p*s)


class FieldControl(unittest.TestCase):
    def test_duplicate_id_is_not_a_satellite(self):
        first = dict(tle={"SatelliteCatalogNumber": 55}, info=[[2, 1, -1000.]])
        other = dict(tle={"SatelliteCatalogNumber": 77}, info=[[2, 2, -1100.]])
        rows, ambiguous = sa.observed([first, first, other])
        self.assertEqual(list(rows), [(1, 77)])
        self.assertEqual(ambiguous, 2)
        self.assertEqual(sa.summarize([dict(fit=None)])["within_1cm"], 0)

    @patch.object(sa, "geometry", orbit)
    def test_recover_site_clock_offset_and_common_rate(self):
        site = np.array([6378137., 0., 0.])
        eph = dict(enumerate(range(6)))
        rows = {}
        for i in eph:
            p, v = orbit(i, None, np.arange(41.) + 0.65)
            rate = np.einsum("ij,ij->i", p-site, v) / np.linalg.norm(p-site, axis=1)
            for k, a in enumerate(np.diff(rate)):
                rows[k,i] = [k+1, i, -a*11.950e9 / 299792458. + 2.]
        x, rms = sa.solve(eph, None, rows)
        self.assertLess(np.linalg.norm(sa.ecef(*x[:2])-site), 0.01)
        self.assertAlmostEqual(x[2], .65, places=5)
        self.assertAlmostEqual(x[3], 2., places=4)
        self.assertLess(rms, 1e-4)


if __name__ == "__main__":
    unittest.main()
