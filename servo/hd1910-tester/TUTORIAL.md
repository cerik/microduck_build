# HD1910M 舵机测试工具（Rust）
Rust 实现的飞特 HD1910M 串口舵机（FT-SCS 协议，1 Mbps 8N1，TTL 半双工）测试工具，覆盖官方内存表全部可读写寄存器。硬件：HD1910M（6V 12kg·cm、360° 磁编码、力控）、Rust 1.98+、树莓派、CH340 USB 转串口。
## 1 硬件连接
引脚（AMP2.0-3P）：1 黑 Signal（TTL 串口信号）→ CH340 的 TX 与 RX 短接后一起接信号线（半双工，需加 `--echo`）；2 黑 Vcc（4~8.4V，典型 6V/7.4V）→ 外部电源正极（**不能靠 USB 供电**，6V 堵转可达 1.6A）；3 黑 GND → 外部电源负极，**必须与 CH340 GND 共地**。用飞特官方半双工转接板（URT-1 等）不需要 `--echo`；树莓派上 CH340 默认识别为 `/dev/ttyUSB0`。

## 2 快速上手
```bash
cargo build                                   # 产物在 target/debug/
cargo run -- scan                             # 编译并执行，-- 后是程序参数
./target/debug/feetech-HD1910M-tester scan      # 1. 扫描总线（带进度条）
./target/debug/feetech-HD1910M-tester dump      # 2. 读取整张内存表
./target/debug/feetech-HD1910M-tester monitor   # 3. 实时监控（位置/速度/电压/温度/电流，Ctrl+C 停）
./target/debug/feetech-HD1910M-tester goto 1024 # 4. 转到 1024（≈90°，中位 2048）
./target/debug/feetech-HD1910M-tester --help    # 5. 全部命令；`pid --help` 看子命令
```
全局参数（子命令前后均可）：`-p/--port` 默认 `/dev/ttyUSB0`；`-b/--baud` 默认 `1000000`；`-i/--id` 默认 `1`；`-t/--timeout` 默认 `50` ms（扫描可调小到 20）；`-v/--verbose` 打印收发原始报文；`--echo` TX/RX 短接接法时丢弃回显。

## 3 FT-SCS 通信协议
主机下发包：`FF FF ID Length Instruction 参数... Checksum`；ID 0~253，`0xFE` 广播（执行但不应答）；Length = 参数数 N + 2；Checksum = `~(ID + Length + Instruction + 所有参数)` 取低 8 位。应答包：`FF FF ID Length Error 参数... Checksum`；Error=0 正常，非 0 按位：BIT0 电压、BIT1 磁编码、BIT2 温度、BIT3 电流。
指令：PING `0x01`；READ `0x02`（参数 [起始地址, 字节数]）；WRITE `0x03`（[起始地址, 数据...]，立即生效）；REG WRITE `0x04`（缓存不执行）；ACTION `0x05`（触发所有缓存）；RESET `0x06`；SYNC WRITE `0x83`（一条报文给多舵机写同地址）。
例 `goto 911 --speed 500`（`-v` 可见）：`>> [FF FF 01 05 03 2E F4 01 D3]`（WRITE 46 速度=0x01F4=500）、`>> [FF FF 01 04 03 28 01 CE]`（WRITE 40 扭矩=1）、`>> [FF FF 01 05 03 2A 8F 03 3A]`（WRITE 42 位置=0x038F=911）、`<< [FF FF 01 02 00 FC]`（Error=0）。校验和手算：`0x01+0x05+0x03+0x2E+0xF4+0x01=0x12C`，低 8 位 `0x2C`，取反 `0xD3`。

## 4 内存表
| 地址 | 分区 | 权限 | 说明 |
|---|---|---|---|
| 0~4 | 版本信息 | 只读 | 固件/舵机版本号、字节序标志 |
| 5~39 | EPROM 配置 | 读写 | ID、波特率、PID、保护参数，**掉电保存** |
| 40~55 | SRAM 控制 | 读写 | 扭矩开关、目标位置/电流/速度，实时生效、掉电丢失 |
| 56~75 | SRAM 反馈 | 只读 | 当前位置/速度/负载/电压/温度/电流 |
| 77~86 | 出厂参数 | 只读 | 工厂标定值，不要动 |

