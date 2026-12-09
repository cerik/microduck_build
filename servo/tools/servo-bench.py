#!/usr/bin/env python3
"""Bench-side Feetech STS servo tool for a Microduck, over the FE-URT-2's USB port.

Read commands never write to a servo. Write commands are explicit and refuse
without --yes: a servo that is asked to move while a leg is on the ground can
break the robot or a finger.

    python servo-bench.py --port COM17 scan
    python servo-bench.py --port COM17 read 24
    python servo-bench.py --port COM17 watch 24
    python servo-bench.py --port COM17 limits 24
    python servo-bench.py --port COM17 move 24 2048 --yes
    python servo-bench.py --port COM17 nudge 24 100 --yes
    python servo-bench.py --port COM17 release 24 --yes
    python servo-bench.py --port COM17 set-limits 24 700 3400 --yes

Register addresses are the ones this robot's own backend uses
(duck-control/src/bus_feetech.rs: GOAL_ADDR=42, READ_ADDR=56).
"""
import argparse
import sys
import time

import _bootstrap

_bootstrap.ensure("serial")

try:
    import serial
except ImportError:
    sys.exit("pyserial is required: py -3 -m pip install pyserial")

BAUD = 1_000_000

JOINTS = {
    20: "left_hip_yaw", 21: "left_hip_roll", 22: "left_hip_pitch", 23: "left_knee", 24: "left_ankle",
    30: "neck_pitch", 31: "head_pitch", 32: "head_yaw", 33: "head_roll", 34: "mouth",
    10: "right_hip_yaw", 11: "right_hip_roll", 12: "right_hip_pitch", 13: "right_knee", 14: "right_ankle",
}

# Confirmed against this robot's servos: 5=ID, 6=baud code, 9..12 angle limits,
# 13 max temperature, 14 max voltage, 15 min voltage, 18 shutdown, 40 torque
# enable, 42 goal position, 56 present position, 62 present voltage, 63 temperature.
ADDR = {
    "id": 5, "baud": 6, "min_angle": 9, "max_angle": 11,
    "max_temp": 13, "max_volt": 14, "min_volt": 15,
    "shutdown": 19, "protect_current": 28, "offset": 31,
    "torque": 40, "goal": 42,
    "position": 56, "voltage": 62, "temperature": 63,
}

ALL_IDS = [20, 21, 22, 23, 24, 30, 31, 32, 33, 34, 10, 11, 12, 13, 14]

ERR_BITS = [(0, "VOLTAGE"), (1, "ANGLE SENSOR"), (2, "OVERHEAT"),
            (3, "OVERCURRENT"), (4, "ANGLE LIMIT"), (5, "OVERLOAD")]


def packet(sid, instr, params=b""):
    body = bytes([sid, len(params) + 2, instr]) + params
    return b"\xff\xff" + body + bytes([(~sum(body)) & 0xFF])


def _status(port, want, timeout=0.08):
    buf = bytearray()
    deadline = time.time() + timeout
    while time.time() < deadline:
        n = port.in_waiting
        if n:
            buf += port.read(n)
        else:
            time.sleep(0.002)
        i = 0
        while i + 4 <= len(buf):
            if buf[i] == 0xFF and buf[i + 1] == 0xFF:
                sid, ln = buf[i + 2], buf[i + 3]
                if i + 4 + ln <= len(buf):
                    frame = bytes(buf[i:i + 4 + ln])
                    if frame[-1] == ((~sum(frame[2:-1])) & 0xFF) and sid == want:
                        return frame[4], frame[5:4 + ln - 1]
                    i += 1
                    continue
                break
            i += 1
    return None


def _retry(port, sid, payload, tries=3):
    for _ in range(tries):
        port.reset_input_buffer()
        port.write(payload)
        port.flush()
        r = _status(port, sid)
        if r:
            return r
    return None


def ping(port, sid):
    return _retry(port, sid, packet(sid, 0x01))


def read(port, sid, addr, length, tries=3):
    return _retry(port, sid, packet(sid, 0x02, bytes([addr, length])), tries)


def write(port, sid, addr, data):
    return _retry(port, sid, packet(sid, 0x03, bytes([addr]) + bytes(data)))


def u16(buf, off=0):
    return buf[off] | (buf[off + 1] << 8)


def i16(buf, off=0):
    v = u16(buf, off)
    return v - 0x10000 if v > 0x7FFF else v


def name(sid):
    return JOINTS.get(sid, "unknown")


def describe_err(err):
    if not err:
        return "ok"
    return "0x%02x %s" % (err, "|".join(n for b, n in ERR_BITS if err & (1 << b)) or "?")


