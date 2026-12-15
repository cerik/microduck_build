# 06 Radxa Zero 3W 调试控制台：UART3/UART5 + USB-C 串口

UART2 已让给舵机总线（`overlays=uart2-m0`，GPIO0_D0/D1），无 IP、无 HDMI 时用 **UART3-M0（pin 3/5）** 或 **USB-C 串口** 进入系统；两者都不占舵机总线，可同时启用。

## 所需

| 项 | 要求 |
|---|---|
| 板子 | Radxa Zero 3W（RK3566，aarch64），Armbian 26.8.1 trixie（Debian 13），内核 `6.1.115-vendor-rk35xx`；以下操作全在板上完成，无需编译 |
| 工具 | `~/dev/microduck_build/radxa/deploy/rescue/`（部署包内也有 `~/duck-bundle/rescue/`）：`setup-console.sh`（主入口，改设备树/装服务/`--status`）、`usb-gadget-acm`（configfs 建 CDC-ACM 串口，幂等）、`usb-console.service`（开机建 gadget 并在 `/dev/ttyGS0` 跑 agetty）、`install-rescue.sh`（旧入口，等价 `--no-uart`） |
| UART3-M0 | 40 pin 的 pin 3（板 RX，GPIO1_A0）/ pin 5（板 TX，GPIO1_A1）/ pin 6（GND），需一个 **3.3 V** USB-TTL；参数 **115200 8N1 无流控** |
| USB-C 串口 | 板子 USB-C ↔ PC，需**数据线**；Windows 实测出现 `COM12`，115200 可登录，不依赖 IP/HDMI/引脚 |

## 步骤

1. **拷工具**：编译机 `scp -r ~/dev/microduck_build/radxa/deploy/rescue user@192.168.3.182:~/rescue`（或用包内的 `~/duck-bundle/rescue`）；板上 `ls -l ~/rescue` 应见 `usb-gadget-acm`、`usb-console.service`、`install-rescue.sh`、`setup-console.sh`。

2. **空跑**：`cd ~/rescue && sudo ./setup-console.sh --dry-run`。确认将改 `/boot/armbianEnv.txt`：`overlay_prefix=rk35xx`→`rk3568`（否则 `rk3568-uart3-m0.dtbo` 静默不加载）、`overlays=` 追加 `uart3-m0 dwc3-peripheral`、`console=both|serial`→`display`（内核不再往 UART2 打日志）、`extraargs=` 追加 `console=ttyS3,115200n8`；并安装 `usb-gadget-acm`、`usb-console.service`。`console=ttyS3` 会让 systemd `serial-getty-generator` 自动生成 `serial-getty@ttyS3.service`；内核侧 `/proc/device-tree/serial@fe670000/status` 应为 `okay`，`dmesg` 见 `fe670000.serial: ttyS3 at MMIO 0xfe670000 (irq = 34, base_baud = 1500000)`。

3. **真装**：`sudo ./setup-console.sh`（默认 UART3 + USB-C）；自动备份 `/boot/armbianEnv.txt` 到 `armbianEnv.txt.before-console`，并把 USB 串口装为开机自启的 `usb-console.service`。变体：`--uart5`（UART5 pin 32/33，overlay `uart5-m1`，`/dev/ttyS5`，`console=ttyS5,115200n8`，不占 HAT 的 I²C3，未物理实测）；`--no-uart`（只要 USB-C，零引脚代价）；`--no-usb`（只要 UART）。

4. **UART 接线（交叉）**：USB-TTL `TX`→pin 3（板 RX）、`RX`→pin 5（板 TX）、`GND`→pin 6（或任意 GND：9/14/20/25/30/34/39），**VCC/5V 不接**（板子自己供电）。**电平必须 3.3 V**（5 V 打坏 GPIO；CH340/CP2102 跳线选 3.3V）；同一 UART3 上不要同时接 USB-TTL 和其他设备；UART3 与舵机总线 UART2 不冲突。

5. **二选一**：`--uart3`（默认 pin 3/5）同时是 HAT 的 **I²C3**，会失去 TLV320AIC3104 音频、VL53L5CX ToF、板上 BMI088；`--uart5` 用 pin 32/33（板 RX=pin 33、TX=pin 32），不冲突除非 HAT 占用那两脚（引线电平需实测）；只排障进系统用 `--no-uart`；要接 USB-TTL 看内核启动日志（USB 口做不到）优先 `--uart5`，`--uart3` 适合纯调试、暂不装 HAT。

6. **重启**：`sudo reboot`（设备树在 bootloader 阶段读，不重启不生效）。

7. **板侧自检**：`sudo ~/rescue/setup-console.sh --status`；成功应见：`console=display`、`overlay_prefix=rk3568`、`overlays=uart3-m0 dwc3-peripheral`、`extraargs=cma=256M console=ttyS3,115200n8`、`/dev/ttyS3 present, held by agetty`、`/dev/ttyGS0 present, held by agetty`、`UDC fcc00000.usb` + `UDC state configured`、`usb-console enabled / active`、`gadget vid:pid 0x1d6b/0x0104`、`class 0x02 (serial)`；`/dev/ttyS2 absent` 是还没开舵机总线，正常。

