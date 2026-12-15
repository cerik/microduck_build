# policy/tools · 策略上板与离线分析

脚本用于检查策略在板端看到的观测与发出的动作，不参与训练和固件构建；记录与参数见 [`docs/policy/`](../../docs/policy/)。

## 上板

| 脚本 | 作用与命令 |
|---|---|
| `capture_state.py` | 订阅连续 `robot.state` 帧存 JSON 供回放：`python3 capture_state.py --seconds 3 --guard-ma 8000 --out /tmp/frames.json` |
| `policy_watch.py` | 板端限时开策略，电流/姿态超限自动 relax：`python3 policy_watch.py 20 --dry` |
| `posture_check.py` | 按 `robotd/src/posture.rs` 复算站立/坐姿/躺倒判定，默认模型 `identification/assets/model/robot_walk.xml`，换模型用 `--xml=路径`：`python3 posture_check.py /tmp/frames.json` |

## 离线

| 脚本 | 作用与命令 |
|---|---|
| `check_obs.py` | 用 ONNX 重放观测，核对 `home + scale * action` 是否等于 robotd 目标：`python check_obs.py /tmp/frames.json identification/assets/policy/walk.onnx --scale 1.0 --after 2.0` |
| `gap_analysis.py` | 把跟踪误差拆成幅值（刚度/力矩）与滞后（带宽/延迟）：`python gap_analysis.py /tmp/frames.json --after 2.0` |
| `policy_probe.py` | 不接仿真，直接问 ONNX 对速度指令的输出：`python policy_probe.py identification/assets/policy/walk.onnx` |
| `policy_sim_bam.py` | 用训练同款 BAM 执行器跑无界面仿真；需 `mujoco` 及 `microduck_rl` 仓库的 `scripts/infer_policy.py`、`src/.../scene.xml`，必须在 `microduck_rl` 根目录运行：`python <microduck_build>/policy/tools/policy_sim_bam.py <onnx> --vx 0.05 --seconds 6` |

依赖：`numpy`、`onnxruntime`；`policy_sim_bam.py` 另需 `mujoco` 和上述 `microduck_rl` 代码；`posture_check.py` 需要 `mujoco`。