def snapshot(port, sid):
    r = read(port, sid, ADDR["position"], 15)
    if not r:
        return None
    err, p = r
    if len(p) < 8:
        return None
    return {
        "id": sid, "name": name(sid), "err": err,
        # bit 15 is the multi-turn sign flag, not part of the angle: mask it off, as the
        # daemon's own backend does (bus_feetech.rs: angle_from_raw).
        "position": u16(p, 0) & 0x7FFF, "speed": i16(p, 2), "load": i16(p, 4),
        "volts": p[6] * 0.1, "temp": p[7],
    }


def snapshot_row(s):
    return "%-16s %3d err=%-28s pos=%4d speed=%6d load=%6d %5.1fV %3dC" % (
        s["name"], s["id"], describe_err(s["err"]), s["position"],
        s["speed"], s["load"], s["volts"], s["temp"])


def cmd_scan(port, args):
    found = []
    for sid in sorted(set(JOINTS) | set(range(1, 35))):
        if ping(port, sid):
            found.append(sid)
    print("answered: %s" % (found or "NONE"))
    missing = [i for i in sorted(JOINTS) if i not in found]
    if missing:
        print("MISSING (expected joints that did not answer): %s"
              % ", ".join("%s/%d" % (name(i), i) for i in missing))
    else:
        print("all 15 expected IDs answered")
    print()
    print("%-16s %3s %-28s %6s %6s %6s %6s %4s" % ("joint", "id", "error", "pos", "speed", "load", "volt", "temp"))
    print("-" * 92)
    volts = []
    for sid in found:
        s = snapshot(port, sid)
        if not s:
            print("%-16s %3d (pinged but block read failed)" % (name(sid), sid))
            continue
        volts.append(s["volts"])
        print(snapshot_row(s))
    if volts:
        print("\nservo supply: %.1f-%.1f V" % (min(volts), max(volts)))


def cmd_read(port, args):
    for sid in args.ids:
        s = snapshot(port, sid)
        if not s:
            print("%-16s %3d  NO ANSWER" % (name(sid), sid))
            continue
        print(snapshot_row(s))
        te = read(port, sid, ADDR["torque"], 1)
        g = read(port, sid, ADDR["goal"], 2)
        print("    torque_enable=%s goal=%s" % (
            te[1][0] if te else "?", u16(g[1], 0) if g else "?"))
        for label, addr, ln in (("min_angle_limit", ADDR["min_angle"], 2),
                                ("max_angle_limit", ADDR["max_angle"], 2),
                                ("max_temp", ADDR["max_temp"], 1),
                                ("max_voltage", ADDR["max_volt"], 1),
                                ("min_voltage", ADDR["min_volt"], 1)):
            r = read(port, sid, addr, ln)
            if not r:
                print("    %-16s ?" % label)
                continue
            v = u16(r[1], 0) if ln == 2 else r[1][0]
            extra = ""
            if "voltage" in label:
                extra = "  (%.1f V)" % (v * 0.1)
            print("    %-16s %d%s" % (label, v, extra))


def cmd_watch(port, args):
    print("watching %s (%d) - Ctrl-C to stop. Read only." % (name(args.ids[0]), args.ids[0]))
    try:
        while True:
            s = snapshot(port, args.ids[0])
            print(snapshot_row(s) if s else "NO ANSWER")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print()


def cmd_pose(port, args):
    """Live readout of all 15 joints - for posing the robot by hand."""
    print("posing readout, Ctrl-C to stop. Read only.  (2048 = joint zero)")
    try:
        while True:
            cells = []
            for sid in ALL_IDS:
                s = snapshot(port, sid)
                cells.append("%3d:%s" % (sid, ("%4d" % s["position"]) if s else "  --"))
            print("  ".join(cells[:5]) + "  |" + "  ".join(cells[5:10]) + "  |" + "  ".join(cells[10:]))
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print()


