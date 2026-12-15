# MicroDuck 系统识别工程

目标：测准"指令 → 编码器 → 连杆 → 脚底 → 地面"各环节，识别结果唯一出处为 `out/id-YYYYMMDD-HHMM/`。

## 1. 前提与已知状态

- 一次识别 = `out/id-YYYYMMDD-HHMM/`（`params.json` + `report.md` + `data/` 指针）；训练、部署、回滚只 pin 该目录。测量只存原始日志 + meta；拟合从 `data/` 复现；落地由 `out/` 生成，不手改数字。
- 已知：`1910_m6.json`（kt 0.6238 / R 4.91，BAM m6 台架拟合）；HD-1910 与 XL330 15 轴全反向；零位 = 舵机 EEPROM reg 31；Kd（EEPROM 22 / 运行 51）必须 **0**（出厂 40），P（21/50）保持 20 非 0；robotd `[policy] gain=12`、`action_scale=1.0`（`12 × p_scale 0.5 = P 6`）。
- 矛盾/未知：训练模型 771.5 g（已 patch，CoM 前移 7.5 mm）vs robotd `kinematics/assets/alpha/robot_walk.xml` 744.36 g（差 27 g）；脚底 µ 写死 1.0 未测；背隙 DR≈2°（手册 ≤0.5°）实机未测；延迟训练已覆盖（DR 3–6 物理步 × 0.005 s = 15–30 ms，实机估 16–26 ms）；IMU 安装旋转、结构柔顺无。`use_projected_gravity=False` 会喂原始加速度导致假倾斜。
- 优先级：**P0** = A1、A4、B3、B4、B6、C3、D1/D4；**P1** = A2/A3/A5、B1/B2/B5、C1/C2、D2/D3、E1；**P2** = A6、B7、C4（建议放弃）、E2。

## 2. 执行顺序（全程吊着，绳子留余量）

**P0 对账与基线快照（≈1 h）**
1. 15 颗寄存器全 dump（P/D/I、offset、限位、保护电流、DTs、相位、运行模式）→ `out/id-…/regs.csv`。
2. diff 四份模型（仓库外路径仅对照）：`microduck/kinematics/assets/alpha/robot_walk.xml`（robotd FK/CoM，无 geom，744.36 g，golden fixture `fk_alpha.json`）、`microduck_rl/src/mjlab_microduck/robot/microduck/robot_walk.xml`（训练，771.5 g）、`joints_properties.xml`、`1910_m6.json`；确认上次训练 scene（`scene_walk.xml` 或 `scene_walk_backlash.xml`）。
- 判据：能答"改 CoM 要改几个文件"（≥2 文件 + 1 fixture）；失败：模型质量互异先只统一质量与关节原点，余留 C 组。

**P1 延迟与观测链（≈2 h，最优先；标定完并关闭调试台独占总线后）**
1. **B6 总线时序**：1 Mbps 单进程循环发送 15 颗 `sync_read` + `sync_write`，跑 3000 轮取分布与 p99。
2. **A4 IMU 对齐**：6 个静态朝向（正立/倒立/左右侧躺/前倾/后倾各一）各停 3 s 记投影重力，拟合 sensor→body 旋转与残差。
3. **A1 零位重复性**：同姿势断电/上电 ×10；**A5 滞后**（可选）：快速左右摇 + 手机 240 fps 录像。
4. **A2/A3/A6 核对**：单关节 +0.1 rad 用 FK 看躯干倾角，15/15 一致；手动转 90° 对 IMU 当量角器，误差 <0.5%；`present_speed` 单位看 reg 18 bit2（1 步/秒）。
- 判据：IMU 拟合残差 <1°；零位散布 <0.5°；A5 群延迟 <1 tick；1 Mbps 总线 p99 <10 ms（半个 tick）。失败：p99 >15 ms（训练包络上限）先修时序（提 tick、减读取字节、换板），再谈重训。

