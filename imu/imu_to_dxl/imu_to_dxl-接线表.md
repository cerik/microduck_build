# imu_to_dxl 接线表

> 手工连线与核网用。位号/引脚以 [原理图 PDF](imu_to_dxl-原理图.pdf) 为准；方案稿，未经实物验证。

## 器件清单（含立创编号）

| 位号 | 器件 | 封装 | 立创编号 |
|---|---|---|---|
| U1 | STM32G031F8P6 | TSSOP-20 | C529334 |
| U2 | LSM6DSV16XTR | LGA-14 | C5267406 |
| U3 | SN74LVC2G241DCUR | VSSOP-8 | C10430 |
| U4 | HT7533-1（30V 输入，100mA） | SOT-89 | C14289 |
| F1 | PPTC MF-NSMF020X-2（24V / 200mA 保持） | 1206 | C210358 |
| D1 | TVS SMF12A | SOD-123FL | C2943870 |
| R1, R2, R4, R5, R7 | 10kΩ | 0603 | C25804 |
| R6 | 150Ω | 0603 | C22808 |
| D2 | BZT52C5V1 5.1V 稳压管 | SOD-123 | C151588 |
| C1–C4, C8 | 100nF 50V | 0603 | C14663 |
| C5 | 4.7µF / 16V X5R | 0603 | C19666 |
| C6 | 10µF / 25V X5R | 0805 | C15850 |
| C7 | 10µF / 10V | 0603 | C19702 |
| J1, J2 | B3B-EH-A（3P 2.5mm，Dynamixel / 官方 HAT 线） | 直插 | C160259 |
| J4, J5 | B3B-PH-K-S（3P 2.0mm 立式，对口飞特 `AMP2.0-3P`） | 直插 | 待定 |
| J3 | SWD+串口 6P 排针 PZ254V-11-06P | 直插 | C492405 |
| X1, R3, C9 | 16 MHz 有源晶振（HSE 旁路）+ 去耦，默认贴片 | — | — |

## 电源、地与上拉

| 网络 | 连接点 |
|---|---|
| VDD_BUS | J1.2 · J2.2 · J4.2 · J5.2 · F1.1；J1.2→J2.2→J5.2→J4.2 直通铜皮 0.76 mm |
| VDD_F | F1.2 · D1 阴极 · C6.1 · C8.1 · U4.2 (Vin) |
| +3V3 | U4.3 (Vout) · C7.1 · U1.4 (VDD/VDDA) · C4.1 · C5.1 · R2.2 · U2.5 (Vdd_IO) · U2.8 (Vdd) · C1.1 · C2.1 · R1.2 · U3.8 (VCC) · C3.1 · J3.6 · R7.2 |
| GND | D1 阳极 · C6.2 · C8.2 · U4.1 (GND) · C7.2 · U1.5 (VSS/VSSA) · C4.2 · C5.2 · U2.2 (SDx) · U2.3 (SCx) · U2.6 · U2.7 · C1.2 · C2.2 · U3.4 (GND) · C3.2 · J1.1 · J2.1 · J3.1 · J4.3 · J5.3 · C9.2 · X1.2 |
| NRST | U1.6 (PF2-NRST) · R2.1 |
| 上拉（另一端 x.2 接 +3V3） | R1→SPI_CS（防 CS 浮空误判 I²C）、R2→NRST、R4→DE（1OE#，上拉=默认关发送）、R5→DXL_DATA（定义空闲电平）、R7→RX_EN（2OE，上拉=接收常开） |

## 信号引脚对应

| 网络 | U1 (STM32) | 对端 / 其他 |
|---|---|---|
| SPI_CS | 11 · PA4 | U2.12 (CS) · R1.1 |
| SPI_SCK | 12 · PA5 | U2.13 (SCL) |
| SPI_MISO | 13 · PA6 | U2.1 (SDO/SA0) |
| SPI_MOSI | 14 · PA7 | U2.14 (SDA) |
| IMU_INT1 | 7 · PA0 | U2.4 (INT1) |
| IMU_INT2 | 15 · PB0/PA8 | U2.9 (INT2) |
| MCU_TX | 9 · PA2 (USART2_TX) | U3.2 (1A) |
| MCU_RX | 10 · PA3 (USART2_RX) | U3.3 (2Y) |
| DE | 8 · PA1 (USART2_DE) | U3.1 (1OE#) · R4.1 |
| DXL_DATA | — | U3.6 (1Y) · U3.5 (2A) · R5.1 · R6.1（缓冲侧） |
| DXL_BUS | — | R6.2 · D2 阴极 · J1.3 · J2.3 · J4.1 · J5.1（连接器侧） |
| RX_EN | 1 · PB7/PB8 | U3.7 (2OE) · R7.1 |
| 悬空脚 | U1.3 (PC15-OSC32_OUT)、U1.20 (PB3/PB4/PB5/PB6)、U2.10 (OCS_Aux)、U2.11 (SDO_Aux) | U2.2 (SDx)、U2.3 (SCx) 必须接地；X1.1 Tri-state 固定接 3.3V |

## 座子与调试口

| 接口 | 脚位定义 |
|---|---|
| J1 / J2（B3B-EH-A 2.5mm） | 1=GND，2=VDD_BUS，3=DXL_BUS |
| J4 / J5（B3B-PH-K-S 2.0mm） | 1=DXL_BUS，2=VDD_BUS，3=GND（与 J1/J2 相反） |
| J3（6P） | 1=GND，2=SWDCLK(U1.19 PA14)，3=SWDIO(U1.18 PA13)，4=UART_RX(U1.17 PA12[PA10]→重映射 PA10 USART1_RX)，5=UART_TX(U1.16 PA11[PA9]→重映射 PA9 USART1_TX)，6=+3V3（VTref，勿接 5V） |

## 接线步骤

1. 按器件清单焊接；核对 U1 一脚、D1/D2 阴极方向（D2 阴极接 DXL_BUS）、J1/J2/J4/J5 一脚标记。
2. 先完成电源链 F1 → D1 → C6/C8 → U4 → C7，再补去耦 C1–C5/C9（C5 4.7µF 与 C4 100nF 贴近 U1.4，C1/C2 贴近 U2 的 Vdd_IO/Vdd），确认 +3V3 对 GND 无短路。
3. 接舵机座：J1/J2 按 1=GND、2=VDD_BUS、3=DXL_BUS；J4/J5 反序 1=DXL_BUS、2=VDD_BUS、3=GND。J4/J5 首板需削外壳才配飞特插头；J1/J2 直通电流受限，推荐挂链尾。
4. 接 J3：SWD 用 1/2/3/6 脚（6=VTref，勿接 5V），串口用 4/5 脚接 3.3V USB-TTL；旧四针排线不可整排插 1–4 脚。
5. 上电前复核 +3V3/GND 连通、悬空脚清单与 X1 使能脚接 3.3V；3V3 正常后经 J3 烧录固件。