- 两字节数据**低字节在前（小端）**。锁（55 号）：`1`（出厂默认）写 EPROM 区（5~39）只改内存、掉电恢复；`0` 真写入 EPROM、掉电保存。持久化流程：解锁→写入→上锁（`set <寄存器> <值> --save`、`set-id`、`set-baud` 自动执行）；EPROM 擦写寿命约 10 万次，平时保持上锁。
- 符号-幅值编码（**不是补码**）：一般量（位置、速度、电流、负载、位置偏移）BIT15 是方向位、低 15 位绝对值（-100 = `0x8000 | 100 = 0x8064`）；当前负载（60 号）BIT10 是方向位、低 10 位绝对值。
- 运行模式（33 号）：0 位置伺服（位置闭环+目标电流限力，可力控）；1 电机恒速（速度闭环，负载增加速度不降）；2 电机恒流（输出恒定力矩）；3 PWM 开环调速（转速随负载波动）；4 纯位置 PD（**本机出厂默认**，Sim2Real）。
- PID：EPROM 配置区（上电拷贝到运行区）21/22/23 = 位置环 P/D/I，37/39 = 速度环 P/I，34/35 = 电流环 P/I；SRAM 运行区 50 Kp / 51 Kd / 52 Ki 立即生效、掉电丢失。调参先用 `--ram` 试，满意再 `--save`；模式 1 下 50/51/52 变速度环 PI（Kd 无效）。
- 保护：13 最高温度上限（默认 80°C，超温关扭矩）；14/15 最高/最低输入电压（0.1V）；28 保护电流（6.5mA）+ 38 过流保护时间（10ms），超限持续即保护（重发位置指令可清）；19 卸载条件 / 20 LED 报警条件为位掩码：BIT0(1)=电压、BIT1(2)=磁编码、BIT2(4)=过热、BIT3(8)=过流，如电压+过热写 `1+4=5`。

## 5 命令参考
写操作默认只改内存（掉电恢复）；EPROM 寄存器加 `--save` 才掉电保存（自动解锁→写入→上锁）。
```bash
feetech-HD1910M-tester scan [--from 1 --to 10]        # 扫描 ID 0~253
feetech-HD1910M-tester dump                          # 整张内存表（分 5 区，含单位说明）
feetech-HD1910M-tester get pos-p                     # 英文名；get 21（十进制）；get 0x15（十六进制）；get status（状态中文化）
feetech-HD1910M-tester monitor [--interval 50 --count 100]   # Ctrl+C 停
feetech-HD1910M-tester set <寄存器> <值>             # 写内存；--save 写 EPROM；--defer 异步缓存
feetech-HD1910M-tester action                        # 广播触发所有缓存的异步写
feetech-HD1910M-tester swrite 1,2,3 goal-pos 2048    # 同步写：多舵机同寄存器
feetech-HD1910M-tester set-id 2                      # 改 ID 并自动保存，改完用 -i 2 连接
feetech-HD1910M-tester set-baud 4                    # 波特率索引 0~7，例：改为 115200，重启生效
feetech-HD1910M-tester lock on | lock off            # 上锁（默认）/解锁
feetech-HD1910M-tester factory-reset                 # 恢复出厂（慎用！ID 回 1，波特率回 1M）
feetech-HD1910M-tester mode 0                        # 0~4，含义见第 4 节
feetech-HD1910M-tester goto 2048                     # 转到中位（自动开扭矩）；可选 --speed 500 --acc 50
feetech-HD1910M-tester torque on | off | damp        # 扭矩开关 / 松轴 / 阻尼（示教用）
feetech-HD1910M-tester speed 1000                    # 运行速度（恒速模式 BIT15 决定方向）
feetech-HD1910M-tester torque-limit 500              # 转矩限制 50%（0~1000 = 0~100%）
feetech-HD1910M-tester goal-current 100              # 目标电流 ≈650mA（单位 6.5mA）
feetech-HD1910M-tester pid position --kp 40 --kd 8 [--ram|--save]  # 另有 velocity --kp 60 --ki 20；current --kp 200 --ki 50
feetech-HD1910M-tester protect --max-temp 80 | --min-voltage 40 --max-voltage 100 | --overcur-time 200 | --unload 12 --led 12
feetech-HD1910M-tester limits 0 4095 --save          # 角度限制（多圈设 0 0）；offset -100 --save（位置偏移）
```
常用写例：`set deadband-cw 3`、`set integral-limit 10 --save`、`set min-start-force 20 --save`、`set max-torque 800 --save`（EPROM，上电拷贝给 48 号）、`set protect-current 300 --save`（≈1.95A）。

