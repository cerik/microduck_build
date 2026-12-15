# imu_to_dxl 固件 0.2.0

用于自制 **STM32G031F8P6 + LSM6DSV16X** 小板（硬件基线 V1，2026-09-08 含 J4/J5 和 RX_EN）。0.2.0 起实现飞特 SCS/STS 从机协议：ID 200、1 Mbps、地址 56 的 15 字节块、sync_read 排队（0.1.0 为 Dynamixel 2.0）；数据流 LSM6DSV16X → SPI1 → STM32 → USART2 + 外部缓冲 → 单线半双工总线 → Linux 主控。代码不驱动舵机、不写 MCU Option Bytes、不写固件配置到 Flash。真总线/舵机尚未实测；验证边界见 [VALIDATION.md](VALIDATION.md)，第三方版本见 [DEPENDENCIES.md](DEPENDENCIES.md)。

## 1. 构建与烧录（Keil + J-Link）

1. 打开 `MDK-ARM/imu_to_dxl_jlink.uvprojx`（ST-LINK 配置保留在 `MDK-ARM/imu_to_dxl.uvprojx`）。
2. Keil 中选择已合法安装的 Arm Compiler 6（验证过 6.24、6.22；CMSIS 6 头文件要求 ≥6.10，6.7 会报 `cmsis_clang.h` 找不到）和 `STM32G031F8Px` 器件包。
3. 按 **F7** 编译；烧录产物 [`Build/imu_to_dxl.hex`](Build/imu_to_dxl.hex)（唯一保留预编译产物；从 `0x08000000` 起 10,724 字节，SHA-256 `66bc7c532f5a1ad87e3dfff71a4b51f8c4f20840a8f62436874fa5b7c665938e`），`.axf` 用于源码断点；`.map`/`.bin` 被 `.gitignore` 排除。
4. Debug → Settings 选自己的 J-Link，核对 SWD、STM32G0xx 64KB Flash 算法、Run to main；保留 `JLinkSettings.JLinkScript`（连接和复位后 100 kHz）——首板 4 MHz 下载曾失败，初次建议 100 kHz。
5. 按 **Ctrl+F5** 进调试停在 `main`；**F10** 单步跳过、**F11** 进入、**F5** 运行。连续通信测试须全速运行（暂停会改变采样与总线时序）。

VS Code：打开本目录编辑源码，终端执行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\Tools\build.ps1`（默认编译器 `E:\Keil_v5\ARM\ARMCLANG` 仅为示例，其他电脑加 `-ToolchainRoot <Arm Compiler>`）；无需 CubeMX/CubeIDE/GCC，源码自带 CMSIS 与 ST IMU 驱动，首次构建无需联网。构建会替换 `Build` 中预编译固件，需保留网页基线时先备份原产物。

## 2. 接线与默认硬件配置

- **J3**（以 [原理图 PDF](../imu_to_dxl-原理图.pdf) 和实板网络为准）：1=GND、2=SWDCLK、3=SWDIO、4=UART_RX（U1 脚17）→USB-TTL TX（3.3V）、5=UART_TX（U1 脚16）→USB-TTL RX（3.3V）、6=3.3V（调试器电压参考，勿接 5V）。SWD 用 1、2、3、6 脚，勿将旧 4 针排线整排插 1–4（第4脚是串口输入）；J3 无 NRST。
- **J1/J2**：1=GND、2=VDD_BUS、3=DATA；**J4/J5**：1=DATA、2=VDD_BUS、3=GND。总线测试需单线半双工 USB 适配器（URT-2 等）；普通 USB-TTL 仅用于 J3 日志。调试器带电源输出时勿与另一电源盲目并联。

| 功能 | 芯片引脚 / 配置 |
|---|---|
| MCU | STM32G031F8P6 TSSOP20，64KB Flash / 8KB RAM；HSI16→PLL M=1、N=8、R=2，64MHz，Flash 2 wait states；`BOARD_USE_HSE_BYPASS=1` 时 X1 16MHz 有源时钟接封装脚2，启动失败回退 HSI 并记录状态；PLL 启动异常时保留 HSI16 运行（SPI 降为 0.5MHz），属故障诊断模式，不作验收配置 |
| IMU SPI | SPI1 mode3、8bit、软件 CS，64MHz 下 2MHz；PA4=CS、PA5=SCK、PA6=MISO、PA7=MOSI；首版轮询 FIFO，PA0/封装脚15 中断暂不用 |
| 总线/DE/RX_EN | USART2 PA2=TX、PA3=RX，AF1，1Mbps 8N1，不启用 USART 单引脚 HDSEL；DE PA1→U3.1 `1OE#` 低有效（等 USART TC 后释放）；RX_EN PB7→U3.7 `2OE` 高有效（发送期间关、PA3 上拉；PB8 保持模拟输入） |
| 调试/SWD/看门狗 | USART1 PA9/PA10 经 SYSCFG 重映射到封装脚16/17，115200 8N1（`BOARD_LOG_UART_SWAP=0`）；SWD PA13=SWDIO、PA14=SWCLK；看门狗默认开约 2 s，调试暂停冻结 |

