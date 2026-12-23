# Radxa Zero 3W 部署套件

把一台装好的鸭子做成**手机 App 能直接控制**：编译机打包一次，板子上一条命令安装，一次重启；**所有编译在编译机完成，板子只收安装包**。

| 项 | 规格 |
|---|---|
| 目标机 | Radxa Zero 3W（RK3566，aarch64），**Armbian trixie**（Debian 13，kernel vendor 6.1.115） |
| 舵机 / IMU | Feetech HD-1910 ×15，STS v1 协议，**1 Mbps**；MD-HUB-IMU-01 上 STM32G031 + LSM6DSV16X FT6，ID 200；默认 profile `radxa-hd1910` |
| 编译机 | Ubuntu x86_64，Rust 1.94.1 + cargo-zigbuild + zig + aarch64 sysroot（Debian trixie） |
| 源码 | 另一个 checkout `microduck`，默认 `~/dev/microduck`，用 `DUCK_REPO` 覆盖（**2026-12-11 起只认 GitHub 那份**） |
| 示例地址 | 编译机 `192.168.3.130`（user/user）；板子 `192.168.3.182`（user/user，root/root），均为 DHCP |

> Radxa 官方 Debian 镜像也能用，但 GStreamer 1.18 导致 `mediad` 跑不起来，**Armbian 才是推荐路径**。
## 两台机器，三条命令
```bash
# ① 编译机，一次性：装工具链（含 sysroot，需网络）
cd ~/dev/microduck_build/radxa/deploy && ./build/01-toolchain.sh
# ② 编译机，每次改完代码：打包（约 2 分钟；只改脚本加 --no-build）
DUCK_REPO=~/dev/microduck ./build/02-make-package.sh   # → bundle/microduck-bundle-<sha7>-<YYYYMMDD-HHMMSS>-aarch64.tar.gz
# ③ 编译机：传包到板子并安装（一条命令，含 App 全部配置）
DUCK_REPO=~/dev/microduck BOARD=user@192.168.3.182 ./deploy.sh --app
```
装完重启一次（首次安装的 UART overlay 要重启生效，App 的 WiFi 迁移也在重启时收尾）：
```bash
sudo reboot
sh ~/duck-bundle/status.sh        # "app (phone)" 一节就是手机要的东西
```
## `--app` 做了什么
| App 需要 | 套件做的 |
|---|---|
| 视频 + 控制（8443 WebRTC） | 启用 `mediad`，先确认能加载（缺 GStreamer 时明确告警，不假装成功） |
| `hello`（首次调用比 API 版本） | 装 `updater.toml`、`trusted_keys`，启用 `updaterd`；**无信任锚 `updaterd` 拒绝启动** |
| BLE 配网 | 启用 `btd` 并落 `--require-pairing` drop-in：手机必须先配对才能读 |
| 广播带 IP / 扫 WiFi | WiFi 从 netplan 交给 NetworkManager（`configd` 只有 NM 后端；`btd` 问 `configd` 要地址，无 NM 广播 `0.0.0.0`） |
交接信息在 `/etc/robot/app.txt`（0640 root:robot），字段 `name serial address webrtc ble pin`（如 `webrtc = ws://192.168.3.182:8443`，`pin = 000000`）。**PIN 出厂是 `000000`，等于公开**；出货前每台改：`sudo robotctl system set-pin 123456`（六位数字）。
**WiFi 迁移是唯一危险的一步**：安装时装 `network-manager`、把凭据迁移成 `robot-wifi`、装回退开关后提示重启；重启时 `robot-app-support.service` 确认 wlan0 归 NM 后再拆回退开关。回退开关 `robot-net-check.service`：**重启后 90 秒 wlan0 仍无地址就恢复 netplan 并再重启一次**，所以钥匙填错也不会变成失联砖。真出问题时两条不依赖网络的通道：
```bash
sudo ~/duck-bundle/rescue/setup-console.sh          # USB-C 串口（0 引脚代价）
sudo ~/duck-bundle/rescue/setup-console.sh --uart5  # 或 40pin 的 32/33（UART3 为 40 pin 3/5）
```
## 目录（真正用到的）
| 路径 | 作用 |
|---|---|
| `build/01-toolchain.sh` | 装/校验 rust 1.94.1、aarch64 target、cargo-zigbuild、zig、aarch64 sysroot；`--check` 只体检 |
| `build/02-make-package.sh` | 汇总 `~/dev/exports` 的策略、可选 `ort/` 与 `../../servo/servo-web` 在线校准工具包，调源码仓 `scripts/make-deploy-bundle.sh` 出包并写 `VERSION`；默认选 `radxa-hd1910`；`--no-build` 复用已编译二进制 |
| `deploy.sh` | 编译机一条命令：传包 → 板端解包 → 装；`BOARD=` 换板子，`--app` 透传 `install.sh` |
| `rescue/` | 救砖：USB-C / UART3 串口、eMMC 从零配置（`setup-console.sh` 装控制台，`--no-uart` 仅 USB-C） |
| `config/` | 本套硬件配置副本，对照/灾难恢复 |
| `docs/` | [部署手册](docs/部署手册.md)、[故障对照](docs/故障对照.md)、[整机适配与实测指南](../../docs/measurements/髋部FT6与HD1910行走适配.md) |
| `pack.sh` | 整个目录连同产物冻成 `../radxa-deploy.tar.xz`，交给没有仓库的人 |
| `head-limits.py` | 头部 4 颗舵机硬限位（写 EEPROM） |

`bundle/`、`policies/`、`ort/` 是派生物、不入库；`ort/` 放 `onnxruntime-linux-aarch64-1.28.0.tgz` 就会打进包（板子离线可跑策略）；放之前 `~/dev/exports/src_files/` 须为当前 `65/15` 策略。包内 `tools/servo-web/` 是随包携带的在线校准工具包（`servo/servo-web` 全量内容），`install.sh` 不安装；需要时到 `~/duck-bundle/tools/servo-web` 按 [部署手册](docs/部署手册.md) 手动 `start-8081.sh`/`stop-8081.sh`。
源码仓只用 GitHub 那份（`github.com/cerik/microduck`，分支 `feetech_hd1910`，当前 `0.24.1`）；二进制与策略必须成套（当前 robotd 只收 `65/15` 策略），不能只换单个二进制。`DUCK_REPO` 没设或指错时 `02-make-package.sh` 编译前即报错。
安装器在 Armbian 上会动四处：`overlay_prefix=rk35xx`→`rk3568`、追写 `overlays=uart2-m0`（同时禁用 `fiq_debugger`）、`console=both`→`console=display`、mask `serial-getty@ttyS2` 和 `@ttyFIQ0`；副作用是串口调试控制台消失（HDMI 和 ssh 仍可用）。
## 验证（没有手机也能验）
```bash
python microduck_app/Common/probe/duck_webrtc_probe.py 192.168.3.182   # 期望 hello -> {"api_version": 41, ...}，robot.health healthy:true
python microduck_app/Common/probe/duck_ble_probe.py                    # 期望 adv IPv4 = 192.168.3.182（非 0.0.0.0），未配对连接被拒 exit=4
```
手机步骤（真机装 APK、BLE 配对、驾驶）需 Android 设备，模拟器测不了 BLE。救砖细节见 [`docs/部署手册.md`](docs/部署手册.md) 与 [`docs/故障对照.md`](docs/故障对照.md)。
