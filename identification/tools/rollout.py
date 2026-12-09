"""Closed-loop rollout in MuJoCo, with the control experiment that decides whether it means anything.

The point of this file is the `--hold` mode. A rollout that shows the policy falling is only
evidence against the policy if the same harness can hold a standing pose with no policy at all
— otherwise what it measures is the harness, which is what happened once already (§9 of the
test record: a rigid hold toppled in 0.76 s, so the comparison had no discriminating power and
the conclusion had to be withdrawn).

    python rollout.py --hold                      control: no policy, targets frozen at home
    python rollout.py --policy walk.onnx --vx 0.15

Both run through `scripts/infer_policy.py`'s own builders, so the actuator is BAM with the
identified M6 parameters and the same `vin` clamp training used. `--kp-fw` defaults to 5.0:
that is what the HD-1910 tasks trained with, and 200 (the XL330 value, and this script's
ancestor's default) is a different robot.
"""
import argparse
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
from mdid.paths import ACTUATOR_HD1910, DEFAULT_POLICY, SCENE_WALK  # noqa: E402

SCENE = str(SCENE_WALK)
HD1910_JSON = str(ACTUATOR_HD1910)


def tilt_of(data, body=1):
    up = data.xmat[body].reshape(3, 3).T @ np.array([0.0, 0.0, 1.0])
    return math.degrees(math.acos(max(-1.0, min(1.0, up[2]))))


def build(kp_fw, vin, current_limit, model_json=HD1910_JSON):
    """The actuator this robot's policy was trained against.

    Not `infer_policy.load_bam_model`, which hardcodes `motor_name="xl330"` and `kp_fw=200`:
    that is the prototype, and an XL330 actuator on an HD-1910 robot produces 0.028 Nm against
    7.57 Nm of gravity, so a frozen-target hold collapses in 0.78 s and every rollout from it
    measures the harness rather than the policy. Loading the trained parameters directly picks
    up the sts3215 actuator class from the JSON's own `actuator` field.
    """
    from bam.model import load_model
    from bam.mujoco import MujocoController

    bam = load_model(json_file=model_json)
    bam.actuator.kp = kp_fw
    bam.actuator.vin = vin
    bam.actuator.max_current = current_limit if (current_limit and current_limit > 0) else None
    print("actuator %s  kt=%.4f R=%.4f armature=%.2e kp_fw=%.1f vin=%.2f"
          % (type(bam.actuator).__name__, bam.kt.value, bam.R.value,
             bam.actuator.get_extra_inertia(), kp_fw, vin))
    # Reuse the loader for the scene rewiring, but hand it our model rather than building one.
    model, data, _, names = ip.load_mujoco_with_bam(
        SCENE, bam, 0.005, None, ip.BAM_VIN_MIN)
    bam_ctrl = MujocoController(bam, names, model, data,
                                vin_drop_resistance=None, vin_min=ip.BAM_VIN_MIN)
    kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "STAND")
    if kid < 0:
        raise SystemExit("scene has no STAND keyframe")
    mujoco.mj_resetDataKeyframe(model, data, kid)
    mujoco.mj_forward(model, data)
    # The sts3215 slew-limits its internal target against the previous one, and only
    # `load_log` ever seeds that field -- a path a fresh model never takes. Left at its
    # constructor value the first hundred milliseconds are a ramp from zero.
    bam_ctrl.q_target[:] = data.qpos[bam_ctrl.qpos_indexes]
    bam.actuator.q_target_smooth = bam_ctrl.q_target.copy()
    return model, data, bam_ctrl, names


def set_friction(model, mu):
    """Set sliding friction on the floor and both foot pads, so max() cannot undo it."""
    import mujoco
    touched = []
    for g in range(model.ngeom):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
        if name == "floor" or name.endswith("_foot_collision"):
            model.geom_friction[g][0] = mu
            touched.append(name)
    if len(touched) != 3:
        raise SystemExit("expected floor + 2 feet, touched %r" % (touched,))
    print("  friction mu = %.2f on %s" % (mu, ", ".join(touched)))


