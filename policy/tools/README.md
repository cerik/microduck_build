# policy/tools · 策略上板与离线分析

这些脚本用来回答“策略在板子上到底看到了什么、发了什么”，不参与训练和固件构建。记录与参数见 [`docs/policy/`](../../docs/policy/)。

## 上板

| 脚本 | 作用 |
|---|---|
| `capture_state.py` | 订阅连续 `robot.state` 帧，存成 JSON，供离线回放 |
| `policy_watch.py` | 在板端限时开策略，电流/姿态超限自动 relax |
| `posture_check.py` | 按 `robotd/src/posture.rs` 复算站立/坐姿/躺倒判定 |

```bash
# 板端
python3 capture_state.py --seconds 3 --guard-ma 8000 --out /tmp/frames.json
python3 policy_watch.py 20 --dry
python3 posture_check.py /tmp/frames.json
```

`posture_check.py` 默认模型是仓库里的 `identification/assets/model/robot_walk.xml`；换模型用 `--xml=路径`。

## 离线

| 脚本 | 作用 |
|---|---|
| `check_obs.py` | 用 ONNX 重放观测，核对 `home + scale * action` 是否等于 robotd 发出的目标 |
| `gap_analysis.py` | 把跟踪误差拆成幅值（刚度/力矩）和滞后（带宽/延迟） |
| `policy_probe.py` | 不接仿真，直接问 ONNX 对速度指令的输出 |
| `policy_sim_bam.py` | 用训练同款 BAM 执行器跑无界面仿真（需在 `microduck_rl` 仓库根目录运行） |

```bash
python check_obs.py /tmp/frames.json identification/assets/policy/walk.onnx --scale 1.0 --after 2.0
python gap_analysis.py /tmp/frames.json --after 2.0
python policy_probe.py identification/assets/policy/walk.onnx
```

`policy_sim_bam.py` 依赖 `microduck_rl` 仓库里的 `scripts/infer_policy.py` 和 `src/.../scene.xml`，必须在那个仓库根目录运行：

```bash
cd <microduck_rl>
python <microduck_build>/policy/tools/policy_sim_bam.py <onnx> --vx 0.05 --seconds 6
```

依赖：`numpy`、`onnxruntime`；`policy_sim_bam.py` 还需要 `mujoco` 和上面那套 `microduck_rl` 代码。`posture_check.py` 需要 `mujoco`。
