# Microduck 上机文档

按 01→05 顺序做，06 排障；打包/部署套件在 `~/dev/microduck_build/radxa/deploy/`，台架工具在 [servo/tools/](../../servo/tools/)，网页调试台在 [servo/servo-web/](../../servo/servo-web/)。

## 文档
[01 整机接线](01-整机接线.md)：电源、保险、共地、HAT 与舵机接线 · [02 舵机](02-舵机-配置与校准.md)：改 ID、波特率、开保护、Kd=0、方向、中位校准、验收、换舵机、过载恢复 · [03 IMU](03-IMU-安装与朝向.md)：位置、朝向、3 根线、`mount`、三姿态 · [04 板端](04-板端安装与验收.md)：`robotd.toml` 汇总、总验收、断电顺序 · [05 Radxa](05-RadxaZero3W.md)：Armbian、overlay、部署包、安装、验收、网页遥控 · [06 调试控制台](06-RadxaZero3W-调试控制台.md)：UART3/UART5/USB-C · [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md)：第三方来源与许可

## 物料清单
| 类别 | 型号 | 数量 | 备注 |
|---|---|---|---|
| 主控+存储 | Radxa Zero 3W（RK3566，4 GB）+ 官方 RPI Robot HAT；高耐久 microSD 32/64 GB | 1+1 | HAT 供板子 5 V 并出三路舵机口；普通卡会读超时 |
| 舵机+转接 | Feetech HD-1910-C001；FE-URT-2（USB 版） | 15+1 | 出厂 ID 全 1、1 Mbps，装车前必须改 ID（[02](02-舵机-配置与校准.md)）；URT-2 仅台架改 ID/校准，上机后由 HAT 出舵机口 |
| IMU | `DK_IMU2TTL`（内含 LSM6DSV16X，按舵机协议应答） | 1 | 挂舵机总线，ID 必须 `200`；非 I²C 模块 |
| 电源+保护 | NP-F550 2S（6.6–8.4 V）；5 V 降压 ≥ 3 A（UBEC）；5 A 保险丝 + 电源开关 | 各 1 | HD-1910 上限 8.4 V，满电零余量；UBEC 给板子，舵机走电池原压；锂电短路会喷火 |
| 音频+USB | USB 声卡（带麦更好）；USB-C → USB-A **数据型**转接头 | 各 1 | `pet-detect` 需要麦克风；转接头只给声卡，很多 C 转 A 仅充电 |
| 线材+开关+可选 | 18–20 AWG 硅胶线、2.0 mm 舵机线；轻触/船型开关（PB4 检测）；VL53L5CX、IMX219、NFC 读卡器 | —/1/— | 舵机主干别用杜邦线；开关低有效、对地闭合；可选件本套文档不覆盖 |
台架另需：可调直流电源（0–12 V / 5 A，带限流）、万用表、直角尺、Type-C 数据线。
## 三台机器与接线
电脑（Windows）：舵机改 ID/波特率/校准、烧 SD 卡，需 URT-2 Type-C、读卡器；板子（Radxa Zero 3W）：跑 `robotd`，接舵机、IMU、声卡，需烧好卡的 microSD；编译机（虚拟机/Linux）：交叉编译 `robotd` 等，需 Rust、`cargo-zigbuild`、zig。
接线不同：**台架**（改 ID/校准）URT-2 Type-C 插电脑、排针一根不接；**整机** Type-C 空着永远不插、排针接板子 `PB0`/`PB1`/`GND`。
## 安装顺序
| # | 阶段 | 在哪 | 做完的标志 | 看哪 |
|---|---|---|---|---|
| 1 | 15 颗改 ID + 开保护 | 电脑 | 每颗按自己 ID 搜到 | [02](02-舵机-配置与校准.md) |
| 2 | 中位校准 + Kd=0 | 电脑 | 15 颗读数对上官方折叠 | [02](02-舵机-配置与校准.md) |
| 3–4 | 烧卡、联网、装部署包、装服务 | 板子 | 重启后 `/dev/ttyS2` 在；`systemctl is-enabled robotd` = enabled | [05](05-RadxaZero3W.md) |
| 5–6 | 电源共地、舵机总线接 UART2 | 实物 | 通断全通、5 V 极性对；单颗 ping 通、15 颗 `missed=0` | [01](01-整机接线.md) · [02](02-舵机-配置与校准.md) |
| 7 | IMU 上机 + 三姿态验收 | 实物 | 直立/前倾 90°/侧躺 90° 的 `gravity` 三个方向都对 | [03](03-IMU-安装与朝向.md) |
| 8–9 | 改 `robotd.toml`、`robot init`、导入策略 | 板子 | 吊架 2 秒到站姿不抖不反向；`robotctl health` 里策略在跑 | [04](04-板端安装与验收.md) · [05](05-RadxaZero3W.md) |

第 1、2 步不需要板子，先做；3/4 与 5/6 可并行。
## 工具（详表见 [servo/tools/README.md](../../servo/tools/README.md)）
`servo-report.cmd` 15 颗体检（只读）· `servo-bench.cmd scan` 每颗读数/电压/温度/错误位（只读）· `servo-bench.cmd pose` 实时刷 15 读数（只读）· `servo-bench.cmd configure` 干跑看保护/限位（只读）· `servo-bench.cmd configure --yes` 写保护+放开角度限位（写 EEPROM）· `start-servo-web.cmd` 网页调试台（3D 鸭子、滑块、方向 ±、一键校准）· `urt2-servo-ping.py` 单颗验证（板端 `--port /dev/ttyS2 --id 30`，只读）· `imu/tools/lsm6dsv16x-fifo-probe.py` IMU FIFO 探针（只读）· `servo/tools/head-limits.py` 头部 4 颗角度硬限位（写 EEPROM，需 reboot 验证）

## 最容易做错
| 做错 | 后果 | 正确做法 |
|---|---|---|
| 两腿串成一条线 | 下游电流全过前一颗舵机的 5264 连接器，掉线发烫 | 三路各插 HAT 一个舵机口，别跨链串（[01](01-整机接线.md)） |
| 舵机线直插 HAT | HAT 是 JST EH 2.5 mm（1=GND），舵机是 AMP 2.0（1=Signal），**直插就是反接电源**，可能烧舵机 | 做 1↔3 交叉转接线，插前用万用表验（[01](01-整机接线.md)） |
| IMU 装歪不做三姿态验收 | 不报错，只是站不稳、走不动 | 直立/前倾 90°/侧躺 90° 三个 `gravity` 都对（[03](03-IMU-安装与朝向.md)） |
| `[bus.imu] gyro_lsb_per_dps` 留默认值 | 角速度只有真值 28.7%，`health` 正常但一给速度就栽 | 必须写 `16.4`（[03](03-IMU-安装与朝向.md)） |

漏做：15 颗舵机从未中位校准 → 出厂偏移 0，`robot init` 按错坐标顶机械止点，像“电源带不动”；见 [02](02-舵机-配置与校准.md)。

**本机实测**：板子 Radxa Zero 3W + 官方 RPI Robot HAT，`/dev/ttyS2` 1 Mbps；身体 IMU 走舵机总线（`[bus.imu] source = "bus"`，ID 200），头部 IMU 为 HAT 上 BMI088；舵机 15 颗 Feetech HD-1910，ID 20-24 / 30-34 / 10-14，固件 3.46；台架串口 COM17（FE-URT-2 CH343，1 Mbps）；供电 7.5 V 限流 5 A（空载实测 7.8–8.0 V）；校准状态见 [02](02-舵机-配置与校准.md)。
