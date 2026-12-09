#!/usr/bin/env python3
"""Fault-injection matrix on the exact training BAM + MuJoCo plant.

Goal: find which hardware/driver fault reproduces the two real-robot failure signatures
recorded in `microduck_rl/doc_cerik/policy上板测试记录.md`:

  Signature A (§16.3 / §16.4 / §16.7, latest HD-1910 policy):
    - Stands fine initially, legs start swinging (knee ~17 deg p-p), trunk upright (~2-3 deg),
    - Around t = 0.7 - 1.1 s after command, **policy targets explode** (+5.8 -> +16.6 -> +63.9
      or -75.2 deg) even when body tilt is still small (~2-5 deg) or **suspended in mid-air**!
    - Halving `action_scale` (1.0 -> 0.5) or changing P (10 vs 20) barely changes the blow-up time.

  Signature B ("walks a few steps and falls forward" / §14.3 leans forward ~17 deg with ~0 travel):
    - Tracks smoothly without target explosion, takes 1-3 steps (or leans forward) and topples.

Run with `microduck_rl/.venv/Scripts/python.exe` so `bam` is the exact local package
(`file:///E:/Work/Microduck/bam`) used during training.
"""
from __future__ import annotations

import argparse
import math
import sys
import types
from dataclasses import dataclass
from pathlib import Path

import mujoco
import numpy as np

for _name in ("termios", "tty"):
    sys.modules.setdefault(_name, types.ModuleType(_name))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdid.infer_policy as ip  # noqa: E402
from mdid.paths import ACTUATOR_HD1910, DEFAULT_POLICY, SCENE_WALK, SCENE_WALK_BACKLASH  # noqa: E402


@dataclass
class FaultCfg:
    name: str
    kp_fw: float = 10.0
    vx: float = 0.15
    action_scale: float = 1.0
    suspended: bool = False          # weld/hold trunk in air (replicates §13.3 mid-air test)
    vel_obs_scale: float = 1.0       # multiplies obs[20:34] joint velocities
    gyro_obs_scale: float = 1.0      # multiplies obs[0:3] gyro
    gyro_flip_axis: int | None = None
    imu_pitch_bias_deg: float = 0.0  # static mounting pitch bias on projected gravity & gyro
    imu_yaw_rot_deg: float = 0.0     # mounting rotation around Z (e.g. 180 deg = front wall vs back wall!)
    max_pwm: float = 0.97            # reg 48 torque_limit (0.30 = reg 48 set to 300)
    kd_pwm_per_rads: float = 0.0     # unmodelled firmware Kd (reg 51) opposing dq in PWM
    foot_mu: float | None = None     # foot sliding friction override
    ctrl_delay_ticks: int = 0        # extra 20 ms control-loop ticks of delay
    ankle_bias_deg: float = 0.0      # calibration offset on both ankles (rad added to q_zero)
    backlash: bool = False


def rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)


def tilt_and_pitch_deg(data: mujoco.MjData, body: int = 1) -> tuple[float, float]:
    R = data.xmat[body].reshape(3, 3)
    up_in_body = R.T @ np.array([0.0, 0.0, 1.0])
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, float(up_in_body[2])))))
    # Positive pitch = nose down (forward lean): world -Z has +X component in body when nose is down
    grav_body = -up_in_body
    pitch = math.degrees(math.atan2(float(grav_body[0]), float(-grav_body[2])))
    return tilt, pitch


