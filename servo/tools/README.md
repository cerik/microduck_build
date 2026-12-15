# servo/tools · 台架命令行工具
网页调试台和 `0x0B` 校准在 [`../servo-web/`](../servo-web/)；这里放不适合塞进网页、但台架排查要用的命令行工具。两者不能同时占用同一个串口。
## 依赖
`py -3 -m pip install -r ..\servo-web\requirements.txt`
## 文件
- `servo-bench.py` / `.cmd`：扫描、逐颗读数、摆姿势、限位、`soak` 总线测试；`move` / `nudge` / `release` / `configure` 等要显式 `--yes`（写入）。
- `servo-report.cmd`：调 `../servo-web/servo_report.py` 做只读体检（❌ 不写）；`start-servo-web.cmd`：调 `../servo-web/server.py` 启动网页调试台（看页面操作）。
- `urt2-servo-ping.py`：FE-URT-2 / 板端单颗 PING 与 UART 回环测试（❌ 不写）；`head-limits.py`：头部 4 颗（30–33）角度硬限位，写 EEPROM 后用 REBOOT 验证（✅ 写）。
- `_bootstrap.py`：让 `servo-bench.py` 在误激活虚拟环境时改用系统 Python。另：`servo_report.py`、`servo_kd.py`、网页调试台都在 [`../servo-web/`](../servo-web/)。
## 常用命令
```powershell
servo-bench.cmd scan                 # 15 颗明细
servo-bench.cmd pose                 # 边用手摆边看读数，Ctrl+C 停
servo-bench.cmd read 24              # 单颗详情；watch 24 实时盯一颗
servo-bench.cmd configure            # 保护/限位干跑；加 --yes 真写 EEPROM
servo-bench.cmd soak 12 --times 500 --verbose        # 单颗 500 次（只读）
servo-bench.cmd soak-sync --times 500 --verbose      # 15 颗 500 轮（只读）
servo-bench.cmd soak-sync --groups 5 --times 3000
```
`head-limits.py` 在板端跑，先停 `robotd`：`sudo systemctl stop robotd` → `sudo python3 ~/servo/tools/head-limits.py --verify` → `sudo python3 ~/servo/tools/head-limits.py --apply` → `sudo systemctl start robotd`。
## 总线偶发丢包
`soak` 是单颗一问一答，`soak-sync` 是一条 SYNC_READ 读多颗。HD-1910 15 颗背靠背应答时 **#13 的末字节会压到下一帧起始边沿**，表现为「坏帧永远落在 #13 前一颗」，校验字节 bit7 被抬高。实测（500 kbps 旧板）：

| 测法 | 结果 |
|---|---|
| 15 颗一条 SYNC_READ × 3000 | 69 轮失败（2.3%），全是 #12 |
| 拆成 3 段 × 5 颗 × 3000 | 0 |
| 单颗 #12 × 5000 | 0 |
所以 `servo-web` 和 `robotd` 都按 **3 段 × 5 颗** 读（`READ_GROUPS`），`soak-sync --groups 5` 可复现这个读法。2% 的孤立丢帧会让该 tick 沿用上一帧，属质量损失，不是某颗舵机坏了。同一时间只能一个程序占串口，跑之前关掉网页调试台和 FD。
