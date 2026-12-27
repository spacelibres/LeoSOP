# 共享参考、独立复位与径向钟差验证

本轮有三类证据。WUT 实录检验换参考星的一致性。复位样例检验软件能否拒绝错误记录。IGS 星位与 CORS 站点只提供几何，径向误差、钟差和外部半径约束均为人工设定。三者均未提供真实 Starlink 跨站同束厘米级位置真值。

## 共享参考星

[实现](../src/carrier_phase/reference.rs) 使用独立目标方差 $v_i$ 与一个共享参考方差 $v_0$，单位均为周²。协方差为 $Q=\operatorname{diag}(v_i)+v_0\mathbf1\mathbf1^T$。参考误差同时出现在所有差分中，见 [Gopaul 等的差分协方差推导](https://www.yorku.ca/jgwang/pub/NGopaul_Paper_VCE.pdf)。令 $d_i=x_i-n_i$，对候选的评分为

$$S(n)=\min_t\left[ t^2/v_0+\sum_i (d_i-t)^2/v_i\right],\quad t_* = \frac{\sum_i d_i/v_i}{1/v_0+\sum_i 1/v_i}.$$

[Lean 证明](../formal/LeoSOP.lean) 中 `reference_profile` 展开最优点附近的平方差，`reference_datum` 证明保留参考行并整体平移基准后目标不变。若公共偏差绝对值大于 1 周，沿同一方向改动一周和两周可给出两个代价更低的不同向量，见 `reference_window`。因此只须在正负一周内检查。以最近整数为基准，`reference_breakpoints` 给出每个通道两个舍入切换点。固定公共偏差时，沿用对角模型的相邻候选界。Rust 遍历切换点两侧的候选及相邻一步，重新消元评分，保留两个不同标签，分数并列时拒绝固定。包含多重共享源、时间相关噪声或任意协方差的情形不在范围内。尚未对 Rust 浮点舍入和完整遍历程序作形式化证明。

[独立数值检查](../tests/reference_clock.rs) 对三组权重、每个通道从负一周到正一周的九个四分之一周格点，共 2187 组输入，以完整协方差逆矩阵对每组 343 个三通道整数向量直接评分。分别检查最优、次优分数和向量代入值。

### WUT0 与 WUT1 实测换参考对照

使用 Borio、Susi 和 Węzka 发布的 [GNSS data from a zero-baseline configuration](https://zenodo.org/records/15118153)，原始资料为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。2024 年 3 月 8 日两台接收机共用天线，GPS L1C，1 Hz。[Rust 回放](../src/carrier_phase/replay.rs) 按[原件清单](splitter-sources.json)检查两份 ZIP 的 SHA-256、48 个小时文件的站名、接收机序列号和 GPS 时标。计算两接收机相位之差的一秒增量，再对卫星作差。只取小时内相邻秒，排除两端有失锁标志的通道，至少四星。每对分别取最低、最高 PRN 作参考，整数向量统一换回最低 PRN 后比较。各星取等权，参考前方差取 1，忽略相关性的对照取对角元 2。比值阈值 3 为试验设置。

| [实测输出](wut-reference103.json) | 共享参考 | 忽略非对角项 |
|---|---:|---:|
| 总尝试 / 可用 | 86376 / 86376 | 86376 / 86376 |
| 两种参考均通过 / 均拒绝 | 86352 / 24 | 86352 / 24 |
| 换参考导致判决改变 | 0 | 0 |
| 均通过但标签不一致 | 0 | 0 |
| 最优分数最大变化 | 1.11 × 10⁻¹⁶ | 1.2321 |
| 次优分数最大变化 | 6.66 × 10⁻¹⁶ | 1.2301 |

相关模型恢复了数值上的换参考一致性。两种模型均无判决翻转，这批数据无法证明误固定率下降。相邻秒共用样本，不能将其视作独立试验。接收机没有提供独立起锁真值。

## 独立硬件起点

[采集字段样例](origin-example.json) 为合成记录。实际采集按[复位约定](reset.md)在锁定前下发主链 ±1 周、旁路 0 周的成对指令。独立记录器在同一个边沿锁存两链寄存器和主值小数周。控制器、记录器、主链、旁路、时基与预测源的标识必须分离。实机还须独立核验电气连接、锁存延迟与连续性。载波观测量背景见 [GNSS-SDR](https://gnss-sdr.org/docs/sp-blocks/observables/)。

[核验器](../src/carrier_phase/origin.rs) 将测量清单、指令和锁存记录按站点、卫星、波束、两条锁定弧、精确 GPS 纳秒和顺序绑定。每通道从首锁到观测历元有 2 至 256 条连续样本。先以整数作差再加小数周变化，不取模。两路累计变化都必须符合独立预测，预测与测量合成的硬误差上界严格小于半周。若共享参考星也须提供其记录。标识、时序或结构错误直接返回错误。计数、锁定或增量不一致会否决候选并返回首个失败索引。

`origin_paired_reset` 证明同加整周可以逃过双链相减，但无法满足独立旁路零指令。`origin_bridge` 证明在预测界可信时额外非零整周必越界。对目标星和参考星各在首锁或第二次锁存共同注入 ±1、±10 周，共 16 例均被拒绝。预测源若与主链共错，前提会失效。没有独立硬件观测时 `local_reset` 为空。即使本地复位一致，也不能由此得出天线到卫星的绝对传播整周。没有完成实体接收机验收。

## 逐波束钟差与径向轨道改正

[求解器](../src/clock/radial.rs) 面向单星单历元，输入已改正站钟和传播延迟的残差 $y_i=a_i r-c_b+e_i$，$a_i$ 是视线对地心径向单位向量的投影。$c_b$ 为波束钟差等效距离，单位米。权重 $w_i=1/\sigma_i^2$，各观测误差须独立。可选外部观测 $z$ 是相同卫星、历元和物理参考点的地心半径改正，权重 $p$，未提供时取零。不能直接使用测站斜距或星载接收机钟。有关径向与钟差相关性见 [Galileo 产品质量研究](https://www.sciencedirect.com/science/article/pii/S0273117714004104) 和 [GNSS 与 SLR 联合定轨](https://portal.fis.tum.de/en/publications/galileo-orbit-determination-using-combined-gnss-and-slr-observati/)。

各波束分别作加权中心化，记中心化变量为 $a'_i,y'_i$。解为

$$I=p+\sum_i w_i (a'_i)^2,\quad r=(p z+\sum_i w_i a'_i y'_i)/I,\quad c_b=\bar a_b r-\bar y_b.$$

当 $I=0$ 时拒绝求解。每束仅一站时，不同束之间的投影差无法提供径向信息。外部信息占比 $p/I$ 接近 1 时主要依赖外部半径，外部偏差向时钟的传递系数为 $\bar a_b p/I$。自由度为零时没有残差冗余。三个新命题 `beam_clock_profile`、`radial_profile_minimum` 和 `beam_covariance` 分别验证消元、正信息时的唯一极小值和协方差块的正行列式。另用独立稠密法方程核对两波束解、方差、互协方差和加权残差。

### 真实几何与受控注入

[输入清单](cors-clock-sources.json) 中的 13 个 NOAA CORS 站 ITRF2020 天线参考点和 2025 年 1 月 13 至 17 日 IGS 快速 SP3 产品只用于几何。采用静态站坐标及地心仰角 10° 截止。[Rust 试验](../src/clock/geometry.rs) 在单公共钟模型中注入径向 100 mm、钟差等效距离 40 mm。残差由几何距离变化生成，没有加入随机噪声。假设每站标准差 1 mm、独立半径标准差 10 mm。比较无约束、正确半径与半径偏高 10 mm 三种情况。

[结果](clock-geometry103.json) 共 480 个历元，15360 条星位记录中 10696 条不足四站，4664 条进入计算。

| 指标（mm） | 中位数 | P95 |
|---|---:|---:|
| 无外部半径的钟差形式标准差 | 93.04 | 458.84 |
| 加外部半径的钟差形式标准差 | 9.74 | 9.93 |
| 半径偏高 10 mm 引起的钟差变化绝对值 | 9.70 | 9.90 |

这些数值反映模型条件和偏差传播。形式标准差不是实测误差，不能据此判断 Starlink 接收机定位精度。

## 复现

将两份 ZIP 放在 `data/field/controls/splitter`，五份快速 SP3 和 13 份坐标文件放在 `data/field/controls/cors-clock`。按上述清单中的 URL 和文件名取原件。回放仅在 Rust 的 replay 功能下构建，无需将原件传给 MCP。

```text
cargo run --locked --release --no-default-features --features replay --example reference_replay
cargo run --locked --release --no-default-features --features replay --example clock_geometry
cargo test --locked --test reference_clock
cargo test --locked --no-default-features --features mcp --test mcp
cargo run --locked --no-default-features --example verify_math
```

[证明依赖准备](verification.md) 和 [MCP 输入约定](mcp.md) 分别说明 Lean 环境与参数。回放统计已保留所有尝试与排除原因。
