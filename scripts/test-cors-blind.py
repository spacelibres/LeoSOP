"""Registration, data separation and discontinuity tests."""
import io
import json
from pathlib import Path
import unittest

import numpy as np

from cors_blind import DAYS, PAIRS, WINDOWS, allowed_names, cut_slips, freeze
from cors_observations import L1, break_arc, splice

DOCS = Path(__file__).resolve().parents[1]/"docs"


class BlindTests(unittest.TestCase):
    def test_lli(self):
        self.assertEqual([break_arc(c) for c in " 01234567"],
                         [False, False, True, True, True, False, True, True, True])
        with self.assertRaises(ValueError):
            break_arc("8")

    def test_no_truth_inputs(self):
        files = json.loads((DOCS/"cors-blind-sources.json").read_bytes())
        self.assertEqual(files.keys(), allowed_names())
        for ref, station in PAIRS:
            key = station.lower()+"_20.coord.txt"
            self.assertNotIn(key, files)
            with self.assertRaisesRegex(ValueError, "held coordinates"):
                freeze(dict(files, **{key: None}))

    def test_midfile_metadata(self):
        for stamp in (" "*28, " 25  1 19  1  0  0.0000000  "):
            event = stamp+"4  1\n"
            comment = "other post-header comments skipped".ljust(60)
            self.assertTrue(splice(io.StringIO(comment+"COMMENT\n"), event, 19))
            for bad in ("", comment+"MARKER NAME\n", "changed".ljust(60)+"COMMENT\n"):
                with self.assertRaises(ValueError):
                    splice(io.StringIO(bad), event, 19)

    def test_arc_cuts_preserve_clock(self):
        t = np.repeat([30, 60, 90], 5)
        labels = np.tile(np.arange(5), 3)
        y = t*2.
        arcs, count = cut_slips(t, labels, y)
        self.assertEqual(count, 0)
        np.testing.assert_array_equal(arcs, labels)
        y[[6, 11]] += L1
        arcs, count = cut_slips(t, labels, y)
        self.assertEqual(count, 1)
        self.assertEqual(arcs[6], arcs[11])
        self.assertNotEqual(arcs[6], arcs[1])

    def test_all_attempts_frozen(self):
        d = json.loads((DOCS/"cors-blind-frozen.json").read_bytes())
        expected = [(a, b, day, hour) for day in DAYS for a, b in PAIRS for hour in WINDOWS]
        self.assertEqual(expected, [(r["reference"], r["target"], r["day"], r["gps_hour"])
                                    for r in d["records"]])
        for r in d["records"]:
            self.assertNotIn("error_3d_m", r)
            self.assertNotEqual("failure" in r, "ecef_m" in r)


if __name__ == "__main__":
    unittest.main()
