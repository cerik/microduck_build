# HD-1910 行走配置存档 · 2026-12-08 参数 / 2026-12-15 当前版

> **测试结论（必须随配置一起读）**
>
> 本配置**只在拆掉头部顶盖时验证可以行走**；**装回头部顶盖后会向前栽倒失败**。
>
> - 装盖时恢复零位/姿态、关闭 idle 后仍会前倒；把 `gain` 从 12 提高到 20（P=10）也没有恢复，反而电流更高、跟踪误差更大。
> - 拆掉顶盖后 `gain=12` 可以走；随后把策略切到 2026-12-14 最新导出集，在无顶盖状态下可走（速度比 12/8 的 `0.15 m/s` 测试快，见 §6）。
> - 因此这是**无头部顶盖**的已知可走基线，不是带顶盖可用的验收版本。

GitHub 协调标签：`hd1910-walk-dec08-config-2026-12-15`。

## 1. 记录对象

| 项 | 值 |
|---|---|
| 机器 | Radxa Zero 3W，`duck-4feb`，`192.168.3.182` |
| 系统 | Armbian trixie |
| 已安装部署包 | `0.24.1-bundle.1797299140.gc20ac76`（`microduck` 提交 `c20ac764`） |
| 生效配置 | `/etc/robot/robotd.toml`（部署 profile 原样安装），本机覆盖 `/var/lib/robot/robotd.toml` |
| 策略 | 2026-12-14 14:35:51 +08:00 最新导出集，见 §4 |
| 校准 | 2026-12-15 13:49 恢复到当天 11:34:21 最后一次校准后的值，见 §5 |
| 记录时间 | 2026-12-15 14:2x +08:00（板子随后离线，内容来自最后一次板端回读与会话记录） |

## 2. 可追溯的 GitHub 组件版本

同一标签 `hd1910-walk-dec08-config-2026-12-15` 打在以下仓库；下表是标签所指提交。

| 仓库 | 提交 | 在本基线中的角色 |
|---|---|---|
| `cerik/microduck_build` | 包含本目录的提交（`git rev-parse hd1910-walk-dec08-config-2026-12-15^{}`） | 部署快照、完整配置、策略文件、说明 |
| `cerik/microduck` | `c20ac764a79e8f39626dd116bf6b201c217104f5` | 板上实际运行的 daemon/bundle 源码；含已验证 profile `f408bc24` |
| `cerik/microduck_rl` | `34424d19a58ea2b84a25b840ade1fc861162c77f` | HD-1910 训练/导出代码分支 `feetech_hd1910` |
| `cerik/bam` | `a57c54d6ba007abc476191fe8dc0e7b1f3d187cb` | HD-1910 舵机模型 `feetech_hd1910` |
| `cerik/microdjck_app` | `19db33b64ea1ef000df6fa6fd2175b4a7c0b3185` | 手机 App 当前提交（仓库地址按实际 remote；不参与行走控制，环境记录） |
| `cerik/microduck-gst-plugins` | `a9a839f274fb20698d3abc2639a28d75421c5471` | 视频插件当前提交（不参与行走控制，环境记录） |

说明：

- `cerik/microduck` 的 `feetech_hd1910` 分支在存档时 HEAD 为 `f0e6e5fd`（把 8080 网页 `MAX_LINEAR` 从 `0.3` 改为 `0.15` 的源码提交）。该提交**没有编译、没有部署到板子**，所以标签打在板上实际运行的 `c20ac764`，不是 `f0e6e5fd`。
- `microduck-3Board` 是 Gitee 仓库且工作区有改动，不属于这套 GitHub 可追溯基线。
- 2026-12-08 原始快照（robotd 0.17.2）仍在 [`../本机配置-2026-12-08.md`](../本机配置-2026-12-08.md)；本目录是同一组 12/8 行走参数在 **0.24.1 + 当前最新策略集** 上的复现存档，不是旧固件包。

## 3. robotd 完整配置

### 3.1 `/etc/robot/robotd.toml`（完整原样保存在 [`robotd.etc.toml`](robotd.etc.toml)）

与 `microduck@c20ac764:deploy/profiles/radxa-hd1910.toml` 逐字节一致；关键生效项：

```toml
[board]
version = "zero3"

[bus]
port = "/dev/ttyS2"
protocol = "feetech-sts"

[bus.feetech]
p_scale = 0.5
baud_rate = 1000000

[bus.imu]
source = "bus"
device_id = 200
gyro_lsb_per_dps = 16.4
mount = [0.7071067811865476, 0.0, 0.7071067811865476, 0.0]

[control]
hz = 50

[policy]
enabled = true
mode = "walk"
action_scale = 1.0
gain = 12
head_lowpass = 1.0
legs_lowpass = 1.0
mouth_closed_deg = 0.0
soft_start_ms = 1500

[safety]
gain_limp = 3
limp_fall_pose_gain = 10

[pickup]
enabled = false

[media]
source = "test"
```

