"""Receiver-pair differencing across wraps, outages, and identity changes."""
import json
from pathlib import Path
import unittest

import numpy as np

from beam_track import DifferentialTrack, FS, N, nonoverlap, project
from beam_verify import transform
from starloc_coherence import phasors

KEY = ("a", "s", "b")
WEAK = np.full(3, .01+0j)


def signal(turns):
    return np.exp(2j*np.pi*np.array([.0, turns, .15]))


class BeamTests(unittest.TestCase):
    def test_projection(self):
        rng = np.random.default_rng(12)
        x = rng.normal(size=(3, N))+1j*rng.normal(size=(3, N))
        for hz in (-48270.22, 0., 314159.265):
            np.testing.assert_allclose(project(x, hz), phasors(x, np.array([hz, hz+40*FS/N])),
                                       rtol=1e-9, atol=1e-8)
            np.testing.assert_allclose(project(x, hz), transform(x, hz), rtol=1.e-9, atol=1.e-8)
        with self.assertRaises(ValueError):
            project(x, FS/2-1)

    def test_wrap_and_common_mode(self):
        t = DifferentialTrack()
        for i, cycles in enumerate([.48, .51, .54]):
            event = t.push(i*N, KEY, signal(cycles)*np.exp(2j*i), WEAK)
            self.assertAlmostEqual(event["differential_cycles"][0], cycles)
        self.assertEqual(t.longest, 3)
        self.assertEqual(t.push(3*N, KEY, signal(1.54), WEAK)["length"], 4)
        self.assertEqual(t.push(4*N, KEY, signal(.41), WEAK)["length"], 1)

    def test_breaks(self):
        t = DifferentialTrack()
        for i, key in enumerate((KEY, ("a","s","c"), ("a","q","c"), ("p","q","c"), KEY)):
            self.assertEqual(t.push(i*N, key, signal(0), WEAK)["length"], 1)
        self.assertIsNone(t.push(5*N, KEY, WEAK, WEAK))
        for i in (6, 8):
            self.assertEqual(t.push(i*N, KEY, signal(0), WEAK)["length"], 1)
        with self.assertRaises(ValueError):
            t.push(8*N+1, KEY, signal(0), WEAK)
        with self.assertRaises(ValueError):
            t.push(9*N, "abc", signal(0), WEAK)
        self.assertEqual(t.links, 0)

    def test_schedule(self):
        self.assertEqual(list(nonoverlap([N, N+1, 2*N], [2, 3, 4])), [(N, 2.), (2*N, 4.)])
        with self.assertRaises(ValueError):
            list(nonoverlap([N, N], [0, 0]))

    def test_full_receipts(self):
        docs = Path(__file__).resolve().parents[1]/"docs"
        audit = json.loads((docs/"beam-track.json").read_bytes())
        long = json.loads((docs/"starloc-long78.json").read_bytes())
        self.assertEqual((long["complete_channels"], long["complete_sessions"], long["missing"]),
                         (33, 11, []))
        self.assertEqual(len(long["raw_receipts"]), 33)
        for row in long["raw_receipts"]:
            self.assertEqual(audit["channels"][row["observation"]][row["channel"]], row["digest"])
        records = audit["records"]
        self.assertEqual(len({(r["observation"], r["label"]) for r in records}), 81)
        self.assertEqual(sum(r["available"] for r in records), 168858)
        for panel, total in audit["summary"].items():
            for field in ("windows", "above", "arcs", "linked_pairs"):
                self.assertEqual(sum(r[panel][field] for r in records), total[field])
            self.assertEqual(total["above"], total["arcs"]+total["linked_pairs"])
            self.assertEqual(total["longest_linked_windows"],
                             max(r[panel]["longest_linked_windows"] for r in records))
        for r in records:
            self.assertLessEqual(r["signal"]["above"]+r["control"]["above"], r["signal"]["windows"])
            for key in ("signal", "control"):
                a = r[key]
                if a["longest_linked_windows"]:
                    self.assertEqual(a["last_center"]-a["first_center"], (a["longest_linked_windows"]-1)*N)

    def test_added_sessions(self):
        docs = Path(__file__).resolve().parents[1]/"docs"
        replay = json.loads((docs/"beam-track.json").read_bytes())
        extra = json.loads((docs/"beam-verify.json").read_bytes())
        before = json.loads((docs/"starloc-complete.json").read_bytes())
        current = json.loads((docs/"starloc-complete78.json").read_bytes())
        self.assertTrue(all(r["complete_triplet"] for r in current["sessions"].values()))
        for k in ("window_set_sha256", "raw_windows", "multi_epochs", "joint", "longest_joint_ms"):
            self.assertEqual(before[k], current[k])
        expected = {(r["observation"], r["label"]): r["signal"] for r in replay["records"]
                    if r["observation"] in ("obs_4", "obs_6")}
        self.assertEqual(extra["windows"], sum(r["windows"] for r in expected.values()))
        for row in extra["records"]:
            original = expected.pop((row["observation"], row["label"]))
            self.assertEqual(row["windows"], original["windows"])
            self.assertEqual(row["longest"], original["longest_linked_windows"])
            self.assertLessEqual(row["max_step_cycles"], replay["threshold_cycles"])
        self.assertFalse(expected)


if __name__ == "__main__":
    unittest.main()
