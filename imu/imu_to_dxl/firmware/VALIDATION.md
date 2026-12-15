# 固件验证记录

对象：imu_to_dxl 0.2.0（飞特协议），STM32G031F8P6 + LSM6DSV16X。

## 1. 构建与镜像判据

前提：Keil MDK 5.41 + Arm Compiler 6.22（或 `Tools/build.ps1`，需 MSVC x64 Native Tools / Developer PowerShell 且 `cl` 在 PATH；测试不改硬件）。构建判据：0 错误，0 警告（`-Wall -Wextra`）。

| 项目 | 判据 / 结果 |
|---|---|
| Flash / RAM | Flash 10,724 / 65,536 字节；RAM 含 2 KiB 栈 4,664 / 8,192 字节 |
| HEX 解码镜像 | `0x08000000` 起 10,724 字节，SHA-256 `66bc7c532f5a1ad87e3dfff71a4b51f8c4f20840a8f62436874fa5b7c665938e` |
| MAP 符号（仅此基线） | `sample=0x2000006C`（60 字节，imu.o）、`tick_ms=0x20000A34`（4 字节，board.o）；`tools/servo-web/imu_bridge.py` 按其 MAP 校验 |

改固件后须重新审核 Flash 校验值与两符号地址/大小，不能沿用旧地址；J-Link/SWD 观察器按哈希只认此镜像。

## 2. 桌面测试（MSVC，无硬件）

在 **x64 Native Tools Command Prompt / Developer PowerShell** 运行 `Tools/test.ps1`（可传 `-PythonExe`；单独 `.cmd` 可传 `vcvars64.bat` 完整路径；需自行安装 MSVC 与 Python）。

| 测试 | 判据 | 覆盖 |
|---|---|---|
| `Tests/protocol_test.c` | 104 checks，0 failures | 总线协议 §10 测试向量逐字节、各指令应答、sync_read 排队（等前序/跳离线/被取消/超时）、名单校验、校验和重同步、假帧头、字节间隙、让位与过期、时间戳回绕 |
| 变异测试 | 9/9 植入 bug 被抓 | ERROR 字节、排队、重同步、广播 PING、让位、长度识别、T_resp、跳过空档、主控指令误判 |
| `Tests/control_table_test.c` | 32 checks 通过 | 块布局、未就绪全 0、状态位 BIT0–3、BIT3 跨读取计数与重初始化、诊断区、越界 |
| IMU 模拟测试 | 16 场景通过 | 身份错误、缺件、配置回读失败、FIFO、浮点边界、冻结、自动恢复、快照过期 |
| `Tests/bus_sim_test.py`（真协议 C 编 DLL 挂模拟总线） | **24/24** | `imu200.py check` 主控判据全过（计数每帧 +2~3、12 字节窗口最长相同 3–4 帧、约 75/80 帧被接受）；抢话 0 次；16 设备 sync_read 虚拟总线 p99 ≈3.9 ms（模拟舵机 T_resp 30 µs；协议逻辑 T_resp 50 µs，CPU 未计）；ID200 居中/前序离线顺序正确；调试台 `--imu-bus` live |

## 3. 实板验证（原开发板）

1. 0.2.0 板（ST-LINK/V2）：CubeProgrammer 烧录并读回校验；断电重启后 pyOCD 读 RAM。
2. 0.2.0 判据：`WHO_AM_I=0x70`、`ready=1`、约 121 Hz、SPI/FIFO/四元数错误 0；协议上下文空闲、收发计数全 0（未接总线）；J3 日志 115200/8N1。
3. 0.1.0 基线（原开发板）：J-Link 100 kHz SWD 连接、烧录及读回校验通过；Keil 可停在 `main`；64MHz 时钟与 IMU 采样正常；浏览器经 J-Link 读取真实姿态约 20 Hz；参考电压约 3.29 V（非电流/纹波/温升测量）。
4. J-Link 9.78 建连会重启板上程序；网页归零仅改显示参考，不写校准参数。
5. 板上若为审查前版本，用 SWD/J-Link 观察器前须重烧仓库 HEX（观察器按哈希只认此版）。
6. 空片首次烧录后软件复位会进 ST Bootloader（`FLASH_ACR.EMPTY` 仅上电更新），需断电重启一次才跑用户程序。

## 4. 尚未完成的验收

- 外部单线半双工总线与舵机：跑 `tools/imu200/imu200.py check --port COMx`，先量飞特舵机 T_resp；电气查 1Mbps、DE 释放、电平、共线抗干扰与最坏应答延迟（逻辑分析仪）。接收中断仅溢出清空、噪声/帧错仅计数为寄存器级改动，主机测试覆盖不到，需真总线验。
- 安装坐标、温漂、SFLP 长期收敛、栈高水位、看门狗恢复、长时间稳定性。
- 正式运动前主控须读诊断状态并处理数据过期；单板返回全零姿态不等于整机具有自动停车能力。不声称已完成整机站立、运动或飞特真总线验收。
