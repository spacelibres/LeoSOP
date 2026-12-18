# 静态多星观测与轨道钟差改正

从 v0.1.45 开始，原生 CLI 可以用同一接收机的已标定多星观测和外部轨道钟差产品估计静态天线坐标。现有两份单星录波可以复验广播轨道插值，仍缺少一次覆盖上述全部输入的独立外场实验。**目前不能据此认定接收机具有厘米级绝对定位精度。**

## 复现

在项目根目录使用 Rust 和 Python 3.10 以上版本。脚本仅使用 Python 标准库。

```sh
cargo build --release --locked
python scripts/check-session.py
cargo run --release --locked -- solve-session target/session-demo/observations.json target/session-demo/products.json
cargo run --release --locked -- solve-session target/session-demo/observations.json target/session-demo/products.json --survey target/session-demo/survey.json
cargo run --release --locked -- check-orbit
```

[独立验证脚本](../scripts/check-session.py) 生成以上三份合成样例和带评分的 `result.json`，可直接核对字段。观测文件和改正产品须使用 UTF-8 JSON。CLI 只有在解算完成后才读取可选的测站文件。未提供测站时，`score` 为 `null`。不合法的输入会返回非零退出码并将原因写入标准错误。

## 观测、改正与真值

时间采用 GPS 系统时。所有纳秒字段均为相对于 `origin_gps_s` 整秒的有符号整数偏移，绝对值不超过 1000 秒。实际接收时刻需由前端对齐至系统时，接收机残余钟差作为测距偏差估计。时间基准的字符串相等只能检查元数据，无法验证天线、采样时钟或授时精度。

| 文件与层次 | 必需字段及物理约定 |
|---|---|
| 观测文件 | `kind` 取 `synthetic` 或 `recorded`，由采集方声明。另含 `receiver_id`、`timebase`、`origin_gps_s`、`epoch_ns`、`carrier_hz`、`sigma`、`clock`、`robust` 和 `tracks`。同一批次共用一个载频，支持 1 至 100 GHz。 |
| 噪声 | `sigma` 按码、相位、多普勒、多普勒变化率给出正标准差，单位依次为 m、m、m/s、m/s²。`clock` 包含正值 `bias_psd_m2_s` 和 `drift_psd_m2_s3`，可选 `arc_drift`。示例值用于仿真，外场需重新标定。 |
| 观测轨迹 | 每条包含相同的 `receiver_id` 和 `timebase`、整数 `satellite_id`、字符串 `signal_id` 及 `observations`。一个卫星只允许一条轨迹，不能将不同波束重复计为卫星。 |
| 单条观测 | `rx_ns` 精确匹配网格。提供绝对码伪距 `code_m`、连续累积相位 `phase_cycles`、`doppler_hz`、`doppler_rate_hz_s`、`path_errors` 和布尔值 `loss_of_lock`。相位随距离增大，多普勒在接近时为正。 |
| 路径与硬件偏差 | `path_errors` 按上述四个通道顺序给出观测中的加性误差，单位与 `sigma` 相同。相位和频率先乘波长，再逐通道扣除此项。已经改正的量填写 0，不能重复扣除卫星钟差。 |
| 改正文件 | `origin_gps_s` 与观测一致，`source` 记录来源。`tracks` 按 `satellite_id` 与 `signal_id` 联合匹配，每条含时间有序的 `knots`。 |
| 改正节点 | `offset_ns`、三维地固坐标 `ecef_m` 及其地固系导数 `velocity_m_s`、该信号的卫星钟相对系统时偏差 `clock_s` 和导数 `drift_s_s`、连续段编号 `segment`。产品应与天线参考点使用一致的坐标框架。 |
| 独立测站文件 | `receiver_id`、`origin_gps_s`、`source`、天线参考点 `ecef_m`、三维标准不确定度 `sigma_3d_m`。实测要求不确定度大于零。输出保留该值并报告东、北、天和三维偏差，无自动达标判定。 |

每批 4 至 128 颗卫星、2 至 900 个严格递增的历元，历元间隔 10 微秒至 0.5 秒。每历元至少四颗不同卫星，连续弧数加历元数最多 1019。缺测或失锁会开启新弧。记录可乱序，重复历元、偏离网格 1 纳秒、混用时钟或重复卫星都会被拒绝。四颗卫星只满足输入下限，仍需足够的几何变化和可观测性。

## 计算方法

