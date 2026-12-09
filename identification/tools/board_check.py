#!/usr/bin/env python3
"""One-shot 60-second board diagnostic on Radxa Zero 3W (pure Python 3 stdlib).

Runs three decisive checks without modifying any servo EEPROM or config file:

  1. [Stage A: raw bus @ 1 Mbps, robotd briefly paused ~3 s]
     - Dumps registers 0..86 on all 15 HD-1910 servos (HLS memory map):
       checks reg 16/48 (torque limit), reg 28/44 (current limit), reg 18 (phase),
       reg 21/22/23 & 50/51/52 (EEPROM & SRAM Kp/Kd/Ki), reg 33 (mode), idle current.
     - Measures 200-round 1 Mbps sync_read turnaround distribution (median / p99 ms)
       across ID 200 (DK_IMU2TTL) + 3x5 servo groups.

  2. [Stage B1: robotd live @ 50 Hz, robot resting still, 2 s]
     - Audits `/etc/robot/robotd.toml` (gain, p_scale, action_scale, voltage_adapt, pickup).
     - Checks static `gravity` roll/pitch offset and idle currents (catches #30 stall).

  3. [Stage B2 & B3: robotd live @ 50 Hz, interactive hand motion, 5 s each]
     - Joint velocity unit & sign check: compares `robotd` `velocities` against
       numerical derivative `d(joints)/dt` while you wiggle a leg by hand ->
       distinguishes 1x (OK) vs 50x vs 0.02x vs -1x immediately.
     - IMU gyro scale & axis sign check: compares `g x gyro` against `d(gravity)/dt`
       while you rock the trunk in pitch & roll -> distinguishes 1x (OK) vs 3.48x /
       0.29x (`16.4` vs `57.14` LSB/dps) vs flipped/swapped axes immediately.

Usage on Radxa board:
    sudo python3 board_check.py --all
    sudo python3 board_check.py --regs-only      # Stage A only (stops/starts robotd)
    sudo python3 board_check.py --live-only      # Stage B only (robotd stays running)
"""
from __future__ import annotations

import argparse
import errno
import json
import math
import os
import select
import socket
import struct
import subprocess
import sys
import termios
import time

JOINT_IDS = [20, 21, 22, 23, 24, 30, 31, 32, 33, 34, 10, 11, 12, 13, 14]
JOINT_NAMES = [
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
]
READ_GROUPS = [[10, 11, 12, 13, 14], [20, 21, 22, 23, 24], [30, 31, 32, 33, 34]]
IMU_ID = 200
API_VERSION = 41

PING, READ, SYNC_READ = 0x01, 0x02, 0x82


def sign15(v: int) -> int:
    return -(v & 0x7FFF) if (v & 0x8000) else (v & 0x7FFF)


