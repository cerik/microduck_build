# microduck_build

Microduck（HD-1910-C001 + 髋部水平 MD-HUB-IMU-01 FT6）的装机、检测、标定与部署工具；不承担 MCU 固件编译或 RL 训练。当前操作入口见 [docs/README.md](docs/README.md)。

## 目录

| 目录 | 内容 |
|---|---|
| `microduck-3Board/imu-source/` | 当前 STM32G031 + LSM6DSV16X FT6 固件；`microduck-3Board/MD-HUB-IMU-01/` 是髋部 HUB/IMU PCB；`imu/imu200/` 是 ID 200 的旧工具代码，当前主板应用应按水平安装验收 |
| `servo/` | `servo-web` 网页调试台（滑块+3D、校零/折叠校准、寄存器导出/写入、只读体检、IMU 叠加）；`hd1910-tester` Rust CLI（scan/dump/monitor/参数读写，含 TUTORIAL 与规格书）；`fold_contact` 官方折叠接触角；`feetech-fd` 官方 FD 软件 + CH340 驱动（解压 `FD1.9.8.5(250729).7z`，波特率 1000000）；`tools/` servo-bench、URT-2 单颗 ping、头部限位、soak |
| `radxa/` | Zero 3W 做卡、WiFi 预置、镜像核验、联网/摄像头/HAT 排查（见 `radxa/镜像使用说明.md`）；`tools/` netplan 换网/双地址、USB-C 串口控制台 |
| `identification/` | 系统辨识与闭环验收：`board_check` / `step_resp` / `analyze_walk` / `rollout` 等 |
| `policy/` · `docs/` | `policy/tools/` 上板 watchdog、状态抓取、观测/跟踪误差离线分析；`docs/` `bringup/` 上机顺序、`reference/` 本机配置、`policy/` 上板记录与训练参数、`measurements/` 重心、`build/` 交叉编译部署、`飞特资料/` 飞特 SCS 协议/内存表/指令生成表 |
| `tools/doc-export/` | Markdown → DOCX / PDF 导出 |

## 工具边界（首选）

| 要做什么 | 首选 | 说明 |
|---|---|---|
| 图形化调试、0x0B 校准、3D、IMU 叠加 | `servo/servo-web` | 浏览器 + pyserial；`--imu-bus/--imu-swd/--imu-jlink` |
| 无头扫描/寄存器/PID；台架批量、soak、头部限位 | `servo/hd1910-tester` · `servo/tools/` | `servo-bench.py` 写操作要 `--yes`；`head-limits.py` 写 EEPROM 后用 REBOOT 验证 |
| 只读体检 / Kd 检查 | `servo/servo-web/servo_report.py` · `servo_kd.py` | `servo_report.py` 含 Kd 非 0 报警 |
| 板端 60 秒总检 | `identification/tools/board_check.py` | 舵机 + robotd + IMU |
| IMU 验收 / 单关节阶跃 | `identification/tools/hip_bench.py`、`imu/imu200` | FT6 总线只读验收、双秤重心计算和离线阶跃响应分析；真实舵机阶跃前先查对应舵机工具和防护要求 |
| 厂商 Windows GUI | `servo/feetech-fd` | 备用，与 servo-web 重叠 |

## 关键命令

```bash
cd imu/imu200 && python imu200.py check --port COM6     # 总线侧解码+真板一致性；python imu200.py demo 无硬件
cd servo/servo-web && pip install -r requirements.txt && python server.py --port COM5  # 或 --fake 无硬件
python servo_report.py --port COM5                      # 只读体检（保护/温度/电压/电流/偏移/限位/Kd）
python servo_kd.py --port COM5                          # 干跑；--apply 写 EEPROM 22 + 运行 51
sudo python3 identification/tools/board_check.py --all   # 60 秒总检；另有 --regs-only / --live-only
sudo python3 identification/tools/step_resp.py --id 23 --step 10
cd servo/hd1910-tester && cargo run -- scan             # 或 dump / monitor
cd servo/fold_contact && python fold_contact.py --mjcf <microduck_rl>/src/mjlab_microduck/robot/microduck/robot_walk.xml  # 需 mujoco + python-fcl
sudo bash radxa/build-armbian-card.sh Armbian_xxx.img.xz radxa/card.conf  # Linux/WSL；Windows 改 radxa/card.conf 后运行 radxa/make-card.ps1（需 WSL2）
```

舵机 ID、零位及各关节方向以当前装配实测为准。HD-1910 的运行 P 由部署 `gain × p_scale` 控制。不要从旧机器复制 EEPROM 偏移、方向表或策略快照。HD-1910 的 D 增益要按当前行走模型/部署验收为 0。详见 [舵机工具说明](servo/servo-web/README.md) 和[当前系统适配指南](docs/measurements/髋部FT6与HD1910行走适配.md)。

## 环境

- Python 3.12（`identification` 要求 `>=3.12,<3.13`）；`servo/servo-web` 与 `identification` 分别 `pip install -r requirements.txt`。
- BAM 坑：PyPI `better-actuator-models==1.0.1` 的 `MujocoController` 参数名 `vin_drop_gain`，而 `mdid/infer_policy.py` 用 `vin_drop_resistance`；跑仿真工具改用本地 `bam` 仓库（`PYTHONPATH=<bam 仓库>`）。
- Rust：`cargo`（`servo/hd1910-tester`，无硬件可 `cargo test`）。

## 许可与第三方声明

原创代码 Apache-2.0；第三方组件、上游模型与 3D 模型许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。`servo/servo-web/model/` 为上游 MJCF/STL 衍生作品，遵循 **CC BY-NC-SA 4.0**，仅供学习/研究与个人复刻，**禁止商用**，不能当作最新打印件。完整署名见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [LICENSE](LICENSE)。
