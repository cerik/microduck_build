# imu_to_dxl 小板

第三方复刻件（非官方设计，未经实物验证）。本板挂在 1 Mbps 半双工舵机总线上，作为 **ID 200** 的飞特 SCS/STS 从机；主控读地址 56 的 15 字节块获取 IMU 数据（板载 LSM6DSV16X 片内 SFLP 直接输出四元数）。

## 文件与入口

| 文件 | 用途 |
|---|---|
| [imu_to_dxl-原理图.pdf](imu_to_dxl-原理图.pdf) | 原理图（引脚与封装以此为准） |
| [imu_to_dxl-接线表.md](imu_to_dxl-接线表.md) | 器件清单、网络表、引脚对应、接线步骤 |
| [firmware/](firmware/) | 固件 0.2.0、Keil 工程、主机测试、预编译 [`Build/imu_to_dxl.hex`](firmware/Build/imu_to_dxl.hex) |
| [firmware/README.md](firmware/README.md) | 构建/烧录步骤、寄存器与诊断、板到后的验收顺序 |
| [总线协议.md](总线协议.md) | 帧格式、15 字节块、时序、指令应答、测试向量、验收 |
| [servo-web](../../servo/servo-web) | 3D 姿态叠加调试台：`--imu-bus`（舵机总线，同一条 sync_read 读 ID 200 地址 56）、`--imu-swd`（ST-Link/DAPLink）、`--imu-jlink`（J-Link） |

## 器件与板卡

| 位号 | 器件 |
|---|---|
| U1 | STM32G031F8P6（TSSOP-20，64KB Flash / 8KB RAM） |
| U2 | LSM6DSV16XTR（LGA-14，SPI 四线 + 两路中断，WHO_AM_I=0x70） |
| U3 | SN74LVC2G241DCUR（VSSOP-8，双缓冲半双工收发） |
| U4 | HT7533-1（30V 输入，3.3V 输出） |
| F1 / D1 | PPTC MF-NSMF020X-2（24V / 200mA 保持）/ TVS SMF12A |
| R6 / D2 | 150Ω 串阻 / BZT52C5V1 5.1V 钳位（阴极接 DXL_BUS，阳极接地） |
| J1, J2 | B3B-EH-A（3P 2.5mm，Dynamixel / 官方 HAT 线） |
| J4, J5 | B3B-PH-K-S（3P 2.0mm，对口飞特 AMP2.0-3P） |
| J3 | SWD + 串口 6P 排针 PZ254V-11-06P |

- 板框 **45 × 22 mm**，2 层板，1 oz 铜，四角 R2；贴片件全在正面。
- 安装孔：**2 × M2 非金属化 φ2.2 mm**，对角放置；左下角为原点 MH1 (2.667, 2.413)、MH2 (42.672, 19.685) mm；孔距 X 40.00 / Y 17.27 / 对角 43.57 mm。
- 阻容一律 **0603**，D2 用 **SOD-123**，不用 0402/SOD-323；C6 保持 0805。
- 时钟：固件默认 HSI16 → PLL 64 MHz；X1 16 MHz 有源晶振（HSE 旁路，接封装脚 2）+ R3 + C9 默认贴片，X1 使能脚固定接 3.3 V（PC15 空置，MCU 关不掉），实测 1 Mbps 有误码再启用 HSE 旁路。HSI16 最坏约 −1.85%/+1.55%，1 Mbps UART 容差约 ±3%。
- 供电：VDD_BUS（2S 锂电 6.0–8.4 V）→ F1 → D1 → C6/C8 → U4 → +3V3；J1/J2/J4/J5 的 VDD_BUS/GND 直通，F1 只串在本板取电支路。

## 接线

| 接口 | 定义 |
|---|---|
| J1 / J2（2.5mm） | 1=GND，2=VDD_BUS，3=DXL_BUS |
| J4 / J5（2.0mm） | 1=DXL_BUS，2=VDD_BUS，3=GND（与 J1/J2 相反，勿照抄） |
| J3（6P） | 1=GND，2=SWDCLK(PA14)，3=SWDIO(PA13)，4=UART_RX(PA10)，5=UART_TX(PA9)，6=+3V3（调试器 VTref，勿接 5V） |
| SWD | J3 的 **1、2、3、6** 脚；旧四针排线不能整排插 1–4 脚（第 4 脚是串口输入，不是 3.3V） |
| 日志串口 | J3 的 4/5 脚接任意 3.3V USB-TTL，USART1 115200 8N1 |
| 总线 | 1 Mbps 半双工 TTL 单线，3.3 V；总线验收需单线半双工适配器，J3 日志口不响应总线协议指令 |

