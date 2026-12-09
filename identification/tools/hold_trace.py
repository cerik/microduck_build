"""Trace the first second of a frozen-target hold: sagging joints or tipping body?

Two very different faults look the same in a tilt number. If the joints drift away from their
targets the actuator is not producing torque; if the joints hold and the trunk still rotates,
the centre of mass is outside the feet and no servo can help.
"""
import math
import sys
import types
from pathlib import Path

import mujoco
import numpy as np

for _name in ("termios", "tty"):
    sys.modules.setdefault(_name, types.ModuleType(_name))
# 本文件在 tools/ 下，仓库根进 sys.path 才能 `import mdid`；不装包也能直接跑。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdid.infer_policy as ip  # noqa: E402
from mdid.paths import SCENE_WALK  # noqa: E402

SCENE = str(SCENE_WALK)

bam = ip.load_bam_model(5.0, 7.4, None)
model, data, bam_ctrl, names = ip.load_mujoco_with_bam(SCENE, bam, 0.005, None, ip.BAM_VIN_MIN)
kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "STAND")
mujoco.mj_resetDataKeyframe(model, data, kid)
mujoco.mj_forward(model, data)

qidx = bam_ctrl.qpos_indexes
target = data.qpos[qidx].copy()
bam_ctrl.q_target[:] = target
dof = bam_ctrl.dof_indexes

def tilt():
    up = data.xmat[1].reshape(3, 3).T @ np.array([0.0, 0.0, 1.0])
    return math.degrees(math.acos(max(-1.0, min(1.0, up[2]))))

print("targets: %s" % np.round(target, 3))
print("%6s %7s %7s %7s %9s %9s %6s %8s"
      % ("t", "tilt", "roll", "pitch", "maxerr", "ctrl_max", "ncon", "z"))
for i in range(200):          # 1 s at 5 ms
    bam_ctrl.update()
    mujoco.mj_step(model, data)
    if i % 5:
        continue
    q = data.qpos[qidx]
    quat = data.xquat[1]                       # w,x,y,z
    w, x, y, z = quat
    roll = math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x)))))
    print("%6.3f %7.1f %7.1f %7.1f %9.3f %9.4f %6d %8.4f"
          % (data.time, tilt(), roll, pitch, np.abs(q - target).max(),
             np.abs(data.ctrl).max(), data.ncon, data.qpos[2]))

print("\nper-joint drift after 1 s (rad):")
q = data.qpos[qidx]
for n, d in sorted(zip(names, q - target), key=lambda kv: -abs(kv[1]))[:6]:
    print("  %-18s %+.3f" % (n, d))
print("\nqfrc_actuator max %.4f Nm   qfrc_bias max %.4f Nm"
      % (np.abs(data.qfrc_actuator).max(), np.abs(data.qfrc_bias).max()))
