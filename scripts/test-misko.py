"""Small negative and recovery controls for the public-data replay."""
import unittest

import numpy as np
import misko as m


def pair(case="one"):
    return [dict(case=case, algorithm=arm, raw_authority_sha256=case,
                 requested_raw_authority_sha256=case, physical_content_sha256=case,
                 release_100="0", elapsed_s="1", fitted_c_fix="True", fitted_c_error_km="0.2",
                 outcome="complete", c0_fix="True", c0_error_km="0.2")
            for arm in ("installed", "successor")]


class ReplayTests(unittest.TestCase):
    def test_failures_and_disjoint_subsets(self):
        a, b = pair(), pair("two")
        a[1].update(fitted_c_fix="False", fitted_c_error_km="", outcome="withheld")
        for r in b:
            r["release_100"] = "1"
        stats = m.paired(a + b)
        self.assertEqual(stats["all"]["attempts"], 2)
        self.assertEqual(stats["all"]["installed_only_km"], 1)
        self.assertEqual(stats["other"]["successor"]["fixes"], 0)
        self.assertIsNone(stats["other"]["successor"]["median_m"])

    def test_reject_mismatch_and_duplicate(self):
        for key in ["physical_content_sha256", "requested_raw_authority_sha256",
                    "release_100", "fitted_c_error_km", "elapsed_s"]:
            rows = pair()
            rows[1][key] = "nan"
            with self.assertRaises(ValueError):
                m.paired(rows)
        for rows in [pair()[:1], pair() + pair()]:
            with self.assertRaises(ValueError):
                m.paired(rows)

    def test_causal_clocks(self):
        r = dict(cutoff_utc_ns=20, origin_utc_ns=21, reference_position_used=False)
        prov = dict(element_epoch_utc_ns=18, collected_utc_ns=19, norad=1)
        m.causal(r, {"1": {"provenance": prov}})
        for key in ["element_epoch_utc_ns", "collected_utc_ns"]:
            with self.assertRaises(ValueError):
                m.causal(r, {"1": {"provenance": {**prov, key: 21}}})

    def test_bins_do_not_manufacture_synchrony(self):
        cov = m.coverage([0., 0., .2, .3, .4], [1, 1, 2, 3, 4])
        self.assertEqual(cov["max_exact"], 1)
        self.assertEqual(cov["seconds_four_plus"], 1)
        self.assertEqual(cov["seconds_empty"], 299)

    def test_alias_lift(self):
        self.assertAlmostEqual(m.lift(7, 7 - 250e6/1100), 7 - 250e6/1100)
        with self.assertRaises(ValueError):
            m.lift(7, 100)

    def test_control_requires_same_anchor(self):
        row = dict(case="A", RX1_ID="1", RX2_left_ID="2", RX2_right_ID="2",
                   RX2_left_weight="1", RX2_right_weight="0", interpolation_gap_s="0",
                   norad="10", projected_differential_hz="2", predicted_differential_hz="0")
        rows = [dict(row, method=method) for method in m.METHODS]
        self.assertEqual(m.contrast_stats(rows)["anchors"], 1)
        for bad in [rows[:-1], rows + rows[:1], [*rows[:-1], dict(rows[-1], RX2_left_ID="4")],
                    [dict(r, interpolation_gap_s="3") for r in rows]]:
            with self.assertRaises(ValueError):
                m.contrast_stats(bad)

    def test_doppler_fit_recovers_site_without_truth_input(self):
        # Analytic geometry with distinct track offsets and zero orbital error.
        from importlib import import_module
        orbit = import_module("test-starangle").orbit
        truth = [35., -120.]
        t = np.linspace(0., 200., 81)
        pos, vel = zip(*(orbit(i, None, t) for i in range(8)))
        p, v = np.vstack(pos), np.vstack(vel)
        fam = np.repeat(np.arange(8), len(t))
        f = np.full(len(p), 11.5e9)
        y = m.doppler(p, v, f, truth) + fam * 850.
        fit = m.solve(p, v, f, y, fam, fam, [35.3, -120.4], None)
        np.testing.assert_allclose(fit["site"], truth, atol=1e-6)
        from scipy.interpolate import CubicHermiteSpline
        grid = np.arange(-11., 212., .5)
        curves = {i: CubicHermiteSpline(grid, *orbit(i, None, grid)) for i in range(8)}
        times = np.tile(t, 8)
        fit = m.nonlinear(curves, times, fam, fam, f, y, [35.3, -120.4])
        np.testing.assert_allclose(fit["site"], truth, atol=1e-6)
        self.assertEqual(fit["max_abs_shift_s"], 0)
        # A common displacement within each satellite must move every track
        # together. Recovery should reduce scatter despite the phase prior.
        shifted = [orbit(i, None, t+(-1)**i*2) for i in range(8)]
        pp, vv = (np.vstack(a) for a in zip(*shifted))
        y = m.doppler(pp, vv, f, truth) + fam*850.
        fixed = m.solve(p, v, f, y, fam, fam, [35.3, -120.4], None)
        corrected = m.nonlinear(curves, times, fam, fam, f, y, [35.3, -120.4])
        self.assertLess(corrected["rms_hz"], fixed["rms_hz"])
        self.assertGreater(corrected["max_abs_shift_s"], 0)

    def test_reject_retroactive_orbit_in_causal_set(self):
        later = [dict(norad="X", median_prescan_to_later_3d_km="1",
                      median_xyz_to_later_3d_km="0.5")]
        retro = [dict(norad="X", update_available="1", median_utc_ns="100",
                      update_first_collected_ns="99")]
        with self.assertRaises(ValueError):
            m.rooftop(later, retro)


if __name__ == "__main__":
    unittest.main()