- J4/J5：首板实测 `B3B-PH-K-S` 外壳与飞特插头不配，削外壳只留针可用；v2 换实配座子。
- J1/J2 三线并联直通，本板挂链中时下游电流流经本板；JST EH 单触点额定 3 A，推荐本板挂链尾。
- 完整网络、上拉/悬空脚及接线步骤见 [imu_to_dxl-接线表.md](imu_to_dxl-接线表.md)。

## 烧录

- Keil：J-Link 打开 [`firmware/MDK-ARM/imu_to_dxl_jlink.uvprojx`](firmware/MDK-ARM/imu_to_dxl_jlink.uvprojx)，ST-LINK 打开 [`firmware/MDK-ARM/imu_to_dxl.uvprojx`](firmware/MDK-ARM/imu_to_dxl.uvprojx)；F7 编译，烧录文件 [`firmware/Build/imu_to_dxl.hex`](firmware/Build/imu_to_dxl.hex)，`.axf` 用于断点调试。J-Link 脚本 SWD 速度 100 kHz。
- 命令行：在 `firmware/` 下执行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\Tools\build.ps1`；需 Arm Compiler 6（验证过 6.22/6.24），其他路径用 `-ToolchainRoot` 指定。
- 探针接 J3 的 1/2/3/6 脚（ST-LINK/V2 经此烧录并读回校验通过）。**首次给空片上电烧录后必须断电重启一次**：`FLASH_ACR.EMPTY` 仅上电时更新，软复位会停在 ST 自带 Bootloader（USART2 即舵机总线，按 NRST 不重新检查）。
- 调试输出：SWD RTT（`probe-rs`，不停 CPU）或 J3.4/5 串口 printf；STM32G031 无 USB 外设，Cortex-M0+ 无 SWO/ITM。

## 协议要点

- 物理层/链路：1 Mbps，8N1，半双工单线 TTL 3.3 V；设备 ID **200**（`0xC8`），广播 ID 254（`0xFE`），ID 范围 0–253；字节序小端。
- 帧格式：`FF FF ID LEN INSTR/ERR ...params... CHK`，`LEN = 参数数 + 2`（最小 2 不为 0），`CHK = ~(ID+LEN+INSTR+Σparams)`（超 255 取低字节）；V2 包为 `FF FF FD 00` + CRC-16（poly 0x8005），飞特包用第 3–4 字节区分。
- 主控每 tick（50 Hz）发 `sync_read 0x82`：地址 56，长度 15，ID 列表 `[200, 20..24, 30..34, 10..14]`（200 恒定第一位）；板子只在自己的 ID 出现在列表时应答并按位次排队，T_resp 标称 50 µs，tick 预算 < 6 ms。
- 15 字节块（地址 56）：陀螺 X/Y/Z（i16 小端，17.5 mdps/LSB，±500 dps）、四元数 x/y/z（binary16 小端）、采样计数 u8（+1，255→0 回绕）、状态位 u8（BIT0 未就绪、BIT1 SPI/IMU 错误、BIT2 自检失败、BIT3 刷新 ≥5 次）、保留字节必须 0。主控只看前 12 字节，四元数 w 由主控计算。
- 坐标系：块内放芯片原始轴序裸数据，**不得重排轴、翻符号或做坐标变换**；安装方向由主控 mount 处理（`DEFAULT_MOUNT` 绕 Y +90°）。
- IMU 未就绪时回全 0 四元数（BIT0=1），**绝不能沉默**；应答帧 ERROR 字节恒为 `0x00`。
- 完整状态位、时序/排队规则、各指令应答、寄存器、测试向量见 [总线协议.md](总线协议.md)。

## 使用与验收

```bash
cd imu/imu200
python imu200.py demo                 # 不接硬件，看假小板应答
python imu200.py check --port COM6    # 接半双工适配器，13 项逐条 PASS/FAIL
```

- `check` 逐条按主控判据：PING/READ、完整 16 ID sync_read 无错位（`bad_id = 0`）无校验错、采样计数每帧 +1~4、12 字节窗口连续相同 <25 帧（冻结判据）、主控接受帧数与 ready 时间、事务耗时 **p99 < 6 ms**、广播 PING 不应答、写寄存器不损坏；日志在 `imu/imu200/logs/`。
- 只接 IMU 时可用 `python imu200.py check --port COMx --only-imu`。
- 人工确认：板子水平静置时 `decode_block` 解出的重力应 ≈ `[0, 0, −1]`。
- 现状：固件 0.2.0 主机测试与「真协议代码 + 模拟总线」`check` 通过；**真总线待实测**（先用 `imu200.py check --port` 验收，并量飞特舵机 T_resp，板子取同值）。
