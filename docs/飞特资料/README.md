# 飞特舵机资料

飞特《飞特舵机电子使用手册》快照（2026-09-17，来源 [doc.feetech.cn](http://doc.feetech.cn/#/prodinfodownload?srcType=FTServo-emanual-ab4947a479784a71a8cb7928)）；以官网为准。

| 文件 | 版本 | 官网更新 | 用途 |
|---|---|---|---|
| [`SCS通信协议-v1.0-2026-06-09.md`](SCS通信协议-v1.0-2026-06-09.md) | v1.0 | 2026-06-09 | 包格式、指令表；含重启 `0x08`、参数备份 `0x09`、状态重置 `0x0A`（2019 版无） |
| [`磁编码STS内存表手册-v1.1-2026-08-27.md`](磁编码STS内存表手册-v1.1-2026-08-27.md) | v1.1 | 2026-08-27 | HD-1910 所属 STS 系列内存表：EEPROM/SRAM 分区、出厂值、锁标志、状态位 |

- 本机使用 HD-1910-C001。原厂规格书位于 [`servo/hd1910-tester/`](../../servo/hd1910-tester/)，可直接查看额定电压、速度、扭矩及机械尺寸。
- 其它入口：调试软件 FD [gitee.com/ftservo/fddebug](https://gitee.com/ftservo/fddebug)、Linux SDK [gitee.com/ftservo/FTServo_Linux](https://gitee.com/ftservo/FTServo_Linux)、Python SDK [gitee.com/ftservo/FTServo_Python](https://gitee.com/ftservo/FTServo_Python)。
- 更新接口：索引 `http://longbos.com:9009/workflow/yf-specification/getBysrcType/FTServo-emanual-ab4947a479784a71a8cb7928`；正文 `http://longbos.com:9009/workflow/yf-specification/getQr/<q>`（q 取索引正文 `#/f?q=…`；STS `2506abfb1cb0` · SMS `2602a06ca658` · SCS `2506ba160b93`）；返回 JSON `data.mdcontent`、`data.lastModifiedDate`。
