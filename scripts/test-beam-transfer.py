"""Clock datum, covariance, common modes, and pinned instrument evidence."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from arc_study import fixture
from beam_transfer import M_PER_PS, Transfer, bind_events
from network_arc import Network, position, score
from radial_study import instrument
from station_capture import load_plan
from transfer_study import simulator, summarize


class TransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.truth = fixture(0, .01)
        cls.clock = simulator(cls.truth, 0)
        cls.net = Network(dict(cls.doc, clock_transfer=cls.clock))
        cls.cal = cls.net.calibrate()

    def test_sign_and_common_covariance(self):
        tr = self.net.transfer
        raw = self.clock["samples"][0]
        self.assertAlmostEqual(tr.values[0], M_PER_PS*(raw["receiver_minus_anchor_ps"]
                               +raw["frame_minus_receiver_ps"]-raw["comparator_bias_ps"]))
        self.assertAlmostEqual(tr.noise[0, 1]/M_PER_PS**2, 12**2+15**2)
        self.assertAlmostEqual(tr.noise[0, 2], 0.)
        self.assertEqual(np.flatnonzero(tr.h[0]).tolist(), [42, 43])
        a = position(self.net, self.cal, integrity=True)
        self.assertTrue(a["calibration"]["clock_transfer"]["passed"])
        self.assertLess(score(a, self.truth)["beam_rms_m"], .01)
        self.assertIn("clock_satellite", {x["kind"] for x in a["integrity"]["responses"]})
        self.assertTrue(all(abs(b["radial_clock_correlation"]) <= 1. for p in a["products"] for b in p["beams"]))

    def test_actual_transmission_epoch(self):
        data = deepcopy(self.clock)
        data["samples"][0]["tx_gps_ns"] -= 2000000
        tr = Transfer(data, self.net)
        self.assertAlmostEqual(tr.h[0, 43], .998)

    def test_missing_bias_inconsistent_datum_or_covariance(self):
        for field, value in [("source_id", "test"), ("anchor", "R1"), ("time_scale", "UTC"),
                             ("observable", "carrier"), ("comparator_id", self.clock["source_id"]),
                             ("joint_covariance_ps2", [[1.]])]:
            with self.assertRaises(ValueError):
                Transfer(dict(self.clock, **{field: value}), self.net)
        for field, value in [("satellite", "none"), ("tx_gps_ns", 1), ("receiver_minus_anchor_ps", True),
                             ("burst_id", "sim-1"), ("comparator_bias_ps", None)]:
            item = deepcopy(self.clock)
            item["samples"][0][field] = value
            with self.assertRaises(ValueError):
                Transfer(item, self.net)
        item = deepcopy(self.clock)
        item["joint_covariance_ps2"][0][1] += 1
        with self.assertRaises(ValueError):
            Transfer(item, self.net)

    def test_common_bias_caught_by_independent_radius(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            Network(dict(self.doc, clock_transfer=simulator(self.truth, 0, "single_beam"))).calibrate()
        data = dict(self.doc, clock_transfer=simulator(self.truth, 0, "shared"))
        # Without independent geometry, a coherent 10 cm shift can pass.
        self.assertTrue(Network(data).calibrate()[2]["clock_transfer"]["passed"])
        with self.assertRaisesRegex(ValueError, "disagree"):
            Network(dict(data, radial_observations=instrument(self.truth, 0))).calibrate()

    def test_held_station_does_not_calibrate(self):
        data = deepcopy(self.doc)
        for epoch in data["epochs"]:
            for obs in epoch["observations"]:
                if obs["station"] == "test":
                    obs["corrected_range_m"] += .1
        net = Network(dict(data, clock_transfer=self.clock))
        np.testing.assert_allclose(net.calibrate()[0], self.cal[0], atol=1.e-8, rtol=0.)

    def test_pinned_metrology_and_schedule(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path, plan = folder/"clock", folder/"plan"
            raw = json.dumps(self.clock).encode()
            path.write_bytes(raw)
            plan.write_text(json.dumps(dict(clock_transfer_file=dict(path="clock",
                                                                      sha256=sha256(raw).hexdigest()))))
            self.assertEqual(load_plan(plan)["clock_transfer"], self.clock)
            path.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "Changed"):
                load_plan(plan)
        item = deepcopy(self.clock["samples"][0])
        tx = item["tx_gps_ns"]
        doc = dict(self.clock, samples=[item])
        mapping = dict(pps_files={}, burst_file={}, burst_schedule=dict(events=[
            dict(item, gps_ns=tx, stations=["R0"])]))
        packet = dict(sample_rate_hz=10000000, waveforms=[dict(burst_id=item["burst_id"],
                      start_pps_gps_ns=tx, start_sample_since_pps=20000)])
        series = {"R0": {tx: packet}}
        bind_events(doc, mapping, set(), series)
        with self.assertRaises(ValueError):
            bind_events(doc, mapping, {self.clock["source_id"]}, series)
        item["tx_gps_ns"] += 1
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            bind_events(doc, mapping, set(), series)

    def test_frozen_results(self):
        d = json.loads((Path(__file__).resolve().parents[1]/"docs/transfer-study.json").read_bytes())
        self.assertTrue(d["synthetic_only"])
        self.assertEqual(len(d["trials"]), 100)
        for key, totals in summarize(d["trials"]).items():
            for name, value in totals.items():
                if value is None:
                    self.assertIsNone(d["summary"][key][name])
                else:
                    self.assertAlmostEqual(d["summary"][key][name], value, places=10)


if __name__ == "__main__":
    unittest.main()