1. 用扣除路径偏差的码距除以光速初始化传播时间，以码观测估计初始坐标。对位置和卫星钟差分别使用带一阶导数的三次 Hermite 插值。查询区间长度限于 10 微秒至 1 秒。禁止外推和跨段解算，包括发生在相邻观测之间的产品重置。产品须覆盖初始化时刻、迭代中的发射时刻和缺测网格所需的接收时刻。
2. 对位置估计 `x`、接收时刻 `t`、地固卫星位置 `s`，迭代解 `c τ = ‖Rz(−ω τ) s(t−τ) − x‖`。将发射时刻的卫星位置变换到接收时刻的地固系，遵循 [ESA Navipedia 对坐标时刻的约定](https://gssc.esa.int/navipedia/index.php?title=Satellite_Coordinates_Computation)。采用恒定地球自转角速度。每条链路最多迭代 10 次。
3. 卫星钟对距离的贡献为 `−c δt_sat(t−τ)`。对光行时方程和卫星钟求接收时刻的一、二阶导数，再将多普勒变化率换算到内层求解器的加速度约定。按[随机钟模型](precision.md)估计公共钟和各连续弧的浮点偏差。外层最多迭代 6 次，位置改变量小于 10 微米才返回。这个阈值仅判定数值收敛。
4. 报告包含产品来源、卫星列表、历元有效星数、光行时间范围、最大地球自转距离改正、迭代次数和拟合诊断。协方差以提供的改正为条件，尚未传播外部轨道钟差产品的系统误差。未进行整周模糊度固定。

[Morgan 等人 2026 年 11 月的 Starlink 实验预印本](https://arxiv.org/abs/2611.13655)讨论了精密轨道和定时改正的作用。本接口要求采集方提供匹配的信号改正产品。它不直接读取 SP3 或 RINEX，也不会把广播状态时间、PSS 峰相位或频偏当作绝对伪距。

## 两组独立检查

**合成观测。** Python 在惯性系中生成八颗圆轨道卫星，并令测站随地球转动。用五点差分生成多普勒与变化率，加入卫星二次钟差、码相位差异、一次缺测和一次已标明的 30 周跳变。Rust 使用地固坐标输入。160 历元、1279 条观测形成 10 条弧。无随机噪声时，本地解算 2 次外迭代收敛，地球自转距离改正最大约 1.031 m。CI 检查三维数值差小于 1 mm、四通道残差 RMS 分别小于各自单位的 0.0001、提供独立测站前后拟合结果完全相同，并检查 15 种错误输入。该试验只检验模型、符号、单位和接口。

**真实广播状态。** 运行 [IQ 扫描命令](../README.md#windowed-iq-replay-and-frame-discovery) 生成两份外部回放文件，再分别执行以下命令。仓库中的工作簿可直接用无参数 `check-orbit` 检查。

```sh
cargo run --release --locked -- check-orbit --trace target/legacy.json
cargo run --release --locked -- check-orbit --trace target/ut.json
```

按卫星分组，对每个内部状态只使用前后两点的位置和速度进行预测，跳过跨度超过 1 秒的窗口。表中单位为毫米。

| 数据 | 广播 ID | 有效状态 | 留出点数 | 三维 RMS | 三维最大值 |
|---|---:|---:|---:|---:|---:|
| 工作簿 11.5 GHz | 5890 | 17 | 15 | 0.000107 | 0.000129 |
| 工作簿 11.9 GHz | 32108 | 14 | 12 | 0.490134 | 1.334400 |
| Legacy 480 MS/s | 2472 | 17 | 15 | 0.032761 | 0.061286 |
| UT 250 MS/s | 31848 | 9 | 7 | 1.078344 | 2.853029 |

49 个留出点共享同源轨道信息，无法发现共同的轨道偏移或卫星钟差。这四条轨迹分别检查，未拼接成同一时刻的四星几何。

## 外场验收仍需的证据

- 同一静态站、同一时基、同时观测至少四星，保留原始 IQ、采样时间、接收链路延迟标定、连续相位及失锁标记。
- 提供独立可追溯的轨道和逐信号钟差产品，记录天线相位中心、传播路径改正及其误差预算。
- 使用独立测量的天线坐标盲评。按站点和时段留出测试集，预先固定阈值。分别公布三维与水平误差分位数、总尝试数、收敛率和以全部尝试为分母的三维误差不超过 10 mm 的比例。