**P2 静态执行器与质量/CoM（≈3 h；前置 P1 的 A1/A2）**
1. **B4 刚度=f(P)**：台钳夹连杆末端，已知力臂挂已知质量，命令保持，读 present position 稳态偏转 θ，刚度 = m·g·L / θ；P=10/20/32（3 配重 × 3 P = 9 点），取 hip_pitch、knee、ankle 各一颗；先做 B1。
2. **B1/B5 复核**：2 颗舵机上台架跑 BAM（`bam/feetech/record.py`）复核 kt/摩擦；读 reg 16/28/48 + 阶跃试探，记录过流跳闸点。
3. **C2/C3**：整机与分段称重；吊架下 30 姿势 × 15 力矩回归（每姿势停稳 500 ms 平均 100 帧，编码器角 + FK 力臂，最小二乘解每段 m、r），两点悬吊求整机 CoM 校验；被测腿脚夹住/压台面、其余关节松力矩（C3 时全关节有力矩）。
- 判据：刚度-P 单调可拟合、负载下沉误差 <10%；整机质量 ±2 g；CoM 与悬吊差 <5 mm。失败（多解）：左右对称合并或 ankle+foot 合一段。

**P3 动态：背隙、延迟、频响（≈3 h）**
1. **B3 背隙**：被测关节自由（腿吊着），从 0 起 +0.02 rad 递增台阶，每步停 1 s 记 position，反向重复；画出指令-响应滞回环，半宽即死区。
2. **B6 端到端延迟**：单关节 8° 阶跃，单进程高频采样 position（单颗 200–500 Hz）+ 手机 240 fps 录像（帧间隔 4 ms）作独立时钟。
3. **扫频**：0.5→15 Hz chirp（幅度 8°）得 Bode，与 BAM 模型仿真叠加。
- 判据：阶跃超调/上升时间/延迟与模型误差 <10%；1–10 Hz 相位误差 <15°。失败：背隙 >1° 先放进模型再谈线性模型。

**P4 接触（≈1.5 h）**
1. **D1 µ**：每脚 × 2 种地面（瓷砖/木地板或实走地面）；力矩开着放木板，缓抬一端至脚底将滑未滑，记临界角 θ，µ = tan θ；θ 用卡尺量 h、l 算 atan(h/l) 或手机水平仪两次平均；每脚 3 次、正反向各一次。
2. **备选拉动法**（35° 前先翻倒时）：吊到脚刚贴地，细线过圆珠笔杆滑轮挂水瓶缓慢加水至滑动，µ = 水重 / 正压力（秤测）。
3. **D2/D3**：脚平放秤上加不同配重看柔度/压痕；白纸拓印脚底对 STL 网格碰撞体，轮廓差 <2 mm；D4 在实走地面做 D1。
- 判据：µ 重复性 <10%；柔度曲线可重复。

**P5 结构柔顺（按需，≈2 h；C3 后残差集中再测；E1 腿、E2 躯干/颈部同法）**
1. **E1**：台钳夹躯干，脚挂 0.5/1/1.5 N 配重，卡尺量脚高度变化 + 手机慢动作看弯曲段。
- 判据：挠度-载荷线性可重复；1 N 下 >2 mm 必须把等效刚度写进识别报告并在 sim 用串联弹簧近似；非线性（打印件咬合）用分段线性表。

**P6 闭环验收（≈3 h；P1–P4 全过后才可改训练参数）**
1. `rollout.py` 用识别参数重跑 `hold` / `vx=0` / `vx=0.15`，导出躯干 pitch/高度/关节角；实测同三情形（先吊后落地，手机录像 + 舵机日志）。
2. 用一次明确动作对齐时间轴，算 pitch 相关系数。
- 判据 F1–F3：pitch 轨迹相关 >0.8；悬空迈腿 10 s 无单调 pitch 漂移；落地短程无滑步（逐帧看脚底相对地面位移）。失败：**不要重训**，回残差最大组（B3/B4/B6 或 D1）补测。

