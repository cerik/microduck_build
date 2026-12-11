# Radxa Zero 3W 部署套件

把一台装好的鸭子做成**手机 App 能直接控制**的状态：编译机上一次打包，板子上一条命令安装，一次重启。

所有编译都在编译机上完成，板子只接收安装包。

| | |
|---|---|
| 目标机 | Radxa Zero 3W（RK3566，aarch64），**Armbian trixie**（Debian 13，kernel vendor 6.1.115） |
| 舵机 | Feetech HD-1910 ×15，STS v1 协议，**1 Mbps** |
| 体感 IMU | 总线上的 ID 200（`imu_to_dxl` / `DK_IMU2TTL`），`gyro_lsb_per_dps = 16.4` |
| 编译机 | Ubuntu x86_64，Rust 1.94.1 + cargo-zigbuild + zig + aarch64 sysroot（Debian trixie） |
| 源码 | 另一个 checkout：`microduck`，默认 `~/dev/microduck`，用 `DUCK_REPO` 覆盖（**2026-12-11 起只认 GitHub 那份**） |
| 本机示例 | 编译机 `192.168.3.130`（user/user），板子 `192.168.3.182`（user/user，root/root）。两个地址都是 DHCP |

> 也支持 Radxa 官方 Debian 镜像，但那个镜像的 GStreamer 是 1.18，`mediad` 跑不起来，
> **Armbian 才是推荐路径**。

## 两台机器，三条命令

```bash
# ① 编译机，一次性：装工具链（含 sysroot，需要网络）
cd ~/dev/microduck_build/radxa/deploy
./build/01-toolchain.sh

# ② 编译机，每次改完代码：打包（约 2 分钟；改的只是脚本时加 --no-build）
DUCK_REPO=~/dev/microduck ./build/02-make-package.sh
#   → bundle/microduck-bundle-<sha7>-b<epoch>-aarch64.tar.gz

# ③ 编译机：传到板子并安装（一条命令，含 App 需要的全部配置）
DUCK_REPO=~/dev/microduck BOARD=user@192.168.3.182 ./deploy.sh --app
```

装完重启一次（首次安装的 UART overlay 要重启才生效，App 的 wifi 迁移也是在重启时收尾的）：

```bash
sudo reboot
```

重启后板子自己完成剩下的部分，**不需要再敲任何命令**。要看结果：

```bash
sh ~/duck-bundle/status.sh        # 其中 "app (phone)" 一节就是手机要的东西
```

## `--app` 做了什么

| App 需要 | 套件做的 |
|---|---|
| 视频 + 控制（8443 WebRTC） | 启用 `mediad`，并先确认它真的能加载（缺 GStreamer 时明确告警，不假装成功） |
| `hello`（第一次调用，比 API 版本） | 装 `updater.toml`、装 `trusted_keys`、启用 `updaterd`。**没有信任锚 `updaterd` 会拒绝启动**，`hello` 就永远答不上来 |
| BLE 配网 | 启用 `btd` 并落一个 `--require-pairing` 的 drop-in：手机必须先配对才能读 |
| 广播里带 IP、能扫 WiFi | 把 wifi 从 netplan 交给 NetworkManager（`configd` 只有 NM 一个后端；`btd` 也是问 `configd` 要地址的，没有 NM 就广播 `0.0.0.0`） |

交接信息写在 `/etc/robot/app.txt`（0640 root:robot）：

```
name    = duck-4feb
serial  = 80785dacabe2a820
address = 192.168.3.182
webrtc  = ws://192.168.3.182:8443
ble     = duck-4feb (pairing required)
pin     = 000000
# factory default -- set one: sudo robotctl system set-pin <6 digits>
```

**PIN 出厂是 `000000`，等于公开**。出货前每台换一次：

```bash
sudo robotctl system set-pin 123456     # 六位数字
```

## wifi 迁移是唯一危险的一步

`--app` 会把 wifi 从 netplan 交给 NetworkManager，这一步**只有重启后才生效**，所以拆成两半：

1. 安装时：装 `network-manager`、把凭据迁移成 `robot-wifi` 配置、**装好回退开关**，然后提示重启；
2. 重启时：`robot-app-support.service` 自动跑第二半，确认 wlan0 真的归 NM 了，再拆掉回退开关。

回退开关（`robot-net-check.service`）的意思是：**重启后 90 秒 wlan0 还没地址，就恢复 netplan 并再重启一次**。
所以钥匙填错也只是回到原来的网络，不会变成一块连不上的板子。

真出问题时有两条独立通道，都不依赖网络：

```bash
sudo ~/duck-bundle/rescue/setup-console.sh        # USB-C 串口（0 引脚代价）
sudo ~/duck-bundle/rescue/setup-console.sh --uart5 # 或 40pin 的 32/33
```

## 目录