## 6 实验教程（建议全程 `-v` 看报文）
1) 握手：`-v get pos` 看 READ 报文 `FF FF 01 04 02 38 02 ...`（`02` READ、地址 56、读 2 字节），应答含位置小端字节，手算校验和。2) 内存表：`dump`、`get mode`（出厂 4）、`get status`。3) 示教：`torque off` → 手转看 `monitor`（位置随手变化、负载≈0）→ `torque damp`（明显阻力）→ `torque on`。
4) 运动：`monitor --count 100 &`（或另开终端），`goto 1024 --speed 300`、`goto 3072 --speed 1000`；观察 `moving` 变 1、速度先升后降、到位稳定在目标 ±1。5) PID：`pid position --kp 8 --ram` 动作变软到位慢；`--kp 80 --ram` 响应快可能抖动；恢复 `pid position --kp 32 --kd 40 --ram`（或重新上电）。
6) 力控：`mode 0` → `goal-current 30`（≈195mA）→ `goto 2048`，轻挡推不过（monitor 看电流被钳位）；`goal-current 500`（≈3.25A 上限）恢复。7) 保护：`protect --max-temp 40` 超 40°C 关扭矩、`get status` 显示过热；完后 `protect --max-temp 80`。8) EPROM 锁：`set resp-level 1`、`set min-angle 10`（不加 `--save`），断电重启回 0；加 `--save` 后保留；完后 `set min-angle 0 --save`。
9) 改 ID：`set-id 2` → `-i 2 dump` → `-i 2 set-id 1`。10) 同步（需 2 台）：`-i 1 set goal-pos 1024 --defer`、`-i 2 set goal-pos 3072 --defer`、`action` 两台同时启动。
## 7 安全与故障排查
安全：堵转 6V 可达 1.6A，力控实验用 `torque-limit`/`goal-current` 限流并盯温度；EPROM 约 10 万次擦写，调参用 `--ram` 或不带 `--save`，勿循环 `--save`；18 号相位寄存器控制电机/编码器方向等底层配置，乱改会失控乱转，除非完全理解文档 3.1 节否则不要碰；改 ID/波特率前记下新参数，忘了可 `factory-reset` 或逐波特率扫描；实验时舵机别带负载悬空甩动。
| 现象 | 排查 |
|---|---|
| `响应超时` | ①供电？②GND 共地？③波特率（默认 1M，改过用 `-b`）？④ID（`scan` 找）？⑤TX/RX 短接要加 `--echo` |
| `串口错误: Permission denied` | `sudo usermod -aG dialout $USER`，重新登录 |
| `校验和错误` | 线路干扰/接触不良，检查杜邦线；或波特率不匹配 |
| scan 扫不到但确定在线 | `-t 30` 加长超时；逐波特率试（`-b 115200 scan` 等） |
| 舵机报错“过流” | 重发一次位置指令可清除；长期调低 `protect-current` 或 `torque-limit` |
| 改了配置重启后没了 | EPROM 写入要加 `--save`（锁机制，见 4.2 节） |
| 位置读数是怪异负大数 | 符号-幅值编码被误当补码（见 4.3 节） |