## 3. 器材、记录与安全

- 器材：电子秤/厨房秤、卡尺、台钳/夹具、手机慢动作（240 fps = 4 ms）、可调直流电源（固定 7.4 V 隔离电池，读总电流与 reg 69 交叉校验）、绳子吊架；配重 = 矿泉水瓶 + 电子秤（550 ml ≈ 5.4 N）。
- 每次测量一个目录 `data/<session>/<exp>-<joint>-<n>/`，写 `meta.yaml`：`session`、`exp`（static_torque|backlash|step|bus_bench|…）、`joint`（左 20-24 / 右 10-14 / 头 30-34）、`pose`（suspended|clamped|ground）、`gains {P:20,D:40,I:0}`（运行 reg 50/22/23）、`torque_limit`（reg 48，0.1%）、`voltage_nominal` 7.4、`temp_start_c`/`temp_end_c`、`baud` 1000000、`port` `/dev/ttyS2`、`retries`、`checksum_errors`、`operator_note`、`video`。
- 纪律与安全：每条件 ≥3 次；同条件温度变化 >3 °C 作废重测；测量前热身 5 min 并记温度；全程吊着；`Ctrl-C` 必须松力矩；单点大电流不硬跳闸，用看门狗（连续 N ms 超阈值降力矩）；温度 >55 °C 停止（#30 neck 稳态 2.09 A / 36→37 °C 先查堵转）。

## 4. 本机陷阱

1. 调试台与识别工具不能同时占总线（须排他锁），否则读数互踩；调试台改 P 是 reg 21（上电默认），运行时用 reg 50（robotd 每 tick 写）。
2. `present position`（reg 56）是多圈计数器，角度 = `raw mod 4096`（读到 7947 正常）；不要跨 56..63 读 8 字节（会错位），读 2 字节。
3. 1 Mbps 下 #12 偶发校验错（~0.07%），任何测量都重试并把重试次数写日志；`present_speed` 单位看 reg 18 bit2（HD-1910 出厂 1 步/秒）。
4. 绳子是 <1 Hz 的摆：阶跃窗 ≤0.35 s，正反两方向各一次取平均。
5. 单点 22 A 跳闸会杀掉健康配置：用看门狗，不硬跳闸；写板端文件要 fsync + drop_caches 后重读。

## 5. 工具清单

- 目录：`mdid/{paths.py,infer_policy.py}`（`paths.py` 为资产路径唯一出处）；`assets/{model/（scene_walk.xml、robot_walk.xml 及 backlash 变体、STL）,actuator/1910_m6.json,policy/walk.onnx}`；`data/<session>/`；`out/id-YYYYMMDD-HHMM/`；`requirements.txt`/`pyproject.toml`（仅 4 个 PyPI 依赖，模型/参数/策略全在 `assets/`，无其它仓库运行时依赖；隔离目录 + 全新 venv 已验证 `model_diag`、`hold_trace`、`rollout --hold`、`rollout --vx 0.15`，后者加载 `walk.onnx` 3 s 走 0.273 m）。
- [tools/rollout.py](tools/rollout.py)：P6 唯一可信闭环回放；`--kp-fw` 默认 5、执行器从 `assets/actuator/1910_m6.json` 加载、`use_projected_gravity=True`。
- [tools/step_resp.py](tools/step_resp.py)：板上单关节阶跃 + `--dump` 寄存器（纯 stdlib，可 scp 上板），B1/B6 起点；[tools/hold_trace.py](tools/hold_trace.py) · [tools/model_diag.py](tools/model_diag.py)：保持/几何/接触/CoM 诊断，内部 `load_bam_model` 硬编码 XL330（kt=0.366），力矩数字不可信。
- 复用：BAM `bam.feetech.record`（5 条轨迹 `lift_and_drop`/`sin_sin`/`up_and_down`/`sin_time_square`/`nothing`）、`bam.fit --actuator --model m6 --method cmaes --load-study`、`bam.to_mujoco`/`bam.mjlab`；robotd `achieved_hz`/健康报告；`servo-web`（会占总线，47.5 Hz 遥测）。
- 待实现：`mdid/{bus,rig,log}.py`、`mdid/exp/{static_torque,backlash,step,bus_bench,imu_align,com_regress,foot_grip,compliance}.py`、`mdid/fit/{actuator,body}.py`、`mdid/export/{to_bam,to_mjcf,to_robotd}.py` + `regen_fk_fixture.py`、`mdid/report.py`。
- BAM 版本坑：PyPI `better-actuator-models==1.0.1` 与本地 `bam` 1.0.1 实现不同（`feetech/actuator.py` 3.2 KB vs 6.2 KB，同 `--hold` tilt 4.3° vs 6.9°）；记录写明用哪份，仿真改用本地 `bam`（`PYTHONPATH=<bam 仓库>`）。
- 不做：每段惯量张量（拆机双线摆；30% 误差对 2 Hz 步态影响 <5%，建议放弃，C4 P2）、电机电感、IMU 噪声/Allan、电池内阻/放电曲线、15 颗全测（2 颗抽检 + C3 静态力矩回归覆盖）。