## 3. 上电与验收步骤

1. 核实硬件版本、J3 方向及电源；单板限流上电，检查 3.3V、短路、发热和复位。
2. SWD 识别 STM32，下载 HEX；确认可在 `main` 断点、复位和断电重启都能启动。
3. 接 J3 日志串口 115200/8N1：应输出版本信息，每秒输出 ready、id、错误和数据；`s` 打印状态、`l` 切换周期日志、`r` 重新初始化 IMU、`?` 帮助。
4. 检查 `WHO_AM_I=0x70`、ready=1、采样计数增长；翻面/转动三轴核对加速度与姿态方向。
5. 只接 IMU 的总线（URT-2 等半双工适配器）跑 [`imu200/imu200.py`](../../../imu/imu200/imu200.py) `check --port COMx --only-imu`（即 `python tools/imu200/imu200.py ...`）；再接舵机跑完整 `check`（13 项逐条 PASS/FAIL，判据照主控源码；需 Python 3.10+、pyserial，日志在 `tools/imu200/logs/`，J3 日志口不响应总线指令；`imu200.py demo` 可无硬件运行）。
6. 用逻辑分析仪检查 1Mbps、DE 极性、最后停止位后释放、RX 恢复及最坏回复延迟。
7. 接入一个舵机再接入完整总线；ID200 放在 Sync Read 列表第一位（与官方 `bus.rs` 相同）。记录错误、丢包、FIFO 与采样年龄。
8. 完成主控失效处理和安装方向核对后，再做支撑状态下的整机联调；主控须读诊断 `ready`、采样计数和年龄并处理全零姿态。

## 4. 协议、寄存器与 IMU 行为

- 帧格式 `FF FF ID LEN INSTR 参数… CHK`，`CHK = ~(ID+LEN+INSTR+Σ参数)`，无字节填充；载荷可含 `FF FF`，接收按长度收完再验校验和，错则丢 1 字节重找帧头。各指令应答：`SYNC_READ 0x82`（广播）在列表第 k 位时，k=0 收完指令 50 µs 后发，k>0 等前 k 个设备应答帧（ID 匹配、长度对、第5字节非指令码），1 ms 无声判前序离线跳过；`PING`/`READ`（单播）回状态/数据（ERROR 恒 0；广播 PING 不答）；单播 `WRITE`/`REG_WRITE` 回 ACK 并忽略；`ACTION 0x06/0x09/0x0A/0x0B` 回 ACK 不动作；`REBOOT 0x08` 不答并真重启；`SYNC_WRITE` 及其它广播不答。
- 时序（推断值，待实测）：T_resp 50 µs；帧内字节间隙 >500 µs 丢残帧；排队总线静默 1 ms 判前设备离线；轮次 25 ms 放弃；到点晚 2 ms 发不出则放弃；发送前原子查 RX/USART BUSY/故障，忙则放弃。RX 中断仅溢出（ORE）清空，噪声/帧错仅计数。多字节字段全部小端。
- 寄存器：0/1=固件版本 0.2（主/次）；3=型号 `0x4D44`；5=ID 200；6=波特率 0（1Mbps）；8=应答状态级别 1；**56=15 字节主控块**（gyro XYZ int16 17.5 mdps/LSB、四元数 XYZ binary16、采样计数 u8、状态位、保留 0；原始轴序不做坐标变换）；124=gyro XYZ（±500dps）、130=quat XYZ（binary16，W 主控重建）、136=accel XYZ（±4g）；142=姿态采样计数低8位；143=状态位（bit0 ready、bit1 configured、bit2 error）；144/145=WHO_AM_I/错误码；146/147=时钟状态/看门狗开关；148/152/156=姿态/gyro/accel 计数；160/164/168=uptime/gyro年龄/姿态年龄 ms；172/176/180/184=SPI错/FIFO溢出/非法四元数/恢复次数；188/192/196/200=RX队列溢出/UART错/校验和错/非法包；204/208/212/216=收包超时/有效收包/实际发包/取消应答；220/224/228/232=RCC复位原因/主频Hz/TX超时/日志丢弃；236=诊断表版本 2；240=跳过离线设备次数；244=总线忙放弃应答次数。其余读 0、写 ACK 不生效（重初始化 IMU 用 J3 串口 `r`）。
- 块 status（byte13）：BIT0 融合未就绪（四元数全 0）；BIT1 IMU 通信失败（SPI/复位超时/配置/过期/FIFO）；BIT2 自检失败（WHO_AM_I 不对）；BIT3 两次读块间刷新 ≥4 次（120Hz 采样、50Hz 读正常 2~3 次）。错误码（`imu.h`）：0 正常、1 启动、2 SPI、3 身份、4 复位超时、5 配置、6 过期、7 FIFO、8 四元数。时钟状态：0=HSI PLL、1=HSE PLL、2=HSE 失败回退 HSI PLL、3=PLL 失败 HSI16、4=切换失败回退。
- IMU：WHO_AM_I=`0x70`；加速度 ±4g 0.122mg/LSB，陀螺 ±500dps 17.5mdps/LSB；加速度/陀螺/SFLP/FIFO 批处理均 120Hz 供 50Hz 主控；FIFO 按标签区分，每轮最多 16 条；初始化/SPI/FIFO 溢出/数据过期时 `ready=0`，约 1 s 自动重试；gyro 或 quaternion 任一 >100ms 未更新即失效；有效单位姿态仅将 x 半精度设为负零 `0x8000`，未就绪全零；不保存实测偏置（SFLP 从上电默认估计）、不提供绝对航向；安装旋转留给主控；官方主控收到全零姿态可能保留上次姿态且 `ready()` 不自动撤销，主控须读诊断 ready/采样计数/年龄并处理失效。
- 观察器：SWD/J-Link 从 HEX 解码 `0x08000000` 起 10,724 字节并校验上述 SHA-256 及板上镜像；仅此基线可用 RAM 布局 `sample=0x2000006C`（60 字节）、`tick=0x20000A34`（4 字节，按 0.2.0 MAP 核对）；改固件须重审校验值与符号地址/大小。调试台 [`servo-web`](../../../servo/servo-web) 可用 `--imu-bus`（舵机总线）、`--imu-swd`（ST-Link/DAPLink）、`--imu-jlink`（J-Link）叠加姿态。

