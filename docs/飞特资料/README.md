# 飞特舵机官方资料 · 副本

飞特《飞特舵机电子使用手册》快照（2026-09-17，来源 [doc.feetech.cn](http://doc.feetech.cn/#/prodinfodownload?srcType=FTServo-emanual-ab4947a479784a71a8cb7928)）；以官网为准。

| 文件 | 版本 | 官网更新 | 用途 |
|---|---|---|---|
| [`SCS通信协议-v1.0-2026-06-09.md`](SCS通信协议-v1.0-2026-06-09.md) | v1.0 | 2026-06-09 | 包格式、指令表；含重启 `0x08`、参数备份 `0x09`、状态重置 `0x0A`（2019 版无） |
| [`磁编码STS内存表手册-v1.1-2026-08-27.md`](磁编码STS内存表手册-v1.1-2026-08-27.md) | v1.1 | 2026-08-27 | HD-1910 所属 STS 系列内存表：EEPROM/SRAM 分区、出厂值、锁标志、状态位 |
| [`磁编码SMS内存表手册-v1.1-2026-08-27.md`](磁编码SMS内存表手册-v1.1-2026-08-27.md) | v1.1 | 2026-08-27 | SMS（RS485）版；与 STS 差异：7 应答返回延时（STS 预留）、33 运行模式 0~2、40 扭矩开关无阻尼值 2、83=Hts、相位 BIT5 含义不同 |
| `磁编码SMS&STS&HTS-十六进制指令生成表-250508.xlsx` | 250508 | 2025-05-08 | 填参数生成十六进制指令帧，串口助手直接发；含解锁/改 ID/清圈数/中位校准示例 |

- HD-1910-C001 为定制型号，官网无单独内存表；差异（出厂模式 4、扭矩、减速比）见 HD-1910 训练前数据清单（不在本仓库）。
- 其它入口：调试软件 FD [gitee.com/ftservo/fddebug](https://gitee.com/ftservo/fddebug)、Linux SDK [gitee.com/ftservo/FTServo_Linux](https://gitee.com/ftservo/FTServo_Linux)、Python SDK [gitee.com/ftservo/FTServo_Python](https://gitee.com/ftservo/FTServo_Python)。
- 更新接口：索引 `http://longbos.com:9009/workflow/yf-specification/getBysrcType/FTServo-emanual-ab4947a479784a71a8cb7928`；正文 `http://longbos.com:9009/workflow/yf-specification/getQr/<q>`（q 取索引正文 `#/f?q=…`；STS `2506abfb1cb0` · SMS `2602a06ca658` · SCS `2506ba160b93`）；返回 JSON `data.mdcontent`、`data.lastModifiedDate`。
