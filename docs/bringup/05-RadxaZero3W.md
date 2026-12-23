# 05 Radxa Zero 3W：从新板到跑起来

板子不编译任何东西：编译机出 tar.gz 包，板子解包、安装、重启。
相关：[01 接线](01-整机接线.md) · [02 舵机](02-舵机-配置与校准.md) · [03 IMU](03-IMU-安装与朝向.md) · [04 板端验收](04-板端安装与验收.md) · [06 调试控制台](06-RadxaZero3W-调试控制台.md)

## 前提

- 板子：Radxa Zero 3W（RK3566，aarch64），microSD ≥ 16 GB，USB-C 5 V / 2 A 以上，能 `ssh`；首次空板不接 HAT/舵机/IMU/摄像头。
- 系统：**Armbian 26.8.1 Minimal（Debian 13，vendor 内核 `6.1.115-vendor-rk35xx`）**；不要 Radxa 官方 Debian/Ubuntu，也不要用 current 6.18 内核（缺 HAT 音频/overlay；官方镜像 GStreamer 1.18 导致 `mediad` 不可用）。
- 机器：编译机 `192.168.3.130`（`user/user`，主机名 `duck130`），源码 `~/dev/microduck`（分支 `feetech_hd1910`），打包套件 `~/dev/microduck_build/radxa/deploy/`；板子 `192.168.3.182`（`user/user`，`root/root`，DHCP，主机名 `radxa-zero3`）。

## 步骤

1. **烧卡**：用 Armbian Imager / `dd` / balenaEtcher 把镜像写到 microSD，插卡上电；首次启动扩分区并自动重启一次（约 2–3 分钟）。

2. **登录与联网**：用 HDMI+键盘、路由器 DHCP 列表（主机名 `radxa-zero3`）后 `ssh user@<IP>`，或 UART2 串口（出厂 `console=both`，1500000，装完 microduck 后归舵机）。首次向导设 root 密码、建 `user`、时区随意、不装 Docker。联网用 `sudo nmtui`。检查：
   ```bash
   uname -r                         # 6.1.115-vendor-rk35xx
   ip -brief addr; ping -c1 deb.debian.org
   ```

3. **编译机工具链（仅一次）**：
   ```bash
   ssh duck130
   cd ~/dev/microduck_build/radxa/deploy
   ./build/01-toolchain.sh --check   # 只体检
   ./build/01-toolchain.sh           # 缺什么装什么（Rust 1.94.1、aarch64 target、cargo-zigbuild、zig、sysroot）
   ```
   国内 apt 源可用阿里云镜像替换 `/etc/apt/sources.list.d/debian.sources` 后 `sudo apt-get update`。

4. **准备打包输入**（编译机）：
   - 策略：`~/dev/exports/src_files/` 与 `policy_set/` 必须是最新导出（当前 `policy_contract` 为 `obs [1,65] -> actions [1,15]`）；从训练机 `Skill/exports/` 拷过来。
   - ONNX Runtime：把 `onnxruntime-linux-aarch64-1.28.0.tgz` 放到 `~/dev/microduck_build/radxa/deploy/ort/`；缺它包能装但板上不能跑策略。

5. **出包**（编译机）：
   ```bash
   cd ~/dev/microduck_build/radxa/deploy
   DUCK_REPO=~/dev/microduck ./build/02-make-package.sh --no-build
   ```
   只改了策略/配置/脚本用 `--no-build`（约 2 分钟）；改了 Rust 就去掉（1 核约 40 分钟）。产物：`bundle/microduck-bundle-<sha7>-<YYYYMMDD-HHMMSS>-aarch64.tar.gz` 和 `VERSION`。

6. **传到板子并安装**（编译机）：
   ```bash
   BOARD=user@192.168.3.182 ./deploy.sh --app
   ```
   它自动 scp → 板端解包到 `~/duck-bundle` → `sudo ./install.sh --app`。**`install.sh` 不带参数就是完整部署**：ORT（包内必须有 `ort/libonnxruntime.so.*`）、GStreamer、NetworkManager/app-support、updaterd、mediad、btd 和修正后的 `robotd.toml` 全部由它装好；只要最小 robotd+configd 才用 `--no-app`。手工等价：
   ```bash
   scp bundle/microduck-bundle-*.tar.gz user@192.168.3.182:/tmp/
   ssh -t user@192.168.3.182 'mkdir -p ~/duck-bundle && tar xzf /tmp/microduck-bundle-*.tar.gz -C ~/duck-bundle && cd ~/duck-bundle && sha256sum -c MANIFEST.sha256 --quiet && sudo ./install.sh 2>&1 | tee /tmp/install.log'
   ```
   **不要** `sudo ./install.sh | head`（SIGPIPE 会让安装中途退出）。装完 `sudo reboot`，WiFi 迁到 NetworkManager 由 `robot-app-support` 在重启时收尾。

7. **重启**：`sudo reboot`（UART2 overlay 和 WiFi 迁移都要重启生效）。重启后 `/dev/ttyS2` 才出现。

