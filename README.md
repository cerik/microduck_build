# microduck_build

Microduck（飞特 HD-1910 版）的**装机、检测、标定、部署工具集**。
这些工具不参与固件与策略训练，只负责把一台装好的鸭子调到能动、能量、能上板。

## 目录

| 目录 | 内容 |
|---|---|
| `imu/imu200/` | ID 200 IMU 小板：协议解码、假小板模拟、真板一致性检查 |
| `imu/imu_to_dxl/` | IMU 小板固件（STM32G031 + LSM6DSV16X）、总线协议、接线表、原理图 |
| `servo/servo-web/` | 网页舵机调试台：滑块 + 3D、一键校零/折叠校准、寄存器导出与写入、只读体检、IMU 姿态叠加 |
| `servo/hd1910-tester/` | Rust CLI：HD-1910 全寄存器扫描 / dump / 实时监控 / 参数读写；含 TUTORIAL 与规格书 |
| `servo/fold_contact/` | 官方折叠姿态的机械接触角，给零位/折叠校准做基准 |
| `servo/feetech-fd/` | 飞特官方 FD 调试软件 + CH340 驱动（Windows） |
| `servo/tools/` | 台架命令行：`servo-bench`、URT-2 单颗 ping、头部限位、总线 soak |
| `radxa/` | Radxa Zero 3W 做卡、WiFi 预置、镜像核验、联网/摄像头/HAT 排查记录 |
| `radxa/tools/` | 板端 netplan 换网/双地址、USB-C 串口控制台 |
| `identification/` | 系统辨识与闭环验收：`board_check` / `step_resp` / `analyze_walk` / `rollout` 等 |
| `policy/tools/` | 策略上板 watchdog、状态抓取、观测/跟踪误差离线分析 |
| `docs/bringup/` | 从散件到站起来的上机顺序（接线 → 舵机 → IMU → 板端验收） |
| `docs/reference/` | 本机实际配置快照 |
| `docs/policy/` | 策略上板测试记录、训练参数与物理特性对照 |
| `docs/measurements/` | 重心测量方法与结果图 |
| `docs/build/` | 编译机环境与交叉编译/部署记录 |
| `docs/飞特资料/` | 飞特 SCS 协议、STS/SMS 内存表、十六进制指令生成表 |
| `imu/tools/` | LSM6DSV16X FIFO 探针 |
| `tools/doc-export/` | Markdown → DOCX / PDF 导出 |

完整文档索引见 [`docs/README.md`](docs/README.md)。

## 工具边界（避免重复选错）

| 要做什么 | 首选 | 说明 |
|---|---|---|
| 图形化调试、0x0B 校准、3D | `servo/servo-web` | 浏览器 + pyserial |
| 无头扫描 / 寄存器 / PID | `servo/hd1910-tester` | Rust CLI，适合板端或无浏览器环境 |
| 台架批量扫描 / soak | `servo/tools/servo-bench.py` | 命令行；写操作要 `--yes` |
| 头部 4 颗硬限位 | `servo/tools/head-limits.py` | 写 EEPROM，用 REBOOT 验证 |
| Windows 只读体检 | `servo/servo-web/servo_report.py` | 含 Kd 非 0 报警 |
| 板端 60 秒总检 | `identification/tools/board_check.py` | 舵机 + robotd + IMU |
| IMU 小板一致性 | `imu/imu200` | 独立 CLI + 模拟器 |
| IMU 在网页里叠加 | `servo/servo-web --imu-bus/--imu-swd/--imu-jlink` | 与 `imu200` 共用判据 |
| 单关节阶跃 | `identification/tools/step_resp.py` | 纯 stdlib，上板跑 |
| 厂商 Windows GUI | `servo/feetech-fd` | 备用；与 servo-web 功能重叠 |

## 场景速查

### 1. 检测 / 校准 IMU

```bash
# 总线侧：解码 + 真板一致性检查（需 pyserial）
cd imu/imu200
python imu200.py check --port COM6
python imu200.py demo            # 不接硬件，假小板跑一遍

# 姿态侧：网页调试台顶栏选 IMU
cd servo/servo-web
pip install -r requirements.txt
python server.py --port COM5     # 或 --fake 无硬件
# 板子走舵机总线：--imu-bus；ST-Link/DAPLink：--imu-swd；J-Link：--imu-jlink

# 板上检查陀螺比例与轴符号（纯 stdlib，scp 到板子直接跑）
sudo python3 identification/tools/board_check.py --all
```

