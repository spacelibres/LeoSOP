"""Coverage audit must reject a missing epoch even if other totals look plausible."""
from copy import deepcopy
import json
import unittest

from starloc_complete import N, timeline, inventory
from starloc_common import DOCS


class CompleteTests(unittest.TestCase):
    def setUp(self):
        ticks = [N, 2*N, 3*N, 5*N, 6*N]
        self.data = {"A": (ticks, [1.]*5), "B": (ticks.copy(), [5000.]*5)}
        self.rows = [dict(tick=t, tones={"A": 1., "B": 5000.}, margin_db=[[1.]*3]*2,
                          disjoint=True, all_above=True, dd_cycles=[[.01, .02, .01]],
                          control_dd_cycles=[[-.12, -.02, .10]]) for t in ticks]

    def test_coverage_and_gaps(self):
        panel = timeline(self.data, self.rows)
        self.assertEqual(panel["longest_joint_run"], 3)
        self.assertEqual(panel["adjacent_passing_pairs"], 3)
        self.assertEqual(panel["phase_signal_only"], 5)
        self.rows[1].update(dd_cycles=self.rows[1]["control_dd_cycles"])
        self.assertEqual(timeline(self.data, self.rows)["longest_joint_run"], 2)
        self.assertEqual(timeline({"A": self.data["A"]}, [])["multi_epochs"], 0)
        self.assertRaises(ValueError, timeline, self.data, self.rows[:-1])
        self.assertRaises(ValueError, timeline, self.data, list(reversed(self.rows)))
        self.assertRaises(ValueError, inventory, {"A": ([N, N], [1., 1.])})

    def test_label_change_and_bad_measurements(self):
        d = deepcopy(self.data)
        d["C"] = ([3*N], [5000.])
        d["B"][0].pop(2)
        d["B"][1].pop(2)
        rows = deepcopy(self.rows)
        rows[2]["tones"] = {"A": 1., "C": 5000.}
        self.assertEqual(timeline(d, rows)["longest_joint_run"], 2)
        for change in (dict(tones={"A": 2., "B": 5000.}), dict(dd_cycles=[[.8, .2, .1]]),
                       dict(all_above=False), dict(control_dd_cycles=[[float("nan")]*3]),
                       dict(margin_db=[[.1]*3])):
            rows = deepcopy(self.rows)
            rows[1].update(change)
            self.assertRaises(ValueError, timeline, self.data, rows)

    def test_archived_coverage(self):
        def read(key):
            return json.loads((DOCS/f"starloc-{key}.json").read_bytes())
        c, replay = read("complete"), read("common74")
        self.assertEqual(len(c["sessions"]), 11)
        self.assertEqual((c["multi_epochs"], c["disjoint"], c["max_labels"]), (12194, 7047, 3))
        self.assertEqual(c["raw_windows"], c["multi_epochs"]*3)
        self.assertEqual(c["window_set_sha256"], replay["window_set_sha256"])
        self.assertEqual(c["joint"], replay["disjoint"]["both"])
        self.assertEqual(sum(c[k] for k in ("phase_both", "phase_signal_only", "phase_control_only",
                                            "phase_neither")), c["disjoint"])
        self.assertEqual(read("compare74")["added_sessions"], ["obs_3"])
        self.assertEqual(read("phase74")["holdout_non_midpoints"], "obs_3")
        self.assertEqual(read("coherence74")["sessions"]["obs_3"]["blocks"], 3)
        for name, row in c["sessions"].items():
            self.assertTrue(row["complete_triplet"] or row["multi_epochs"] == 0)
            self.assertEqual(row["multi_epochs"], read("coverage74")["sessions"][name]["epochs"])
        self.assertIsNone(c["receiver_fix"])


if __name__ == "__main__":
    unittest.main()
