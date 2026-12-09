# -*- coding: utf-8 -*-
"""把 15 颗 HD-1910 的 D 增益（Kd）写成 0，并写进 EEPROM。

为什么必须关：策略训练用的执行器模型没有 D 项，而出厂 HD-1910 的 Kd = 40
（EEPROM 寄存器 22，上电后复制到运行寄存器 51）。D 项作用在 4096 线编码器和
50 Hz 采样的速度估计上，会把量化噪声放大成持续的力矩抖动：同一份策略下
Kd=40 站立电流约 6.6 A、给速度 1.2 s 内侧翻；Kd=0 降到约 2.6 A 并能正常走。

  python servo_kd.py --port COM5            # 干跑：只读，告诉你要改什么
  python servo_kd.py --port COM5 --apply    # 写 EEPROM 22 + 运行 51
  python servo_kd.py --port COM5 --ids 20 21 --apply

板子上先停 robotd 独占总线：

  sudo systemctl stop robotd
  sleep 4 && sudo fuser -v /dev/ttyS2     # 必须没有任何输出
  sudo python3 servo_kd.py --port /dev/ttyS2 --apply
  sudo systemctl start robotd

写完必须验证：先给舵机 REBOOT（0x08）或断电重上电，再跑一次本工具（不加 --apply），
应全部显示「已经是该值」。回读为 0 不等于写进 EEPROM；robotd 还握着串口时写包会丢。
只写一次，不要做开机重写钩子：低电量下反复写 EEPROM 比这个问题更糟。

注意：必须为 0 的是 D（Kd）。P（EEPROM 21 / 运行 50）保持 20，不要设 0；
策略刚度由 robotd.toml 的 gain=12 × p_scale=0.5 = P 6（约 kp_fw 5）决定。
"""
import argparse
import sys
import time

import feetech

D_EEPROM = 22
D_RUNNING = 51
DEFAULT_IDS = [20, 21, 22, 23, 24, 30, 31, 32, 33, 34, 10, 11, 12, 13, 14]
NAMES = {
    10: "右髋 yaw", 11: "右髋 roll", 12: "右髋 pitch", 13: "右膝", 14: "右踝",
    20: "左髋 yaw", 21: "左髋 roll", 22: "左髋 pitch", 23: "左膝", 24: "左踝",
    30: "颈 pitch", 31: "头 pitch", 32: "头 yaw", 33: "头 roll", 34: "嘴",
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="把 HD-1910 的 D 增益（Kd）写成 0")
    ap.add_argument("--port", required=True, help="串口，如 COM5 / /dev/ttyS2")
    ap.add_argument("--baud", type=int, default=1_000_000)
    ap.add_argument("--ids", type=int, nargs="*", default=None, help="默认 15 颗")
    ap.add_argument("--value", type=int, default=0, help="目标 D 增益，默认 0")
    ap.add_argument("--apply", action="store_true", help="真正写入；不加只读/干跑")
    args = ap.parse_args(argv)
    ids = args.ids or DEFAULT_IDS

    try:
        bus = feetech.FeetechBus(args.port, args.baud)
    except Exception as e:
        raise SystemExit(f"打不开串口 {args.port}：{type(e).__name__}: {e}"
                         "（调试台或 FD 占着的话先关掉）")

    online = changed = 0
    bad = []
    try:
        print("总线 %s @ %d，目标 Kd = %d，%s"
              % (args.port, args.baud, args.value,
                 "写入 EEPROM 22 + 运行 51" if args.apply else "干跑（只读）"))
        print()
        print("%-4s %-11s %-8s %-8s %-3s %s" % ("ID", "关节", "EEPROM", "运行", "→", "结果"))
        print("-" * 60)
        for sid in ids:
            if bus.ping(sid) is None:
                print("%-4d %-11s %-8s %-8s %-3s %s"
                      % (sid, NAMES.get(sid, "?"), "", "", "", "不在线"))
                bad.append(sid)
                continue
            online += 1
            e0 = bus.read_u8(sid, D_EEPROM)
            r0 = bus.read_u8(sid, D_RUNNING)
            if e0 == args.value and r0 == args.value:
                print("%-4d %-11s %-8d %-8d %-3s %s"
                      % (sid, NAMES.get(sid, "?"), e0, r0, "=", "已经是该值"))
                continue
            if not args.apply:
                print("%-4d %-11s %-8d %-8d %-3s %s"
                      % (sid, NAMES.get(sid, "?"), e0, r0, "→", "待写入"))
                continue
            bus.unlock(sid)
            bus.write_u8(sid, D_EEPROM, args.value)
            bus.write_u8(sid, D_RUNNING, args.value)
            bus.lock(sid)
            time.sleep(0.05)
            e1 = bus.read_u8(sid, D_EEPROM)
            r1 = bus.read_u8(sid, D_RUNNING)
            good = e1 == args.value and r1 == args.value
            if good:
                changed += 1
            else:
                bad.append(sid)
            print("%-4d %-11s %-8d %-8d %-3s %s（回读 %d/%d）"
                  % (sid, NAMES.get(sid, "?"), e0, r0, "→",
                     "ok" if good else "失败", e1, r1))

        print()
        print("在线 %d/%d" % (online, len(ids)), end="")
        if args.apply:
            print("，本次改动 %d 颗%s" % (changed, ("，失败/不在线 %s" % bad) if bad else ""))
        else:
            print("，干跑结束；确认无误后加 --apply")
        if args.apply and changed:
            print("验证：先给舵机 REBOOT（0x08）或断电重上电，再跑一次本工具（不加 --apply），"
                  "应全部显示「已经是该值」。")
            print("回读为 0 不等于写进 EEPROM；robotd 还握着串口时写包会丢，先停 robotd 并等 4 秒。")
    finally:
        bus.close()
    return 1 if (args.apply and bad) else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
