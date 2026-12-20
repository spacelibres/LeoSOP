"""Tests for WUT fractional checks and archived field replays."""
import json
from pathlib import Path
import unittest

import numpy as np

from splitter_control import phase_blocks
from startup_grid import grid_summary
from startup_phase import grid_check

DOCS = Path(__file__).resolve().parents[1]/"docs"


def cases(panel):
    return {row["shift_cycles"]: row for row in panel["cases"]}


class GridTests(unittest.TestCase):
    def test_shared_shift_and_floor(self):
        blocks = [dict(startup=grid_check([start]*30, 0.)) for start in (33., -10.01)]
        report = grid_summary(blocks+[{}])
        self.assertEqual((report["attempted"], report["usable"], report["excluded"]), (3, 2, 1))
        table = cases(report["panels"][0])
        for shift in (.90, -.90, .5, -.5):
            self.assertEqual(table[shift]["passed"], 0)
        for shift in (.99, -.99, 1., -1.):
            self.assertEqual(table[shift]["passed_both"], 2)
            self.assertEqual(table[shift]["passed_with_changed_rounding"], 2)
        self.assertEqual(table[.05]["passed"], 2)
        self.assertEqual(cases(report["panels"][-1])[.05]["passed"], 0)
        # A bias can move previously failing blocks onto the grid.
        moved = cases(grid_summary([dict(startup=grid_check([.10]*30, 0.))])["panels"][0])
        self.assertEqual((moved[.90]["passed"], moved[.90]["passed_both"]), (1, 0))
        self.assertIsNone(grid_summary([{}])["abs_offset_p95_cycles"])

    def test_no_lookahead_or_substitution(self):
        t = np.repeat(np.arange(3600), 2)
        sv = np.tile([1, 2], 3600)
        values = 4.*sv
        arcs = sv.copy()
        def run():
            return phase_blocks(t, sv, arcs, 3-sv, values)
        baseline = run()
        values[(t >= 30) & (t < 300) & (sv == 1)] += .9
        arcs[(t >= 330) & (sv == 1)] = 3
        arcs[(t >= 629) & (sv == 1)] = 4
        replay = run()
        self.assertGreater(replay[0]["held_max_cycles"], .89)
        for index in (0, 1):
            self.assertEqual(replay[index]["startup"], baseline[index]["startup"])
        self.assertIn("excluded", replay[1])
        self.assertNotIn("startup", replay[2])
        self.assertEqual(grid_summary(replay)["usable"], 11)

    def test_archived_replay(self):
        grid = json.loads((DOCS/"splitter-grid.json").read_bytes())
        self.assertFalse(grid["receiver_counters"] or grid["integer_fixing"] or grid["starlink"])
        self.assertEqual(grid["attempted"], 288)
        for panel in grid["panels"]:
            rows = cases(panel)
            for step in (-1., 1.):
                self.assertEqual(rows[step]["passed_both"], panel["initial_passes"])
                self.assertEqual(rows[step]["passed_with_changed_rounding"], panel["initial_passes"])
        replay = json.loads((DOCS/"starloc-phase68.json").read_bytes())
        old = json.loads((DOCS/"starloc-phase66.json").read_bytes())
        self.assertEqual(old["midpoint_window_set_sha256"], replay["midpoint_window_set_sha256"])
        self.assertEqual(replay["holdout_non_midpoints"], "obs_0")
        group = replay["additional"]
        self.assertGreater(group["initially_within"], 0)
        self.assertEqual(group["still_within_constant"], group["initially_within"])
        manifest = json.loads((DOCS/"starloc-long68.json").read_bytes())
        self.assertEqual(manifest["complete_channels"]+len(manifest["missing"]), 33)
        self.assertEqual(manifest["complete_channels"], len(manifest["raw_receipts"]))


if __name__ == "__main__":
    unittest.main()
