"""Independent rotation diversity, blind control ranges, and shared frame failures."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np
from scipy.spatial.transform import Rotation

from mount_study import SHIFT, occupations, ranges, summarize
from mount_survey import adjust, check_ranges, process


class MountTests(unittest.TestCase):
    def test_rigid_transform_and_common_frame(self):
        mark = np.array([6371000., 0., 0.])
        r = Rotation.from_rotvec(np.eye(3)*.8).as_matrix()
        p = mark+r@SHIFT
        state, cov, chi2, _ = adjust(p, r, np.eye(9)*1.e-6)
        np.testing.assert_allclose(state[:3], mark, rtol=0., atol=1.e-7)
        np.testing.assert_allclose(state[3:], SHIFT, atol=1.e-7)
        x, _, other, _ = adjust(p+SHIFT, r, np.eye(9)*1.e-6)
        np.testing.assert_allclose(x[:3]-state[:3], SHIFT, atol=1.e-7)
        self.assertAlmostEqual(chi2, other)
        self.assertTrue(np.linalg.eigvalsh(cov).min() > 0.)

    def test_common_axis_cannot_resolve_vertical_lever(self):
        r = Rotation.from_rotvec([[0., 0., z] for z in (0., 1., 2.)]).as_matrix()
        with self.assertRaisesRegex(ValueError, "separate"):
            adjust(np.ones((3, 3)), r, np.eye(9))
        r[0, 0, 0] *= -1
        with self.assertRaisesRegex(ValueError, "proper"):
            adjust(np.ones((3, 3)), r, np.eye(9))

    def test_independent_check_never_adjusts_mark(self):
        mark = np.array([6371000., 0., 0.])
        c = ranges(4, mark, 10)
        sol = dict(mark_ecef_m=(mark+SHIFT).tolist(), covariance=(np.eye(6)*1.e-7).tolist(), screen_passed=True)
        before = deepcopy(sol)
        check = check_ranges(sol, c, "test", 10, {"test"})
        self.assertTrue(check["disagreement"])
        self.assertFalse(check["controlled_pass"])
        self.assertEqual(sol, before)
        for target in c["targets"]:
            target["ecef_m"] = (target["ecef_m"]+SHIFT).tolist()
        self.assertTrue(check_ranges(sol, c, "test", 10, {"test"})["controlled_pass"])
        c["joint_covariance_m2"] = (np.eye(6)*.01).tolist()
        self.assertTrue(check_ranges(sol, c, "test", 10, {"test"})["weak_geometry"])

    def test_weak_and_aliased_controls(self):
        mark = np.array([6371000., 0., 0.])
        c = ranges(1, mark, 10)
        sol = dict(mark_ecef_m=mark.tolist(), covariance=np.eye(6).tolist(), screen_passed=True)
        for epoch, reserved in [(11, set()), (10, {"control-0"}), (10, {c["instrument_id"]})]:
            with self.assertRaises(ValueError):
                check_ranges(sol, c, "test", epoch, reserved)
        for target in c["targets"]:
            target["ecef_m"][2] = 0.
        with self.assertRaisesRegex(ValueError, "translation"):
            check_ranges(sol, c, "test", 10, set())

    def test_end_to_end(self):
        plan, cases = occupations(0)
        docs = [d for d, _ in cases]
        origin = np.asarray(cases[0][1]["ecef_m"])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            file = folder/"control.json"
            file.write_text(json.dumps(ranges(0, origin, plan["occupations"][0]["gps_ns"])))
            plan["control_file"] = dict(path=file.name, sha256=sha256(file.read_bytes()).hexdigest())
            result = process(plan, docs, folder)
            self.assertLess(np.linalg.norm(result["mark_ecef_m"]-origin), .002)
            self.assertTrue(result["range_check"]["controlled_pass"])
            self.assertFalse(result["certified"])
            with self.assertRaises(ValueError):
                process(plan, [docs[0], docs[0], docs[2]], folder)

    def test_frozen_accounting(self):
        d = json.loads((Path(__file__).resolve().parents[1]/"docs/mount-study.json").read_bytes())
        self.assertTrue(d["synthetic_only"])
        self.assertFalse(d["absolute_cm_validated"])
        self.assertEqual(len(d["trials"]), 100)
        for key, rows in summarize(d["trials"]).items():
            for name, value in rows.items():
                self.assertAlmostEqual(d["summary"][key][name], value, places=10)
        self.assertGreater(d["summary"]["shared_datum"]["controlled_over_cm"], 0)


if __name__ == "__main__":
    unittest.main()
