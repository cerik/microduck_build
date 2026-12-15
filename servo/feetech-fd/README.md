# 飞特舵机调试软件（Windows）
配 ID、改参数、拉滑杆看舵机转：解压即用，共两个文件。

| 文件 | 干什么 | 版本 | 大小 |
|---|---|---|---|
| `FD1.9.8.5(250729).7z` | **FD 调试软件**：配 ID、开过流过压保护、拉滑杆测舵机 | 1.9.8.5（2025-07-29），中英文可切换 | 167 KB |
| `CH340_URT.rar` | **USB 转串口驱动**。URT-2 用不上：它是 CH343，Win10/11 自带驱动，插上即有 COM 口（实测 2026-09-12）；老款 URT-1 是 CH340，不认串口才装 | — | 224 KB |
## 装法
1. 插 URT-2 → 设备管理器「端口」出现 `USB-Enhanced-SERIAL CH343 (COMx)`，记下号；没出现才装 `CH340_URT.rar`（老款 URT-1）。
2. 解压 `FD1.9.8.5(250729).7z` → 直接运行，不用安装。
3. FD 里选该 COM 口 → 波特率 `1000000` → 点「打开」→ 点「搜索」。搜到舵机就通了。

飞线、供电、配 ID、改哪些参数、ID 对照表：按 [docs/飞特资料/](../../docs/飞特资料/) 的协议与内存表逐项配置。

## 来源与校验
从飞特官方 Gitee [gitee.com/ftservo/fddebug](https://gitee.com/ftservo/fddebug) master 分支原样复制（2026-09-11），MIT 许可（`LICENSE` 同目录）。sha256：`FD1.9.8.5(250729).7z` = `33b92ac03ff048238bb6455a96aec98e97f6c87a97903ac197406f6d937c7734`；`CH340_URT.rar` = `546aaf96a54647f7a3ddd7e21389d64be2d198926c6058d8b19ee90e9eea4e17`。怀疑损坏用 `sha256sum` 核对；更新：去上述仓库取新版，换文件并改这里的版本号、哈希和 [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) 里的版本。

## 网页调试台
FD 只能在 Windows 上跑。装到板子上或想看 3D 模型跟着动，用 [`../servo-web/`](../servo-web/)：`python server.py --port COM5`，浏览器打开就能拖，还能一键导出 0–90 全部寄存器。
