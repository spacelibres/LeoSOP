"""Exact-sample StarLoc co-observation checks with controlled tone sources."""
import json
import unittest

import numpy as np

from starloc_common import DOCS, FS, N, SNAPSHOT, cohort, dd_changes, measure, schedule, summary


class CommonTests(unittest.TestCase):
    def test_no_nearest_time_join_reuse_or_bin_collision(self):
        ticks = np.array([N, N+1, 2*N, 3*N, 4*N], dtype=np.int64)
        first = (ticks, [0.]*5)
        second = (ticks+[1, 1, 0, -1, 0], [50000.]*5)
        rows = list(schedule({"a": first, "b": second}))
        self.assertEqual([t for t, _, _ in rows], [N+1, 2*N, 4*N])
        self.assertEqual([keep for _, _, keep in rows], [True, False, True])
        json.dumps(rows, allow_nan=False)
        self.assertEqual(list(schedule({"a": first, "b": (ticks+9, [1.]*5)})), [])
        for bad in (([N, N], [10., 20.]), ([N+.3], [0.]), ([N], [np.nan]),
                    ([N], [4*FS/N]), ([N], [42*FS/N])):
            with self.assertRaises(ValueError):
                list(schedule({"a": first, "b": bad}))

    def test_known_tones_common_and_label_specific_faults(self):
        t = np.arange(N)/FS
        hz = {"A": 25000., "B": -70000.}
        a, b = [np.tile(np.exp(2j*np.pi*f*t), (3, 1)) for f in hz.values()]
        clean = measure(a+b, hz)
        self.assertTrue(clean["all_above"])
        np.testing.assert_allclose(clean["dd_cycles"], [[0.]*3], atol=1.e-8)
        a[1, N//2:] *= np.exp(2j*np.pi*.90)
        differential = measure(a+b, hz)
        np.testing.assert_allclose(differential["dd_cycles"], [[-.10, 0., .10]], atol=1.e-8)
        b[1, N//2:] *= np.exp(2j*np.pi*.90)
        shared = measure(a+b, hz)
        np.testing.assert_allclose(shared["dd_cycles"], [[0.]*3], atol=1.e-8)
        # Each combination is wrapped. Never count pairs as independent epochs.
        wrapped = dd_changes([np.array([.49]), np.array([-.49]), np.array([.48])])
        np.testing.assert_allclose(wrapped, [[-.02], [.01], [.03]], atol=1.e-12)

    def test_denominator_and_full_triplets(self):
        good = dict(tones={"a": 1, "b": 2}, disjoint=True, all_above=True,
                    dd_cycles=[[0., .02, .01]], control_dd_cycles=[[.2, .1, .3]])
        report = summary([good, dict(good, disjoint=False), dict(good, all_above=False),
                          dict(good, dd_cycles=[[.05, -.051, .0]])])
        self.assertEqual(report["all_epochs"]["epochs"], 4)
        s = report["disjoint"]
        self.assertEqual((s["epochs"], s["all_above"], s["phase_within"], s["both"]), (3, 2, 2, 1))
        receipt = lambda c, i: dict(observation=c, channel=i, digest=str(i))
        rows = [receipt("a", j) for j in range(3)]+[receipt("b", 0)]
        self.assertEqual(cohort(dict(raw_receipts=rows, complete_sessions=1)), {"a": ["0", "1", "2"]})
        for data in (rows[1:], rows+rows[:1]):
            with self.assertRaises(ValueError):
                cohort(dict(raw_receipts=data, complete_sessions=1))

    def test_zero_epoch_session_is_visible(self):
        counts = json.loads((DOCS/"starloc-coverage69.json").read_bytes())
        self.assertTrue(counts["metadata_only"])
        sessions = counts["sessions"]
        self.assertEqual(len(sessions), 11)
        self.assertEqual(sum(s["epochs"] for s in sessions.values()), 12194)
        self.assertEqual(sum(s["complete"] for s in sessions.values()), 6)
        self.assertTrue(sessions["obs_9"]["complete"])
        self.assertEqual(sessions["obs_9"]["epochs"], 0)
        self.assertEqual(summary([])["all_epochs"]["epochs"], 0)
        self.assertEqual(summary([])["disjoint"]["both"], 0)
        self.assertEqual(sum(s["four_or_more"] for s in sessions.values()), 0)
        self.assertEqual(counts["complete_multi_epochs"], 9496)
        current = json.loads((DOCS/"starloc-long69.json").read_bytes())
        self.assertEqual(set(cohort(current)), {k for k, s in sessions.items() if s["complete"]})
        phase = json.loads((DOCS/"starloc-phase69.json").read_bytes())
        self.assertEqual(phase["holdout_non_midpoints"], "obs_9")
        self.assertEqual(phase["additional"]["still_within_constant"], phase["additional"]["initially_within"])

    def test_snapshot_accounting(self):
        result = json.loads((DOCS/"starloc-common.json").read_bytes())
        self.assertIsNone(result["receiver_fix"])
        self.assertFalse(result["hardware_sync_verified"] or result["independent_satellite_ids"])
        self.assertEqual(set(result["sessions"]), set(cohort(json.loads(SNAPSHOT.read_bytes()))))
        self.assertEqual(result["raw_windows"], 3*result["all_epochs"]["epochs"])
        for key, n in (("all_epochs", 9496), ("disjoint", 5434)):
            panel = result[key]
            self.assertEqual((panel["epochs"], panel["three_labels"], panel["four_or_more"]), (n, 1, 0))
            for name, count in panel.items():
                self.assertEqual(sum(row[key][name] for row in result["sessions"].values()), count)
            self.assertLessEqual(panel["both"], min(panel["all_above"], panel["phase_within"]))


if __name__ == "__main__":
    unittest.main()
