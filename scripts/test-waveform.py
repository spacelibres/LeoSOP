"""Cross-site assembly, ambiguous emissions, hardware time and replay controls."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from station_capture import read_station, record
from waveform import SIZE, audit, load_schedule, match, offset_samples


class WaveformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        rng = np.random.default_rng(17)
        self.a = rng.normal(size=SIZE)+1j*rng.normal(size=SIZE)
        self.b = rng.normal(size=SIZE)+1j*rng.normal(size=SIZE)
        self.t = t = 20_000_000_000
        self.series, self.captures = {}, {}
        labels = [dict(satellite=str(j), beam="A", center_hz=11325000000, burst_id=str(j))
                  for j in range(2)]
        events = [dict(r, gps_ns=t, stations=["x", "y"]) for r in labels]
        schedule = dict(source_id="mapping", events=events)
        path = self.folder/"schedule.json"
        path.write_text(json.dumps(schedule))
        item = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
        self.plan = dict(schedule_gps_ns=[t], test_station="y", max_baseline_m=2000.,
                         burst_file=item, burst_schedule=load_schedule(self.folder, item))
        for site in ("x", "y"):
            clips = []
            for r, raw in zip(labels, (self.a, self.b), strict=True):
                f = 1000. if site == "y" else 0.
                z = (np.roll(raw, 3)*np.exp(2j*np.pi*f*np.arange(SIZE)/2e6)
                     if site == "y" else raw)
                clips.append(dict(r, frequency_offset_hz=f, start_pps_gps_ns=t, continuous_lock=True,
                                  start_sample_since_pps=4 if site == "y" else 0,
                                  samples_b64=b64encode(z.astype("<c8").tobytes()).decode()))
            packet = dict(station=site, chain="rx-"+site, pps_locked=True, frequency_locked=True,
                          pps_gps_ns=t, sample_since_pps=0, sample_rate_hz=2000000, time_bound_ns=20,
                          observations=labels, waveforms=clips)
            dest = self.folder/(site+".ndjson")
            record([json.dumps(packet)], dest, site, 100)
            self.captures[site] = dest
            self.series[site], _ = read_station(dest, site, 100)

    def test_stream_and_signed_lag(self):
        result = audit(self.plan, self.series, self.captures)
        self.assertEqual(result["snippets"], 4)
        self.assertFalse(result["physical_beam_verified"])
        self.assertEqual([r["delay_samples"] for r in result["links"]], [7, 7])
        self.assertNotIn("samples_b64", self.captures["x"].read_text())
        self.assertEqual(match(np.roll(self.a, 3), self.a)["lag_samples"], [-3, -3])

    def test_changed_or_incomplete_evidence(self):
        for fault in ("hash", "duplicate", "id", "rate", "offset", "gap", "missing", "beam",
                      "authority", "path", "schedule"):
            plan, series = deepcopy(self.plan), deepcopy(self.series)
            y = series["y"][self.t]
            x = series["x"][self.t]
            m = y["waveforms"][0]
            if fault == "hash":
                m["sha256"] = "0"*64
            elif fault == "duplicate":
                m.update(x["waveforms"][0])
            elif fault == "id":
                m["burst_id"] = "unknown"
            elif fault == "rate":
                y["sample_rate_hz"] += 1
            elif fault == "offset":
                m["start_sample_since_pps"] += 200
            elif fault == "gap":
                m["continuous_lock"] = False
            elif fault == "missing":
                y["waveforms"].pop()
            elif fault == "beam":
                m["beam"] = "different"
            elif fault == "authority":
                plan["burst_schedule"]["source_id"] = "rx-y"
            elif fault == "path":
                m["path"] = "../escaped.c8"
            else:
                plan["burst_schedule"]["events"].pop()
            with self.assertRaises(ValueError, msg=fault):
                audit(plan, series, self.captures)
        (self.folder/"schedule.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Changed"):
            load_schedule(self.folder, self.plan["burst_file"])

    def test_cross_label_collision(self):
        for s in self.series:
            clips = self.series[s][self.t]["waveforms"]
            raw = np.fromfile(self.folder/clips[0]["path"], dtype="<c8")
            edited = (raw*1.5).astype("<c8").tobytes()
            (self.folder/clips[1]["path"]).write_bytes(edited)
            clips[1]["sha256"] = sha256(edited).hexdigest()
        with self.assertRaisesRegex(ValueError, "Competing"):
            audit(self.plan, self.series, self.captures)

    def test_tones_repetition_and_unrelated_windows(self):
        tone = np.exp(2j*np.pi*.1*np.arange(SIZE))
        repeated = np.tile(self.a[:SIZE//2], 2)
        for a, b in ((tone, tone), (repeated, repeated), (self.a, self.b),
                     (self.a, np.roll(self.a, 32))):
            self.assertFalse(match(a, b)["passed"])
        packet = self.series["x"][self.t]
        meta = packet["waveforms"][0]
        meta.update(start_pps_gps_ns=self.t-1_000_000_000, start_sample_since_pps=1999996)
        self.assertEqual(offset_samples(meta, packet), -4)

    def test_controls(self):
        doc = json.loads((Path(__file__).resolve().parents[1]/"docs/starloc-waveform.json").read_bytes())
        self.assertEqual(len(doc["sessions"]), 11)
        for field in ("same", "shifted"):
            self.assertEqual(doc[field]["pairs"], 2187)
            for key in ("pairs", "passed", "zero_lag_passes"):
                self.assertEqual(sum(s[field][key] for s in doc["sessions"].values()), doc[field][key])
        self.assertFalse(doc["independent_sites"])
        self.assertFalse(doc["independent_beam_identity"])


if __name__ == "__main__":
    unittest.main()