def run_case(cfg: FaultCfg, onnx_path: str, seconds: float = 6.0) -> dict:
    from bam.model import load_model
    from bam.mujoco import MujocoController

    scene = str(SCENE_WALK_BACKLASH if cfg.backlash else SCENE_WALK)
    bam = load_model(json_file=str(ACTUATOR_HD1910))
    bam.actuator.kp = cfg.kp_fw
    bam.actuator.vin = 7.4
    bam.actuator.max_pwm = cfg.max_pwm

    # Optional firmware Kd term inside STS3215Actuator.compute_control
    if cfg.kd_pwm_per_rads != 0.0:
        orig_compute = bam.actuator.compute_control
        kd = cfg.kd_pwm_per_rads
        max_pwm = cfg.max_pwm

        def compute_with_kd(q_target, q, dq, dt):
            bam.actuator.q_target_smooth = bam.actuator.backend.clamp(
                q_target,
                bam.actuator.q_target_smooth - bam.actuator.model.max_velocity.value * dt,
                bam.actuator.q_target_smooth + bam.actuator.model.max_velocity.value * dt,
            )
            duty = (
                (bam.actuator.q_target_smooth - q)
                * bam.actuator.kp
                * bam.actuator.error_gain
                * bam.actuator.model.error_gain_ratio.value
                - kd * dq
            )
            duty = bam.actuator.backend.clamp(duty, -max_pwm, max_pwm)
            return bam.actuator.vin * duty

        bam.actuator.compute_control = compute_with_kd

    model, data, _, names = ip.load_mujoco_with_bam(
        scene, bam, 0.005, 0.06, ip.BAM_VIN_MIN, verbose=False
    ) if "verbose" in ip.load_mujoco_with_bam.__code__.co_varnames else _load_quiet(
        scene, bam, 0.005, 0.06, ip.BAM_VIN_MIN
    )

    if cfg.foot_mu is not None:
        for g in range(model.ngeom):
            gname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
            if "foot" in gname or gname == "floor":
                model.geom_friction[g, 0] = cfg.foot_mu

    bam_ctrl = MujocoController(bam, names, model, data, vin_drop_resistance=0.06, vin_min=ip.BAM_VIN_MIN)
    kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "STAND")
    mujoco.mj_resetDataKeyframe(model, data, kid)
    if cfg.suspended:
        data.qpos[2] = 0.25  # feet well clear of floor
    mujoco.mj_forward(model, data)

    bam_ctrl.q_target[:] = data.qpos[bam_ctrl.qpos_indexes]
    bam.actuator.q_target_smooth = bam_ctrl.q_target.copy()

    policy = _build_quiet_policy(model, data, onnx_path, cfg.action_scale, bam_ctrl)
    policy.set_vel_cmd_quiet(cfg.vx, 0.0, 0.0)

    R_bias = rot_y(cfg.imu_pitch_bias_deg) if cfg.imu_pitch_bias_deg != 0.0 else None
    if cfg.imu_yaw_rot_deg != 0.0:
        rz_rad = math.radians(cfg.imu_yaw_rot_deg)
        R_yaw = np.array(
            [[math.cos(rz_rad), -math.sin(rz_rad), 0.0],
             [math.sin(rz_rad),  math.cos(rz_rad), 0.0],
             [0.0,               0.0,              1.0]],
            dtype=np.float32,
        )
        R_bias = R_yaw if R_bias is None else (R_yaw @ R_bias)
    ankle_bias = math.radians(cfg.ankle_bias_deg)
    delay_q = [np.zeros(14, dtype=np.float32) for _ in range(cfg.ctrl_delay_ticks + 1)]

    start_xy = data.qpos[0:2].copy()
    start_quat = data.qpos[3:7].copy()
    substeps = int(round(1.0 / (50.0 * model.opt.timestep)))
    n_ticks = int(seconds * 50)

    fell_t = None
    explode_t = None
    max_action_deg = 0.0
    max_gap_deg = 0.0
    max_tilt = 0.0
    end_pitch = 0.0
    peak_i_total = 0.0

    for step in range(n_ticks):
        if cfg.suspended:
            data.qpos[0:3] = [0.0, 0.0, 0.25]
            data.qpos[3:7] = start_quat
            data.qvel[0:6] = 0.0
            mujoco.mj_forward(model, data)

        obs = policy.get_observations()
        # Inject observation faults
        obs[0:3] *= cfg.gyro_obs_scale
        if cfg.gyro_flip_axis is not None:
            obs[cfg.gyro_flip_axis] *= -1.0
        if R_bias is not None:
            obs[0:3] = R_bias @ obs[0:3]
            obs[3:6] = R_bias @ obs[3:6]
        if ankle_bias != 0.0:
            obs[6 + 4] += ankle_bias    # left_ankle
            obs[6 + 13] -= ankle_bias   # right_ankle (mirrored axis)
        obs[20:34] *= cfg.vel_obs_scale

        action = policy.ort_session.run([policy.output_name], {policy.input_name: obs.reshape(1, -1)})[0].squeeze(0).astype(np.float32)
        policy.last_action = action.copy()

        delay_q.append(action.copy())
        delayed_act = delay_q.pop(0)
        targets = policy.default_pose + delayed_act * cfg.action_scale
        if ankle_bias != 0.0:
            # Calibration bias shifts both reading and physical actuator zero the same way
            targets_phys = targets.copy()
            targets_phys[4] -= ankle_bias
            targets_phys[13] += ankle_bias
            policy.set_position_targets(targets_phys)
        else:
            policy.set_position_targets(targets)

        act_deg = math.degrees(float(np.abs(action).max()))
        max_action_deg = max(max_action_deg, act_deg)
        if explode_t is None and act_deg > 45.0:
            explode_t = data.time

        for _ in range(substeps):
            bam_ctrl.update()
            if cfg.suspended:
                data.qpos[0:3] = [0.0, 0.0, 0.25]
                data.qpos[3:7] = start_quat
                data.qvel[0:6] = 0.0
            mujoco.mj_step(model, data)

        q_meas = data.qpos[bam_ctrl.qpos_indexes]
        gap_deg = math.degrees(float(np.abs(targets - q_meas).max()))
        max_gap_deg = max(max_gap_deg, gap_deg)
        # Estimate total bus current I = sum(|tau_motor|) / kt
        i_tot = float(np.sum(np.abs(data.ctrl[bam_ctrl.act_indexes])) / bam.kt.value)
        peak_i_total = max(peak_i_total, i_tot)

        tilt, pitch = tilt_and_pitch_deg(data)
        max_tilt = max(max_tilt, tilt)
        end_pitch = pitch
        if not cfg.suspended and tilt > 60.0:
            fell_t = data.time
            break

    travel = float(np.linalg.norm(data.qpos[0:2] - start_xy))
    return dict(
        name=cfg.name,
        survived_s=fell_t if fell_t is not None else seconds,
        fell=fell_t is not None,
        explode_t=explode_t,
        travel_m=travel,
        max_act_deg=max_action_deg,
        max_gap_deg=max_gap_deg,
        max_tilt_deg=max_tilt,
        end_pitch_deg=end_pitch,
        peak_i_a=peak_i_total,
    )