- `gain = 12`、`p_scale = 0.5` → 行走 P=6；`action_scale = 1.0`、头部/腿部低通均为 `1.0`、`soft_start_ms = 1500`。
- `standing_gain_ratio`、`voltage_adapt` 等未列出的默认值都在完整文件里，未改动。
- `[idle]` 没有生效覆盖，即采用默认 **enabled=true**（此前排障临时写过的 `[idle] enabled=false` 已删除）。

### 3.2 `/var/lib/robot/robotd.toml`（本机覆盖，原样保存在 [`robotd.var.toml`](robotd.var.toml)）

```toml
[policy]
stand = "/opt/robot/policies/releases/bundle-0.24.1-bundle.1797299140.gc20ac76/alpha_stand.onnx"
```

- 这是 `robotctl policy load stand /opt/robot/policies/current/alpha_stand.onnx` 之后留下的**本机固定路径**；该路径指向当前安装的 release，不随 bundle 升级自动更新。升级 bundle 后要重新 `robotctl policy load stand /opt/robot/policies/current/alpha_stand.onnx`。
- `gain`、`idle`、旧 `walk = "/opt/robot/policies/custom/walk-20261208.onnx"` 均不在本机覆盖里。

## 4. 策略槽与模型

当前策略槽全部来自 **2026-12-14 14:35:51 +08:00** 生成的 `policy_set`，文件副本在 [`policy_set/`](policy_set/)，导出源清单在 [`policy_export_provenance.json`](policy_export_provenance.json)。接口契约：`obs[1,65] -> actions[1,15]`、50 Hz、`layout="mouth-v1"`、`mouth="robot"`。

| 槽 | 来源 | 文件 | SHA-256 | 训练 run / checkpoint |
|---|---|---|---|---|
| `walk` | official（`/opt/robot/policies/current/velstand.onnx`） | `velstand.onnx` | `42a2e0ca95787fbf5549fd0fd679bfdc046fa54ce83de22a85813db4d4b7e9ba` | `2026-12-11_23-16-57_hd1910_m6_luwu/model_5999.pt` |
| `stand` | local（`/opt/robot/policies/releases/bundle-0.24.1-bundle.1797299140.gc20ac76/alpha_stand.onnx`） | `alpha_stand.onnx` | `950a23480579dec605a833bf3bf8471d65ae4736796c79ab2cff0ae8d2e3de40` | `2026-12-11_09-29-17_hd1910_m6_luwu/model_14999.pt` |
| `sitstand` | official | `alpha_sitstand.onnx` | `de4900e155f7892c01fa0e5078b8fa6d17cc5692022c0a982b0642610c911435` | `2026-12-12_02-20-35_hd1910_m6_luwu/model_14999.pt` |
| `ground_pick` | official | `alpha_ground_pick.onnx` | `9ee47ada26b66ce8f4ef01f69401346b1df20a98bf3b5375cf86af5b3f075e4c` | `2026-12-12_08-57-54_hd1910_m6_luwu/model_19999.pt` |
| `kick_left` | none | — | — | 未导出（没有 checkpoint） |
| `kick_right` | official | `ball_kick_right.onnx` | `b8c235f2301647b3d2b9f8058de442e7ac6ca5aaae00bc2a057c09a9552f08c2` | `2026-12-13_12-36-23_hd1910_m6_luwu/model_9999.pt` |
| `roulade` | official | `roulade.onnx` | `8b6de322dd216ba329e6ad67131d1df8cc5e00a31fb45661bc07a2e49e18d38b` | `2026-12-13_23-01-15_hd1910_m6_luwu/model_9999.pt` |

注意：

- `policy_set/manifest.json` 是 `robotd` 读取的槽位清单；原样副本在 [`policy_set/manifest.json`](policy_set/manifest.json)。导出源 `src_files/manifest.json` 形状不同，只作训练溯源，保存在 [`policy_export_provenance.json`](policy_export_provenance.json)。
- **12/8 的旧 `walk.onnx` 不是当前 walk 槽**。它仍保存在 `microduck_build/identification/assets/policy/walk.onnx`（793820 字节，SHA-256 `7df6505de894fc075833f5f7c7085120da76e36f975145507b62d9e987f982bd`，run `2026-12-04_11-28-56_hd1910_m6_luwu/model_49999.pt`），可单独回滚对照。
- 导出源 `Skill/exports/policy_set/README.md` 中“gain 保持出厂 200 先试”的通用说明不适用于本机；本机已验证的覆盖值以 §3 为准。

## 5. 舵机零位与保存姿态

完整机器可读副本在 [`calibration.json`](calibration.json)。