def cmd_configure(port, args):
    """Open the two things that block calibration, on all 15 servos."""
    want_unload = 13          # 4 overheat + 8 overcurrent + 1 voltage
    want_lo, want_hi = 0, 4095
    want_current = 500        # x 6.5 mA = 3250 mA
    print("%-16s %3s %-14s %-14s %-14s %-6s" % ("joint", "id", "unload 19", "angle limit", "protect current", "torque"))
    print("-" * 78)
    plan = []
    for sid in ALL_IDS:
        s = snapshot(port, sid)
        if not s:
            print("%-16s %3d  NO ANSWER" % (name(sid), sid))
            continue
        u = read(port, sid, ADDR["shutdown"], 1)
        lim = read(port, sid, ADDR["min_angle"], 4)
        cur = read(port, sid, ADDR["protect_current"], 2)
        te = read(port, sid, ADDR["torque"], 1)
        have_u = u[1][0] if u else None
        have_lim = (u16(lim[1], 0), u16(lim[1], 2)) if lim and len(lim[1]) >= 4 else None
        have_cur = u16(cur[1], 0) if cur else None
        have_te = te[1][0] if te else None
        print("%-16s %3d %-14s %-14s %-14s %-6s" % (
            name(sid), sid,
            ("%s -> %d" % (have_u, want_unload)) if have_u != want_unload else "%d ok" % want_unload,
            ("%s -> %d..%d" % (have_lim, want_lo, want_hi)) if have_lim != (want_lo, want_hi) else "%d..%d ok" % (want_lo, want_hi),
            ("%s -> %d" % (have_cur, want_current)) if have_cur != want_current else "%d ok" % want_current,
            have_te))
        plan.append((sid, have_u, have_lim, have_cur, have_te))
    if not args.yes:
        print("\nnothing written. re-run with --yes to write these into EEPROM.")
        return
    print()
    for sid, have_u, have_lim, have_cur, have_te in plan:
        if have_te:
            write(port, sid, ADDR["torque"], b"\x00")
        write(port, sid, 55, b"\x00")           # unlock EEPROM
        time.sleep(0.02)
        if have_u != want_unload:
            write(port, sid, ADDR["shutdown"], bytes([want_unload]))
            time.sleep(0.02)
        if have_lim != (want_lo, want_hi):
            write(port, sid, ADDR["min_angle"], (want_lo & 0xFF, want_lo >> 8))
            time.sleep(0.02)
            write(port, sid, ADDR["max_angle"], (want_hi & 0xFF, want_hi >> 8))
            time.sleep(0.02)
        if have_cur != want_current:
            write(port, sid, ADDR["protect_current"], (want_current & 0xFF, want_current >> 8))
            time.sleep(0.02)
        write(port, sid, 55, b"\x01")           # lock EEPROM
        # read back
        u = read(port, sid, ADDR["shutdown"], 1)
        lim = read(port, sid, ADDR["min_angle"], 4)
        cur = read(port, sid, ADDR["protect_current"], 2)
        ok_u = u and u[1][0] == want_unload
        ok_lim = lim and len(lim[1]) >= 4 and (u16(lim[1], 0), u16(lim[1], 2)) == (want_lo, want_hi)
        ok_cur = cur and u16(cur[1], 0) == want_current
        print("  %-16s %3d  %s %s %s" % (
            name(sid), sid,
            "19 ok" if ok_u else "19 FAIL",
            "limit ok" if ok_lim else "limit FAIL",
            "current ok" if ok_cur else "current FAIL"))


def sync_read_once(port, ids, addr, n, timeout=0.3):
    """One SYNC_READ for the given IDs. Returns (ok, bad) where bad lists why."""
    port.reset_input_buffer()
    port.write(packet(0xFE, 0x82, bytes([addr, n]) + bytes(ids)))
    port.flush()
    ok, bad = {}, []
    buf = bytearray()
    deadline = time.time() + timeout
    while len(ok) + len(bad) < len(ids) and time.time() < deadline:
        chunk = port.read(port.in_waiting or 1)
        if chunk:
            buf += chunk
        while True:
            i = buf.find(b"\xff\xff")
            if i < 0 or len(buf) < i + 4:
                break
            sid, ln = buf[i + 2], buf[i + 3]
            if len(buf) < i + 4 + ln:
                break
            frame = bytes(buf[i:i + 4 + ln])
            del buf[:i + 4 + ln]
            if ((~(frame[2] + frame[3] + sum(frame[4:-1]))) & 0xFF) != frame[-1]:
                bad.append(("crc", frame.hex()))
            elif len(frame[5:-1]) != n:
                bad.append(("len", frame.hex()))
            else:
                ok[frame[2]] = frame[5:-1]
    return ok, bad


def cmd_soak(port, args):
    """Read one servo many times the way a single-target tool (FD) does."""
    sid, n = args.ids[0], args.times
    fail = 0
    t0 = time.time()
    for i in range(n):
        r = read(port, sid, ADDR["position"], 15, tries=1)
        if not r:
            fail += 1
        if args.verbose and (i + 1) % 100 == 0:
            print("  %d/%d  fail=%d" % (i + 1, n, fail), flush=True)
    dt = time.time() - t0
    print("单颗读 #%d × %d：失败 %d，失败率 %.2f%%，用时 %.1f s（%.0f 次/秒）"
          % (sid, n, fail, 100.0 * fail / n, dt, n / dt))