def _load_quiet(xml_path, bam_model, timestep, vin_drop_resistance, vin_min):
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        return ip.load_mujoco_with_bam(xml_path, bam_model, timestep, vin_drop_resistance, vin_min)


def _build_quiet_policy(model, data, onnx_path, scale, bam_ctrl):
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        p = ip.PolicyInference(
            model, data, walking_onnx_path=onnx_path, action_scale=scale,
            bam_ctrl=bam_ctrl, new_cmd_obs=True, use_projected_gravity=True,
        )

    def set_vel_cmd_quiet(vx, vy, vyaw):
        p.vel_cmd = np.array([vx, vy, vyaw], dtype=np.float32)
        p._update_policy_session()
        p._update_command()

    p.set_vel_cmd_quiet = set_vel_cmd_quiet
    return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--seconds", type=float, default=6.0)
    args = ap.parse_args()

    cases = [
        # --- 0. Clean baselines ---
        FaultCfg("0a. Clean baseline (P=5, vx=0.15)", kp_fw=5.0, vx=0.15),
        FaultCfg("0b. Clean baseline (P=10, vx=0.15)", kp_fw=10.0, vx=0.15),
        FaultCfg("0c. Clean baseline (P=20, vx=0.15)", kp_fw=20.0, vx=0.15),
        FaultCfg("0d. Clean suspended mid-air (P=10, vx=0)", kp_fw=10.0, vx=0.0, suspended=True),

        # --- 1. Velocity unit error (obs[20:34]) ---
        FaultCfg("1a. Joint vel obs x50 (on ground, P=10)", kp_fw=10.0, vel_obs_scale=50.0),
        FaultCfg("1b. Joint vel obs x50 (SUSPENDED, vx=0, P=10)", kp_fw=10.0, vx=0.0, suspended=True, vel_obs_scale=50.0),
        FaultCfg("1c. Joint vel obs x50 (scale=0.5, P=10)", kp_fw=10.0, action_scale=0.5, vel_obs_scale=50.0),
        FaultCfg("1d. Joint vel obs x0.02 (1/50th, P=10)", kp_fw=10.0, vel_obs_scale=0.02),
        FaultCfg("1e. Joint vel obs inverted (-1x, P=10)", kp_fw=10.0, vel_obs_scale=-1.0),
        FaultCfg("1f. Joint vel obs inverted (-1x, SUSPENDED)", kp_fw=10.0, vx=0.0, suspended=True, vel_obs_scale=-1.0),
        FaultCfg("1g. Joint vel obs inverted (-1x, scale=0.5)", kp_fw=10.0, action_scale=0.5, vel_obs_scale=-1.0),

        # --- 2. IMU gyro / orientation faults ---
        FaultCfg("2a. Gyro scale 0.287x (default 57.1 vs 16.4)", kp_fw=10.0, gyro_obs_scale=0.287),
        FaultCfg("2b. Gyro scale 3.5x", kp_fw=10.0, gyro_obs_scale=3.5),
        FaultCfg("2b2. Gyro scale -1x (all axes flipped)", kp_fw=10.0, gyro_obs_scale=-1.0),
        FaultCfg("2c. Gyro pitch axis flipped (-Y)", kp_fw=10.0, gyro_flip_axis=1),
        FaultCfg("2d. Gyro roll axis flipped (-X)", kp_fw=10.0, gyro_flip_axis=0),
        FaultCfg("2e. IMU pitch bias +5 deg (thinks nose down)", kp_fw=10.0, imu_pitch_bias_deg=5.0),
        FaultCfg("2f. IMU pitch bias +8 deg", kp_fw=10.0, imu_pitch_bias_deg=8.0),
        FaultCfg("2g. IMU pitch bias -5 deg (thinks nose up)", kp_fw=10.0, imu_pitch_bias_deg=-5.0),
        FaultCfg("2h. IMU pitch bias -8 deg", kp_fw=10.0, imu_pitch_bias_deg=-8.0),
        FaultCfg("2i. IMU mount Z-rot 180 deg (opposite wall!)", kp_fw=10.0, imu_yaw_rot_deg=180.0),
        FaultCfg("2j. IMU mount Z-rot 180 deg (scale=0.5)", kp_fw=10.0, action_scale=0.5, imu_yaw_rot_deg=180.0),
        FaultCfg("2k. IMU mount Z-rot +90 deg", kp_fw=10.0, imu_yaw_rot_deg=90.0),
        FaultCfg("2l. IMU mount Z-rot -90 deg", kp_fw=10.0, imu_yaw_rot_deg=-90.0),

        # --- 3. Servo register / actuator mismatches ---
        FaultCfg("3a. Torque limit 30% (reg 48 = 300, P=10)", kp_fw=10.0, max_pwm=0.30),
        FaultCfg("3b. Torque limit 30% (reg 48 = 300, P=20)", kp_fw=20.0, max_pwm=0.30),
        FaultCfg("3c. Torque limit 50% (reg 48 = 500, P=10)", kp_fw=10.0, max_pwm=0.50),
        FaultCfg("3d. Unmodelled firmware Kd=0.08 (overdamped)", kp_fw=10.0, kd_pwm_per_rads=0.08),
        FaultCfg("3e. Unmodelled firmware Kd=0.20 (heavy D)", kp_fw=10.0, kd_pwm_per_rads=0.20),
        FaultCfg("3f. Very soft P (kp_fw=2.0)", kp_fw=2.0),

        # --- 4. Contact / Delay / Backlash / Calibration ---
        FaultCfg("4a. Very slippery desk mu=0.10", kp_fw=10.0, foot_mu=0.10),
        FaultCfg("4b. Slippery desk mu=0.20", kp_fw=10.0, foot_mu=0.20),
        FaultCfg("4c. Smooth desk mu=0.35", kp_fw=10.0, foot_mu=0.35),
        FaultCfg("4c2. Moderate floor mu=0.50", kp_fw=10.0, foot_mu=0.50),
        FaultCfg("4d. Extra loop delay +1 tick (+20 ms)", kp_fw=10.0, ctrl_delay_ticks=1),
        FaultCfg("4e. Extra loop delay +2 ticks (+40 ms)", kp_fw=10.0, ctrl_delay_ticks=2),
        FaultCfg("4f. Extra loop delay +3 ticks (+60 ms)", kp_fw=10.0, ctrl_delay_ticks=3),
        FaultCfg("4g. Gear backlash 2 deg (scene_walk_backlash)", kp_fw=10.0, backlash=True),
        FaultCfg("4h. Ankle zero-calib error +4 deg", kp_fw=10.0, ankle_bias_deg=4.0),
        FaultCfg("4i. Ankle zero-calib error -4 deg", kp_fw=10.0, ankle_bias_deg=-4.0),
        FaultCfg("4j. action_scale=0.5 on ground (P=10)", kp_fw=10.0, action_scale=0.5),
    ]

    hdr = f"{'Case':46s} | {'Surv':>5s} | {'Expl@':>5s} | {'Dist':>6s} | {'MaxAct':>6s} | {'MaxGap':>6s} | {'MaxTilt':>7s} | {'EndPitch':>8s} | {'PeakI':>5s}"
    print(hdr)
    print("-" * len(hdr))
    for c in cases:
        r = run_case(c, args.policy, seconds=args.seconds)
        surv = f"{r['survived_s']:4.2f}s" + ("*" if r["fell"] else " ")
        expl = f"{r['explode_t']:4.2f}s" if r["explode_t"] is not None else "  -  "
        print(
            f"{r['name']:46s} | {surv:>6s} | {expl:>5s} | {r['travel_m']:5.3f}m | "
            f"{r['max_act_deg']:5.1f}d | {r['max_gap_deg']:5.1f}d | {r['max_tilt_deg']:6.1f}d | "
            f"{r['end_pitch_deg']:+7.1f}d | {r['peak_i_a']:4.1f}A"
        )
    print("\nLegend: Surv '*' = fell (>60 deg tilt); Expl@ = first time |policy action| > 45 deg (target blow-up)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
