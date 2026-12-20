"""Coverage changes must preserve all previously replayed StarLoc windows."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from starloc_common import DOCS, FS, N, MAX_DISAGREEMENT, summary
from starloc_compare import compare, load_report


def record(obs, tick):
    hashes = [sha256(f"{obs} {tick} {i}".encode()).hexdigest() for i in range(3)]
    return dict(observation=obs, tick=tick, tones={"A": 1., "B": -10000.}, sha256=hashes,
                disjoint=True, all_above=True, dd_cycles=[[.01, -.01, 0.]],
                control_dd_cycles=[[.22, .10, -.12]])


def report(rows, sessions):
    entries, digest = [], sha256()
    for site in sessions:
        entries += [dict(observation=site, channel=i, digest=f"{site}-{i}") for i in range(3)]
    for row in rows:
        keys = [row[k] for k in ("observation", "tick", "tones", "sha256")]
        digest.update(json.dumps(keys, separators=(",", ":")).encode()+b"\n")
    data = dict(snapshot="example", sample_rate_hz=FS, window_samples=N,
                threshold_cycles=MAX_DISAGREEMENT, raw_windows=3*len(rows),
                window_set_sha256=digest.hexdigest(), **summary(rows),
                sessions={k: summary([r for r in rows if r["observation"] == k]) for k in sessions})
    return data, dict(complete_channels=len(entries), raw_receipts=entries)


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.rows = [record("added", N), record("old", N), record("old", 2*N)]
        self.original = report(self.rows[1:], ["old"])
        self.latest = report(self.rows, ["added", "old"])

    def test_subset_is_not_assumed_to_be_a_prefix(self):
        result = compare(self.original, self.latest, self.rows)
        self.assertEqual((result["verified_previous_iq_windows"], result["new_iq_windows"]), (6, 3))
        no_hits = report(self.rows[1:], ["old", "empty"])
        self.assertEqual(compare(self.original, no_hits, self.rows[1:])["all_epochs"]["epochs"], 0)

    def test_previous_input_changes_even_with_updated_new_digest(self):
        for key, value in (("tones", {"A": 4., "B": -10000.}), ("tick", N-1),
                           ("sha256", ["8"*64, "9"*64, "a"*64]), ("all_above", False)):
            rows = deepcopy(self.rows)
            rows[1][key] = value
            with self.assertRaises(ValueError, msg=key):
                compare(self.original, report(rows, ["old", "added"]), rows)

    def test_reject_duplicate_mask_and_changed_receipt(self):
        rows = deepcopy(self.rows)
        rows[0]["sha256"] = rows[1]["sha256"]
        with self.assertRaises(ValueError):
            compare(self.original, report(rows, ["old", "added"]), rows)
        rows = deepcopy(self.rows)
        rows[0]["disjoint"] = False
        with self.assertRaisesRegex(ValueError, "Disjoint"):
            compare(self.original, report(rows, ["old", "added"]), rows)
        self.latest[1]["raw_receipts"][-1]["digest"] = "new-source"
        with self.assertRaisesRegex(ValueError, "recording"):
            compare(self.original, self.latest, self.rows)

    def test_frozen_holdout(self):
        old, _ = load_report(DOCS/"starloc-common71.json")
        new, _ = load_report(DOCS/"starloc-common73.json")
        diff = json.loads((DOCS/"starloc-compare73.json").read_bytes())
        self.assertEqual(diff["added_sessions"], ["obs_10"])
        self.assertEqual(diff["verified_previous_iq_windows"], old["raw_windows"])
        self.assertEqual(diff["new_iq_windows"]+old["raw_windows"], new["raw_windows"])
        for key in ("all_epochs", "disjoint"):
            for field, n in old[key].items():
                self.assertEqual(n+diff[key][field], new[key][field])
        previous = json.loads((DOCS/"starloc-coherence.json").read_bytes())
        current = json.loads((DOCS/"starloc-coherence73.json").read_bytes())
        self.assertEqual(previous["window_set_sha256"], current["window_set_sha256"])
        self.assertEqual(previous["blocks"], current["blocks"])
        self.assertEqual(current["sessions"]["obs_10"]["blocks"], 0)


if __name__ == "__main__":
    unittest.main()
