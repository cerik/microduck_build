# imu/tools · IMU 探针

目的：板端直读 LSM6DSV16X 的 `WHO_AM_I`、SFLP 配置和 FIFO 记录，确认融合真的在出数（不只看 `robotctl health` 的 `imu.ready`）。前提：板端运行，脚本会先停 `robotd`，读完拉起。

1. 运行探针：`sudo python3 lsm6dsv16x-fifo-probe.py`（或 `sudo python3 lsm6dsv16x-fifo-probe.py --bus 0 --address 0x6a`）。
2. 验收：输出 `WHO_AM_I = 0x70`、SFLP 60 Hz、`tag 0x13` 记录及非零四元数。

安装位置、`mount` 和验收见 [`docs/bringup/03-IMU-安装与朝向.md`](../../docs/bringup/03-IMU-安装与朝向.md)；总线协议和固件见 [`../imu_to_dxl/`](../imu_to_dxl/)。
