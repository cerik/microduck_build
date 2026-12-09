"""servo_kd.py：干跑不写；--apply 只把 D（22/51）写成 0，不动 I/Ki（23/52）。
Run: python -m pytest -q tests/test_servo_kd.py
"""
import contextlib
import io
import unittest
from unittest.mock import patch

import feetech
import servo_kd
from sim_bus import SimSerial


class KdTests(unittest.TestCase):
    def make_bus(self):
        port = SimSerial([20])
        sv = port.servos[20]
        sv.r[22], sv.r[51] = 40, 40          # 出厂 D = 40
        sv.r[23], sv.r[52] = 7, 9            # I / Ki 不能被顺手改掉
        bus = feetech.FeetechBus(None, ser=port)
        return port, sv, bus

    def run_kd(self, bus, *args):
        with patch.object(feetech, "FeetechBus", return_value=bus):
            with contextlib.redirect_stdout(io.StringIO()):
                return servo_kd.main(["--port", "SIM", "--ids", "20", *args])

    def test_dry_run_does_not_write(self):
        _, sv, bus = self.make_bus()
        self.assertEqual(self.run_kd(bus), 0)
        self.assertEqual((sv.r[22], sv.r[51]), (40, 40))

    def test_apply_zeroes_d_only(self):
        _, sv, bus = self.make_bus()
        self.assertEqual(self.run_kd(bus, "--apply"), 0)
        self.assertEqual((sv.r[22], sv.r[51]), (0, 0))
        self.assertEqual((sv.r[23], sv.r[52]), (7, 9))


if __name__ == "__main__":
    unittest.main()
