#!/usr/bin/env python3
"""Single-joint step response on the real robot, standard library only.

    sudo python3 step_resp.py --id 23 --step 10

Writes nothing to EEPROM. Torque is switched on for the measurement and off again at the end,
including on failure, because a leg left powered under a step command is a leg that sits there
pushing.

Why this exists: the policy walks 1.15 m in the model and falls after a few steps on the
robot, so something the model does not carry is different. A step response measures the things
a model can get wrong one at a time — the position-loop gain, the command delay, the settling
time, and how much the load drags it — without a policy or a daemon in the way.

No `pyserial`: this image has no pip, and the protocol is four bytes of framing around a
register read. `termios` speaks 1 Mbps natively.
"""
import argparse
import errno
import os
import select
import sys
import termios
import time

PING, READ, WRITE = 0x01, 0x02, 0x03
REG_TORQUE, REG_GOAL, REG_POS = 40, 42, 56
REG_P, REG_D, REG_OFFSET = 21, 22, 31


def open_bus(path, baud=1000000):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    speed = getattr(termios, "B%d" % baud, None)
    if speed is None:
        os.close(fd)
        raise SystemExit("this termios has no B%d" % baud)
    # raw, 8N1, no flow control, no echo: the bus is a half-duplex packet line and any
    # cooked-mode processing would eat the 0xFF framing bytes.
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


def checksum(body):
    return (~sum(body)) & 0xFF


def send(fd, sid, instr, params):
    body = [sid, len(params) + 2, instr] + list(params)
    pkt = bytes([0xFF, 0xFF] + body + [checksum(body)])
    os.write(fd, pkt)


def recv(fd, timeout=0.05):
    """One reply packet, or None. Reads the 0xFF 0xFF header first so a stray byte cannot
    shift the framing."""
    deadline = time.monotonic() + timeout
    buf = bytearray()
    while time.monotonic() < deadline:
        r, _, _ = select.select([fd], [], [], 0.005)
        if not r:
            continue
        try:
            chunk = os.read(fd, 64)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                continue
            raise
        if chunk:
            buf.extend(chunk)
            while len(buf) >= 4:
                if buf[0] != 0xFF or buf[1] != 0xFF:
                    buf.pop(0)
                    continue
                length = buf[3]
                total = 4 + length          # header + id + len + ... + checksum
                if len(buf) < total:
                    break
                pkt = bytes(buf[:total])
                del buf[:total]
                body = pkt[2:-1]
                if checksum(list(body)) != pkt[-1]:
                    continue
                return pkt[2], pkt[4], pkt[5:-1]   # id, error, data
    return None


def call(fd, sid, instr, params, tries=3, timeout=0.05):
    for _ in range(tries):
        send(fd, sid, instr, params)
        r = recv(fd, timeout)
        if r and r[0] == sid:
            return r
    return None


def read_bytes(fd, sid, addr, size):
    for _ in range(3):
        r = call(fd, sid, READ, [addr, size])
        if r and len(r[2]) >= size:
            return r[2][:size]
    raise SystemExit("#%d: no answer reading %d bytes at %d" % (sid, size, addr))


def write_u8(fd, sid, addr, value):
    call(fd, sid, WRITE, [addr, value & 0xFF])


def write_u16(fd, sid, addr, value):
    call(fd, sid, WRITE, [addr, value & 0xFF, (value >> 8) & 0xFF])


def u16(data):
    return data[0] | (data[1] << 8)


def s16(data):
    v = u16(data)
    return -(v & 0x7FFF) if v & 0x8000 else v


def read_raw(fd, sid):
    """Raw position register. It is a multi-turn counter, not 0..4095: once the joint passes
    through a full turn the number keeps going, which is exactly why the offset register
    exists. The angle is `raw mod 4096`; the value itself is returned so a step can unwrap
    against it without a discontinuity."""
    d = read_bytes(fd, sid, REG_POS, 2)
    return u16(d)


def angle_of(raw):
    return raw % 4096


