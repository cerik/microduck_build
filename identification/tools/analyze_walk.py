"""Turn a robotd state recording into a stability report.

Reads the `rec.jsonl` written by the walk client (one `robot.state` notification per
line) and prints what "walking well" and "walking badly" look like numerically, so a
run can be judged without watching it:

  - did it keep a heading, or arc away (yaw drift and yaw rate)
  - how upright did it stay (tilt from the gravity vector)
  - did the legs actually follow the policy (per-joint tracking)
  - what did it cost (phase current across the fifteen)
  - is one leg doing more work than the other (left/right DC bias)

    python analyze_walk.py rec.jsonl
    python analyze_walk.py rec.jsonl --walk-only
"""
import argparse
import json
import sys

import numpy as np

JOINTS = ["left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
          "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
          "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee",
          "right_ankle"]
POL = [i for i in range(15) if i != 9]
LEGS = [0, 1, 2, 3, 4, 10, 11, 12, 13, 14]


def load(path):
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p = d.get("params")
            if isinstance(p, dict) and "joints" in p:
                rows.append(p)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--walk-only", action="store_true",
                    help="restrict every statistic to the ticks with a speed command")
    a = ap.parse_args()

    rows = load(a.path)
    if len(rows) < 20:
        raise SystemExit("only %d usable ticks - nothing to say" % len(rows))
    t = np.array([r["t"] for r in rows])
    t -= t[0]
    applied = np.array([r["move"]["applied"] for r in rows])
    q = np.array([r["joints"] for r in rows])
    tg = np.array([r["targets"] for r in rows])
    grav = np.array([r["safety"]["gravity"] for r in rows])
    yaw = np.unwrap(np.array([r["odom"]["yaw"] for r in rows]))
    pos = np.array([r["odom"]["position"] for r in rows])
    cur = np.array([r["currents_ma"] for r in rows])
    fallen = np.array([r["safety"]["fallen"] for r in rows])
    limp = np.array([r["safety"]["limp"] for r in rows])
    gyro = np.array([r["imu"]["gyro"] for r in rows])

    walk = np.abs(applied[:, 0]) > 0.05
    if not walk.any():
        raise SystemExit("no tick ever had a speed command - was robot.move sent?")
    idx = np.where(walk)[0]
    lo, hi = idx[0], idx[-1]
    sel = slice(lo, hi + 1) if a.walk_only else slice(0, len(rows))

    dt = np.diff(t[lo:hi + 1])
    tilt = np.degrees(np.arccos(np.clip(-grav[:, 2], -1.0, 1.0)))
    yaw_deg = np.degrees(yaw)
    yaw_rate = np.degrees(np.gradient(yaw, t))

    # Report the settled command, not the first tick over the threshold: the client
    # ramps vx and vyaw in, so applied[lo] is the ramp's first step and reads low.
    steady = slice(min(lo + 15, hi), hi + 1)
    cmd_vx = float(np.median(applied[steady, 0]))
    cmd_vyaw = float(np.median(applied[steady, 2]))

    print("=" * 68)
    print("file        %s" % a.path)
    print("ticks       %d  (%.2f s total, walk window %.2f s, %.1f Hz)"
          % (len(rows), t[-1] - t[0], t[hi] - t[lo], 1.0 / np.median(dt)))
    print("command     vx %+.3f  vy %+.3f  vyaw %+.3f   (median, settled)"
          % (cmd_vx, float(np.median(applied[steady, 1])), cmd_vyaw))
    print("=" * 68)

    w = slice(lo, hi + 1)
    d = np.linalg.norm(np.diff(pos[w][:, :2], axis=0), axis=1)
    net = float(np.linalg.norm(pos[hi, :2] - pos[lo, :2]))
    path = float(d.sum())
    print()
    print("TRAVEL")
    print("  net displacement   %+.3f m      (straight line for the command "
          "%.3f m)" % (net, abs(cmd_vx) * (t[hi] - t[lo])))
    print("  path length        %+.3f m      (net/path = %.2f, 1.0 would be a line)"
          % (path, net / path if path > 1e-6 else float("nan")))

    print()
    print("HEADING")
    drift = yaw_deg[hi] - yaw_deg[lo]
    print("  yaw drift          %+.1f deg over %.2f s  (%+.1f deg/s average)"
          % (drift, t[hi] - t[lo], drift / (t[hi] - t[lo])))
    print("  yaw rate           mean %+.1f  std %.1f  max|.| %.1f deg/s"
          % (yaw_rate[w].mean(), yaw_rate[w].std(), np.abs(yaw_rate[w]).max()))

    print()
    print("ATTITUDE")
    print("  tilt (from gravity)  mean %.1f  p95 %.1f  max %.1f deg"
          % (tilt[w].mean(), np.percentile(tilt[w], 95), tilt[w].max()))
    print("  gravity x/y bias     %+.3f / %+.3f   (a constant lean shows here)"
          % (grav[w, 0].mean(), grav[w, 1].mean()))

    print()
    print("TRACKING (target - measured, all 14 policy joints)")
    err = np.degrees(np.abs(q[:, POL] - tg[:, POL]))
    rms = np.degrees(np.sqrt(((q[:, POL] - tg[:, POL]) ** 2).mean(axis=1)))
    print("  rms                  mean %.2f  p95 %.2f  max %.2f deg"
          % (rms[w].mean(), np.percentile(rms[w], 95), rms[w].max()))
    worst = np.argsort(-err[w].mean(axis=0))[:5]
    print("  worst joints (mean):  " + "  ".join(
        "%s %.1f" % (JOINTS[POL[k]], err[w, k].mean()) for k in worst))

    print()
    print("CURRENT (sum of the fifteen phase currents)")
    tot = cur.sum(axis=1)
    print("  mean %5.0f mA   p95 %5.0f mA   max %5.0f mA"
          % (tot[w].mean(), np.percentile(tot[w], 95), tot[w].max()))
    pk = int(np.argmax(tot[w]))
    print("  hottest joint at peak: %s (%.0f mA)"
          % (JOINTS[int(np.argmax(cur[w][pk]))], cur[w][pk].max()))

    print()
    print("LEFT / RIGHT (a symmetric gait has mean L + mean R ~ 0 per mirrored joint)")
    pairs = [("hip_yaw", 0, 9), ("hip_roll", 1, 10), ("hip_pitch", 2, 11),
             ("knee", 3, 12), ("ankle", 4, 13)]
    for nm, ia, ib in pairs:
        x = np.degrees(tg[w][:, POL[ia]])
        y = np.degrees(tg[w][:, POL[ib]])
        print("  %-10s L %+6.2f  R %+6.2f  sum %+6.2f   amp L %5.2f R %5.2f"
              % (nm, x.mean(), y.mean(), x.mean() + y.mean(), x.std(), y.std()))

    print()
    print("SAFETY")
    print("  fallen ticks %d, limp ticks %d" % (fallen[w].sum(), limp[w].sum()))
    print("  gyro z (raw)         mean %+.2f  std %.2f rad/s"
          % (gyro[w, 2].mean(), gyro[w, 2].std()))
    spikes = int((np.abs(gyro[w]).max(axis=1) > 5.0).sum())
    print("  gyro samples over 5 rad/s (bus errors look like this): %d of %d"
          % (spikes, w.stop - w.start))
    print()


if __name__ == "__main__":
    sys.exit(main())
