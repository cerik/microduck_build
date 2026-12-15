# Radxa Zero 3W · 做一张能直接开机的 Armbian 卡

配合「不打 HAT」接线流程。V1.12 板（AIC8800 Wi-Fi）所测 Armbian 原版镜像启动失败，换瑞莎引导后能启动；**双闪本身不是故障码**（2026-09-28 官方 B1 正常联网采集也使用 `heartbeat` 双闪）。镜像把换引导、写 WiFi、配置 DHCP、开串口、开 USB 控制台打进卡里。
2026-09-28 修正做卡脚本遗漏 `wlan0` DHCP；旧镜像及校验值未含修复，已烧旧卡按[联网步骤](镜像使用说明.md#4-连-wifi)补配置即可，不必仅为此重刷，卡内旧提示以说明为准。
**不想做卡？** [release 有做好的镜像](https://github.com/cerik/microduck_build/releases)（不带 WiFi，插 USB 当串口登录），首次配置与批次差异见[镜像使用说明](镜像使用说明.md)；换电脑不影响系统，换 WiFi 需重填连接信息，不必重刷。
**首次登录 `root / 1234`**（2026-09-29 勘误）：完成 Armbian 向导后才创建 `duck / duck1234` 并改 root 密码，`card.conf` 的用户名密码是向导预设而非首次凭据，请随即改默认密码。20260929 候选镜像预置 DHCP、更新卡内说明、移除预生成 SSH 主机密钥，仅离线检查未烧卡实测；旧卡不必重刷，按说明补 DHCP 并重建 SSH 主机密钥。

- `card.conf`：改 WiFi 名/密码；首次 `root / 1234` 登录后向导默认创建 `duck` / `duck1234`；国内装官方软件可填 HTTP 代理；WiFi 两行留空 = 公开镜像模式（不写 WiFi 认证信息，仍预置 DHCP）
- `镜像使用说明.md`：烧卡、USB 串口登录、连 WiFi、换引导救别的批次板子
- `make-card.ps1`：Windows 右键「使用 PowerShell 运行」，选 `.img.xz` 生成 `xxx-鸭子卡.img`，用 Rufus 烧
- `build-armbian-card.sh`：Linux / WSL：`sudo bash build-armbian-card.sh xxx.img.xz card.conf`
- `robotd.example.toml`：本版硬件 `robotd.toml` 示例（Kd=0、gain=12、IMU mount 等）
- `tools/wifi-set.py`：板端 netplan 换 WiFi / 增加网络 / 列出当前配置
- `tools/fixed-ip.py`：两个网络各要一个固定地址时的 netplan 配置
- `tools/serial-console.ps1`：Windows 经 USB-C 115200 串口登录并执行命令

镜像底包 **Armbian 26.2.1 trixie vendor 6.1.115 minimal**（国内镜像站只剩 26.8.1，26.2.1 在 `https://fi.mirror.armbian.de/archive/radxa-zero3/archive/`）；瑞莎 `u-boot-rk2410` 从 `radxa-repo.github.io` 自动下载，脚本锁版本与 sha256。
脚本五件事：① 扇区 64 写 `idbloader.img`、扇区 16384 写 `u-boot.itb`（u-boot-rk2410 2017.09-64，DDR v1.25，BL31 v1.46）② 写 `/boot/extlinux/extlinux.conf`（瑞莎 U-Boot 只认 extlinux 不认 `boot.scr`；挂 `uart2-m0`→`/dev/ttyS2`、`dwc3-peripheral`→OTG 串口；内核控制台 `tty1`）③ 首次登录预设 `/root/.not_logged_in_yet`、`wpa_supplicant-wlan0.conf`、`/etc/systemd/network/25-wlan0.network`（DHCP），移除预生成 SSH 主机密钥 ④ `g_serial` + `serial-getty@ttyGS0`（115200，root 可登）⑤ mask `serial-getty@ttyS2` / `ttyFIQ0`。
完成向导和网络后路由器里找 `radxa-zero3`，`ssh duck@IP`；基础镜像不含完整机器人控制环境，联网不等于网页或舵机可用。后续安装参考 Pollen [install-dev.md](https://github.com/pollen-robotics/microduck/blob/main/docs/robot/install-dev.md)，但**不能照搬 `migrate-network.sh` → 重启**（上游从 netplan 导入，不读 `wpa_supplicant-wlan0.conf`，也不退出独立 `wpa_supplicant@wlan0` / `25-wlan0.network`，会重启失联）；对 `armbianEnv.txt` 的修改须核对实际启动的 `extlinux.conf`。
