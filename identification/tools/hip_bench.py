"""HD-1910 / FT6 bench calculations. Only the imu command opens a serial port."""
import argparse
import csv
import math
import struct
import sys
import time
from pathlib import Path

import numpy as np


def com(mass, span, forward, backward):
    if not (mass > 0 and span > 0 and forward >= 0 and backward >= 0):
        raise ValueError('Check mass, support spacing and tared readings')
    if abs(forward + backward - mass) > mass * 0.05:
        raise ValueError('The two support readings should sum to the duck mass within 5%')
    return span * (forward - backward) / (2 * mass)


def stiffness(grams, arm_mm, degrees):
    if min(grams, arm_mm, degrees) <= 0:
        raise ValueError('Use positive load, horizontal moment arm and absolute deflection')
    torque = grams * arm_mm * 9.80665e-6
    return torque, torque / math.radians(degrees)


def step(t_ms, angle_deg, command_deg):
    t, q = np.asarray(t_ms, float), np.asarray(angle_deg, float)
    if (not command_deg or not np.isfinite(command_deg) or not np.all(np.isfinite(t))
            or not np.all(np.diff(t) > 0) or not np.all(np.isfinite(q))):
        raise ValueError('Invalid command, time or angle')
    if sum(t < 0) < 5 or sum(t >= 0) < 10:
        raise ValueError('Need >=5 pre-command samples and >=10 post-command samples')
    q = np.rad2deg(np.unwrap(np.deg2rad(q)))
    base = np.median(q[t < 0])
    response = (q[t >= 0] - base) / command_deg
    after = t[t >= 0]
    final = np.median(response[-max(3, len(response) // 5):])

    def crossing(fraction):
        indices = np.flatnonzero(response >= fraction)
        return float(after[indices[0]]) if len(indices) else None

    t10, t90 = crossing(0.1), crossing(0.9)
    return dict(t10_ms=t10, t90_ms=t90, rise_ms=None if t90 is None else t90 - t10,
                final_deg=float(final * command_deg), error_deg=float((1 - final) * command_deg),
                peak_over_command_pct=float(max(0, response.max() - 1) * 100),
                largest_gap_ms=float(np.diff(t).max()))


POSES = [('直立', [0, 0, -1]), ('倒置', [0, 0, 1]), ('机头朝下', [1, 0, 0]),
         ('机头朝上', [-1, 0, 0]), ('左侧朝下', [0, 1, 0]), ('右侧朝下', [0, -1, 0])]


def decode(block):
    gx, gy, gz, x, y, z, seq, flags, reserved = struct.unpack('<3h3e3B', block)
    s = x*x + y*y + z*z
    if flags & ~8 or reserved or not any(block[6:12]) or not s <= 1.02:
        raise ValueError('Invalid FT6 status or quaternion')
    w = math.sqrt(max(0, 1 - s))
    gravity = np.array([2*(w*y - x*z), -2*(w*x + y*z), x*x + y*y - z*z - w*w])
    return gravity / np.linalg.norm(gravity), np.array([gx, gy, gz]) * 0.0175, seq


def check_faces(gravity):
    target = np.array([v for _, v in POSES])
    measured = np.asarray(gravity, float)
    if measured.shape != target.shape or not np.all(np.isfinite(measured)):
        raise ValueError('Need six finite gravity vectors in the listed pose order')
    lengths = np.linalg.norm(measured, axis=1)
    if np.any(lengths < 0.99):
        raise ValueError('Unstable pose')
    measured = measured / lengths[:, None]
    dots = np.sum(measured * target, axis=1)
    errors = np.degrees(np.arccos(np.clip(dots, -1, 1)))
    return errors


def capture(bus, log, name, count):
    samples = []
    prev = None
    for _ in range(count):
        start = time.monotonic()
        reply = bus.sync_read([200], 56, 15)[200]
        log.writerow([name, start, reply[1].hex() if reply else '', reply[0] if reply else 'timeout'])
        if reply and reply[0] == 0:
            try:
                g, omega, seq = decode(reply[1])
                if seq != prev:
                    samples.append((start, g, omega))
                prev = seq
            except ValueError:
                pass
        time.sleep(max(0, 0.02 - (time.monotonic() - start)))
    print(name, '有效帧', len(samples), '/', count)
    if len(samples) < count * 0.98:
        raise ValueError('Check FT6 status, sequence and serial link')
    ts, gs, rates = map(np.array, zip(*samples))
    if np.diff(ts).max() > 0.05:
        raise ValueError('Sample gap > 50 ms')
    return ts, gs, rates


def imu(bus, log):
    log.writerow(['pose', 'monotonic_s', 'ft6_hex', 'error'])
    input('先预热，静止固定后按回车，保持 10 秒。')
    _, _, still = capture(bus, log, 'bias', 500)
    bias = still.mean(axis=0)
    print('静置均值和标准差 (deg/s)', bias, still.std(axis=0))
    if np.max(still.std(axis=0)) > 0.5:
        raise ValueError('Unstable gyro baseline')
    gravity = []
    for name, _ in POSES:
        input(f'{name}，静止后按回车，保持 3 秒。')
        _, g, rates = capture(bus, log, name, 150)
        if np.max(np.abs(rates - bias)) > 3:
            raise ValueError('Movement during pose')
        gravity.append(g.mean(axis=0))
        print('传感器系投影重力', gravity[-1])
    errors = check_faces(gravity)
    print('各面残差 (deg)', errors)
    if errors.max() > 5:
        raise ValueError('Check fixture orientation, board axes and mount config')
    for axis, move, target in zip('XYZ', ['左侧抬高', '机头向下', '向左转'], np.eye(3) * 90):
        input(f'回到直立，按回车后 4 秒内绕 +{axis} {move} 90 度，停住。')
        ts, _, rates = capture(bus, log, axis, 200)
        angles = (((rates[1:] - bias) + (rates[:-1] - bias)) * np.diff(ts)[:, None] / 2).sum(axis=0)
        print('躯干 XYZ 积分 (deg)', angles.round(2))
        if np.max(np.abs(angles - target)) > 5:
            raise ValueError('Check motion direction, time stamps, gyro scale and bias')
    print('未拟合 mount。按 PCB 丝印对齐安装，再用 robotctl monitor 验收。')


def model(path):
    import mujoco as mj
    m = mj.MjModel.from_xml_path(str(path.resolve()))
    d = mj.MjData(m)
    for side, sign in [('left', 1), ('right', -1)]:
        for name, value in [('hip_yaw', 0), ('hip_roll', -0.0873), ('hip_pitch', -0.4579),
                            ('knee', -0.0049), ('ankle', 0.4530)]:
            d.joint(f'{side}_{name}').qpos[0] = sign * value
    for name in ('neck_pitch', 'head_pitch'):
        d.joint(name).qpos[0] = 0.3491
    mj.mj_forward(m, d)
    ankles = (d.joint('left_ankle').xanchor + d.joint('right_ankle').xanchor) / 2
    trunk = d.body('trunk_base')
    print('mass_g', m.body('trunk_base').subtreemass[0] * 1000)
    print('COM_minus_ankles_mm', (trunk.subtree_com - ankles) * 1000)
    print('COM_minus_trunk_mm', (trunk.subtree_com - trunk.xpos) * 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('com')
    for k in ('mass_g', 'span_mm', 'forward_g', 'backward_g'):
        c.add_argument(k, type=float)
    k = sub.add_parser('stiffness')
    for key in ('grams', 'arm_mm', 'degrees'):
        k.add_argument(key, type=float)
    s = sub.add_parser('step')
    s.add_argument('csv', type=Path)
    s.add_argument('command_deg', type=float)
    i = sub.add_parser('imu')
    i.add_argument('port')
    i.add_argument('output', type=Path)
    sub.add_parser('model').add_argument('xml', type=Path)
    a = parser.parse_args()
    if a.cmd == 'com':
        print('offset_mm', com(a.mass_g, a.span_mm, a.forward_g, a.backward_g))
    elif a.cmd == 'stiffness':
        print('torque_Nm, stiffness_Nm_per_rad', stiffness(a.grams, a.arm_mm, a.degrees))
    elif a.cmd == 'step':
        with a.csv.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        print(step([r['t_ms'] for r in rows], [r['angle_deg'] for r in rows], a.command_deg))
    elif a.cmd == 'imu':
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'servo' / 'servo-web'))
        from feetech import FeetechBus
        with a.output.open('x', encoding='utf-8-sig', newline='') as f:
            bus = FeetechBus(a.port)
            try:
                imu(bus, csv.writer(f))
            finally:
                bus.close()
    else:
        model(a.xml)


if __name__ == '__main__':
    main()