8. **验收**：
   ```bash
   sh ~/duck-bundle/status.sh
   ls -l /dev/ttyS2; sudo fuser -v /dev/ttyS2        # 只应 robotd 持有
   systemctl is-enabled robotd configd               # enabled / enabled
   systemctl is-active  robotd configd               # active / active
   robotctl version                                  # 各行 revision 应一致
   robotctl health
   ```
   空板（没接舵机/IMU）时 `robotctl health` 为 `degraded`、`imu not ready`、日志报 `motor register check failed ... is servo power on?`，**属正常**；接上 HAT/舵机/IMU 后变 15 颗在线 + `imu ready`。

9. **核对配置**。本机新装构建包默认选 `profiles/radxa-hd1910.toml`。如果 `/etc/robot/robotd.toml` 已存在，安装器保留原文件，不会自动换成新模板。检查系统层和用户覆盖层均没有旧值，特别核对 `[bus.imu]` 的 `gyro_lsb_per_dps = 57.14285714285714` 和 `mount = [1.0, 0.0, 0.0, 0.0]`。本项目当前使用此 profile；本地 `/etc/robot/robotd.toml` 与 `/var/lib/robot/robotd.toml` 都要检查是否覆盖这些值。
   ```bash
   grep -nE '^(gain|action_scale|head_lowpass|legs_lowpass)' /etc/robot/robotd.toml /var/lib/robot/robotd.toml
   ```
   看到 `gain = 12`、`action_scale = 1.0` 才接舵机上电；若是旧的 `40 / 1.1`，说明部署包来自未修复的源码，重新同步 `microduck` 到最新提交并重打包。改过配置后 `sudo systemctl restart robotd`。

10. **接 HAT / 舵机 / IMU**：断电核对集成板插头脚序和电池极性。上电后 `robotctl health` 应见 15 颗和 ID 200。用 [IMU 验收流程](03-IMU-安装与朝向.md)检查直立、前倾、侧倾及三轴旋转。未过前不要启用行走策略，不要凭单一姿态试四元数。

11. **救急串口（装完当天做）**：包内自带 rescue：`scp -r ~/dev/microduck_build/radxa/deploy/rescue user@192.168.3.182:~/rescue`；板上 `cd ~/rescue && sudo ./setup-console.sh --no-uart && sudo reboot`；`--status` 应见 `usb-console` enabled/active、`/dev/ttyGS0`。USB-C 数据线接电脑出串口（Windows 如 COM12，115200）。详见 [06](06-RadxaZero3W-调试控制台.md)。

12. **网页遥控（可选，`mediad`）**：无 GStreamer 时先 `sudo ~/duck-bundle/setup-gstreamer.sh`；模板默认 `[media] source = "test"`（本机无摄像头，测试图源；接了摄像头再改回 `camera`）；`sudo systemctl enable --now mediad`；浏览器开 `http://<板IP>:8443/`。`--app` 已把 `mediad` 开到 `0.0.0.0:8443`。

13. **在线校准工具包（可选，`servo-web`）**：部署包已带 `~/duck-bundle/tools/servo-web/`，**`install.sh` 不安装也不启动它**。需要校准时在板上手动启用：
   ```bash
   cd ~/duck-bundle/tools/servo-web
   python3 -m pip install --break-system-packages -r requirements.txt   # 首次使用装依赖
   bash start-8081.sh    # 停 robotd、释放 /dev/ttyS2、8081 启动网页
   bash stop-8081.sh     # 用完停网页并恢复 robotd
   ```
   浏览器开 `http://<板IP>:8081`；只在校准/台架时启用，结束后务必 `stop-8081.sh` 恢复 `robotd`。

14. **升级 / 回滚 / 卸载**：升级＝再打新包后重跑 `deploy.sh --app`（装到新 `bundle-*` 目录并重启所有运行中单元）。回滚：`sudo ln -sfn /opt/robot/daemon/bundle-<旧版本> /opt/robot/daemon/current && sudo systemctl restart robotd configd`。卸载：`sudo ~/duck-bundle/uninstall.sh`（或 `--purge`）；不会删 `/etc/robot/robotd.toml` 与 `/opt/robot/policies`。

## 常见问题

| 现象 | 原因/处理 |
|---|---|
| `robotd` 起不来，日志 `No such file or directory`（`/dev/ttyS2`） | 装完没重启，或 `/boot/armbianEnv.txt` 的 `overlay_prefix` 仍是 `rk35xx`；检查 `overlays=uart2-m0`、`overlay_prefix=rk3568`、`console=display` 后 `sudo reboot` |
| 装完串口调试口没反应 | 正常：`uart2-m0` 把 UART2 给了舵机；装 USB-C 救急串口（步骤 11） |
| 舵机全不在 / `imu not ready` | 空板正常；已接硬件则查供电、接线与是否 `protocol = "feetech-sts"` |
| `warning: mediad cannot start ...` | 缺 GStreamer，只影响网页/摄像头，不影响走路：跑 `setup-gstreamer.sh` |
| `sudo` 在非交互 ssh 报 a password is required | 用 `ssh -t user@板子 'sudo ...'` |
| `robotctl health` 里 `robotd` 或 `configd` 版本不一致 | 旧进程未重启：`sudo systemctl restart robotd configd` |