def cmd_soak_sync(port, args):
    """Read the list in one SYNC_READ per round — or in groups, as robotd now does."""
    n = args.times
    ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else ALL_IDS
    step = max(1, args.groups) if getattr(args, "groups", 0) else len(ids)
    groups = [ids[i:i + step] for i in range(0, len(ids), step)]
    stats = {sid: 0 for sid in ids}
    crc = 0
    rounds_fail = 0
    samples = []
    t0 = time.time()
    for i in range(n):
        ok, bad = {}, []
        for group in groups:
            group_ok, group_bad = sync_read_once(port, group, ADDR["position"], 15)
            ok.update(group_ok)
            bad.extend(group_bad)
        crc += sum(1 for b in bad if b[0] == "crc")
        if bad and len(samples) < 6:
            samples.extend(b[1] for b in bad[:6 - len(samples)])
        miss = 0
        for sid in ids:
            if sid not in ok:
                stats[sid] += 1
                miss += 1
        if miss or bad:
            rounds_fail += 1
        if args.verbose and (i + 1) % 50 == 0:
            worst = max(stats.items(), key=lambda kv: kv[1])
            print("  %d/%d  失败轮次=%d  最差=#%d(%d)" % (i + 1, n, rounds_fail, worst[0], worst[1]), flush=True)
    dt = time.time() - t0
    how = ("%d 段 × %d 颗" % (len(groups), len(groups[0])) if len(groups) > 1
           else "%d 颗" % len(ids))
    print("%s sync 读 × %d 轮：失败轮次 %d（%.1f%%），校验错 %d，用时 %.1f s（%.0f 轮/秒）"
          % (how, n, rounds_fail, 100.0 * rounds_fail / n, crc, dt, n / dt))
    hit = [(sid, c) for sid, c in sorted(stats.items(), key=lambda kv: -kv[1]) if c]
    if hit:
        print("  每颗读不到的次数：" + "  ".join("#%d×%d" % (s, c) for s, c in hit))
    else:
        print("  每颗都读到了")
    if samples:
        print("  坏帧样本（看错在哪一位、ID 还是不是 0C）：")
        for s in samples:
            print("    " + s)


def cmd_limits(port, args):
    for sid in args.ids:
        print("%-16s %3d" % (name(sid), sid))
        for label, key, ln in (("min_angle_limit", "min_angle", 2),
                               ("max_angle_limit", "max_angle", 2),
                               ("max_temp", "max_temp", 1),
                               ("max_voltage", "max_volt", 1),
                               ("min_voltage", "min_volt", 1),
                               ("shutdown_mask", "shutdown", 1)):
            r = read(port, sid, ADDR[key], ln)
            if not r:
                print("    %-16s ?" % label)
                continue
            v = u16(r[1], 0) if ln == 2 else r[1][0]
            extra = "  (%.1f V)" % (v * 0.1) if "voltage" in label else ""
            print("    %-16s %d%s" % (label, v, extra))


def _need_yes(args, what):
    if not args.yes:
        sys.exit("%s writes to the servo. Re-run with --yes when the robot is clear to move." % what)


