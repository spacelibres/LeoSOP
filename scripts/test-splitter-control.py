"""Offline checks for the WUT zero-baseline and clock controls."""
import io
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import unittest

import numpy as np

from cors_observations import C, L1, light_geometry
from splitter_control import epochs, hour_solution, join, phase_blocks, phase_summary, transmit


class SplitterTests(unittest.TestCase):
    def test_signal_fields_and_receiver_identity(self):
        def header(s, k):
            return s.ljust(60)+k+"\n"
        raw = (header("     3.04", "RINEX VERSION / TYPE")+
               header("3069597", "REC # / TYPE / VERS")+header("WUT0", "MARKER NAME")+
               header("INVALID", "APPROX POSITION XYZ")+
               header(" "*48+"GPS", "TIME OF FIRST OBS")+
               header("G    2 C1C L1C", "SYS / # / OBS TYPES")+
               header("", "END OF HEADER")+"> 2024 03 08 00 00  0.0000000  0  2\n"+
               f"G01{22000000.:14.3f}  {125000001.:14.3f}14\nE12\n").encode()
        t, row = next(epochs(io.BytesIO(raw), 0, 0))
        self.assertEqual(t, 0)
        self.assertEqual(row["G01"], (22000000., 125000001., True))
        for data in (raw.replace(b"WUT0", b"WUT1"), raw.replace(b"C1C", b"C1W"),
                     raw.replace(b"3069597", b"4100503"), raw.replace(b"GPS", b"UTC")):
            with self.assertRaises(ValueError):
                next(epochs(io.BytesIO(data), 0, 0))

    def test_gaps_and_missing_orbits(self):
        data = [(t, {"G01": (2e7, 100., False), "G04": (2e7, 120., False)}) for t in range(3600)]
        pairs, missing = join(data, data, 0, {"G01"})
        self.assertEqual(missing, {"G04": 3600})
        self.assertEqual(len(pairs), 3600)
        for other in (data[:-1], data[1:], [], data[:15]+data[16:]):
            with self.assertRaises(ValueError):
                join(data, other, 0, {"G01"})

    def test_unconstrained_nonzero_baseline(self):
        # Generate a moving constellation and a NONZERO displaced antenna.
        # A solver that simply returned its reference would fail this test.
        base = np.array([6371000., 0., 0.])
        target = base+np.array([4., -7., 11.])
        t = np.arange(720)
        z = np.arange(288)*900.-86400.
        rows, grid = [], {}
        for j in range(8):
            angle = .00014*z+.8*j
            xyz = np.column_stack((23000000.+2e6*np.cos(angle), 9e6*np.cos(angle),
                                   1e7*np.sin(angle*(1+.01*j))))
            orbit = grid[f"G{j+1:02d}"] = np.column_stack((xyz, np.zeros(len(z))))
            c0 = np.full(len(t), 2.e7)
            c1 = c0+.0004*C
            p0, _ = transmit(orbit, t, c0)
            p1, _ = transmit(orbit, t, c1)
            a, _ = light_geometry(p0, base)
            b, _ = light_geometry(p1, target)
            phase = (b-a+12000.+t*.01)/L1+j*157.31
            rows.append(np.column_stack((t, t*0+j+1, c0, c1, phase, t*0)))
        data = np.vstack(rows)
        result = hour_solution(base, data, grid)
        for panel in ("code_timed", "injected"):
            np.testing.assert_allclose(result[panel]["ecef_m"], target, atol=1e-4, rtol=0.)
        self.assertGreater(np.linalg.norm(result["equal_epoch"]["ecef_m"]-target), .01)

    def test_phase_holdout_and_loss_of_lock(self):
        t = np.repeat(np.arange(3600), 2)
        sv = np.tile([1, 2], 3600)
        arcs = sv.copy()
        arcs[(t >= 400) & (sv == 1)] = 3
        dd = np.where(sv == 1, 101., 44.)
        dd[(sv == 1) & (t == 29)] += .01
        dd[(sv == 1) & (t == 630)] += 1
        blocks = phase_blocks(t, sv, arcs, 3-sv, dd)
        summary = phase_summary([dict(phase_blocks=blocks)])
        self.assertEqual(summary["attempted"], 12)
        self.assertEqual(summary["complete"], 11)
        self.assertEqual(summary["stable"], 10)
        self.assertEqual(summary["stable_with_changed_rounding"], 10)
        self.assertIn("excluded", blocks[1])
        self.assertEqual(blocks[2]["held_max_cycles"], 1.)


if __name__ == "__main__":
    unittest.main()