- 2026-12-15 13:49 通过回放当天四次校准的 `deltas` 恢复到 **11:34:21 最后一次校准之后** 的偏移；`robotd` 回读验证 **15/15 OK**。
- `EEPROM reg 31` 偏移（`signed_offset` / `raw_u16`）：

| ID | 关节 | signed | raw |
|---:|---|---:|---:|
| 10 | R_hip_yaw | +241 | 241 |
| 11 | R_hip_roll | -1712 | 34480 |
| 12 | R_hip_pitch | -440 | 33208 |
| 13 | R_knee | -224 | 32992 |
| 14 | R_ankle | +1659 | 1659 |
| 20 | L_hip_yaw | -1335 | 34103 |
| 21 | L_hip_roll | -856 | 33624 |
| 22 | L_hip_pitch | -1108 | 33876 |
| 23 | L_knee | -1915 | 34683 |
| 24 | L_ankle | -1932 | 34700 |
| 30 | neck_pitch | -621 | 33389 |
| 31 | head_pitch | +1845 | 1845 |
| 32 | head_yaw | +869 | 869 |
| 33 | head_roll | -1701 | 34469 |
| 34 | mouth | +558 | 558 |

- 保存姿态 `servo-web/poses/站-2026-09-20.json` 与 `缩-2026-09-20.json` 已同步恢复到同一时点，数值见 `calibration.json` 的 `poses`。
- 这些是**本台机器当天最后一次校准后的值**，不是出厂坐标，也不能当作另一台机器的标准值。`Kd=0`（reg 22/51）和头部限位仍沿用 2026-12-08 快照记录的硬件配置，本次未改。
- 原始校准备份仍留在板端 `/home/user/dev/duck/tools/servo-web/calib/undone-eeprom-*.json`，不纳入 Git（运行时数据）。

## 6. 当前已部署的驱动力上限（与源码 HEAD 的区别）

- 板上实际运行的 `c20ac764` 中，8080 网页摇杆满偏仍会发 `vx = 0.3 m/s`、`vyaw = 1.5 rad/s`。
- 12/8 的受控行走使用 `policy_watch --push 0.15,0,0`，只发 `vx = 0.15 m/s`。
- 源码 `f0e6e5fd` 已把网页 `MAX_LINEAR` 降到 `0.15`，但**未编译、未部署**，故不在本运行快照中。
- 手机 App 不受 `[pad_drive]` 限制：HarmonyOS 硬编码 `MAX_V = 0.25 m/s`，Android 硬编码 `MAX_VX = 0.25 m/s`。它们都直接发 `robot.move`，不走 `padd`。

## 7. 已知失效边界与测试证据（2026-12-15）

1. **装头顶盖 → 前倒**：恢复 12/8 参数、零位/姿态并关闭 idle 后仍复现；`gain=12` 时约 0.5 s 因总电流接近 9.9 A 被保护终止。
2. **`gain=20`（P=10）装盖也不解决**：一次 `vx=0.15 m/s` 受控轨迹只走约 `1.68 s`、前进约 `10 cm`；倾角从约 `1°` 增至 `>30°`，总电流常在 `7～10 A`、末端约 `16.5 A`，多关节目标/实际误差超过 `30°`，最终 limp/前倒。
3. **拆顶盖 → 可走**：`gain=12` 用户实测可走；策略切到 §4 最新集后同样可走（无顶盖），之后报告速度比 12/8 快。
4. **不是零点/静态 IMU**：恢复最后校准后装盖仍倒；静止陀螺仪读数约 `0.003～0.007 rad/s`，P=6、D=0 正常。
5. **不是 idle 单独造成**：关 idle 后仍倒；但 idle 的头部环顾会作为额外扰动触发前倾，装盖时不要用 idle 做行走验证。

分析归因：头顶盖增加高位质量/惯量并把重心推向前上方，使原本余量很小的头部负载超出当前舵机力矩与步态相位裕度；具体干涉/减重要求见会话分析和后续测量。

## 8. 复用/回滚提示

- `robotd.etc.toml` 是 **0.24.1** 的完整 profile，不要原样覆盖到旧 0.17.2 固件（字段/语义不同；旧版见 `../本机配置-2026-12-08.md`）。
- `robotd.var.toml` 的 `stand` 绝对路径含本机 release 名；换 bundle 后改指向 `/opt/robot/policies/current/alpha_stand.onnx` 重新 `policy load` 即可。
- `calibration.json` 仅作追溯和本机恢复依据，不应直接写进另一台机器；写 EEPROM 前先备份并确认总线空闲。
- 如果要把旧 12/8 策略作为 walk 槽回滚：板端 `/opt/robot/policies/custom/walk-20261208.onnx` 与 `identification/assets/policy/walk.onnx` 是同一文件，可用 `robotctl policy load walk <path>`；但本存档的当前槽位仍是 §4 最新集。