def read_state(fd, sid):
    d = read_bytes(fd, sid, REG_POS, 4)
    return dict(pos=u16(d[0:2]), speed=s16(d[2:4]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyS2")
    ap.add_argument("--baud", type=int, default=1000000)
    ap.add_argument("--id", type=int, default=23)
    ap.add_argument("--step", type=float, default=10.0, help="degrees")
    ap.add_argument("--seconds", type=float, default=1.5)
    ap.add_argument("--settle", type=float, default=0.4)
    ap.add_argument("--cycle", default="")
    ap.add_argument("--dump", action="store_true",
                    help="read P, D, offset and angle for every joint; touches nothing")
    a = ap.parse_args()

    if a.dump:
        ids = [20, 21, 22, 23, 24, 30, 31, 32, 33, 34, 10, 11, 12, 13, 14]
        names = {20: "L hip_yaw", 21: "L hip_roll", 22: "L hip_pitch", 23: "L knee",
                 24: "L ankle", 30: "neck", 31: "head_pitch", 32: "head_yaw",
                 33: "head_roll", 34: "mouth", 10: "R hip_yaw", 11: "R hip_roll",
                 12: "R hip_pitch", 13: "R knee", 14: "R ankle"}
        fd = open_bus(a.port, a.baud)
        try:
            print("%3s %-12s %4s %4s %8s %7s" % ("id", "joint", "P", "D", "offset", "angle"))
            for i in ids:
                if not call(fd, i, PING, []):
                    print("%3d %-12s  no answer" % (i, names[i]))
                    continue
                p = read_bytes(fd, i, REG_P, 1)[0]
                d = read_bytes(fd, i, REG_D, 1)[0]
                off = s16(read_bytes(fd, i, REG_OFFSET, 2))
                print("%3d %-12s %4d %4d %8d %7d"
                      % (i, names[i], p, d, off, angle_of(read_raw(fd, i))))
        finally:
            os.close(fd)
        return 0

    if not 0 < abs(a.step) <= 10:
        raise SystemExit("--step must be non-zero and at most 10 degrees; verify mechanical clearance first")
    steps = int(round(a.step * 4096 / 360.0))
    fd = open_bus(a.port, a.baud)
    torque_enabled = False
    try:
        r = call(fd, a.id, PING, [])
        if not r:
            raise SystemExit("#%d does not answer on %s at %d" % (a.id, a.port, a.baud))
        p = read_bytes(fd, a.id, REG_P, 1)[0]
        d = read_bytes(fd, a.id, REG_D, 1)[0]
        off = s16(read_bytes(fd, a.id, REG_OFFSET, 2))
        base_raw = read_raw(fd, a.id)
        base = angle_of(base_raw)
        print("# duty: firmware P=%d D=%d offset=%d  raw=%d angle=%d"
              % (p, d, off, base_raw, base))
        print("# step %.1f deg = %d counts, target raw %d"
              % (a.step, steps, (base + steps) % 4096))

        write_u8(fd, a.id, REG_TORQUE, 1)
        torque_enabled = True
        time.sleep(a.settle)

        # Re-read under torque: a limp leg hanging off a suspended robot settles, and the
        # baseline has to be where it is now, not where it was before the servo woke up.
        base = angle_of(read_raw(fd, a.id))
        print("# baseline under torque: angle %d" % base)

        rows = []
        t0 = None
        deadline = time.monotonic() + a.seconds
        while time.monotonic() < deadline:
            now = time.monotonic()
            cur = angle_of(read_raw(fd, a.id))
            if t0 is None:
                t0 = now
                write_u16(fd, a.id, REG_GOAL, (base + steps) % 4096)
            dp = cur - base
            if dp > 2048:
                dp -= 4096
            elif dp < -2048:
                dp += 4096
            rows.append((now - t0, dp))
        write_u8(fd, a.id, REG_TORQUE, 0)
        torque_enabled = False

        print("# t_ms  err_counts")
        for t, dp in rows:
            print("%7.1f %6d" % (t * 1000.0, dp))

        final = rows[-1][1]
        reach = [t for t, dp in rows if abs(dp) >= 0.9 * abs(steps)]
        t90 = reach[0] if reach else float("nan")
        peak = max(rows, key=lambda r: abs(r[1]))[1]
        print("\n# samples %d in %.2f s -> %.0f Hz" % (len(rows), rows[-1][0], len(rows) / rows[-1][0]))
        print("# settled %.1f%% of the command (%.1f of %.1f deg)"
              % (100.0 * final / steps, final * 360.0 / 4096, a.step))
        print("# 90%% rise time %.0f ms   peak %+.1f deg   overshoot %+.1f%%"
              % (t90 * 1000.0 if t90 == t90 else float("nan"),
                 peak * 360.0 / 4096, 100.0 * (peak - final) / steps if steps else 0.0))
    finally:
        if torque_enabled:
            try:
                write_u8(fd, a.id, REG_TORQUE, 0)
            except (OSError, SystemExit):
                pass
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
