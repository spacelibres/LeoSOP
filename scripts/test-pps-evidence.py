"""Pulse continuity, timing integrity and actual archive inventory."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from pps_evidence import check
from station_capture import load_plan, read_station, assemble
from starloc_ephemeris import inspect
from waveform_sample import generate


class PulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)/"capture"
        generate(root)
        cls.file = root/"wave-plan.json"
        cls.plan = load_plan(cls.file)
        cls.paths = {s: root/f for s, f in cls.plan["captures"].items()}
        cls.series = {s: read_station(f, s, 100)[0] for s, f in cls.paths.items()}

    def test_bounds(self):
        result = check(self.plan, self.series)
        self.assertEqual(len(result["stations"]), 15)
        self.assertFalse(result["hardware_independence_verified"])
        self.assertEqual(result["stations"]["R0"]["pulses"], 35)
        without = {k: v for k, v in self.plan.items() if k not in ("pps_files", "pps_evidence",
                                                                   "burst_file", "burst_schedule")}
        with self.assertRaisesRegex(ValueError, "burst schedule"):
            assemble(without, self.paths, require_pps=True)

    def test_inconsistent_receivers(self):
        for case in ("clock", "counter", "tap", "ticks", "gap", "holdover", "truncated",
                     "budget", "nan", "late", "missing"):
            plan = dict(self.plan, pps_evidence=deepcopy(self.plan["pps_evidence"]))
            data = dict(self.series, R0=deepcopy(self.series["R0"]))
            packet = next(iter(data["R0"].values()))
            logs = plan["pps_evidence"]
            log = logs["R0"]
            p = log["pulses"]
            if case == "clock":
                log["oscillator_id"] = logs["R1"]["oscillator_id"]
            elif case == "counter":
                packet["sample_counter"] -= 1
            elif case == "tap":
                packet["waveforms"][0]["first_sample_counter"] += 1
            elif case == "ticks":
                p[7]["counter"] += 1
            elif case == "gap":
                del p[4]
            elif case == "holdover":
                p[8]["locked"] = False
            elif case == "truncated":
                p.pop()
            elif case == "budget":
                p[6]["offset_ns"] = -50.
            elif case == "nan":
                p[2]["uncertainty_ns"] = float("nan")
            elif case == "late":
                del p[0]
            else:
                del logs["R0"]
            with self.assertRaises(ValueError, msg=case):
                check(plan, data)

    def test_local_survey_tie(self):
        source = json.loads(self.file.read_bytes())
        path = self.file.parent/"survey.json"
        tie = dict(source_id="survey-tool", station="test", gps_ns=source["schedule_gps_ns"][0],
                   antenna_minus_mark_ecef_m=[.03, 0., 0.], bound_3d_m=.001)
        raw = json.dumps(tie).encode()
        path.write_bytes(raw)
        source["antenna_tie_files"] = [dict(path=path.name, sha256=sha256(raw).hexdigest())]
        plan = path.parent/"with-survey.json"
        plan.write_text(json.dumps(source))
        loaded = load_plan(plan)
        arc = assemble(loaded, self.paths, require_pps=True, require_waveform=True)
        self.assertEqual(arc["antenna_tie"], [tie])
        loaded["antenna_tie"][0]["source_id"] = loaded["pps_evidence"]["test"]["monitor_id"]
        with self.assertRaisesRegex(ValueError, "antenna tie"):
            assemble(loaded, self.paths)
        path.write_bytes(raw+b" ")
        with self.assertRaisesRegex(ValueError, "differs"):
            load_plan(plan)

    def test_file_substitution(self):
        plan = json.loads(self.file.read_bytes())
        plan["pps_files"]["test"]["sha256"] = "0"*64
        path = self.file.parent/"bad.json"
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "Changed PPS"):
            load_plan(path)

    def test_ephemeris_snapshot(self):
        d = json.loads((Path(__file__).resolve().parents[1]/"docs/starloc-ephemeris.json").read_bytes())
        rows = d["records"]
        self.assertEqual(len({(r["session"], r["catalog"]) for r in rows}), 81)
        self.assertEqual(len(rows), d["queries"])
        self.assertEqual(len({r["session"] for r in rows}), 11)
        self.assertEqual(sum(bool(r["files"]) for r in rows), d["nonempty"])
        for present in (True, False):
            b = BytesIO()
            with ZipFile(b, "w") as z:
                if present:
                    z.writestr("sample.csv", "record")
            self.assertEqual(bool(inspect(b.getvalue())), present)


if __name__ == "__main__":
    unittest.main()
