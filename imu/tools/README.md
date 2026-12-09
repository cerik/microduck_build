# imu/tools · IMU 探针

## `lsm6dsv16x-fifo-probe.py`

直接读板载 LSM6DSV16X 的 `WHO_AM_I`、SFLP 配置和 FIFO 记录，确认融合真的在出数，而不是只看 `robotctl health` 的 `imu.ready`（后者要等 50 Hz 控制循环写）。

在板端跑，脚本会先停 `robotd`，读完再拉起：

```bash
sudo python3 lsm6dsv16x-fifo-probe.py
sudo python3 lsm6dsv16x-fifo-probe.py --bus 0 --address 0x6a
```

正常输出应看到 `WHO_AM_I = 0x70`、SFLP 60 Hz、`tag 0x13` 记录，以及非零的四元数。安装位置、`mount` 和验收见 [`docs/bringup/03-IMU-安装与朝向.md`](../../docs/bringup/03-IMU-安装与朝向.md)；总线协议和固件见 [`../imu_to_dxl/`](../imu_to_dxl/)。