def yaw_of(data):
    """Heading of the trunk's own +X axis projected on the ground, radians."""
    w, x, y, z = data.qpos[3:7]
    return np.arctan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def report(label, rows, start):
    pos = np.array([r["pos"] for r in rows])
    tilt = np.array([r["tilt"] for r in rows])
    travel = float(np.linalg.norm(pos[-1, 0:2] - start[0:2]))
    yaw = np.degrees(np.unwrap([r["yaw"] for r in rows]))
    drift = yaw[-1] - yaw[0]
    print("\n%-10s travel %+.3f m   tilt max %5.1f deg   final z %.3f   final tilt %5.1f"
          "   yaw drift %+6.1f deg"
          % (label, travel, tilt.max(), pos[-1, 2], tilt[-1], drift))
    return tilt.max() < 30.0


def hold(seconds, kp_fw, vin, current_limit):
    """The control: frozen targets, no network. If this cannot stand, nothing below can."""
    model, data, bam_ctrl, names = build(kp_fw, vin, current_limit)
    bam_ctrl.q_target[:] = data.qpos[bam_ctrl.qpos_indexes]
    mujoco.mj_forward(model, data)
    start = data.qpos[0:3].copy()
    print("hold: start z=%.4f tilt=%.1f deg, targets frozen at STAND"
          % (data.qpos[2], tilt_of(data)))

    rows = []
    tick = int(round(1.0 / (50.0 * model.opt.timestep)))
    for i in range(int(seconds * 50)):
        for _ in range(tick):
            bam_ctrl.update()
            mujoco.mj_step(model, data)
        rows.append(dict(pos=data.qpos[0:3].copy(), tilt=tilt_of(data), yaw=yaw_of(data)))
        if i % 50 == 0:
            print("  t=%4.1fs  z=%+.3f  tilt=%5.1f" % (data.time, data.qpos[2], rows[-1]["tilt"]))
        if rows[-1]["tilt"] > 85.0:
            print("  fell over at t=%.2fs" % data.time)
            break
    return report("HOLD", rows, start)


