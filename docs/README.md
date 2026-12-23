# 当前构建与上机文档

本文档针对 Radxa Zero 3W、官方 HAT、HD-1910-C001 和髋部水平安装的 MD-HUB-IMU-01。硬件改动后的第一步不是重训，先完成接线、关节零位和 IMU 验收。

| 任务 | 文档 |
|---|---|
| 新机接线和上机顺序 | [bringup/README.md](bringup/README.md) |
| IMU、重心及系统辨识 | [髋部 FT6 与 HD-1910 实测指南](measurements/髋部FT6与HD1910行走适配.md) |
| Radxa 镜像与服务部署 | [RadxaZero3W.md](bringup/05-RadxaZero3W.md) |
| 构建和打包 | [编译机与部署](build/编译机与部署.md)、[Radxa deploy 套件](../radxa/deploy/README.md) |
| 舵机协议与寄存器 | [飞特资料](飞特资料/README.md) |

## 配置要点

- 部署 profile 为 `radxa-hd1910`，其中身体 IMU 为 FT6 原始角速度比例 `57.142857`，水平安装 `mount=[1,0,0,0]`。
- Radxa profile 和用户层配置不同步时，先检查 `/etc/robot/robotd.toml` 与 `/var/lib/robot/robotd.toml`，再启动控制策略。
- 没有新机器的实测报告前，不要复制旧校准值、旧的重心数值或策略配置快照。

旧的单机行走日志和部署快照已移除，因为它们记录的是不同 IMU、不同结构和一次性机器状态。
