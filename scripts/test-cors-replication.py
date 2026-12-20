"""Separate test days and all incomplete attempts must survive the replay."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from cors_orbit import DAYS, REPLICATION, KNOTS, PANELS, read_esa, summarize
from field_controls import ROOT


class ReplicationTests(unittest.TestCase):
    def test_held_period(self):
        self.assertFalse(set(DAYS) & set(REPLICATION))
        doc = json.loads((ROOT/"docs/cors-replication-study.json").read_bytes())
        self.assertEqual([(r["day"], r["gps_s"]) for r in doc["records"]],
                         [(d, 900*k) for d in REPLICATION for k in KNOTS])
        for r in doc["records"]:
            if "failure" in r:
                self.assertNotIn("estimates", r)
            else:
                self.assertEqual(set(r["estimates"]), set(PANELS))
                for f in ("radial_m", "clock_m"):
                    self.assertEqual(len({len(r["errors"][p][f]) for p in PANELS}), 1)
        total = summarize(doc["records"])
        self.assertEqual(total["solved"], doc["summary"]["solved"])
        for p in PANELS:
            for f in ("radial_m", "clock_m"):
                self.assertAlmostEqual(total["panels"][p][f]["rms"], doc["summary"]["panels"][p][f]["rms"])

    def test_product_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            for frame, ok, bad in (("IGS20", 26, 25), ("ITRF", 25, 26)):
                path = Path(tmp)/"orbit.gz"
                with gzip.open(path, "wt") as f:
                    f.write(f"#dP2025 289 ORBIT {frame} BHN ESOC\n")
                with self.assertRaisesRegex(ValueError, "Unexpected ESOC"):
                    read_esa(path, bad)
                with self.assertRaisesRegex(ValueError, "complete GPS day"):
                    read_esa(path, ok)


if __name__ == "__main__":
    unittest.main()
