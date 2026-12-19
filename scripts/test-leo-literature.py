"""Offline checks for the LEO literature index."""
import csv
import json
import re
import unittest
from pathlib import Path

from leo_literature import candidates, parse, searches


def example(title, doi, date="2025-01-01", withdrawn=False):
    return title, date, doi, "https://example.org/paper", "", withdrawn


class LiteratureTests(unittest.TestCase):
    def test_query_set(self):
        names = [name for name, _, _ in searches()]
        self.assertEqual(len(names), 55)
        self.assertEqual(len(set(names)), len(names))

    def test_late_bridge_by_doi_and_title(self):
        records = [
            ("oa01", example("LEO Doppler", "https://doi.org/10.1/ABC")),
            ("cr02", example("LEO-PNT", "10.1/b", "2024")),
            ("cr03", example("LEO PNT", "10.1/abc")),
        ]
        first = list(candidates(records))
        self.assertEqual(len(first), 1)
        self.assertEqual(first, list(candidates(reversed(records))))
        self.assertEqual(first[0][0], "2024")
        self.assertEqual(first[0][4], "https://doi.org/10.1/abc https://doi.org/10.1/b")
        self.assertEqual(first[0][5], "cr02,cr03,oa01")

    def test_exclusions_including_retraction_from_another_index(self):
        self.assertEqual(list(candidates([
            ("oa01", example("LEO timing", "x", withdrawn=True)),
            ("cr01", example("LEO clocks", "x")),
            ("cr01", example("LEO navigation", "y", "2026-12-20")),
            ("cr01", example("LEO navigation", "z", None)),
            ("cr01", example("GPS-only Doppler", "a")),
            ("cr01", example("Iridium complex chemistry", "b")),
        ])), [])

    def test_metadata_and_cues(self):
        oa = {"results": [{
            "title": "Starlink positioning", "doi": None, "publication_date": "2026-01-01",
            "id": "https://openalex.org/W1", "is_retracted": False,
            "abstract_inverted_index": {"filter": [1], "Kalman": [0], "simulation": [2]},
        }]}
        cr = {"message": {"items": [{
            "title": ["Starlink\nPositioning"], "DOI": "10.1/demo", "URL": "unused",
            "published": {"date-parts": [[2025, 1]]}, "abstract": "<p>Field trials</p>",
        }]}}
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
            <title>Starlink positioning</title><id>http://arxiv.org/abs/2401.00123v2</id>
            <published>2024-01-02T00:00:00Z</published><summary>1 cm</summary></entry></feed>"""
        inputs = [("oa01", json.dumps(oa)), ("cr01", json.dumps(cr)), ("ax0", xml)]
        row, = candidates((name, item) for name, data in inputs for item in parse(name, data))
        self.assertEqual(row[0], "2024-01-02")
        self.assertEqual(row[3], 1)
        self.assertIn("https://arxiv.org/abs/2401.00123", row[4])
        self.assertEqual(row[6], "KF,cm,field,simulation")

    def test_centimetre_audit_matches_snapshot(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        with (docs / "leo-pnt-catalog.tsv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        expected = {i: row["links"].split() for i, row in enumerate(rows, start=1)
                    if "cm" in row["mentions"].split(",")}
        self.assertEqual(len(expected), 91)
        audit = (docs / "leo-pnt-centimeter-audit.md").read_text(encoding="utf-8")
        entries = re.findall(r"^\| \[(\d+)\]\((https://[^)]+)\)", audit, re.MULTILINE)
        self.assertCountEqual([int(i) for i, _ in entries], list(expected))
        for index, url in entries:
            self.assertIn(url, expected[int(index)])

    def test_unicode_titles(self):
        row, = candidates([("oa01", example("低轨卫星导航与精密定轨", "10.1/test"))])
        self.assertEqual(row[2], "orbit")
        self.assertEqual(row[3], 0)


if __name__ == "__main__":
    unittest.main()
