# 第三方声明 / Third-Party Notices

本仓库包含或衍生自以下第三方作品。分发、修改或商用前请遵守各自许可证。

## 上游模型与代码

| 项目 | 作者 | 许可证 | 在本仓库中的用途 |
|---|---|---|---|
| [pollen-robotics/microduck_rl](https://github.com/pollen-robotics/microduck_rl) | Pollen Robotics | 代码 Apache-2.0；3D 模型 CC BY-NC-SA 4.0 | 仿真 MJCF/STL、策略训练来源、`servo/servo-web/model/` 与 `identification/assets/model/` 的几何基础 |
| [pollen-robotics/microduck](https://github.com/pollen-robotics/microduck) | Pollen Robotics | Apache-2.0 | 运行时、设备树与配置参考 |
| [Rhoban/BAM](https://github.com/Rhoban/bam) | Rhoban | Apache-2.0 | 执行器模型与系统辨识依赖 |
| [LuwuDynamics/xgoduck_rl](https://github.com/LuwuDynamics/xgoduck_rl) | LuwuDynamics | Apache-2.0 | HD-1910 M6 执行器参数参考 |

## 3D 模型

`servo/servo-web/model/` 与 `identification/assets/model/` 中的网格来自上游
microduck_rl 公开发布的 MJCF/STL，属于 **CC BY-NC-SA 4.0** 衍生作品：

- 仅限学习、研究与个人复刻，**禁止商业使用**；
- 必须保留本声明与署名；
- 不是最新机械打印文件，不能直接用于生产或销售。

## 第三方软件与文档

| 内容 | 来源 | 许可证 | 位置 |
|---|---|---|---|
| 飞特 FD 调试软件 1.9.8.5 + CH340 驱动 | [gitee.com/ftservo/fddebug](https://gitee.com/ftservo/fddebug) | MIT | `servo/feetech-fd/`（LICENSE 同目录） |
| 飞特 SCS 协议、STS/SMS 内存表 | 飞特官网公开资料 | 官方文档，仅供对照 | `docs/飞特资料/` |
| STM32 CMSIS / LSM6DSV16X 驱动 | STMicroelectronics | 见各自 LICENSE | `imu/imu_to_dxl/firmware/Drivers/` |
| Three.js | three.js authors | MIT | `servo/servo-web/vendor/three.module.js` |

如发现署名或许可证遗漏，请在本仓库开 issue 更正。