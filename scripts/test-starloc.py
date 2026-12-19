"""Offline controls for the single-array replay."""
import unittest
from datetime import datetime, timezone

import numpy as np
import starloc as s


class Field(unittest.TestCase):
    def test_count_distinct_satellites_at_same_sample(self):
        cov = s.coverage({"A": [100, 100, 101], "B": [100, 103], "C": [101]})
        self.assertEqual(cov["max_simultaneous"], 2)
        self.assertEqual(cov["epochs"], 3)
        self.assertEqual(cov["multi_epochs"], 2)
        self.assertEqual(cov["four_plus"], 0)

    def test_duplicate_bins_do_not_add_satellites(self):
        rows = np.array([[1., 10., 1., 2., 3.], [1., 12., 1., 2., 3.],
                         [1., 10., 1., 2., 3.], [2., 20., 1., 2., 3.]])
        ticks, hz = s.collapse(rows)
        np.testing.assert_array_equal(ticks, [2000000, 4000000])
        np.testing.assert_array_equal(hz, [11., 20.])
        rows[0, 0] += 1e-7
        with self.assertRaises(ValueError):
            s.collapse(rows)

    def test_reject_receiver_or_session_mismatch(self):
        rows = [dict(path=f"starloc/obs_0/x_ts_1700000000.0_inrx{i}.dat",
                     session="case", first_sample=32000, bytes=512000) for i in range(3)]
        self.assertEqual(s.bind(rows), 1700000000)
        for bad in (rows[:2], rows[:2]+rows[:1], rows[:2]+[dict(rows[2], session="wrong")],
                    rows[:2]+[dict(rows[2], bytes=8)]):
            with self.assertRaises(ValueError):
                s.bind(bad)

    def test_unique_imu_matching(self):
        from pathlib import Path
        paths = [Path(f"imu_utctime_2024_03_12_23_{i}.txt") for i in ["16_53", "35_25"]]
        t = datetime(2024, 3, 12, 23, 17, 14, tzinfo=timezone.utc).timestamp()
        self.assertEqual(s.imu_path(paths, t), paths[0])
        for candidates in (paths[1:], paths+paths[:1]):
            with self.assertRaises(ValueError):
                s.imu_path(candidates, t)

    def test_frequency_control_and_bad_iq(self):
        x = np.exp(2j*np.pi*2000*np.arange(s.N)/s.N)
        tone = s.power(x, 2000*s.FS/s.N)
        self.assertGreater(tone[0], tone[1]+30)
        for bad in [x[:-1], x*0., x*np.nan]:
            with self.assertRaises(ValueError):
                s.power(bad, 0.)

    def test_no_cross_session_pooling(self):
        self.assertEqual(s.overlap([(10, 20), (20, 30)]), 0)
        self.assertEqual(s.overlap([(10, 20), (19, 30)]), 1)

    def test_long_recording_reads_the_same_samples_as_the_probe(self):
        import io
        import starloc_iq as iq
        rng = np.random.default_rng(42)
        x = (rng.normal(size=s.N*3)+1j*rng.normal(size=s.N*3)).astype("<c8")
        raw = io.BytesIO(x.tobytes())
        self.assertEqual(iq.read_at(raw, 42000), x[s.N:s.N*2].tobytes())
        with self.assertRaises(ValueError):
            iq.read_at(raw, 80000)
        with self.assertRaises(ValueError):
            iq.read_at(raw, 200)

    def test_controls_cannot_reuse_a_channel(self):
        import starloc_iq as iq
        with self.assertRaises(ValueError):
            iq.summary([dict(signal_db=11., control_db=2., sha256="a")]*3)

    def test_interrupted_transfer_rechecks_boundary(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from starloc_transfer import checked_prefix
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"recording.partial"
            data = bytes(range(64))*6
            read = lambda a, b: data[a:b]
            path.write_bytes(data[:192]+bytes(128))
            self.assertEqual(checked_prefix(path, read, 64), 192)
            path.write_bytes(data[:128]+b"x"*64)
            self.assertEqual(checked_prefix(path, read, 64), 128)
            path.write_bytes(data[:150])
            self.assertEqual(checked_prefix(path, read, 64), 128)
            self.assertEqual(path.read_bytes(), data[:150])


if __name__ == "__main__":
    unittest.main()