| 路径 | 作用 |
|---|---|
| `build/01-toolchain.sh` | 装/校验 rust 1.94.1、aarch64 target、cargo-zigbuild、zig、aarch64 sysroot；`--check` 只体检 |
| `build/02-make-package.sh` | 汇总 `../../exports` 的策略、可选 `ort/`，调**源码仓库**的 `scripts/make-deploy-bundle.sh` 出包，写 `VERSION`；`--no-build` 复用已编译二进制 |
| `bundle/` | 打好的部署包（**派生物，不入库**） |
| `policies/` | 从 `exports` 汇总来的 ONNX，已改成 `robotd` 的出厂文件名（**派生物**） |
| `ort/` | `onnxruntime-linux-aarch64-*.tgz`；放着就会打进包，板子无需联网（**派生物**） |
| `deploy.sh` | 编译机一条命令：传包 → 板端解包 → 装。`BOARD=` 换板子，`--app` 透传给 `install.sh` |
| `config/` | 本套硬件配置的副本，仅供对照/灾难恢复 |
| `rescue/` | 救砖：USB-C / UART3 串口、eMMC 从零配置 |
| `head-limits.py` | 头部 4 颗舵机硬限位（写 EEPROM） |
| `docs/` | 实测记录、故障对照、部署手册 |
| `pack.sh` | 把整个目录连同产物冻成 `../radxa-deploy.tar.xz`，交给没有仓库的人 |

## 为什么套件不放在 `microduck` 里

会进**安装包**的东西由源码仓库定义：`scripts/make-deploy-bundle.sh`（包里有啥）、
`scripts/deploy-bundle-install.sh`（怎么装）、`deploy/status.sh`、`deploy/uninstall.sh`、
以及各 daemon 的 unit。它们必须和二进制同一次提交。

只在**编译机或装机前**跑的东西放这里：工具链、编排、`deploy.sh`、`pack.sh`、`rescue/`、本文档。

> **2026-12-11：源码仓只用 GitHub 那份**（`E:\Work\Microduck_github\microduck`，
> 远端 `github.com/cerik/microduck`，分支 `feetech_hd1910`）。gitee 的 `RadxaZero3W` 冻结，
> 编译机上环的旧克隆改名成 `~/dev/microduck-gitee` 留作历史。
>
> 搬过来的那六个文件（`make-deploy-bundle.sh`、`deploy-bundle-install.sh`、`app-support.sh`、
> `ble-pairing.sh`、`deploy/status.sh`、`deploy/uninstall.sh`）在 GitHub 那份里**尚未提交**。
>
> **两个版本不要混**：GitHub 这棵树是 `0.24.1`，板子上跑的是 gitee 编的 `0.17.2`。
> `btd` 的配对修复在 GitHub 里已经是正式实现（`btd/src/agent.rs` 的 `request_confirmation`），
> 所以换树本身就能解决配对失败；但 0.24.1 与 0.17.2 的 IPC 不通用，**不能只换单个二进制**，
> 要么整包升级，要么整包不动。

所以：

```bash
DUCK_REPO=~/dev/microduck ./build/02-make-package.sh   # 只出包，不重写仓库里的规则
```

`DUCK_REPO` 没设或指错时，`02-make-package.sh` **在编译前**就报错并给出建议值——以前它靠相对路径推导，
在 Windows 上要等 40 分钟编译完才失败。

## 安装器在 Armbian 上会动哪四处

缺一条，`/dev/ttyS2` 就不会出现，或者出现了但每颗舵机都「不在」：

| 改什么 | 为什么 |
|---|---|
| `overlay_prefix=rk35xx` → `rk3568` | 镜像里的 overlay 只有 `rk3568-*`，前缀错 → 加载不到 → **静默启动成功却没有 ttyS2** |
| 追写 `overlays=uart2-m0` | 把 UART2 接到 HAT 引脚；同时把 `fiq_debugger` 置为 disabled |
| `console=both` → `console=display` | 否则内核 printk 以 1.5 Mbps 打到舵机总线上，间歇性咬掉应答 |
| mask `serial-getty@ttyS2` **和** `@ttyFIQ0` | getty 会**读**这个口，把舵机回包吃掉。Rockchip 镜像上这个口叫 `ttyFIQ0` |

副作用只有一个：**串口调试控制台消失**（`ttyFIQ0` 不再存在）。HDMI 和 ssh 仍然可用。

## 验证（没有手机也能验的部分）

```bash
# 编译机 / 任意 Windows 机器
python microduck_app/Common/probe/duck_webrtc_probe.py 192.168.3.182
#   期望 hello -> {"api_version": 41, ...}，robot.health healthy:true

python microduck_app/Common/probe/duck_ble_probe.py
#   期望 adv IPv4 = 192.168.3.182（不是 0.0.0.0）
#   期望未配对连接被拒（exit=4）——这正是 --require-pairing 生效的证据
```

手机那一步（真机安装 APK、BLE 配对、驾驶）需要一台 Android 设备，模拟器测不了 BLE。

## 救砖

`uart2-m0` 把 UART2 让给了舵机总线，所以那 3 针调试口**不再是控制台**。套件里有两条独立通道，都实机验证过：

```bash
sudo ~/duck-bundle/rescue/setup-console.sh            # UART3（40 pin 的 3/5）+ USB-C
sudo ~/duck-bundle/rescue/setup-console.sh --uart5    # 改成 32/33，不占 HAT 的 I2C3
sudo ~/duck-bundle/rescue/setup-console.sh --no-uart  # 只要 USB-C
sudo reboot
```

| 通道 | 电脑上看到什么 |
|---|---|
| **USB-C 串口** | Windows：设备管理器 → `USB Serial Device (COM12)`；Linux：`/dev/ttyACM0`。115200 打开就是登录提示 |
| **UART3** | 3.3 V USB-TTL，115200 8N1，能看到内核启动日志 |

完整步骤、接线、排障见 [`docs/部署手册.md`](docs/部署手册.md) 与 [`docs/故障对照.md`](docs/故障对照.md)。
