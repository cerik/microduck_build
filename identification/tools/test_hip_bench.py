import csv
import io
import struct
import unittest
from unittest.mock import patch

import numpy as np

import hip_bench as bench


class HipBenchTests(unittest.TestCase):
    def test_scale(self):
        self.assertAlmostEqual(bench.com(820, 180, 425, 395), 3.29268, places=5)
        self.assertAlmostEqual(bench.com(800, 160, 390, 410), -2)
        with self.assertRaises(ValueError):
            bench.com(800, 160, 300, 400)

    def test_stiffness(self):
        torque, k = bench.stiffness(100, 50, 2)
        self.assertAlmostEqual(torque, 0.04903325)
        self.assertAlmostEqual(k, 1.40469914)

    def test_step(self):
        t = np.arange(-5, 16)
        for sign in (-1, 1):
            q = (359 + sign * np.clip(t, 0, 10)) % 360
            result = bench.step(t, q, sign * 10)
            self.assertAlmostEqual(result['error_deg'], 0)
            self.assertIsNone(bench.step(t, q, -sign * 10)['t90_ms'])
            self.assertAlmostEqual(result['rise_ms'], 8, delta=1)

    def test_ft6(self):
        raw = struct.pack('<3h3e3B', 1000, -200, 0, 0, 2**-0.5, 0, 255, 8, 0)
        g, rate, seq = bench.decode(raw)
        self.assertEqual(seq, 255)
        np.testing.assert_allclose(g, [1, 0, 0], atol=0.0003)
        np.testing.assert_allclose(rate, [17.5, -3.5, 0])
        for flag in [1, 2, 4, 16, 128]:
            with self.assertRaises(ValueError):
                bench.decode(raw[:-2] + bytes([flag, 0]))
        with self.assertRaises(ValueError):
            bench.decode(bytes(15))

    def test_six_faces_verify_only(self):
        g = np.array([v for _, v in bench.POSES])
        errors = bench.check_faces(g)
        self.assertLess(max(errors), 1e-5)
        g[[0, 1]] = g[[1, 0]]
        self.assertGreater(max(bench.check_faces(g)), 170)

    def test_read_only_and_wrap(self):
        class Bus:
            seq = 254

            def sync_read(self, ids, addr, size):
                self.request = ids, addr, size
                self.seq = (self.seq + 1) % 256
                return {200: (0, struct.pack('<3h3e3B', 0, 0, 0, 0, 0, 0.1, self.seq, 0, 0))}

        bus = Bus()
        with patch.object(bench.time, 'sleep'):
            t, _, _ = bench.capture(bus, csv.writer(io.StringIO()), 'test', 5)
        self.assertEqual(len(t), 5)
        self.assertEqual(bus.request, ([200], 56, 15))


if __name__ == '__main__':
    unittest.main()