## 5. 工程内容、验证与资料

- 工程：`Core/Inc/board_config.h`（板级开关/时钟/波特率/SPI）；`Core/Src/{board.c,imu.c,protocol.c,control_table.c,main.c}`；`Drivers/` 固定版本 ST/CMSIS 源码与许可证；`MDK-ARM/` Keil 工程、链接布局、J-Link 脚本；`Tests/` 无板测试（`bus_sim_test.py` 将真协议编为 DLL 挂模拟总线，用 [`imu200`](../../../imu/imu200) `check` 判据）。无动态内存/RTOS/HAL；外部总线中断环形队列、日志独立中断队列。
- 主机验证：在 **x64 Native Tools Command Prompt / Developer PowerShell** 运行 `Tools/test.ps1`（要求 `cl` 在 PATH；可传 `-PythonExe`；单独 `.cmd` 可把 `vcvars64.bat` 完整路径作第一参数；不安装编译器、不连硬件）。SPI/FIFO 测试用模拟寄存器和时间，不等同芯片实测。记录见 [VALIDATION.md](VALIDATION.md)，第三方源版本见 [DEPENDENCIES.md](DEPENDENCIES.md)。
- 待实板确认：电源与装配、HSI 波特率误差、SPI 模式/边沿/片选时序、TX 使能时序、总线电气电平、FIFO 更新率、SFLP 初始收敛与坐标方向、温漂、看门狗恢复及长时间共线运行。软件测试通过不能替代这些验收。
- 资料：[本板硬件](../README.md)、[总线协议](../总线协议.md)、[STM32G031 数据手册](https://www.st.com/resource/en/datasheet/stm32g031f8.pdf)、[LSM6DSV16X 数据手册](https://www.st.com/resource/en/datasheet/lsm6dsv16x.pdf)、[ST IMU 驱动](https://github.com/STMicroelectronics/lsm6dsv16x-pid)、飞特《SCS 通信协议》与内存表 [`docs/飞特资料/`](../../../docs/飞特资料/)、上游主控接口 [bus.rs](https://github.com/pollen-robotics/microduck/blob/5984efb770855432b03dafd3d879e9929981e45b/duck-control/src/bus.rs)。本项目新写代码按 MIT 许可提供，第三方文件保留各自版权与许可（见各 Drivers 目录）。