## 6. 导出落点（默认只改 microduck_rl；bam 默认不改）

同一识别结果必须同步所有落点（`HD1910_KT` 与 JSON `kt`；MJCF 质量与 `kinematics/assets/alpha/robot_walk.xml`），否则留下两份矛盾模型（744.36 vs 771.5 g）。

| 识别项 | 位置 | 写入方式 |
|---|---|---|
| B1 kt、B2 摩擦、command_delay | microduck_rl `src/mjlab_microduck/robot/hd1910/1910_m6.json` | 整文件覆盖（`bam fit` 原始输出）；`hd1910_actuators.py` → `HD1910_KT` 手改一行同步（须 = JSON kt，否则 vin_drop 错）；JSON `model` 只 m1–m6、`actuator` 须在字典内 |
| B4 刚度=f(P)、B6 延迟 | `hd1910_actuators.py` → `HD1910_KP_FW`、`HD1910_DELAY_MIN_LAG`/`MAX_LAG` | 手改；延迟单位 = 物理步 0.005 s，不是控制步 |
| C2 质量、C3 CoM | `robot/microduck/robot_walk.xml` 及 backlash 变体 | 不手改；`apply_measured_inertials.py --check` 后改顶部常量再跑（幂等带 marker，CAD 重导后重跑） |
| B3 背隙 | `robot/microduck/robot_walk_backlash.xml` | 不手改；`python add_backlash.py robot_walk_backlash.xml --backlash-deg <实测峰峰值>`（总峰峰值非单边；passive 铰链被 `^(?!passive_).*` 排除；DR 保持 ≈2° 不缩到实测） |
| D1 µ | `robot/microduck_constants.py` → `FULL_COLLISION.friction` | 手改 `(1.0,)` 为实测值（如 `(0.8,)`） |
| C1 尺寸、关节阻尼/摩擦/armature/forcerange | `robot/microduck/joints_properties.xml` → `chosen_actuator` 类；CAD → MJCF | 卡尺量 12 尺寸对 MJCF（误差 <1 mm）；手改 default 类；重导 CAD → 重跑 post_import → 同步 robotd |
| A4 IMU 安装旋转 | microduck `kinematics/assets/alpha/robot_walk.xml` 的 `<site name="imu">` | 手改 pos/quat + 重生成 `kinematics/tests/fixtures/fk_alpha.json` → `cargo test -p kinematics` |
| `motor_name="hd1910"`（可选） | bam `params/hd1910/m6.json` + `actuators.py` | 默认用 `load_model(json_file=…)`（`sts3215` 已注册开箱可用，默认路线不改 bam）；bam 为第三方 Rhoban/bam（Apache-2.0），仅内置调用才改 bam（加 `"hd1910": lambda: STS3215Actuator(Pendulum)`；电气形状不同需新类 `HD1910Actuator`） |

