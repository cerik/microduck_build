"""Why the STAND pose falls over with no policy: geometry, contacts and the centre of mass.

A rigid pose is stable or not before any actuator is involved. If the centre of mass is not over
the feet, no kp holds it up, and the rollout harness cannot be used to judge a policy at all —
which matters because that is exactly the mistake §9 of the test record had to withdraw.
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

print("nq=%d nv=%d nu=%d nmesh=%d" % (model.nq, model.nv, model.nu, model.nmesh))
print("total mass %.4f kg" % model.body_mass.sum())
print("gravity %s   timestep %.4f" % (model.opt.gravity, model.opt.timestep))
print("actuators: %d  -> %s" % (len(names), ", ".join(names[:4]) + (" ..." if len(names) > 4 else "")))

for kid_name in ("INIT", "STAND"):
    kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, kid_name)
    if kid < 0:
        print("keyframe %s: absent" % kid_name)
        continue
    mujoco.mj_resetDataKeyframe(model, data, kid)
    mujoco.mj_forward(model, data)
    print("\n=== keyframe %s ===" % kid_name)
    print("  trunk z  %.4f" % data.qpos[2])
    print("  qpos[7:] %s" % np.round(data.qpos[7:], 3))
    # Where the feet actually are, and whether anything is touching the ground.
    foot_ids = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, n)
                for n in ("left_foot", "right_foot")]
    for n, sid in zip(("left_foot", "right_foot"), foot_ids):
        if sid >= 0:
            print("  site %-10s z=%+.4f  x=%+.4f  y=%+.4f" % (n, data.site_xpos[sid][2],
                                                              data.site_xpos[sid][0],
                                                              data.site_xpos[sid][1]))
    # Lowest geom point, which is what decides contact.
    lows = []
    for g in range(model.ngeom):
        lows.append((data.geom_xpos[g][2], model.geom(g).name or ("geom%d" % g)))
    lows.sort()
    print("  lowest geoms: " + ", ".join("%s z=%+.4f" % (n, z) for z, n in lows[:4]))
    print("  contacts at t=0: %d" % data.ncon)
    # Centre of mass in world, and where it sits relative to the feet.
    com = data.subtree_com[1]
    print("  trunk-subtree CoM: x=%+.4f y=%+.4f z=%+.4f" % (com[0], com[1], com[2]))
    ys = [data.site_xpos[sid][1] for sid in foot_ids if sid >= 0]
    xs = [data.site_xpos[sid][0] for sid in foot_ids if sid >= 0]
    if xs:
        print("  CoM minus foot centre: x=%+.4f  y=%+.4f   (support box x %.3f..%.3f, y %.3f..%.3f)"
              % (com[0] - np.mean(xs), com[1] - np.mean(ys),
                 min(xs), max(xs), min(ys), max(ys)))
