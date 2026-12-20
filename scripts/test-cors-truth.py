"""Check score provenance, frame cutoff, failures and denominator."""
import json
from pathlib import Path
import tempfile
import unittest

from cors_truth import ROOT, load, score, stats, survey


class TruthTests(unittest.TestCase):
    def test_frozen(self):
        data = (ROOT/"docs/cors-blind-frozen.json").read_bytes()
        rows = load(data)
        self.assertEqual(len(rows), 105)
        with self.assertRaisesRegex(ValueError, "changed"):
            load(data+b" ")
        with self.assertRaisesRegex(ValueError, "inventory"):
            score(rows[1:], {})

    def test_coordinate_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"c"
            p.write_text("(TEST) using data through gpswk 2349")
            self.assertEqual(survey(p, "TEST"), 2349)
            with self.assertRaises(ValueError):
                survey(p, "ELSE")
            p.write_text("(TEST) using data through gpswk 2350")
            with self.assertRaises(ValueError):
                survey(p, "TEST")

    def test_inclusive_limit(self):
        s = stats([dict(delta_ecef_m=[.01, 0., 0.]), dict(failure="missing"),
                   dict(delta_ecef_m=[.009, .009, 0.])])
        self.assertEqual((s["within_cm"], s["solved"], s["attempts"]), (1, 2, 3))

    def test_scores(self):
        d = json.loads((ROOT/"docs/cors-truth-study.json").read_bytes())
        self.assertEqual(len(d["windows"]), 105)
        keep = []
        for name, group in d["baselines"].items():
            rows = [r for r in d["windows"] if r["target"] == name.split("-")[1]]
            self.assertEqual(group["primary"], all(r["reference_match"] and r["target_match"] for r in rows))
            if group["primary"]:
                keep.extend(rows)
        a = stats(keep)
        for field, value in d["primary"].items():
            self.assertAlmostEqual(a[field], value)


if __name__ == "__main__":
    unittest.main()