- microduck（robotd 侧）：从 microduck_rl 裁剪（保留 body 树/inertial/site，丢 geom/mesh）→ 重生成 golden fixture `fk_alpha.json` → `cargo test -p kinematics`（跳过则 `fk_against_mujoco.rs` 红）；`gain`/`action_scale` 在 `deploy/profiles/radxa-hd1910.toml`。
- 导出验收（1–5 全过才可重训/部署）：① BAM 读 JSON：`python -c "from bam.model import load_model; m=load_model(json_file='…');print(m.kt.value)"`；② microduck_rl `pytest tests/test_hd1910_stance.py tests/test_hd1910_rollout.py -q`；③ `tools\rollout.py --hold --seconds 2` → `VERDICT: … CAN hold`；④ `tools\model_diag.py` 的 `total mass` = 秤上数；⑤ microduck `cargo test -p kinematics`。
- 禁止：① 不要手改 `robot_walk.xml`（CAD 重导覆盖 + 幂等 marker 误判）；② 不要把 `1910_m6.json` 的 `q_offset` 抄进实机零位（实机零位 = 舵机 EEPROM reg 31）；③ 不要把 BAM `command_delay`（6 ms）与 mjlab delay lag（3–6 物理步 = 15–30 ms）相加当实机总延迟（实机延迟靠 P1 实测）。

## 7. 寄存器与关键事实来源

- 寄存器：13 最高温度上限（出厂 70 °C）；16 最大扭矩（EEPROM）；18 相位（**bit2=速度单位**，HD-1910 出厂置位）；19 卸载条件；21/22/23 P/D/I（EEPROM=上电默认，≠运行时）；28 保护电流；31 位置偏移（标定，断电保留）；40 扭矩开关（写 42 自动打开）；42 目标位置（每 tick 写唯一寄存器）；48 转矩限制（RAM 上限，0.1%）；50 **运行 Kp**（robotd 每 tick 写）；56/58/60/62/63/69 位置/速度/负载/电压/温度/电流（电流单位 **6.5 mA**）；81 DTs（应答转向时间，决定总线一轮下限）。
- 已确认事实：一轮 15 颗 `sync_read` = 8.4/9.5 ms（500 kbps），整组撞帧 → 拆 3×5（`bus_feetech.rs` 注释，3000 轮实测）；1 Mbps 推算 ≈15×(168+224) µs ≈ 5.9 ms（15 字节载荷应答 21 字节=168 bit；余 ~224 µs 为 DTs reg 81）；`1910_m6.json` `command_delay=6 ms` 仅 BAM 内部延迟（不可与 lag 相加）；训练 DR=3–6 物理步×0.005 s=15–30 ms；HD-1910 与 XL330 15 轴方向全反（`bus_feetech.rs` 2026-09-20）；训练模型 771.5 g（`apply_measured_inertials.py`：质量×K、CoM 前移 7.5 mm；`model_diag.py` 打印 0.7715 kg）；robotd 744.36 g 无 7.5 mm（`kinematics/assets/alpha/robot_walk.xml`）；头壳 172.6 g(23%)、腿 240 g(32%)、躯干 264 g(36%)（按 744.36 g）；µ 显式 1.0（`microduck_constants.py`）；关节阻尼/摩擦/armature/kp=.053/.0048/.0018/.55、forcerange ±0.96（`joints_properties.xml` XL330 作者值）；背隙 DR≈2°、手册 ≤0.5°、实机未测（`add_backlash.py`、`BacklashEncoderBamActuatorCfg`、`HD1910_GEAR_BACKLASH_DEG`）；#30 neck 稳态 2.09 A/22.8%/36 °C 仍升（调试台 2026-12-07），B7 温漂长时记录判据 <5%；#12 校验错 ~0.07%（`stats.bad_checksum` 2026-12-07）。