def cross3(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def norm3(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 1e-9 else [0.0, 0.0, 0.0]


def qmul(a: list[float], b: list[float]) -> list[float]:
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return [
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ]


def qrot_inv(q: list[float], v: list[float]) -> list[float]:
    w, x, y, z = q
    t = cross3([x, y, z], v)
    t = [2.0 * c for c in t]
    c2 = cross3([x, y, z], t)
    return [v[i] - w * t[i] + c2[i] for i in range(3)]


def rotmat_to_quat_wxyz(R: list[list[float]]) -> list[float]:
    """3x3 proper rotation matrix -> unit quaternion [w, x, y, z] (w >= 0)."""
    tr = R[0][0] + R[1][1] + R[2][2]
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        q = [0.25 * s, (R[2][1] - R[1][2]) / s, (R[0][2] - R[2][0]) / s, (R[1][0] - R[0][1]) / s]
    elif R[0][0] > R[1][1] and R[0][0] > R[2][2]:
        s = math.sqrt(1.0 + R[0][0] - R[1][1] - R[2][2]) * 2.0
        q = [(R[2][1] - R[1][2]) / s, 0.25 * s, (R[0][1] + R[1][0]) / s, (R[0][2] + R[2][0]) / s]
    elif R[1][1] > R[2][2]:
        s = math.sqrt(1.0 + R[1][1] - R[0][0] - R[2][2]) * 2.0
        q = [(R[0][2] - R[2][0]) / s, (R[0][1] + R[1][0]) / s, 0.25 * s, (R[1][2] + R[2][1]) / s]
    else:
        s = math.sqrt(1.0 + R[2][2] - R[0][0] - R[1][1]) * 2.0
        q = [(R[1][0] - R[0][1]) / s, (R[0][2] + R[2][0]) / s, (R[1][2] + R[2][1]) / s, 0.25 * s]
    n = math.sqrt(sum(c * c for c in q))
    q = [c / n for c in q]
    return [-c for c in q] if q[0] < 0 else q


def linreg(x: list[float], y: list[float]) -> tuple[float, float]:
    """Return (slope, r) for y ~ slope * x."""
    n = len(x)
    if n < 5:
        return float("nan"), float("nan")
    mx = sum(x) / n
    my = sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    syy = sum((yi - my) ** 2 for yi in y)
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    if sxx < 1e-9 or syy < 1e-9:
        return float("nan"), float("nan")
    return sxy / sxx, sxy / math.sqrt(sxx * syy)


# ---------------------------------------------------------------------------
# Stage A: Raw 1 Mbps Feetech / HLS bus check
# ---------------------------------------------------------------------------

def open_serial(port: str, baud: int) -> int:
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    speed = getattr(termios, f"B{baud}", None)
    if speed is None:
        os.close(fd)
        raise SystemExit(f"termios does not support baud {baud}")
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = speed
    attrs[5] = speed
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


def checksum(body: list[int]) -> int:
    return (~sum(body)) & 0xFF


def send_pkt(fd: int, sid: int, instr: int, params: list[int]) -> None:
    body = [sid, len(params) + 2, instr] + params
    os.write(fd, bytes([0xFF, 0xFF] + body + [checksum(body)]))


def recv_pkts(fd: int, count: int, timeout: float = 0.025) -> list[tuple[int, int, bytes]]:
    deadline = time.monotonic() + timeout
    buf = bytearray()
    out: list[tuple[int, int, bytes]] = []
    while len(out) < count and time.monotonic() < deadline:
        rem = max(0.0005, deadline - time.monotonic())
        r, _, _ = select.select([fd], [], [], min(0.002, rem))
        if not r:
            continue
        try:
            chunk = os.read(fd, 256)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                continue
            raise
        if not chunk:
            continue
        buf.extend(chunk)
        while len(buf) >= 4:
            if buf[0] != 0xFF or buf[1] != 0xFF:
                buf.pop(0)
                continue
            total = 4 + buf[3]
            if len(buf) < total:
                break
            pkt = bytes(buf[:total])
            del buf[:total]
            if checksum(list(pkt[2:-1])) == pkt[-1]:
                out.append((pkt[2], pkt[4], pkt[5:-1]))
    return out


def read_regs(fd: int, sid: int, addr: int, length: int, tries: int = 3) -> bytes | None:
    for _ in range(tries):
        termios.tcflush(fd, termios.TCIFLUSH)
        send_pkt(fd, sid, READ, [addr, length])
        ans = recv_pkts(fd, 1, timeout=0.02)
        if ans and ans[0][0] == sid and len(ans[0][2]) == length:
            return ans[0][2]
    return None


def run_stage_a(port: str, baud: int, manage_robotd: bool, out_dir: str) -> None:
    print("=" * 78)
    print("STAGE A: Raw HLS Register Dump & 1 Mbps Bus Turnaround Timing")
    print("=" * 78)
    was_active = False
    if manage_robotd:
        rc = subprocess.run(["systemctl", "is-active", "--quiet", "robotd"]).returncode
        was_active = (rc == 0)
        if was_active:
            print("Stopping robotd briefly to read /dev/ttyS2 directly...")
            subprocess.run(["systemctl", "stop", "robotd"], check=True)
            time.sleep(0.4)

    fd = None
    try:
        fd = open_serial(port, baud)
        dump_rows = []
        issues = []
        hdr = (
            f"{'ID':>2s} {'Joint':15s} | {'FW':>5s} {'Md':>2s} {'Ph':>4s} | "
            f"{'MaxT':>4s} {'LimT':>4s} | {'ProtI':>5s} {'GoalI':>5s} | "
            f"{'P/D/I(EE)':>9s} {'Kp/Kd/Ki':>9s} {'~kp_fw':>6s} | {'V':>4s} {'T':>3s} {'IdleI':>6s}"
        )
        print(hdr)
        print("-" * len(hdr))

        for sid, jname in zip(JOINT_IDS, JOINT_NAMES):
            # Read 0..86 in two chunks (0..44, 44..87) to stay well below frame limits
            b0 = read_regs(fd, sid, 0, 44)
            b1 = read_regs(fd, sid, 44, 43)
            if b0 is None or b1 is None:
                print(f"{sid:2d} {jname:15s} | MISSING / NO REPLY")
                issues.append(f"Servo #{sid} ({jname}) did not answer @ {baud} bps")
                continue
            mem = b0 + b1  # 87 bytes: index == register address
            u16 = lambda a: struct.unpack_from("<H", mem, a)[0]

            fw = f"{mem[0]}.{mem[1]}"
            sv = f"{mem[3]}.{mem[4]}"
            mode = mem[33]
            phase = mem[18]
            max_t = u16(16)
            lim_t = u16(48)
            prot_ma = round(u16(28) * 6.5)
            goal_ma = round(sign15(u16(44)) * 6.5)
            ee_p, ee_d, ee_i = mem[21], mem[22], mem[23]
            sr_kp, sr_kd, sr_ki = mem[50], mem[51], mem[52]
            kp_fw_eq = sr_kp / 2.692  # HLS 1/8-step Kp -> BAM sts3215 kp_fw equivalent
            volts = mem[62] * 0.1
            temp_c = mem[63]
            cur_ma = round(abs(sign15(u16(69))) * 6.5)
            offset = sign15(u16(31))

            print(
                f"{sid:2d} {jname:15s} | {fw:>5s} {mode:2d} 0x{phase:02x} | "
                f"{max_t:4d} {lim_t:4d} | {prot_ma:4d}m {goal_ma:4d}m | "
                f"{ee_p:3d}/{ee_d:2d}/{ee_i:2d} {sr_kp:3d}/{sr_kd:2d}/{sr_ki:2d} {kp_fw_eq:6.2f} | "
                f"{volts:4.1f} {temp_c:2d}C {cur_ma:4d}mA"
            )

            if max_t < 950 or lim_t < 950:
                issues.append(f"#{sid} ({jname}): torque ceiling derated! reg16={max_t}, reg48={lim_t} (want 980-1000)")
            if goal_ma > 0 and goal_ma < 1500:
                issues.append(f"#{sid} ({jname}): SRAM goal_current reg44={goal_ma} mA < 1500 mA (derated!)")
            if sr_kd > 0 or ee_d > 0:
                issues.append(f"#{sid} ({jname}): firmware D-gain non-zero (reg22={ee_d}, reg51={sr_kd}); BAM training assumes Kd=0 -> run servo_kd.py --apply")
            if mem[30] != 1:
                issues.append(f"#{sid} ({jname}): angle resolution reg30={mem[30]} != 1")
            if cur_ma > 800:
                issues.append(f"#{sid} ({jname}): drawing {cur_ma} mA right now (check mechanical stop / mouth / neck!)")

            dump_rows.append({
                "id": sid, "name": jname, "fw": fw, "servo_ver": sv, "mode": mode,
                "phase": phase, "max_torque_16": max_t, "torque_limit_48": lim_t,
                "protect_ma_28": prot_ma, "goal_ma_44": goal_ma,
                "eeprom_pdi": [ee_p, ee_d, ee_i], "sram_kpkdki": [sr_kp, sr_kd, sr_ki],
                "offset_31": offset, "volts": round(volts, 2), "temp_c": temp_c,
                "current_ma": cur_ma, "raw_0_86": list(mem),
            })

        # Bus turnaround benchmark: 200 ticks of (IMU 200 + 3x5 servo sync_read @56 len 15)
        print("\nMeasuring 200 rounds of full robotd bus read (ID 200 + 3x5 servos @ 56 len 15)...")
        times_ms = []
        short_reads = 0
        imu_answers = 0
        for _ in range(200):
            t0 = time.monotonic()
            # 1) IMU ID 200
            send_pkt(fd, 0xFE, SYNC_READ, [56, 15, IMU_ID])
            r_imu = recv_pkts(fd, 1, timeout=0.008)
            if len(r_imu) == 1 and len(r_imu[0][2]) == 15:
                imu_answers += 1
            # 2) Three servo groups
            ok_servos = 0
            for grp in READ_GROUPS:
                send_pkt(fd, 0xFE, SYNC_READ, [56, 15] + grp)
                r_grp = recv_pkts(fd, len(grp), timeout=0.012)
                ok_servos += sum(1 for _, _, d in r_grp if len(d) == 15)
            dt_ms = (time.monotonic() - t0) * 1000.0
            times_ms.append(dt_ms)
            if ok_servos != 15:
                short_reads += 1

        times_ms.sort()
        p50 = times_ms[len(times_ms) // 2]
        p99 = times_ms[int(len(times_ms) * 0.99)]
        mx = times_ms[-1]
        print(
            f"Bus read (IMU+15 servos): median={p50:.2f} ms, p99={p99:.2f} ms, max={mx:.2f} ms | "
            f"short_servo_rounds={short_reads}/200, imu_ok={imu_answers}/200"
        )
        if p99 > 15.0:
            issues.append(f"Bus read p99={p99:.2f} ms > 15 ms (eats the 20 ms 50 Hz tick!)")

        os.makedirs(out_dir, exist_ok=True)
        reg_path = os.path.join(out_dir, "stage_a_regs.json")
        with open(reg_path, "w", encoding="utf-8") as fh:
            json.dump({"servos": dump_rows, "bus_ms": {"p50": p50, "p99": p99, "max": mx}, "issues": issues}, fh, indent=2)
        print(f"Saved full register dump -> {reg_path}")

        if issues:
            print("\n[STAGE A WARNINGS / FINDINGS]:")
            for it in dict.fromkeys(issues):
                print(f"  ! {it}")
        else:
            print("\n[STAGE A]: All 15 servos & bus timing look clean.")
    finally:
        if fd is not None:
            os.close(fd)
        if manage_robotd and was_active:
            print("Restarting robotd...")
            subprocess.run(["systemctl", "start", "robotd"], check=True)
            time.sleep(1.5)


# ---------------------------------------------------------------------------
# Stage B: Live 50 Hz stream checks via /run/robotd.sock
# ---------------------------------------------------------------------------

def connect_robotd(sock_path: str):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5.0)
    s.connect(sock_path)
    hello = {"jsonrpc": "2.0", "id": 0, "method": "hello", "params": {"api_version": API_VERSION}}
    s.sendall((json.dumps(hello) + "\n").encode())
    stream = s.makefile("rb")
    line = stream.readline()
    if not line:
        raise SystemExit("robotd closed socket on hello")
    rep = json.loads(line)
    if "error" in rep:
        raise SystemExit(f"robotd hello error: {rep['error']}")
    sub = {"jsonrpc": "2.0", "id": 1, "method": "robot.subscribe", "params": {}}
    s.sendall((json.dumps(sub) + "\n").encode())
    s.settimeout(None)
    return s, stream


def collect_frames(stream, seconds: float) -> list[dict]:
    frames = []
    t_end = time.monotonic() + seconds
    while time.monotonic() < t_end:
        line = stream.readline()
        if not line:
            break
        if not line.startswith(b'{"'):
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        if msg.get("method") != "robot.state":
            continue
        p = msg["params"]
        frames.append({
            "host_t": time.monotonic(),
            "t": p.get("t"),
            "gyro": p["imu"]["gyro"],
            "gravity": p["safety"]["gravity"],
            "joints": p["joints"],
            "velocities": p.get("velocities") or [0.0] * 15,
            "currents": p["currents_ma"],
            "policy": p.get("policy"),
        })
    return frames


def audit_toml(path: str = "/etc/robot/robotd.toml") -> list[float]:
    default_mount = [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0]
    print("\n--- Config Audit (/etc/robot/robotd.toml) ---")
    if not os.path.exists(path):
        print(f"  {path} does not exist (using built-in defaults!)")
        return default_mount
    try:
        import tomllib
        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
    except Exception as exc:
        print(f"  ERROR parsing {path}: {exc} (watch out for commit=120 NUL corruption!)")
        return default_mount
    pol = cfg.get("policy", {})
    ft = cfg.get("bus", {}).get("feetech", {})
    imu = cfg.get("bus", {}).get("imu", {})
    pk = cfg.get("pickup", {})
    p_scale = ft.get("p_scale", 0.5)
    gain = pol.get("gain", 200)
    p_reg = round(gain * p_scale)
    mount = imu.get("mount", default_mount)
    print(
        f"  gain={gain} x p_scale={p_scale} -> P_reg={p_reg} (~kp_fw={p_reg/2.692:.2f}, trained DR=[2.5..10.0]) | "
        f"action_scale={pol.get('action_scale', 'default(0.9)')} | "
        f"voltage_adapt={pol.get('voltage_adapt', 'default(True)')} | "
        f"pickup.enabled={pk.get('enabled', 'default(True)')}"
    )
    print(
        f"  imu: source={imu.get('source', 'bus')} id={imu.get('device_id', 200)} "
        f"gyro_lsb_per_dps={imu.get('gyro_lsb_per_dps', 57.1429)} mount={mount}"
    )
    return [float(c) for c in mount]


def solve_mount_from_3_poses(
    mount_cur: list[float],
    g_up: list[float],
    g_nosedown: list[float],
    g_leftdown: list[float],
) -> tuple[list[float], float]:
    """Given robotd's reported gravity in 3 poses, solve true sensor->trunk mount [w,x,y,z]."""
    uz = norm3([-g_up[0], -g_up[1], -g_up[2]])
    dot_nd_uz = sum(g_nosedown[i] * uz[i] for i in range(3))
    ux = norm3([g_nosedown[i] - dot_nd_uz * uz[i] for i in range(3)])
    uy = norm3(cross3(uz, ux))
    handedness = sum(g_leftdown[i] * uy[i] for i in range(3))
    R_fix = [ux, uy, uz]  # rows map current reported frame -> true trunk frame
    q_fix = rotmat_to_quat_wxyz(R_fix)
    q_new = qmul(q_fix, mount_cur)
    n = math.sqrt(sum(c * c for c in q_new))
    q_new = [c / n for c in q_new]
    if q_new[0] < -1e-6 or (abs(q_new[0]) <= 1e-6 and q_new[1] < 0):
        q_new = [-c for c in q_new]
    return q_new, handedness


def run_stage_b(sock_path: str, interactive: bool, out_dir: str) -> None:
    print("\n" + "=" * 78)
    print("STAGE B: Live 50 Hz Stream Checks (Attitude, Mount, Velocity Unit, Gyro Scale)")
    print("=" * 78)
    active_mount = audit_toml()

    # Ensure torque is relaxed so the user can move joints freely by hand
    subprocess.run(["robotctl", "--robot-socket", sock_path, "robot", "relax", "--yes"],
                   capture_output=True, text=True)

    s, stream = connect_robotd(sock_path)
    try:
        # B1: Static check
        print("\n[B1] Hold the robot STILL and UPRIGHT on the desk for 1.5 s...")
        if interactive:
            input("     Press Enter when upright and still > ")
        f_static = collect_frames(stream, 1.5)
        if len(f_static) < 20:
            raise SystemExit(f"Only got {len(f_static)} frames in 1.5 s; is robotd healthy?")
        hz = (len(f_static) - 1) / (f_static[-1]["host_t"] - f_static[0]["host_t"])
        g_up = [sum(f["gravity"][k] for f in f_static) / len(f_static) for k in range(3)]
        gx, gy, gz = g_up
        pitch_deg = math.degrees(math.atan2(gx, -gz))
        roll_deg = math.degrees(math.atan2(gy, -gz))
        gyro_bias = [sum(f["gyro"][k] for f in f_static) / len(f_static) for k in range(3)]
        print(
            f"  Stream rate: {hz:.1f} Hz | gravity=[{gx:+.3f}, {gy:+.3f}, {gz:+.3f}] -> "
            f"static pitch={pitch_deg:+.2f} deg, roll={roll_deg:+.2f} deg | "
            f"gyro_mean=[{gyro_bias[0]:+.3f}, {gyro_bias[1]:+.3f}, {gyro_bias[2]:+.3f}] rad/s"
        )
        if gz > -0.85:
            print("  ! WARNING: gravity Z is not near -1.0 (robot tilted >30 deg or IMU mount is wrong!)")

        # B1b: 3-pose mount orientation check (crucial when IMU is mounted opposite battery!)
        if interactive:
            print("\n[B1b] IMU Mount Wall / Yaw Check (catches front-wall vs battery-wall 180 deg flip!):")
            input("     1) Tilt the duck NOSE DOWN ~60-90 deg (beak pointing at desk) and press Enter > ")
            f_nd = collect_frames(stream, 1.0)
            g_nd = [sum(f["gravity"][k] for f in f_nd) / len(f_nd) for k in range(3)]
            print(f"        Nose-down gravity = [{g_nd[0]:+.3f}, {g_nd[1]:+.3f}, {g_nd[2]:+.3f}] (want +X > +0.6!)")

            input("     2) Tilt the duck LEFT SIDE DOWN ~60-90 deg (left wing/leg down) and press Enter > ")
            f_ld = collect_frames(stream, 1.0)
            g_ld = [sum(f["gravity"][k] for f in f_ld) / len(f_ld) for k in range(3)]
            print(f"        Left-down gravity = [{g_ld[0]:+.3f}, {g_ld[1]:+.3f}, {g_ld[2]:+.3f}] (want +Y > +0.6!)")

            if g_nd[0] > 0.55 and g_ld[1] > 0.55 and gz < -0.85:
                print("  -> [B1b] PASS: IMU mount=[w,x,y,z] matches trunk +X(forward), +Y(left), +Z(up)!")
            else:
                q_new, hand = solve_mount_from_3_poses(active_mount, g_up, g_nd, g_ld)
                print("  -> [B1b] FAIL: IMU MOUNT ORIENTATION IS WRONG FOR THIS MOUNTING POSITION!")
                if g_nd[0] < -0.5:
                    print("     (Nose-down gave -X instead of +X: board is rotated 180 deg around Z vs zero3 battery wall!)")
                print(f"     Right-hand check dot={hand:+.3f} (must be > +0.5; if < 0, one chip axis is mirrored)")
                print(f"     Paste this into /etc/robot/robotd.toml under [bus.imu]:")
                print(f"     mount = [{q_new[0]:.8f}, {q_new[1]:.8f}, {q_new[2]:.8f}, {q_new[3]:.8f}]")

        # B2: Joint velocity unit & sign check
        print("\n[B2] Joint Velocity Unit & Sign Check (4.0 s):")
        print("     Wiggle ONE or BOTH legs (knee / hip_pitch / ankle) briskly back and forth by hand!")
        if interactive:
            input("     Press Enter, then start wiggling immediately > ")
        f_vel = collect_frames(stream, 4.0)
        moved = 0
        for j in range(15):
            qs = [f["joints"][j] for f in f_vel]
            span_deg = math.degrees(max(qs) - min(qs))
            if span_deg < 6.0:
                continue
            moved += 1
            fd_vel = []
            rep_vel = []
            for i in range(1, len(f_vel) - 1):
                t0 = f_vel[i - 1]["t"] if f_vel[i - 1]["t"] is not None else f_vel[i - 1]["host_t"]
                t2 = f_vel[i + 1]["t"] if f_vel[i + 1]["t"] is not None else f_vel[i + 1]["host_t"]
                dt = t2 - t0
                if dt <= 1e-4:
                    continue
                dq = (f_vel[i + 1]["joints"][j] - f_vel[i - 1]["joints"][j]) / dt
                if abs(dq) > 0.25:  # above servo speed deadband
                    fd_vel.append(dq)
                    rep_vel.append(f_vel[i]["velocities"][j])
            sl, r = linreg(fd_vel, rep_vel)
            verdict = "OK (1x)"
            if math.isnan(sl):
                verdict = "too slow / insufficient samples"
            elif abs(sl - 1.0) < 0.25 and r > 0.8:
                verdict = "PASS (1.0x, sign & unit match!)"
            elif sl > 15.0:
                verdict = f"FAIL: 50x TOO LARGE (slope={sl:.1f}) -> fix bus_feetech.rs speed_scale!"
            elif 0.0 < sl < 0.1:
                verdict = f"FAIL: 50x TOO SMALL (slope={sl:.3f}) -> speed_scale is 1/50th!"
            elif sl < -0.5:
                verdict = f"FAIL: SIGN INVERTED (slope={sl:.2f}) -> velocity sign bit flipped!"
            else:
                verdict = f"CHECK (slope={sl:.2f}, r={r:.2f})"
            print(f"  Joint {j:2d} ({JOINT_NAMES[j]:15s}): span={span_deg:5.1f} deg | slope={sl:+6.2f}, r={r:+.2f} -> {verdict}")
        if moved == 0:
            print("  ! No joint moved > 6 deg; re-run and wiggle a knee back and forth.")

        # B3: IMU gyro vs d(gravity)/dt check
        print("\n[B3] IMU Gyro Scale & Axis Sign Check (4.0 s):")
        print("     Pick up the duck and rock the trunk smoothly forward/back (pitch) AND left/right (roll)!")
        if interactive:
            input("     Press Enter, then start rocking the trunk > ")
        f_imu = collect_frames(stream, 4.0)
        dg_x, dg_y = [], []
        pred_x, pred_y = [], []
        for i in range(1, len(f_imu) - 1):
            t0 = f_imu[i - 1]["t"] if f_imu[i - 1]["t"] is not None else f_imu[i - 1]["host_t"]
            t2 = f_imu[i + 1]["t"] if f_imu[i + 1]["t"] is not None else f_imu[i + 1]["host_t"]
            dt = t2 - t0
            if dt <= 1e-4:
                continue
            g0, g1, g2 = f_imu[i - 1]["gravity"], f_imu[i]["gravity"], f_imu[i + 1]["gravity"]
            w1 = f_imu[i]["gyro"]
            c = cross3(g1, w1)  # exact kinematic identity: dg/dt == g x gyro
            dg_x.append((g2[0] - g0[0]) / dt)
            dg_y.append((g2[1] - g0[1]) / dt)
            pred_x.append(c[0])
            pred_y.append(c[1])

        # Regress (g x gyro) on true dg/dt -> slope is gyro_reported / gyro_true!
        sl_pitch, r_pitch = linreg(dg_x, pred_x)
        sl_roll, r_roll = linreg(dg_y, pred_y)
        _, r_swap_xy = linreg(dg_x, pred_y)
        print(f"  Pitch axis (gyro_y vs dg_x/dt): slope={sl_pitch:+6.2f}, r={r_pitch:+.2f}")
        print(f"  Roll  axis (gyro_x vs dg_y/dt): slope={sl_roll:+6.2f}, r={r_roll:+.2f}")
        for axis_name, sl, r in [("Pitch(Y)", sl_pitch, r_pitch), ("Roll(X)", sl_roll, r_roll)]:
            if math.isnan(sl):
                print(f"  ! {axis_name}: did not rock enough (<10 deg/s); re-run and tilt briskly.")
            elif abs(sl - 1.0) < 0.25 and r > 0.80:
                print(f"  -> {axis_name}: PASS (gyro scale & sign match quaternion!)")
            elif sl > 2.2:
                print(f"  -> {axis_name}: FAIL: GYRO ~3.5x TOO LARGE (slope={sl:.2f}) -> change gyro_lsb_per_dps from 16.4 to 57.1429!")
            elif 0.1 < sl < 0.5:
                print(f"  -> {axis_name}: FAIL: GYRO ~0.29x TOO SMALL (slope={sl:.2f}) -> change gyro_lsb_per_dps from 57.1429 to 16.4!")
            elif sl < -0.5:
                print(f"  -> {axis_name}: FAIL: GYRO SIGN INVERTED (slope={sl:.2f}) -> gyro axis vs SFLP quat mismatch in IMU mount/firmware!")
            elif abs(r) < 0.3 and abs(r_swap_xy) > 0.7:
                print(f"  -> {axis_name}: FAIL: X/Y AXES SWAPPED (cross-r={r_swap_xy:+.2f}) -> 90 deg yaw error in mount!")

        os.makedirs(out_dir, exist_ok=True)
        b_path = os.path.join(out_dir, "stage_b_streams.json")
        with open(b_path, "w", encoding="utf-8") as fh:
            json.dump({"static": f_static, "vel": f_vel, "imu": f_imu}, fh)
        print(f"\nSaved raw 50 Hz traces -> {b_path}")
    finally:
        s.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyS2")
    ap.add_argument("--baud", type=int, default=1_000_000)
    ap.add_argument("--socket", default="/run/robotd.sock")
    ap.add_argument("--out-dir", default="/tmp/duck_diag")
    ap.add_argument("--regs-only", action="store_true", help="Run Stage A only")
    ap.add_argument("--live-only", action="store_true", help="Run Stage B only")
    ap.add_argument("--all", action="store_true", help="Run both Stage A and Stage B")
    ap.add_argument("--no-prompt", action="store_true", help="Do not wait for Enter in Stage B")
    args = ap.parse_args()

    run_a = args.regs_only or args.all or (not args.regs_only and not args.live_only)
    run_b = args.live_only or args.all or (not args.regs_only and not args.live_only)

    if run_a:
        run_stage_a(args.port, args.baud, manage_robotd=True, out_dir=args.out_dir)
    if run_b:
        run_stage_b(args.socket, interactive=not args.no_prompt, out_dir=args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