8. **PC 侧验证**：USB-C 数据线插 PC，PowerShell 运行 `[System.IO.Ports.SerialPort]::GetPortNames()` 应输出 `COM12`；设备管理器为 `USB Serial Device (COM12)`、`USB\VID_1D6B&PID_0104\...`（Windows 自带 `usbser.sys`，无需驱动；名字是通用名，COM 号随插口变）。用任意串口工具 **115200 8N1 无流控**登录，提示符应含 **`ttyGS0`**；工具：PuTTY/MobaXterm/`New-Object System.IO.Ports.SerialPort 'COM12',115200,'None',8,'One'`，Linux `screen /dev/ttyACM0 115200`。

9. **与机器人部署共存**：`overlays=uart2-m0 uart3-m0 dwc3-peripheral` 可同时存在；`install.sh` 只动 `console=`、`uart2-m0`、`serial-getty@ttyS2`、`serial-getty@ttyFIQ0`，不碰 `ttyS3`/`ttyS5`/`usb-console.service`；`setup-console.sh` 只向 `overlays=` 追加、不删除。先装控制台或先装机器人均可；装好机器人后 `/dev/ttyS2` 应为 `present, held by: <robotd pid>`。

10. **撤销**：`sudo cp /boot/armbianEnv.txt.before-console /boot/armbianEnv.txt`；`sudo systemctl disable --now usb-console.service`；`sudo rm -f /etc/systemd/system/usb-console.service /usr/local/sbin/usb-gadget-acm`；`sudo reboot`。

## 验收
- `sudo ~/rescue/setup-console.sh --status`：`UDC state configured`、`usb-console enabled / active`、`/dev/ttyGS0 present`、`/dev/ttyS3 present`。
- PC 端 `GetPortNames()` 见 `COM12`，115200 登录成功且提示符为 `ttyGS0`；`sudo reboot` 约 60 秒后 COM 口自动回来、`UDC state` 自动回 `configured`。
- UART3：`cat /proc/tty/driver/serial | sed -n '2,5p'` 见 `3: uart:16550A mmio:0xFE670000 irq:34` 且 `tx` 增长；`cat /proc/device-tree/serial@fe670000/status` 为 `okay`；`pin 32/33` 的 pinctrl 为 `function uart3 group uart3m0-xfer`（UART3-M0；UART5 对应 overlay `uart5-m1`）。
- UDC 状态判据：`not attached`=线没插/纯充电线/充电器；`addressed`=主机给了地址没配置（描述符问题，PC 黄色感叹号或什么都没有）；`configured`=主机已接受，PC 应出现串口。

## 常见问题

| 现象 | 原因/处理 |
|---|---|
| USB：PC 上什么都没出现 | USB-C 口还在 host 模式（vendor DTB `dr_mode = "otg"`，无 ID 线偏 host）。确认 overlay `dwc3-peripheral` 已开；`tr -d '\0' < /proc/device-tree/usbdrd/usb@fcc00000/dr_mode` 看 `otg`；`dmesg \| grep 'device reset'` 看枚举；`cat /sys/class/udc/fcc00000.usb/state` 应为 `configured` |
| USB：Windows 报 `VID_0000&PID_0000`、代码 10 | 描述符没写入（configfs 属性不能用 `test -s` 判断）。`cd /sys/kernel/config/usb_gadget/microduck && cat idVendor idProduct bDeviceClass` 必须 `0x1d6b / 0x0104 / 0x02`；`usb-gadget-acm` 已改为无条件写入，`sudo systemctl restart usb-console` |
| 改描述符后 PC 仍没变 | 解绑必须写换行 `printf '\n' > UDC`（零字节写入不触发 store）；然后把 USB 线拔掉再插或换口（Windows 缓存失败节点） |
| `usb-console` active 但串口写不进（超时） | `/dev/ttyGS0` 上没读者；`sudo systemctl restart usb-console` 重建 `ttyGS0` 并重拉 agetty；`sudo fuser -v /dev/ttyGS0` 应见 root/agetty |
| UART3：`/dev/ttyS3` 不存在 | `grep -E '^(overlays\|overlay_prefix\|console\|extraargs)=' /boot/armbianEnv.txt`：`overlay_prefix=rk3568`（写 `rk35xx` 会静默失败）、`overlays=uart3-m0 ...`；`ls /boot/dtb/rockchip/overlay/rk3568-uart3-m0.dtbo`；`cat /proc/device-tree/serial@fe670000/status` 必须 `okay` |
| UART3：有 `/dev/ttyS3` 但看不到东西 | `cat /proc/tty/driver/serial \| sed -n '2,5p'`：`tx` 涨而 `rx: 0` = 板子没收到，TX/RX 没交叉或忘共地；乱码 = 波特率不对（统一 115200）或 5 V 电平；只有上电一瞬有字符 = 正常（U-Boot 在打） |
| 登录提示 `setlocale: LC_CTYPE: cannot change locale (en_US.UTF-8)` | Armbian minimal 未生成 locale；`sudo locale-gen en_US.UTF-8` |