def rollout(onnx, scale, vx, vyaw, seconds, kp_fw, vin, current_limit,
            delay_min=0, delay_max=0, friction=None, gyro_noise=0.0):
    model, data, bam_ctrl, names = build(kp_fw, vin, current_limit)
    if friction is not None:
        # MuJoCo combines a contact pair's friction as the element-wise max of the two
        # geoms, so lowering only the floor leaves the feet's 1.0 in charge. Both go.
        set_friction(model, friction)
    policy = ip.PolicyInference(model, data, walking_onnx_path=onnx,
                                action_scale=scale, bam_ctrl=bam_ctrl, new_cmd_obs=True,
                                use_projected_gravity=True,
                                delay_min_lag=delay_min, delay_max_lag=delay_max)
    if gyro_noise > 0.0:
        # The real board reads its bus IMU with about 0.5-0.9 rad/s of noise per axis
        # and the occasional 10 rad/s spike (robotctl health: stale reads 1 in 16).
        # Inject the same into slots 0..3 so the policy sees what the robot sees.
        inner = policy.get_observations
        rng = np.random.default_rng(12345)

        def noisy():
            obs = inner()
            obs[0:3] = obs[0:3] + rng.normal(0.0, gyro_noise, 3)
            return obs

        policy.get_observations = noisy
        print("  gyro noise sigma %.2f rad/s injected on x,y,z" % gyro_noise)
    bam_ctrl.q_target[:] = data.qpos[bam_ctrl.qpos_indexes]
    mujoco.mj_forward(model, data)
    start = data.qpos[0:3].copy()
    policy.set_vel_cmd(vx, 0.0, vyaw)
    print("policy: start z=%.4f tilt=%.1f deg, cmd %.2f/%.2f m/s"
          % (data.qpos[2], tilt_of(data), vx, vyaw))

    rows = []
    gaps = []
    acts = []
    tick = int(round(1.0 / (50.0 * model.opt.timestep)))
    for i in range(int(seconds * 50)):
        action = policy.infer()
        if i == 0:
            obs = policy.get_observations()
            print("  obs[0:3]   gyro      %s" % np.round(obs[0:3], 3))
            print("  obs[3:6]   gravity   %s" % np.round(obs[3:6], 3))
            print("  obs[6:20]  joints    %s" % np.round(obs[6:20], 3))
            print("  obs[34:48] prev act  %s" % np.round(obs[34:48], 3))
            print("  obs[48:61] cmd+head  %s" % np.round(obs[48:61], 3))
            print("  action max %.3f rad  min %.3f rad"
                  % (np.abs(action).max(), action.min()))
        policy.apply_action(action)
        acts.append(np.asarray(action, dtype=float).copy())
        for _ in range(tick):
            bam_ctrl.update()
            mujoco.mj_step(model, data)
        rows.append(dict(pos=data.qpos[0:3].copy(), tilt=tilt_of(data), yaw=yaw_of(data)))
        gap = np.degrees(np.abs(data.qpos[bam_ctrl.qpos_indexes] - bam_ctrl.q_target))
        gaps.append(float(gap.mean()))
        if i % 25 == 0:
            print("  t=%4.1fs  z=%+.3f  tilt=%5.1f  amax=%5.3f  gap=%4.1f deg" %
                  (data.time, data.qpos[2], rows[-1]["tilt"], np.abs(action).max(),
                   gaps[-1]))
        if rows[-1]["tilt"] > 85.0:
            print("  fell over at t=%.2fs" % data.time)
            break
    if gaps:
        print("  tracking gap (mean |target - measured| over actuators): "
              "mean %.2f  p95 %.2f  max %.2f deg"
              % (np.mean(gaps), np.percentile(gaps, 95), np.max(gaps)))
    if acts:
        # The same per-joint DC bias the real recording shows, so the two can be
        # compared joint by joint: a symmetric gait averages to ~0 on mirrored pairs.
        m = np.degrees(np.array(acts)[len(acts) // 4:].mean(axis=0))
        print("  action mean per joint (deg, settled quarter):")
        for k, nm in enumerate(names):
            print("    %-13s %+7.2f" % (nm, m[k]))
    return report("POLICY", rows, start)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hold", action="store_true")
    ap.add_argument("--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--vx", type=float, default=0.15)
    ap.add_argument("--vyaw", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--kp-fw", type=float, default=5.0)
    ap.add_argument("--vin", type=float, default=7.4)
    ap.add_argument("--current-limit", type=float, default=None)
    ap.add_argument("--delay", type=int, nargs="*", default=None,
                    help="actuator delay in policy steps: --delay MIN MAX, default none")
    ap.add_argument("--friction", type=float, default=None,
                    help="sliding friction of floor and foot pads (model default 1.0)")
    ap.add_argument("--gyro-noise", type=float, default=0.0,
                    help="sigma of Gaussian noise added to the gyro observation, rad/s")
    a = ap.parse_args()
    dmin, dmax = 0, 0
    if a.delay is not None:
        if len(a.delay) == 1:
            dmin = dmax = a.delay[0]
        elif len(a.delay) >= 2:
            dmin, dmax = a.delay[0], a.delay[1]
    if a.hold:
        ok = hold(a.seconds, a.kp_fw, a.vin, a.current_limit)
        print("\nVERDICT: the harness %s hold a standing pose"
              % ("CAN" if ok else "CANNOT"))
        return 0 if ok else 1
    if not a.policy:
        raise SystemExit("give --hold or --policy")
    rollout(a.policy, a.scale, a.vx, a.vyaw, a.seconds, a.kp_fw, a.vin,
            a.current_limit, dmin, dmax, a.friction, a.gyro_noise)
    return 0


if __name__ == "__main__":
    sys.exit(main())