### 2. 检测 / 校准舵机

```bash
# 网页调试台：滑块、3D、0x0B 一键校准、改 ID、寄存器导出/写入
cd servo/servo-web
python server.py --port COM5
python servo_report.py --port COM5    # 只读体检（保护、温度、电压、电流、偏移、限位、Kd）
python servo_kd.py --port COM5        # 干跑：检查 Kd 是否为 0（D 增益，必须 0）
python servo_kd.py --port COM5 --apply  # 写 EEPROM 22 + 运行 51
python selftest.py                    # 协议级模拟器自检，不接硬件

# 网页里同样有：页头 Kd 徽标、D 增益面板（一键写 0）、舵机体检、板端配置

# HD-1910 寄存器 / 参数 CLI
cd servo/hd1910-tester
cargo run -- scan
cargo run -- dump
cargo run -- monitor

# 单关节阶跃响应（板上，纯 stdlib）
sudo python3 identification/tools/step_resp.py --id 23 --step 10

# 官方折叠接触角（零位基准，需 mujoco + python-fcl）
cd servo/fold_contact
python fold_contact.py --mjcf <microduck_rl>/src/mjlab_microduck/robot/microduck/robot_walk.xml
```

Windows 现场调试：解压 `servo/feetech-fd/FD1.9.8.5(250729).7z`，波特率 1000000，选 COM 口。

**HD-1910 必做参数**：Kd（D 增益，EEPROM `22` / 运行 `51`）必须为 `0`；P（`21/50`）不是 0，保持 20。
`/etc/robot/robotd.toml` 用 `[policy] gain=12`、`action_scale=1.0`（`12 × p_scale 0.5 = P 6`）。详见 [servo-web README](servo/servo-web/README.md) 的「HD-1910 必做参数」。

### 3. 检测 robot 配置

```bash
# 60 秒总检：15 颗舵机寄存器、sync_read 时序、/etc/robot/robotd.toml、
# 重力零偏、关节速度单位与符号、IMU 陀螺比例与轴符号
sudo python3 identification/tools/board_check.py --all
sudo python3 identification/tools/board_check.py --regs-only
sudo python3 identification/tools/board_check.py --live-only
```

### 4. Radxa Zero 3W 做卡 / 部署

```powershell
# Windows：先改 radxa/card.conf 的 WiFi，再右键 radxa/make-card.ps1 运行（需 WSL2）
```

```bash
# Linux / WSL
sudo bash radxa/build-armbian-card.sh Armbian_xxx.img.xz radxa/card.conf
```

烧卡、USB 串口登录、联网、批次的差异见 `radxa/镜像使用说明.md`；
镜像核验与排查记录见 `radxa/` 下的日期文档。

## 环境

- Python 3.12（`identification` 要求 `>=3.12,<3.13`）
- `servo/servo-web`：`pip install -r requirements.txt`（starlette / uvicorn / pyserial / numpy）
- `identification`：`pip install -r requirements.txt`（numpy / mujoco / onnxruntime / better-actuator-models==1.0.1）
  - 注意：当前 PyPI 的 `better-actuator-models==1.0.1` 的 `MujocoController` 参数名是 `vin_drop_gain`，而 `mdid/infer_policy.py` 用的是 `vin_drop_resistance`；跑仿真工具时改用本地 `bam` 仓库（`PYTHONPATH=<bam 仓库>`）。本仓库验证用的是本地 bam。
- Rust：`cargo`（`servo/hd1910-tester`，无硬件可 `cargo test`）

## 许可与第三方声明

- 本项目原创代码采用 Apache-2.0；第三方组件、上游模型与 3D 模型许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- `servo/servo-web/model/` 是上游 MJCF/STL 的衍生作品，遵循 **CC BY-NC-SA 4.0**，仅供学习、研究与个人复刻，**禁止商用**；不能当作最新打印件。
- 完整署名见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [LICENSE](LICENSE)。