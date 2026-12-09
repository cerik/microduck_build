#!/usr/bin/env python3
"""Prove whether the LSM6DSV16X on the body I2C bus is really fusing.

`robotctl health` cannot answer this on its own: its `imu.ready` flag is only written by
the 50 Hz control loop, so with the motor bus down (`loop … 0 ticks`) it says "not ready"
about an IMU that is working perfectly. This asks the chip directly.

Run it as root -- it stops `robotd` (which owns the FIFO), reads the registers the driver
programmed, drains the last second of FIFO records, and starts `robotd` again:

    sudo python3 lsm6dsv-fifo-probe.py
    sudo python3 lsm6dsv-fifo-probe.py --bus 0 --address 0x6a

What good looks like:

    WHO_AM_I 0x0f = 0x70                    the chip is there
    EMB_FUNC_EN_A 0x04 = 0x02               SFLP game rotation enabled (bit 1)
    EMB_FUNC_FIFO_EN_A 0x44 = 0x02          … and batched into the FIFO
    SFLP_ODR 0x5e = 0x53                    bits 5:3 = 010 → 60 Hz
    tag 0x13 SFLP game rotation x67         the fusion is producing
    last SFLP xyz = +0.296 -0.729 +0.235    … a real orientation, not zeros

Everything past WHO_AM_I is written by `robotd`'s bring-up, so those values are also a
check that the daemon really configured the chip rather than merely finding it.
"""

import argparse
import os
import struct
import subprocess
import sys
import time

RECORD = 7
TAG_NAMES = {0x01: "gyro", 0x02: "accel", 0x04: "timestamp", 0x13: "SFLP game rotation"}


def run(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.stdout.strip(), p.stderr.strip(), p.returncode


def read(bus, addr, reg, count):
    out, err, rc = run(["i2ctransfer", "-y", bus, "w1@%s" % addr, "0x%02x" % reg, "r%d" % count])
    if rc != 0:
        raise OSError(err or out or "i2ctransfer failed")
    return bytes(int(token, 16) for token in out.split())


def write(bus, addr, reg, value):
    out, err, rc = run(["i2ctransfer", "-y", bus, "w2@%s" % addr, "0x%02x" % reg, "0x%02x" % value])
    if rc != 0:
        raise OSError(err or out or "i2ctransfer failed")


def read1(bus, addr, reg):
    return read(bus, addr, reg, 1)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bus", default="0", help="i2c adapter number (default: 0, twi0)")
    parser.add_argument("--address", default="0x6a", help="7-bit address (default: 0x6a)")
    parser.add_argument("--keep-running", action="store_true",
                        help="do not stop and restart robotd (it will race you for the FIFO)")
    args = parser.parse_args()

    if os.geteuid() != 0:
        sys.exit("run this as root:  sudo python3 %s" % os.path.basename(sys.argv[0]))

    bus, addr = args.bus, args.address

    if not args.keep_running:
        print("stopping robotd so the FIFO is ours")
        run(["systemctl", "stop", "robotd"])
        time.sleep(1.5)

    try:
        print("\nuser bank (what robotd's bring-up programmed)")
        for name, reg in [("WHO_AM_I", 0x0F), ("CTRL1", 0x10), ("CTRL2", 0x11),
                          ("CTRL3", 0x12), ("CTRL6", 0x15), ("CTRL8", 0x17),
                          ("CTRL9", 0x18), ("FIFO_CTRL3", 0x09), ("FIFO_CTRL4", 0x0A)]:
            print("  %-11s 0x%02x = 0x%02x" % (name, reg, read1(bus, addr, reg)))
        who = read1(bus, addr, 0x0F)
        if who != 0x70:
            print("\n  0x%02x is not an LSM6DSV16X (WHO_AM_I should be 0x70)" % who)
            return

        print("\nembedded-function bank (is SFLP running?)")
        write(bus, addr, 0x01, 0x80)          # FUNC_CFG_ACCESS: embedded bank
        try:
            for name, reg in [("PAGE_SEL", 0x02), ("EMB_FUNC_EN_A", 0x04),
                              ("EMB_FUNC_FIFO_EN_A", 0x44), ("SFLP_ODR", 0x5E),
                              ("EMB_FUNC_INIT_A", 0x66)]:
                print("  %-18s 0x%02x = 0x%02x" % (name, reg, read1(bus, addr, reg)))
        finally:
            write(bus, addr, 0x01, 0x00)      # back to the user bank, whatever happened

        print("\nFIFO after 2 s of accumulation")
        status = read(bus, addr, 0x1B, 2)
        words = status[0] | ((status[1] & 0x01) << 8)
        print("  FIFO_STATUS1/2 = %s  words=%d  ovr=%d"
              % (status.hex(" "), words, (status[1] >> 7) & 1))
        if words == 0:
            print("  NOTHING BATCHED: SFLP is enabled but writing nothing to the FIFO")
            return

        data = read(bus, addr, 0x78, min(words, 200) * RECORD)
        counts, last_quat = {}, None
        for i in range(len(data) // RECORD):
            record = data[i * RECORD:(i + 1) * RECORD]
            tag = record[0] >> 3
            counts[tag] = counts.get(tag, 0) + 1
            if tag == 0x13:
                last_quat = record
        print("  records=%d" % (len(data) // RECORD))
        for tag, count in sorted(counts.items()):
            print("    tag 0x%02x %-22s x%d" % (tag, TAG_NAMES.get(tag, "unknown"), count))
        if last_quat is None:
            print("  NO tag 0x13: fusion is enabled but producing no orientation")
        else:
            x, y, z = struct.unpack("<eee", bytes(last_quat[1:7]))
            print("  last SFLP xyz = %+.3f %+.3f %+.3f" % (x, y, z))
    except OSError as exc:
        print("I2C error: %s" % exc)
    finally:
        if not args.keep_running:
            print("\nstarting robotd again")
            run(["systemctl", "start", "robotd"])


if __name__ == "__main__":
    main()