def _ramp(port, sid, target, speed):
    """Step toward target so a wrong target does not arrive at full speed."""
    current = read(port, sid, ADDR["position"], 2)
    if not current:
        sys.exit("cannot read present position of %d" % sid)
    cur = u16(current[1], 0)
    step = max(1, abs(target - cur) // 20)
    direction = 1 if target >= cur else -1
    pos = cur
    while True:
        pos += direction * min(step, abs(target - pos))
        write(port, sid, ADDR["goal"], (pos & 0xFF, (pos >> 8) & 0xFF))
        s = snapshot(port, sid)
        if s:
            print("  goal=%4d  pos=%4d  load=%6d  %5.1fV %3dC  %s" % (
                pos, s["position"], s["load"], s["volts"], s["temp"], describe_err(s["err"])))
            if pos == target:
                return s
        time.sleep(max(0.02, 0.4 * step / max(speed, 1)))


def cmd_move(port, args):
    _need_yes(args, "move")
    sid, target = args.ids[0], args.target
    if not 0 <= target <= 4095:
        sys.exit("target must be 0..4095")
    s = snapshot(port, sid)
    print("before:", snapshot_row(s) if s else "NO ANSWER")
    write(port, sid, ADDR["torque"], b"\x01")
    try:
        final = _ramp(port, sid, target, args.speed)
    finally:
        if args.release:
            write(port, sid, ADDR["torque"], b"\x00")
            print("torque released")
    print("after: ", snapshot_row(final) if final else "?")


def cmd_nudge(port, args):
    _need_yes(args, "nudge")
    sid = args.ids[0]
    cur = read(port, sid, ADDR["position"], 2)
    if not cur:
        sys.exit("cannot read present position of %d" % sid)
    target = max(0, min(4095, u16(cur[1], 0) + args.delta))
    args.target = target
    print("nudging %s from %d to %d" % (name(sid), u16(cur[1], 0), target))
    cmd_move(port, args)


def cmd_release(port, args):
    _need_yes(args, "release")
    for sid in args.ids:
        write(port, sid, ADDR["torque"], b"\x00")
        print("torque off: %-16s %3d" % (name(sid), sid))


def cmd_set_limits(port, args):
    _need_yes(args, "set-limits")
    sid = args.ids[0]
    if not 0 <= args.low < args.high <= 4095:
        sys.exit("need 0 <= low < high <= 4095")
    write(port, sid, ADDR["torque"], b"\x00")
    time.sleep(0.05)
    write(port, sid, ADDR["min_angle"], (args.low & 0xFF, (args.low >> 8) & 0xFF))
    time.sleep(0.05)
    write(port, sid, ADDR["max_angle"], (args.high & 0xFF, (args.high >> 8) & 0xFF))
    time.sleep(0.05)
    print("limits written on %s (%d): %d..%d" % (name(sid), sid, args.low, args.high))
    cmd_limits(port, args)


def main(argv=None):
    p = argparse.ArgumentParser(description="Bench tool for the Microduck Feetech bus.")
    p.add_argument("--port", default="COM17", help="serial port (default: COM17)")
    p.add_argument("--baud", type=int, default=BAUD, help="bus speed (default: 1000000)")
    p.add_argument("--serial-timeout", type=float, default=0.08,
                   help="pyserial timeout in seconds (default 0.08; the web UI uses 0.02)")
    p.add_argument("--interval", type=float, default=0.5, help="watch interval, seconds")
    sub = p.add_subparsers(dest="cmd", required=True)

    for name_, fn in (("scan", cmd_scan), ("pose", cmd_pose), ("configure", cmd_configure),
                      ("soak", cmd_soak), ("soak-sync", cmd_soak_sync),
                      ("limits", cmd_limits), ("read", cmd_read),
                      ("watch", cmd_watch), ("move", cmd_move), ("nudge", cmd_nudge),
                      ("release", cmd_release), ("set-limits", cmd_set_limits)):
        sp = sub.add_parser(name_)
        sp.set_defaults(func=fn)
        if name_ in ("scan", "pose", "configure"):
            if name_ == "configure":
                sp.add_argument("--yes", action="store_true",
                                help="actually write the EEPROM registers")
            continue
        if name_ in ("soak", "soak-sync"):
            if name_ == "soak":
                sp.add_argument("ids", type=int, nargs=1)
            else:
                sp.add_argument("--ids", default="",
                                help="comma-separated IDs to sync-read (default: all 15)")
                sp.add_argument("--groups", type=int, default=0,
                                help="split the list into groups of N, one SYNC_READ each"
                                     " (robotd reads 3 groups of 5; default: one big read)")
            sp.add_argument("--times", type=int, default=500,
                            help="rounds (default 500)")
            sp.add_argument("--verbose", action="store_true")
            continue
        if name_ in ("move", "nudge", "set-limits"):
            sp.add_argument("ids", type=int, nargs=1)
        else:
            sp.add_argument("ids", type=int, nargs="+")
        if name_ == "move":
            sp.add_argument("target", type=int)
            sp.add_argument("--speed", type=int, default=200)
            sp.add_argument("--release", action="store_true", help="cut torque when done")
        if name_ == "nudge":
            sp.add_argument("delta", type=int)
            sp.add_argument("--speed", type=int, default=200)
            sp.add_argument("--release", action="store_true")
        if name_ == "set-limits":
            sp.add_argument("low", type=int)
            sp.add_argument("high", type=int)
        if name_ in ("move", "nudge", "release", "set-limits"):
            sp.add_argument("--yes", action="store_true", help="confirm the write")

    args = p.parse_args(argv)
    try:
        port = serial.Serial(args.port, baudrate=args.baud, timeout=args.serial_timeout,
                             write_timeout=1)
    except Exception as exc:
        sys.exit("cannot open %s: %s" % (args.port, exc))
    try:
        args.func(port, args)
    finally:
        port.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
