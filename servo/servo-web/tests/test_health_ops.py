"""网页新增的 Kd / 体检 / robotd 配置接口：协议级模拟器，不接硬件。
Run: python -m pytest -q tests/test_health_ops.py
"""
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import feetech
import server
from sim_bus import SimSerial


class KdHealthOpsTests(unittest.TestCase):
    def setUp(self):
        self.port = SimSerial([20, 21])
        for s in self.port.servos.values():
            s.r[22] = 40          # 出厂 D
            s.r[51] = 40
        self.bus = feetech.FeetechBus(None, ser=self.port)
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(patch.multiple(
            server, BUS=self.bus, IDS=[20, 21], PRESENT=[20, 21], LOG=[], LOG_N=0))
        self.stack.enter_context(patch.object(server, "log", lambda *a, **k: None))
        self.addCleanup(self.stack.close)

    def test_kd_check_and_apply(self):
        r = server.op_kd_check([20, 21])
        self.assertEqual(r["bad"], [20, 21])
        self.assertTrue(all(x["ee"] == 40 for x in r["rows"]))
        a = server.op_kd_apply([20, 21])
        self.assertEqual(a["changed"], 2)
        self.assertFalse(a["bad"])
        self.assertEqual((self.port.servos[20].r[22], self.port.servos[20].r[51]), (0, 0))
        again = server.op_kd_apply([20, 21])
        self.assertEqual(again["changed"], 0)

    def test_health_flags_kd(self):
        r = server.op_health([20, 21])
        self.assertEqual(set(r["red"]), {20, 21})
        self.assertTrue(any("D 增益" in x for x in r["rows"][0]["red"]))

    def test_robotd_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "robotd.toml"
            p.write_text(
                "[policy]\ngain = 12\naction_scale = 1.0\n[bus.feetech]\np_scale = 0.5\n",
                encoding="utf-8",
            )
            with patch.object(server, "ROBOTD_TOML", str(p)):
                r = server.read_robotd_config()
                self.assertTrue(r["available"])
                self.assertTrue(r["ok"])
                self.assertEqual(r["values"]["p_reg"], 6.0)
            p.write_text(
                "[policy]\ngain = 27\naction_scale = 1.3\n[bus.feetech]\np_scale = 0.5\n",
                encoding="utf-8",
            )
            with patch.object(server, "ROBOTD_TOML", str(p)):
                self.assertFalse(server.read_robotd_config()["ok"])
        with patch.object(server, "ROBOTD_TOML", str(Path(tempfile.gettempdir()) / "missing-robotd.toml")):
            self.assertFalse(server.read_robotd_config()["available"])


if __name__ == "__main__":
    unittest.main()
