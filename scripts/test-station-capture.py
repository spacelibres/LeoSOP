"""End-to-end packet replay and negative controls for integer calibration."""
import io
import json
from pathlib import Path
import tempfile
import unittest

from carrier_study import case
from network_arc import solve, score
from phase_reference import estimate
from station_capture import record, assemble, epoch


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        doc, self.truth = case(0, .002, "calibrated")
        epochs = doc.pop("epochs")
        schedule = [e["gps_ns"] for e in epochs]
        doc.update({k: epochs[0][k] for k in ("references", "test_station", "anchor")})
        doc.update(max_time_bound_ns=100, schedule_gps_ns=schedule)
        self.plan, self.files = doc, {}
        del doc["carrier"]["calibration"]
        for name in list(doc["references"])+["test"]:
            packets = []
            for e in epochs:
                t = e["gps_ns"]
                rows = [{k: v for k, v in r.items() if k not in ("gps_ns", "station")}
                        for r in e["observations"] if r["station"] == name]
                monitor = [dict(satellite=c["satellite"], beam=c["beam"],
                                observed_cycles=m["observed_cycles"], reference_cycles=m["reference_cycles"])
                           for c in doc["carrier"]["evidence"] if name == c["station"]
                           for m in c["measurements"] if m["gps_ns"] == t]
                packets.append(dict(station=name, chain=name+"-rx", pps_locked=True,
                                    frequency_locked=True, pps_gps_ns=t, sample_since_pps=0,
                                    sample_rate_hz=2000000, time_bound_ns=50,
                                    observations=rows, phase_monitor=monitor))
            path = Path(self.tmp.name)/name
            record(io.StringIO("".join(json.dumps(p)+"\n" for p in packets)), path, name, 100)
            self.files[name] = path
        self.packet = packets[0]
        for c in doc["carrier"]["evidence"]:
            c["measurements"] = c["measurements"][:8]

    def test_full_capture_without_manual_offsets(self):
        arc = assemble(self.plan, self.files)
        self.assertEqual(len(arc["station_sha256"]), 15)
        self.assertEqual(arc["worst_station_time_bound_ns"], 50)
        result = solve(arc, fix=True)
        self.assertEqual(result["carrier"]["status"], "fixed")
        self.assertEqual(score(result, self.truth)["wrong_integer_arcs"], 0)
        self.assertEqual(arc, assemble(self.plan, self.files))

    def test_invalid_timestamps_or_locks(self):
        p = self.packet
        self.assertEqual(epoch(dict(p, sample_since_pps=1), "test", 100), p["pps_gps_ns"]+500)
        for changes in (dict(time_bound_ns=101), dict(pps_locked=False), dict(frequency_locked=False),
                        dict(sample_since_pps=1, sample_rate_hz=3), dict(chain="changed"),
                        dict(pps_gps_ns=1.4e18), dict(sample_since_pps=-1)):
            with self.assertRaises(ValueError):
                epoch(dict(p, **changes), "test", 100)

    def test_missing_and_corrupted_data(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            assemble(self.plan, {})
        schedule = self.plan["schedule_gps_ns"]
        with self.assertRaisesRegex(ValueError, "scheduled"):
            assemble(dict(self.plan, schedule_gps_ns=schedule[1:]), self.files)
        p = self.files["R0"]
        p.write_bytes(p.read_bytes().replace(b'"chain"', b'"chaim"'))
        with self.assertRaisesRegex(ValueError, "altered"):
            assemble(self.plan, self.files)

    def test_reference_failure_modes(self):
        for mode in ("bias", "unmonitored", "transient"):
            d, _ = case(0, .002, mode)
            self.assertEqual(solve(d, fix=True)["carrier"]["status"], "float")
        for fault in ("chain", "stale", "post", "table_only", "wrong_beam"):
            d, _ = case(0, .002)
            cfg = d["carrier"]
            c = cfg["evidence"][0]
            if fault == "chain":
                c["chain"] = "other"
            if fault == "stale":
                c["measurements"][0]["gps_ns"] -= 601000000000
            if fault == "post":
                c["measurements"][5]["observed_cycles"] += 1
            if fault == "table_only":
                del cfg["evidence"]
            if fault == "wrong_beam":
                c["beam"] = "3"
            self.assertEqual(solve(d, fix=True)["carrier"]["status"], "float", fault)

    def test_held_checks_never_train(self):
        c = assemble(self.plan, self.files)["carrier"]["evidence"][0]
        for m in c["measurements"][4:]:
            m["observed_cycles"] += .03
        value, = estimate([c], self.plan["schedule_gps_ns"], c["wavelength_m"]).values()
        self.assertEqual(value["bias_cycles"], 0.)
        self.assertAlmostEqual(value["max_monitor_cycles"], .03)
        self.assertAlmostEqual(value["max_check_cycles"], .03)


if __name__ == "__main__":
    unittest.main()
