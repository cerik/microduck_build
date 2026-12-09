# MicroDuck 系统识别工程

> 把"指令 → 磁编码器 → 连杆 → 脚底 → 地面"这条链上每一个会撒谎的环节测出来，
> 并且让识别结果只有一个出处。

本文档是**可执行清单**，不是论文。每一项都写了：怎么测、用什么测、什么时候算过。
代码模块在 [§5](#5-工具清单) 里列出 —— `mdid/` 已落地 `paths.py` 和 `infer_policy.py`，
`tools/` 四个工具可直接跑；`exp/` 那些还没写。

---

## 0. 这份文档怎么用

| 角色 | 做什么 | 不做什么 |
|---|---|---|
| 测量 | 按 §3 的顺序做实验、存原始日志、记录 meta | 不改模型文件 |
| 拟合 | 从 `data/` 复现参数，写进 `out/id-YYYYMMDD/` | 不碰机器 |
| 落地 | 由 `out/id-…/` 生成模型/配置，跑验收 | 不手工改数字 |

**版本化规则**：一次完整识别 = 一个 `out/id-YYYYMMDD-HHMM/` 目录，里面
`params.json`（识别值）+ `report.md`（判据通过与否）+ `data/` 指针。
训练、部署、回滚都只能 pin 某个目录，不允许"用最新的"。

**当前已知 / 未知**（这是本文档存在的原因）：

| 项目 | 状态 | 值 / 出处 |
|---|---|---|
| 执行器 kt / R / 摩擦 / 延迟 | ✅ 有 | `1910_m6.json`，BAM m6 台架拟合（单颗、离线） |
| 关节方向符号 | ✅ 有 | HD-1910 与 XL330 **全部 15 轴反向**（实测 2026-09-20） |
| 零位 offset | ✅ 有 | 舵机 EEPROM reg 31，调试台标定 |
| 舵机 D 增益（Kd） | ✅ 已确认 | 必须 **0**（EEPROM reg 22 + 运行 reg 51）；出厂 40，不关会「站着稳、一走就散」。工具：`servo/servo-web/servo_kd.py` |
| 每段质量 / CoM / 惯量 | ⚠️ 两份互相矛盾 | 训练模型 771.5 g（已按实测打过补丁、CoM 前移 7.5 mm）；robotd 用的 `kinematics/assets/alpha/robot_walk.xml` 仍求和 744.36 g —— **差 27 g** |
| 闭环刚度 = f(P) | ⚠️ 部分确认 | 2026-12-08 实机：Kd 40→0、robotd `gain=12`、`action_scale=1.0` 后正常行走；P（reg 21/50）保持 20，**不是 0**。P=20 与 `kp_fw=5` 的对应仍待台架测 |
| 背隙 | ⚠️ 有机制、无实测值 | `add_backlash.py` + `robot_*_backlash.xml` + 训练 DR ≈2°；数据手册 `HD1910_GEAR_BACKLASH_DEG = 0.5`；**实机从未测**，且主线 `scene_walk` 未启用 |
| 脚底摩擦 µ | ❌ 无实测 | 不是 MuJoCo 默认值，而是 `microduck_constants.py` 里 `FULL_COLLISION.friction=(1.0,)` 显式写死 |
| 真实端到端延迟 | ❌ 无实测，但**训练已覆盖** | 训练 `delay_min/max_lag=3/6` 物理步 × dt 0.005 s = **15–30 ms**；实机估计 16–26 ms，落在包络内 |
| 结构柔顺 | ❌ 无 | sim 里完全没有这一项 |
| IMU 安装旋转 | ❌ 无 | 只能用 site 位置猜；本会话已证明"假倾斜"能直接走倒 |

---

## 1. 为什么做：五条有证据的可疑项

不是为了"更精确"，而是因为下面每条都能单独解释"能迈腿但向前栽"。

1. **延迟：训练已经覆盖，不是缺口 —— 这一条我先前写错了。**
   `1910_m6.json` 里的 `command_delay = 6 ms` 只是 BAM 执行器内部的延迟，**不是训练时的总延迟**。
   训练实际用的是 `hd1910_actuators.py` 的 `HD1910_DELAY_MIN_LAG = 3` / `MAX_LAG = 6`，
   单位是 **物理步**（mjlab 明确写着 `delay_min_lag: Minimum command delay in physics
   timesteps`），而 `MujocoCfg(timestep=0.005)` → **15–30 ms 的命令延迟 DR**。
   按 §2 的算术，实机端到端约 16–26 ms，**落在训练包络之内**。
   所以延迟仍然是 P1 要测的（要确认没有 p99 长尾），但它的身份是"验证"，不是"找缺口"。
2. **刚度对不上**。部署 P=20（reg 50 运行时），训练带是 2.5–10；
   模型里的 `kp=0.55 Nm/rad` 是训练时那个 P 的表现，**从未在 P=20 上测过**。
   另外训练用的 `forcerange` 是 **±0.96 Nm**（XL330 量级），而实测 #30 在 2.09 A 下
   按 kt 0.6238 推算 ≈1.3 Nm —— 如果那个电流是真的（看着像堵转），
   **训练时这一路力矩是被削过的**。
3. **脚底 µ 是写死的 1.0，从没测过。** 不是 MuJoCo 默认值，而是
   `microduck_constants.py` 里 `FULL_COLLISION.friction = {r"^(left|right)_foot_collision$": (1.0,)}`
   显式指定。打滑 → 支撑腿往回趟 → 躯干继续前冲 → 前栽。和你的症状一致。
4. **CoM 有两份互相矛盾的模型。** 训练用的 `robot_walk.xml` 已被
   `apply_measured_inertials.py` 按实测 771.5 g 打过补丁、整机 CoM 前移 7.5 mm；
   而 robotd 做 FK/CoM 用的 `kinematics/assets/alpha/robot_walk.xml` 求和只有 **744.36 g**，
   也没有那 7.5 mm。同一个鸭子，两份模型差 **27 g / 7.5 mm** —— 这一项本身就是 P0。
   另外头壳一件 **172.6 g（占整机 23%）**，挂在 4 个关节的臂上；腿只占 32%。
5. **背隙：机制齐全，实测值为零。** `add_backlash.py` 能插 passive 关节、
   `BacklashEncoderBamActuatorCfg` 能让编码器读在背隙之后、训练 DR 用 ≈2°，
   数据手册写 ≤0.5°（`HD1910_GEAR_BACKLASH_DEG`）。**但实机从没测过**，
   而腿长 10 cm，1° 背隙 = 脚位移 1.7 mm，足以造成极限环与相位丢失。

---

## 2. 参数清单（六组）

优先级：**P0** = 不做后面就没意义 / 能一票否决结论；**P1** = 影响一阶行为；**P2** = 收益递减。

### A 组 · 观测链（policy 直接吃，错一点就是"看见假世界"）

| # | 参数 | 影响 | 测量方法 | 器材 | 优先级 | 判据 |
|---|---|---|---|---|---|---|
| A1 | 零位 offset **重复性** | obs 关节角整体平移 | 同一姿势断电/上电 ×10，读 position | 无 | P0 | 散布 <0.5° |
| A2 | 方向符号 | 反向即翻车 | 单关节 +0.1 rad，用 FK 看躯干倾角符号 | 无 | P1 | 15/15 一致 |
| A3 | 位置标度 / 多圈回绕 | obs 线性误差 | 手动转 90°，拿 IMU 当量角器核对计数 | 无 | P1 | 误差 <0.5% |
| A4 | **IMU 安装旋转** | 假倾斜 → 自己走倒 | 6 个静态面采样重力向量，拟合旋转矩阵 | 无 | **P0** | 残差 <1° |
| A5 | IMU 相位滞后 | 等效额外延迟 | 手转 → 陀螺积分 vs 四元数差分，互相关 | 手机慢动作 | P1 | 群延迟 <1 个 tick |
| A6 | 速度观测单位/量化 | obs 噪声 | 读 reg 18 bit2（已确认=1 步/秒） | 无 | P2 | 与训练一致 |

> A4 是性价比最高的一项：不拆机、不要器材、半小时出结论，而它的失效模式恰好是"向前栽"。
> 本会话已经踩过一次：`use_projected_gravity=False` 导致喂给 policy 的是原始加速度计，
> 直立时读到 `[0.501, 0, -0.865]`（30° 假倾斜），policy 2.3 s 把自己走倒。

### B 组 · 执行器与传动

| # | 参数 | 现状 | 要补的 | 器材 | 优先级 | 判据 |
|---|---|---|---|---|---|---|
| B1 | kt / R | 0.6238 / 4.91 | 2 颗复核批次差 | 秤 + 台钳 | P1 | 批次差 <10% |
| B2 | 摩擦（Stribeck / 库仑 / 粘滞） | m6 已拟合 | 同上 | 同上 | P1 | — |
| B3 | **背隙** | 机制有、实测无（DR≈2°，手册≤0.5°） | 准静态 ± 递增步进，找编码器开始响应的阈值 | 台钳 | **P0** | 重复性 <0.2° |
| B4 | **闭环刚度 = f(P)** | 无 | 恒定外力下测偏转，扫 P = 10 / 20 / 32 | 台钳 + 配重 | **P0** | 单调、可拟合，误差 <10% |
| B5 | 限幅 / 过流保护 | 吃过单点 22 A 跳闸 | 读 reg 16/28/48 + 阶跃试探 | 可调电源 | P1 | 记录跳闸点 |
| B6 | **总线时序（1 Mbps）** | 只有 500 kbps 的数 | 单进程时间戳，15 颗一轮读+写 | 无 | **P0** | 有耗时分布 + p99 |
| B7 | 温升降额 | #30 neck 现 2.09 A / 36→37 °C | 长时记录 | 可调电源 | P2 | 漂移 <5% |

**B6 的算术**（先写下来，测完对答案）：一轮读 8.4 ms / 15 颗 = **560 µs 一颗**。

- 线速：15 字节载荷的应答帧 = 21 字节 = 168 bit，500 kbps → **336 µs**
- 余下的 **~224 µs** 是应答转向时间（DTs，reg 81）

所以 1 Mbps 下推算 ≈ 15 × (168 + 224) µs ≈ **5.9 ms**。这是推算不是结论：
若实测明显偏离 6 ms，说明 DTs 不是唯一开销（重试、tick 错位、驱动缓冲都在里面）。
而 5.9 ms 已经占掉 20 ms tick 的 30% —— 这才是延迟预算要重新算的原因。

**B4 的做法**（没有扭矩传感器也能做）：台钳夹住连杆末端，在已知力臂上挂已知质量
（矿泉水瓶 + 电子秤称过），命令关节保持不动，读 `present position` 的稳态偏转量
θ，刚度 = m·g·L / θ。换 3 个配重 × 3 个 P 值 = 9 个点，拟合 `K(P)`。
注意：**必须先做 B1**，否则电流→力矩的换算没有基准。

### C 组 · 刚体

| # | 参数 | 影响 | 方法 | 器材 | 优先级 | 判据 |
|---|---|---|---|---|---|---|
| C1 | 关节原点 / 连杆长 | FK 与真实偏差 | 卡尺量 12 个尺寸，对 MJCF | 卡尺 | P1 | 误差 <1 mm |
| C2 | 每段质量 | 重力矩 | 秤（整机 + 可拆段） | 电子秤 | P1 | 总和 = 整机 ±2 g |
| C3 | **每段 CoM** | 静稳定边界 | **30 姿势 × 15 力矩的回归**（用舵机当力矩传感器）+ 两次悬吊交叉验证 | 吊架 | **P0** | 与悬吊差 <5 mm |
| C4 | 惯量 | 步态频响 | 双线摆（要拆机） | — | P2 | **建议放弃**，见 §2.1 |

**C3 的关键技巧**：`present load` / `present current` 就是力矩传感器。摆 30 个互不相同的
静态姿势，每个姿势停稳 500 ms 后平均 100 帧，得到 30×15 个力矩方程；
关节角来自编码器，力臂来自 FK，未知量是每段的 `m_i` 和 `r_i`（3 维）。
最小二乘一次解出全部 —— **不拆机、不额外器材**，这是这套工具里最值钱的一个实验。

悬吊法校验：从两个不同点各吊一次，两次铅垂线求交 = 整机 CoM。10 分钟，用来验证回归。

### D 组 · 接触（最可能解释"能迈腿但向前栽"）

| # | 参数 | 现状 | 方法 | 器材 | 优先级 | 判据 |
|---|---|---|---|---|---|---|
| D1 | **脚底滑动 µ** | `microduck_constants.py` 写死 1.0，没测过 | **倾斜法**：µ = tan θ（见 §4.2） | 木板 + 卡尺 + 手机 | **P0** | 重复性 <10% |
| D2 | 脚底柔度 | 无 | 秤 + 卡尺测压强-位移斜率 | 电子秤 + 卡尺 | P1 | 可重复 |
| D3 | 接触几何 | 来自 STL | 白纸拓印 vs 网格碰撞体 | 无 | P1 | 轮廓差 <2 mm |
| D4 | **真实地面** | 未知 | D1 在你真正让它走的地面上做 | — | **P0** | — |

### E 组 · 结构柔顺（sim 里完全没有）

| # | 参数 | 方法 | 器材 | 优先级 | 判据 |
|---|---|---|---|---|---|
| E1 | 腿弯曲刚度 | 台钳夹住躯干，脚挂配重，手机慢动作/卡尺测挠度 | 台钳 + 配重 + 卡尺 | P1 | **1 N 下 >2 mm 就必须进模型** |
| E2 | 躯干 / 颈部 | 同上 | 同上 | P2 | — |

### F 组 · 验收（不是识别，是闸门）

| # | 内容 | 判据 |
|---|---|---|
| F1 | `rollout.py` 用识别参数重跑 `hold` / `vx=0` / `vx=0.15` | 与实测躯干 pitch 轨迹相关系数 >0.8 |
| F2 | 悬空迈腿 10 s | 不出现单调 pitch 漂移 |
| F3 | 落地短程 | 无滑步（手机录像逐帧看脚底相对地面位移） |

### 2.1 明确**不做**的项（附理由，省时间）

| 项 | 为什么不测 |
|---|---|
| 每段惯量张量 | 要拆机做双线摆；30% 误差对 2 Hz 步态影响 <5%，而背隙/延迟/摩擦是一阶项 |
| 电机电感 | 带宽远高于 50 Hz 控制环，无影响 |
| IMU 噪声密度 / Allan 方差 | 芯片内部 SFLP 融合已滤波，policy 吃的是融合后的姿态 |
| 电池内阻 / 放电曲线 | 用可调电源固定 7.4 V 即可隔离；真要测，记电压就够 |
| 舵机个体一致性（15 颗全测） | 2 颗抽检 + 全 15 颗的静态力矩回归（C3 顺带覆盖）即可 |

---

## 3. 执行顺序

每阶段：**目的 / 前置 / 姿势 / 步骤 / 判据 / 失败怎么办**。
时间是最坏的估计，含反复。

### P0 · 对账与基线快照（≈1 h）

**目的**：确认"现在有多少份模型、各是谁在读"，避免测完落到没人用的地方。

1. 15 颗寄存器全 dump（P/D/I、offset、限位、保护电流、DTs、相位、运行模式）→ `out/id-…/regs.csv`
2. 四份模型 diff：质量总和、关节原点、脚底 site 位置（**下面是仓库外路径，只作对照，不是本目录的运行依赖**）
   - `microduck/kinematics/assets/alpha/robot_walk.xml`（robotd 的 FK/CoM，**无 geom**，求和 744.36 g，有 golden fixture `fk_alpha.json`）
   - `microduck_rl/src/mjlab_microduck/robot/microduck/robot_walk.xml`（训练，有碰撞体，求和 771.5 g）
   - `microduck_rl/src/mjlab_microduck/robot/microduck/joints_properties.xml`（关节参数，XL330 派生）
   - `microduck_rl/src/mjlab_microduck/robot/hd1910/1910_m6.json`（BAM 执行器，与本目录 `assets/actuator/` 那份应一致）
3. 确认**上一次训练用的是哪个 scene**（`scene_walk.xml` 还是 `scene_walk_backlash.xml`）

**姿势**：吊着，不动。
**判据**：能回答"改了 CoM 要改几个文件" —— 答案是至少 2 个文件 + 1 个 fixture。
**失败怎么办**：如果四份模型质量互不相同，先只统一**质量与关节原点**，其余留到 C 组。

### P1 · 延迟与观测链（≈2 h）· 最优先

> **等标定做完再开始**：调试台独占总线，P1 的第一步要求整个总线只有测量进程。

**目的**：确认实机延迟落在训练包络（15–30 ms）内且没有长尾，并查清 IMU 对齐 ——
后者是本会话唯一被证实能一脚踩死的项（假倾斜 → policy 自己走倒）。
延迟本身**不是**已证实的缺口，别把它当结论用。

1. **B6 总线时序**：关掉调试台（它会占 `/dev/ttyS2`），单进程在 1 Mbps 下循环发
   15 颗 `sync_read` + `sync_write`，记录每轮耗时；跑 3000 轮取分布与 p99。
2. **A4 IMU 对齐**：把鸭子摆到 6 个静态朝向（正立、倒立、左右侧躺、前倾/后倾各一），
   每个朝向停 3 s 记录投影重力；拟合 sensor→body 旋转，看残差。
3. **A1 零位重复性**：同一姿势断电/上电 ×10。
4. **A5 IMU 滞后**（可选）：手拿鸭子快速左右摇，同时手机 240 fps 录像。

**姿势**：吊着，绳子放松但**不要让它着地**；手扶稳定后松手再采样。
**判据**：IMU 拟合残差 <1°；零位散布 <0.5°；1 Mbps 下的总线 p99 < 10 ms（即不超过半个 tick）。
**失败怎么办**：若 p99 明显超过 15 ms（训练包络上限），先解决时序再谈 retrain
—— 提高 tick 周期、减少每 tick 读取字节数、或换更强的板子，都比重新训练便宜。

### P2 · 静态执行器与质量/CoM（≈3 h）

**前置**：P1 的 A1/A2 通过（否则关节角是错的）。

1. **B4 刚度(P)**：台钳夹住被测连杆，挂配重，测稳态偏转；P = 10 / 20 / 32 三档；
   关节取 hip_pitch、knee、ankle 各一颗。
2. **B1 复核**：2 颗舵机上台架跑 BAM 记录（`bam/feetech/record.py`），复核 kt/摩擦。
3. **C2 整机与分段称重**。
4. **C3 力矩回归**：30 个姿势 × 15 力矩 → 最小二乘解每段 `m, r`。
5. **C3 校验**：两点悬吊求整机 CoM，与回归比对。

**姿势**：吊着；**被测腿的脚夹住或压在台面上，其余关节松力矩**（避免互相较劲）。
C3 回归时**所有关节都要有力矩**（保持姿态），所以用吊架而不是台钳。
**判据**：刚度- P 单调可拟合、负载下沉误差 <10%；整机质量 ±2 g；CoM 与悬吊差 <5 mm。
**失败怎么办**：若回归病态（多解），减少未知量 —— 左右对称合并、把 ankle 与 foot 合成一段。

### P3 · 动态：背隙、延迟、频响（≈3 h）

1. **B3 背隙**：被测关节自由（腿吊着），命令从 0 开始以 +0.02 rad 递增的台阶，
   每步停 1 s，记录 position；反方向重复。画出"指令-响应"的滞回环，半宽即死区。
2. **B6 端到端延迟**：单关节 8° 阶跃，同一进程内高频采样 position（单颗可到 200–500 Hz），
   同时**手机 240 fps 录像**作为独立时钟（帧间隔 4 ms）。
3. **扫频**：0.5→15 Hz 的 chirp（幅度 8°），得 Bode 图，与 BAM 模型仿真叠加。

**姿势**：吊着；被测关节**自由**、其余关节松力矩（只保留被测那一路）。
**判据**：阶跃的超调 / 上升时间 / 延迟三项与模型误差 <10%；1–10 Hz 相位误差 <15°。
**失败怎么办**：若背隙 >1°，先把背隙放进模型再谈线性模型 —— 否则拟合出的是"平均的错"。

### P4 · 接触（≈1.5 h）

1. **D1 倾斜法**：见 §4.2。每个脚底 × 2 种地面（瓷砖 / 木地板，或你实际走的地面）。
2. **D2 脚底柔度**：脚平放秤上，压不同配重，测脚印压痕（卡尺或慢动作）。
3. **D3 轮廓**：白纸拓印脚底，对 STL 网格。

**姿势**：吊着，脚平放在地面/秤上，绳子只承担"不倒"。
**判据**：µ 重复性 <10%；柔度曲线可重复。
**失败怎么办**：若倾斜到 35° 前鸭子先翻，改用**水瓶+滑轮拉动法**（见 §4.2 备选）。

### P5 · 结构柔顺（按需，≈2 h）

**只在 C3 完成后判断**：如果 CoM 回归的残差集中在某个连杆上，那它多半在弯。

1. **E1**：台钳夹住躯干，脚挂 0.5 / 1 / 1.5 N 配重，卡尺量脚的高度变化；
   同时手机慢动作看是哪一段在弯。
2. 若 1 N 下挠度 >2 mm：把等效刚度写进识别报告，sim 里用串联弹簧近似。

**姿势**：吊着，只夹住躯干，腿完全松弛。
**判据**：挠度-载荷线性、可重复。
**失败怎么办**：非线性（打印件咬合）→ 分段线性表，别硬拟合成弹簧。

### P6 · 闭环验收（≈3 h）

**前置**：P1–P4 全部通过。**这是唯一允许改训练参数之前的闸门。**

1. `rollout.py` 用识别参数重跑三种情形，导出躯干 pitch / 高度 / 关节角轨迹。
2. 实测同样三种情形（先吊着，再落地），手机录像 + 舵机日志。
3. 对齐时间轴（用一次明确的动作作为同步点），算相关系数。
4. 只有 F1/F2/F3 都过了，才讨论要不要重新训练、以及改哪些 DR 范围。

**判据**：pitch 轨迹相关系数 >0.8；10 s 悬空无单调漂移；落地无滑步。
**失败怎么办**：**不要重训**。回到残差最大的那一组（几乎总是 B3/B4/B6 或 D1），
补测后再验收。重训是把误差学进策略，不是消除误差。

---

## 4. 器材与替代方案

### 4.1 现有器材

| 器材 | 用在 |
|---|---|
| 电子秤 / 厨房秤 | C2 称重、B4 配重标定、D2 脚底柔度 |
| 卡尺 | C1 尺寸、E1 挠度、D2 压痕、D1 倾斜高度 |
| 台钳 / 夹具 | B3 背隙、B4 刚度、E1 柔顺（夹住连杆/躯干） |
| 手机慢动作 | 独立时钟源（240 fps = 4 ms）、延迟验证、挠度观察 |
| 可调直流电源 | 固定 7.4 V 隔离电池；读总电流与 reg 69 交叉校验 |
| 绳子吊架 | 所有动态实验的支撑；CoM 悬吊法 |

**配重怎么来**：矿泉水瓶 + 电子秤 = 精确配重（一瓶 550 ml ≈ 5.4 N）。比买砝码快。

### 4.2 没有拉力计，µ 怎么测

**主方法 · 倾斜法**（精度 ±5%，够用）：

1. 鸭子力矩开着（保持姿势），放在一块平整木板上，木板放在目标地面上。
2. 缓慢抬高一端，直到**脚底开始相对木板滑动**（不是鸭子翻倒）。
3. 记下临界角 θ，则 **µ = tan θ**。
4. 角度怎么读：卡尺量抬高高度 `h` 与支点到底边距离 `l`，`θ = atan(h/l)`；
   或用手机水平仪 app 直接读（两次读数取平均）。
5. 两个脚各测 3 次，正反向各一次（抬脚端 / 抬另一端）。

**备选 · 拉动法**（若先翻倒）：把鸭子用绳子吊到刚好接触地面，脚底贴地；
用细线绕过桌沿的滑轮挂水瓶，**缓慢加水**直到滑动；µ = 水重 / 正压力（正压力用秤测）。
细线要水平，滑轮摩擦要小（用圆珠笔杆当滑轮即可）。

**注意**：µ 是"脚底-地面"的配对属性。训练的 µ=1.0 是 MuJoCo 默认值，
你测出来的数才是模型该用的数 —— 这一项改了**大概率要重训**，但改之前先做 P6 验收。

### 4.3 安全（每阶段都适用）

- 全程**吊着**，绳子留一点余量：能自己站，但倒了不摔。
- 任何时刻可以 `Ctrl-C`：安全壳要保证**松力矩**而不是保持最后指令。
- 单点大电流不跳闸（22 A 那条教训），改用看门狗：连续 N ms 超阈值才降力矩。
- 温度 >55 °C 停止（#30 neck 现在稳态 2.09 A、36 °C 在涨，先查它为什么堵转）。

---

## 5. 工具清单

### 5.0 目录现状

```
identification/
  README.md              本文档
  requirements.txt       四个 PyPI 依赖（含版本坑的说明）
  pyproject.toml         同一份依赖，`pip install -e .` 也能装
  mdid/                  Python 包（MicroDuck IDentification）
    paths.py             所有资产路径的唯一出处
    infer_policy.py      闭环推理（从 microduck_rl/scripts 复制，已不依赖那个仓库）
  assets/
    model/               scene_walk.xml / robot_walk.xml (+backlash 变体) + assets/*.stl
    actuator/1910_m6.json
    policy/walk.onnx     P6 的基线策略
  tools/                 四个可执行工具（只用 mdid 和 assets）
    rollout.py           P6 闭环验收（唯一可信的 rollout）
    step_resp.py         板上单关节阶跃 + --dump 寄存器，纯 stdlib，可直接 scp 上板
    hold_trace.py        保持轨迹诊断：关节下沉还是躯干倾倒
    model_diag.py        几何 / 接触 / CoM 诊断
  data/<session>/        原始记录（每次测量一个子目录，见 §7）
  out/id-YYYYMMDD-HHMM/  识别结果 + report.md（训练和部署只 pin 这里）
```

**独立可执行**：本目录不自带对其它仓库的运行时依赖。模型、执行器参数、策略都在
`assets/` 里，代码在 `mdid/`，依赖只有 PyPI 上的四个包（见 `requirements.txt`）。
已在**隔离目录 + 全新 venv**上验证：`model_diag.py`、`hold_trace.py`、
`rollout.py --hold`、`rollout.py --vx 0.15`（加载 `assets/policy/walk.onnx`，3 s 走 0.273 m）
四个全部跑通。

> ⚠️ BAM 有个同版本号不同代码的坑：PyPI 的 `better-actuator-models==1.0.1` 与本地
> `bam` 仓库的 1.0.1 **实现不同**（`feetech/actuator.py` 3.2 KB vs 6.2 KB），
> 同一个 `--hold` 给出 tilt 4.3° vs 6.9°。历史结论里的数（1.147 m/10 s 等）出自本地那份；
> 本工具以自己的实测为基线，不追那两个数，但记录里要写清用的是哪一份。

### 5.1 直接复用（不要重写）

> 下面三条是 **BAM 项目**（PyPI 包 `better-actuator-models`）自带的台架识别流程，
> 只在 B 组用；它们需要真的插上单颗舵机 + 力臂，跟本目录的运行时无关。

| 已有 | 用途 |
|---|---|
| `bam.feetech.record`（BAM 项目） | 挂已知质量+力臂，跑 5 条标准轨迹（`lift_and_drop` / `sin_sin` / `up_and_down` / `sin_time_square` / `nothing`），采 position/speed/voltage |
| `bam.fit`（BAM 项目） | `--actuator --model m6 --method cmaes --load-study` → params.json |
| `bam.to_mujoco` / `bam.mjlab`（BAM 项目） | 识别结果注入 MuJoCo / 训练环境 |
| robotd 自带 `achieved_hz` / 健康报告 | 总线时序与抖动的第一手数据 |
| `servo-web` 调试台 | 手动 jog + 47.5 Hz 实时遥测（**会占用总线**） |
| [tools/rollout.py](tools/rollout.py) | 闭环回放，P6 验收。**只信这一个**：`--kp-fw` 默认 5、执行器从 `assets/actuator/1910_m6.json` 加载、`use_projected_gravity=True` |
| [tools/step_resp.py](tools/step_resp.py) | 板上阶跃 / 寄存器 dump，B1/B6 的起点（纯 stdlib，无第三方依赖） |
| [tools/hold_trace.py](tools/hold_trace.py) · [tools/model_diag.py](tools/model_diag.py) | 保持 / 几何诊断。⚠️ 这两个内部仍调 `load_bam_model`（会硬编码 XL330，kt=0.366），**结论只对几何、接触和 CoM 有效，别拿它们的力矩数字说事** |

### 5.2 待实现（本文档只定职责，不写实现）

已经落地的：`mdid/paths.py`、`mdid/infer_policy.py`。下面这些还没有：

```
mdid/bus.py            独占锁（调试台开着就拒绝）、时间戳、重试与校验错记账
mdid/rig.py            安全壳：电流看门狗、温度上限、Ctrl-C 松力矩
mdid/log.py            统一日志 csv + meta.json
mdid/exp/static_torque.py   B1/B4：配重 + 偏转，扫 P
mdid/exp/backlash.py        B3：准静态递增步进
mdid/exp/step.py            B6/F：阶跃 + 扫频，单进程单颗高频采样
mdid/exp/bus_bench.py       B6：1 Mbps 一轮读写耗时分布
mdid/exp/imu_align.py       A4/A5：6 面拟合 + 互相关
mdid/exp/com_regress.py     C2/C3：30 姿势 × 15 力矩回归
mdid/exp/foot_grip.py       D1/D2
mdid/exp/compliance.py      E1
mdid/fit/{actuator,body}.py 前者包 BAM，后者最小二乘
mdid/export/{to_bam,to_mjcf,to_robotd}.py + regen_fk_fixture.py
mdid/report.py              参数表 + 与训练模型差异 + 判据通过与否
```

### 5.3 出口规则

识别结果**怎么写回 `bam` / `microduck_rl` / `microduck` 三个仓库**，见 §8：
那里按仓库逐个列了文件名、写入方式、命令和验收判据。这里只留一条铁律：

> **同一份识别结果不允许只改一处。** `HD1910_KT` 与 JSON 里的 `kt`、
> MJCF 里的质量与 `kinematics/assets/alpha/robot_walk.xml`，都必须同步，
> 否则你测出来的数会以"两份互相矛盾的模型"的形式活下来 —— 现在就是 744.36 g 对 771.5 g。

---

## 6. 本机陷阱清单（每次测量前过一遍）

1. **调试台和识别工具不能同时开总线** —— 必须有排他锁，否则读数互相踩。
2. `present position`（reg 56）是**多圈计数器**，角度 = `raw mod 4096`；读到 7947 是正常的。
3. **不要跨 56..63 读 8 字节**（会错位，load 字永远不变），读 2 字节。
4. 1 Mbps 下 **#12 偶发校验错**（实测 ~0.07% / 分钟级），任何测量都要重试并把重试次数写进日志。
5. 绳子是 **<1 Hz 的摆**：阶跃窗 ≤0.35 s，且正反两个方向各做一次取平均。
6. 单点 **22 A 跳闸**会杀掉健康配置 —— 用看门狗，不要硬跳闸。
7. 往板子上写文件要 **fsync + drop_caches 后重读**（NUL 配置那个坑）。
8. 调试台改的 P 是 **reg 21（上电默认值）**，运行时用的是 **reg 50**（robotd 每 tick 写）。
   在调试台改 P 可能不立即生效 —— 别把"没变化"误判成"参数没用"。
9. 温度随测量漂移：每次测量前**热身 5 min**，并把温度记进 meta。
10. `present_speed` 的单位取决于 reg 18 的 bit2（HD-1910 出厂为 1 步/秒），别假设。

---

## 7. 记录模板

每次测量一个目录 `data/<session>/<exp>-<joint>-<n>/`：

```yaml
# meta.yaml
session: 2026-12-08T10-30
exp: step              # static_torque | backlash | step | bus_bench | ...
joint: 23              # 关节 ID（左边 20-24 / 右边 10-14 / 头 30-34）
pose: suspended        # suspended | clamped | ground
gains: {P: 20, D: 40, I: 0}   # 运行时 reg 50/22/23，不是 EEPROM
torque_limit: 1000     # reg 48，0.1% 单位
voltage_nominal: 7.4
temp_start_c: 34
temp_end_c: 37
baud: 1000000
port: /dev/ttyS2
retries: 3             # 总重试次数
checksum_errors: 0
operator_note: 绳子摆幅约 2 cm
video: step-23-1.mp4   # 手机慢动作，做独立时钟
```

**测量纪律**：每个条件至少 3 次；同一条件内温度变化 >3 °C 就作废重测。

---

## 8. 导出：识别结果怎么落到 bam / microduck_rl / microduck

三个仓库的角色不同，**默认只改 microduck_rl**，`bam` 大多数情况不用动。

### 8.0 先看一张总表

| 识别项 | 落点仓库 | 文件 / 位置 | 写入方式 |
|---|---|---|---|
| B1 kt、B2 摩擦、command_delay | microduck_rl | `src/mjlab_microduck/robot/hd1910/1910_m6.json` | 整个文件覆盖（`bam fit` 的原始输出） |
| kt 变了 | microduck_rl | `src/mjlab_microduck/robot/hd1910_actuators.py` → `HD1910_KT` | **手改一行**，只用于 vin_drop 换算，但必须与 JSON 同步 |
| B4 刚度 = f(P) | microduck_rl | 同上 → `HD1910_KP_FW` | 把实测刚度换算成 kp_fw 后手改 |
| B6 延迟 | microduck_rl | 同上 → `HD1910_DELAY_MIN_LAG` / `MAX_LAG` | 手改；**单位是物理步**（0.005 s），不是控制步 |
| C2 质量、C3 CoM | microduck_rl | `robot/microduck/robot_walk.xml`（及 `robot_*_backlash.xml`） | **不手改**，下节 §8.2 的脚本 |
| C1 关节原点 / 连杆尺寸 | microduck_rl（+ microduck） | MJCF（CAD 导出）→ `kinematics/assets/alpha/robot_walk.xml` | 重导 CAD → 重跑 post_import → 同步 robotd 资产 |
| B3 背隙 | microduck_rl | `robot/microduck/robot_walk_backlash.xml` | **不手改**，§8.2 的 `add_backlash.py --backlash-deg` |
| D1 脚底 µ | microduck_rl | `robot/microduck_constants.py` → `FULL_COLLISION.friction` | 手改一行（`(1.0,)` → 实测值） |
| 关节阻尼/摩擦/armature/forcerange | microduck_rl | `robot/microduck/joints_properties.xml` → `chosen_actuator` 类 | 手改 default 类 |
| A4 IMU 安装旋转 | microduck（robotd 侧） | `kinematics/assets/alpha/robot_walk.xml` 的 `<site name="imu">` | 手改 pos/quat + **重生成 fk fixture** |
| 想要 `motor_name="hd1910"` | **bam** | `bam/params/hd1910/m6.json` + `bam/actuators.py` | 见 §8.1，可选 |

### 8.1 bam 仓库：默认**不改**

`bam/model.py::load_model` 有两条互斥的路径：

```python
load_model(json_file="…/1910_m6.json")          # 读任意 JSON
load_model(motor_name="hd1910", model="m6")     # 只认 bam/params/<motor>/<model>.json
```

第一条路径会按 JSON 里的 `"actuator": "sts3215"` 去 `bam/actuators.py` 的 `actuators`
字典里取实现 —— **`sts3215` 已经注册，所以 `1910_m6.json` 开箱可用**，识别结果只需覆盖
microduck_rl 里那个 JSON。这是最不容易污染上游的走法，也是当前训练和 `tools/rollout.py` 的做法。

只有当你想让 BAM 像内置电机一样被调用时，才需要动 bam 仓库，两处：

1. 新增 `bam/params/hd1910/m6.json` —— 就是识别输出的 JSON，原样拷过去。
2. `bam/actuators.py` 的字典里加一行：

   ```python
   # Feetech protocol, HD-1910 (LuwuDynamics) — same electrical model shape as STS3215,
   # different identified parameters. Params: bam/params/hd1910/m6.json
   "hd1910": lambda: STS3215Actuator(Pendulum),
   ```

   如果识别发现它和 STS3215 **不是**同一套电气形状（例如换向/限速逻辑不同），
   那是新类 `bam/feetech/actuator.py::HD1910Actuator`，不是加一行字典能解决的。

`bam` 是第三方仓库（Rhoban/bam，Apache-2.0）。本地加参数属于 fork；
如果只是自己用，就走 `json_file=` 那条路，别去改它。

### 8.2 microduck_rl 仓库：四个落点，其中两个必须走脚本

**① 执行器参数（B1/B2/B6）**

```powershell
copy out\id-2026-12-08-1030\params.json `
     microduck_rl\src\mjlab_microduck\robot\hd1910\1910_m6.json
```

然后**必须**手工同步 `hd1910_actuators.py` 里那个重复常量：

```python
HD1910_KT = 0.6237611235393989      # 必须等于 JSON 的 kt，否则 vin_drop 换算错了
```

JSON 里 `"model"` 只能是 `m1`–`m6`（BAM 的 `models` 字典），`"actuator"` 只能是
`actuators` 字典里有的名字 —— 写错会在 `load_model` 时直接 KeyError，不算隐蔽。

**② 质量与 CoM（C2/C3）—— 用脚本，别手改 XML**

`robot_walk.xml` 是 CAD（onshape-to-robot）导出的产物，手改会在下次重导时丢掉。
现有工具 `robot/microduck/apply_measured_inertials.py` 已经把"实测总质量 + 整机 CoM 位移"
编码成"所有 body 质量乘 K + 所有惯性原点平移 DX"：

```powershell
cd microduck_rl\src\mjlab_microduck\robot\microduck
python apply_measured_inertials.py --check     # 先看现在是什么状态
# 用本次识别的 771.5 g / +7.5 mm 之类数值改脚本顶部的常量，再跑
python apply_measured_inertials.py
```

它是**幂等且带 marker** 的：对已打补丁的文件会拒绝第二次运行。所以流程是
"从 CAD 重新导出 → 改脚本里的常数 → 再跑一次"，不是反复叠加。

**③ 背隙（B3）—— 用脚本**

```powershell
python add_backlash.py robot_walk_backlash.xml --backlash-deg <实测峰峰值>
```

`--backlash-deg` 要的是**总峰峰值**（左右晃动的全宽），不是单边。
插进去的是 `passive_<joint>_backlash` 未驱动铰链，会被所有 `^(?!passive_).*` 的正则自动排除；
编码器读在背隙之后这一侧由 `BacklashEncoderBamActuatorCfg` 负责。
**注意**：训练 DR 故意用 ≈2°（比手册 0.5° 大，图鲁棒），别把 DR 缩到实测值。

**④ 摩擦系数（D1）—— 一个数**

```python
# robot/microduck_constants.py
FULL_COLLISION = CollisionCfg(
    friction={r"^(left|right)_foot_collision$": (0.8,)},   # ← 实测值
)
```

### 8.3 microduck 仓库（robotd 侧）：只跟几何走

robotd 的 FK / CoM / 里程计读 `kinematics/assets/alpha/robot_walk.xml`。
它是 microduck_rl 那个 MJCF 的**裁剪版**（只有 `inertial` + `site`，没有 geom），
目前比训练模型旧 27 g。所以：

1. 从 microduck_rl 重新裁剪生成（保留 body 树、`inertial`、`site`，丢掉 geom/mesh）
2. **重生成 golden fixture**：`kinematics/tests/fixtures/fk_alpha.json`
3. 跑 `cargo test -p kinematics`

第 2 步不做，`fk_against_mujoco.rs` 会红 —— 这是设计如此，防止几何悄悄漂移。
另外 `gain` / `action_scale` 在 `deploy/profiles/radxa-hd1910.toml`（不在 microduck_rl），
B4 若改变了"P=20 对应的实际刚度"，那边也得跟着改，且要写清理由（该文件已有先例）。

### 8.4 导出的验收清单

| # | 检查 | 命令 |
|---|---|---|
| 1 | 执行器 JSON 能被 BAM 读 | `python -c "from bam.model import load_model; m=load_model(json_file='…');print(m.kt.value)"` |
| 2 | 模型能构建、能步进 | `pytest tests/test_hd1910_stance.py tests/test_hd1910_rollout.py -q`（microduck_rl） |
| 3 | 保持实验仍然过 | `tools\rollout.py --hold --seconds 2` → `VERDICT: … CAN hold` |
| 4 | 质量/CoM 与实测一致 | `tools\model_diag.py` → `total mass` 等于秤上的数 |
| 5 | robotd 的 FK 没漂 | `cargo test -p kinematics`（microduck） |

**只有 1–5 全过，才允许重训或部署。** 任何一项红着去训练，等于把错误学进策略。

### 8.5 三条禁止事项

1. **不要手改 `robot_walk.xml`** —— CAD 重导会覆盖，而且 `apply_measured_inertials.py`
   的幂等 marker 会以为已经改过。
2. **不要把 `1910_m6.json` 的 `q_offset` 抄进实机零位** —— 那是 BAM 拟合时的相位偏置，
   实机零位在舵机 EEPROM（reg 31），两者不是同一个物理量。
3. **不要把 BAM 的 `command_delay`(6 ms) 和 mjlab 的 delay lag 相加** 当作"实机总延迟"。
   前者是执行器模型内部的，后者是训练用的命令队列 DR（3–6 物理步 = 15–30 ms）。
   实机总延迟要靠 §3 P1 实测。

---

## 附录 A · HD-1910 寄存器速查（本工程用到的）

| 地址 | 名称 | 备注 |
|---|---|---|
| 13 | 最高温度上限 | 出厂 70 °C |
| 16 | 最大扭矩 | EEPROM |
| 18 | 相位 | **bit2 = 速度单位**（1 步/秒 vs 50）；HD-1910 出厂置位 |
| 19 | 卸载条件 | 每位一种故障源 |
| 21 / 22 / 23 | 位置环 P / D / I | **EEPROM = 上电默认值**，不等于运行时 |
| 28 | 保护电流 | 过流阈值 |
| 31 | 位置偏移 | 标定结果，断电保留 |
| 40 | 扭矩开关 | 写 42 会自动打开 |
| 42 | 目标位置 | 每 tick 写的唯一寄存器 |
| 48 | 转矩限制 | RAM 上限，0.1% 单位 |
| 50 | **运行 Kp** | robotd 每 tick 写 |
| 56 / 58 / 60 / 62 / 63 / 69 | 位置 / 速度 / 负载 / 电压 / 温度 / 电流 | 电流单位 **6.5 mA** |
| 81 | DTs | 应答转向时间，**决定总线一轮的下限** |

## 附录 B · 已确认的事实与来源

| 事实 | 来源 |
|---|---|
| 一轮 `sync_read` 15 颗 = 8.4 / 9.5 ms（500 kbps），15 颗整组会撞帧 → 拆 3×5 | `bus_feetech.rs` 注释，2026-10-31 实测 3000 轮 |
| `1910_m6.json` 的 `command_delay = 6 ms` **只是 BAM 执行器内部延迟** | 该 JSON；`robot/hd1910/README.md` 明确写了不可与 lag 相加 |
| 训练的命令延迟 DR = 3–6 **物理步** × 0.005 s = **15–30 ms** | `hd1910_actuators.py` + `MujocoCfg(timestep=0.005)` + mjlab `delay_min_lag` 文档 |
| HD-1910 与 XL330 15 轴方向全部相反 | `bus_feetech.rs`，2026-09-20 实测 |
| 训练模型整机 **771.5 g**（已按实测 patch：质量 ×K、CoM 前移 7.5 mm） | `apply_measured_inertials.py` 文件头；`model_diag.py` 打印 0.7715 kg |
| robotd 的 FK/CoM 模型 **744.36 g**，无那 7.5 mm | `kinematics/assets/alpha/robot_walk.xml` 的 `inertial` 求和 |
| 头壳 172.6 g（23%）；腿合计 240 g（32%）；躯干 264 g（36%） | 同上（按 744.36 g 那份算） |
| 脚底 µ **显式写死 1.0** | `microduck_constants.py` → `FULL_COLLISION.friction=(1.0,)` |
| 关节阻尼/摩擦/armature/kp = .053/.0048/.0018/.55，forcerange ±0.96 | `joints_properties.xml`（XL330 作者值） |
| 背隙：DR≈2°，手册 ≤0.5°，实机未测 | `add_backlash.py`、`BacklashEncoderBamActuatorCfg`、`HD1910_GEAR_BACKLASH_DEG` |
| #30 neck_pitch 稳态 2.09 A / 22.8% / 36 °C 仍在升 | 调试台实测 2026-12-07 |
| #12 校验错 ~0.07% | 调试台 `stats.bad_checksum` 实测 2026-12-07 |
