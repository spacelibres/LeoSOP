# LeoSOP 数学验证与实验证据

当前清单按 18 个算法族整理 65 个 Rust 领域文件，关联 57 条不同的数学定理。一个文件可能服务多个算法族。**覆盖单位是定理中的命题**。文件已登记不能推出每个函数都已证明。历史研究脚本、外部依赖和适配器不计作已验证算法。

[八信道录波回放](downlink.md)列出中频栅格、线性功率与模拟双站偏差传递的四个命题，另有 Rust 时域单音对照和逐帧比对。实测帧、混播仿真和本地频谱分开报告。

共享单参考星模型、独立计数复位证据和逐束钟差联合估计见[专项验证与复现](reference-clock.md)。下文的对角模型只适用于不含共享误差的输入。

## 从 AI 的回答追溯到原始证据

1. 调用原生 MCP 的 `leosop_algorithms` 并传入 `{}`。按 `families[].id` 选取一族，例如 `{"family":"clock"}`。再次调用可得到对应定理的完整 Lean 原文和引用。静态来源是 [算法清单](algorithms.json) 和 [证明文件](../formal/LeoSOP.lean)。
2. 记录版本和提交号，核对数学前提、Rust 路径、单位、参考资料和 `limitations`。清单中的 `refs` 指向同文件的 `references`。论文给出相关方法或实验背景，项目链接给出可对照的实现。只有实际执行且有数据、版本、误差指标的比较才可以报告为复现。
3. 同一提交须检查 CI 的 `mathlib` 和 `rust` 两项或本地复跑。MCP 不启动 Lean，`live_verification=false`。核对证明记录时需要完整的定理名、公理依赖和进程成功退出。接口只提供清单和源码。
4. 另用 `leosop_evidence` 核实真实观测条件。仿真通过率按全部尝试计算。收敛子集的 RMSE、P95、NEES 与覆盖率须标明分母。历史 TLE 可视化误差、星钟残差、信号相关峰均不能代替独立坐标误差。

## 三个可证伪的定位问题

### 轨道和钟差何时可分离

令 $r$ 为径向误差（米），$c$ 为共用钟差的等效距离（米），$a,b$ 为两条视线的无量纲径向投影。假设两条观测对应同一时刻、同一卫星和同一钟差，其他误差已去除。

$$y=ar-c,\qquad z=br-c.$$

当 $a\ne b$ 时，`radial_clock_separation` 给出 $r=(y-z)/(a-b)$ 和 $c=ar-y$。`radial_noise` 给出观测误差 $e,f$ 引起的径向误差 $(e-f)/(a-b)$。例如投影差为 0.01，差分观测误差为 1 毫米，径向误差就会达到 10 厘米。分离存在唯一解也可能对噪声极敏感。

若每条观测的发射钟差都独立自由，`free_beam_gauge` 证明任意径向变化都能同时被两个钟差吸收。后续需要独立测距或独立定轨、同波束身份、异几何的同步观测和实测钟差联系。这组推导描述线性化模型，当前软件并未凭这组方程获得新的精密星历。参照 [Morgan 等的伪距研究](https://arxiv.org/abs/2611.13655) 和 [Morgan 与 Humphreys 双站实验](https://radionavlab.ae.utexas.edu/wp-content/uploads/sMorganNavicon.pdf)，两项研究不能充当本项目的现场真值。

### 为什么低残差仍可能误固定

令相位以米计，波长 $\lambda$ 以米计，$k$ 为整数。对一段连续跟踪弧，`startup_integer_gauge` 证明

$$(L_1+k\lambda)-(L_0+k\lambda)+I=L_1-L_0+I.$$

$I$ 可以是任意多普勒积分。初始整数无论多大都不会改变该检验量。`phase_unique` 的严格半波长界需要独立预测，等号处没有保证。[实际创新函数的测试](../src/pnt/estimator/wnbls.rs) 同时检查三次多普勒积分、整段偏移不变与单历元跳变。没有独立复位计数或相位起点时，应保留整周未知状态。可用 [LAMBDA 工具箱研究](https://doi.org/10.1007/s10291-024-01738-z) 设计后续独立整数搜索对照。

#### 对角协方差下的整周比值

令 $x_i$ 为浮点周数，$n_i$ 为最近整数，$r_i=x_i-n_i$。假设协方差为正对角阵，$w_i$ 为各通道方差的倒数。[Rust 排序函数](../src/carrier_phase.rs) 使用两个不同整数向量的最小和次小分数，允许分数相等。

$$S_1=\sum_i w_i r_i^2,\qquad S_2=S_1+\min_i w_i(1-2|r_i|).$$

`phase_cycle_gap` 给出任意非零整周改变量的代价下界。`phase_adjacent_gap`、`phase_vector_bound` 和 `phase_vector_witness` 证明选择代价增量最小的一维、沿残差方向移动一周即可达到下界。该结论允许多个通道同时改变。

按 [GNSS-SDR 的比值方向](https://gnss-sdr.org/docs/sp-blocks/pvt/) 比较 $S_2/S_1$ 和大于 1 的阈值。当 $S_1=0<S_2$ 时单独判为候选通过，MCP 返回空比值。若任何通道恰好位于半周，两个向量同分，`phase_tie_rejected` 要求拒绝。旧版会跳过同分候选，单通道 0.5 周输入错误地得到 9 并通过阈值 3。新版返回 1。阈值 3 仅为测试设置，参见 [GNSS 模糊度比值检验研究](https://doi.org/10.1179/003962609X390058)。

`phase_shift_score` 表明浮点周数与候选共同移动同一整数不会改变分数。独立参考必须另行给出同一基准下的周数估计和可信的绝对误差上界。仅当真值和候选都在半径严格小于 0.5 周的同一区间时，`phase_anchor_unique` 才保证二者相同。软件能检查候选是否在区间内，无法凭输入证明真值也在其中。若误差上界被低估或参考与观测共用偏差，仍可能误固定。

[独立 Rust 对照](../tests/carrier_phase.rs) 在双通道 $[-2,2]$ 周范围以八分之一周为步长，使用三组权重，共 3267 组输入。对每组用整数算术直接枚举 49 个候选，核对前两名的分数、向量是否不同及接受结果。另对同一组合成通道施加正负 1 至 50 周的共模偏差，100 次比值均不变，给定正确独立参考时均检出冲突。这些是确定性反例，不能用来估计实测检出率。

**适用边界**。若差分共享参考星，其噪声通常相关。不得删除协方差的非对角项来套用此模型。旧 `lambda_search` 接口遇到相关矩阵返回空候选和零比值。旧 `resolve_ambiguities` 的 success 仅指相对候选通过，不能认证绝对标签。仿真按独立两路等方差噪声差分设置 $2\sigma^2$，`phase_difference_energy` 只证明交叉项为零时的能量关系。旧仿真噪声幅度少了 $\sqrt{2}$ 因子，跨版本比较应重新运行。

### 验证器能保证哪些统计性质

`weighted_minimum` 只对固定非负权、交叉项为零的扰动成立。`huber_cap` 只检查白化范数超过 3 后的权重。[Huber 的工作](https://doi.org/10.1214/aoms/1177703732) 提供稳健估计背景。当前证明没有涵盖迭代全局收敛。

`wilson_score` 证明 [Wilson 得分区间](https://www.jhanley.biostat.mcgill.ca/c607/ch08/wilson_jasa_1927.pdf) 的二次不等式变换。[Rust 回归](../src/pnt/experiment.rs) 对 1、2、11、100、1009 次尝试的所有可能成功次数检查区间端点。`all_attempts` 说明剔除失败会使成功率偏乐观。真实重复录波之间可能相关，区间公式本身不能证明样本独立。

## 对照项目与测试边界

| 方向 | 外部依据 | 仓库中的检查与缺口 |
|---|---|---|
| 轨道 | [Vallado 等](https://celestrak.org/publications/AIAA/2006-6753/)、[python-sgp4](https://github.com/brandon-rhodes/python-sgp4) | [轨道回放对照](../scripts/test-orbit-display.py) 比较相同 TLE 的两种计算路径。共同的 TLE 系统误差仍在。|
| 高阶动力学 | [SatKit](https://github.com/ssmichael1/satkit) | 原生力模型使用该依赖。与同一依赖一致不能证明物理轨道正确。|
| 接收与同步 | [Qin 等](https://arxiv.org/abs/2602.02627)、[原数据](https://rnl-data.ae.utexas.edu/datastore/supplementaryMaterial/qin-starlink-pilots/)、[misko](https://github.com/misko/leo-tracker-reduxredux) | [Qin 审计](qin-timing.json) 和 [StarLoc 审计](starloc-complete78.json) 保留现场限制。相关上界不能证明波束身份。|
| 差分与接收机 | [RTKLIB](https://github.com/tomojitakasu/RTKLIB)、[GNSS-SDR](https://github.com/gnss-sdr/gnss-sdr) | 作为算法和工程对照目标。本次没有开展同一原始观测下的跨项目实测排名。|
| 浮点与模型 | [Rust 性质回归](../tests/science.rs)、[批量钟差测试](../src/pnt/estimator/wnbls.rs)、[历史轨迹插值](../src/orbit/replay.rs) | 直接调用 Rust 算法。包括 64 种元数据组合及 0 到 6 颗总星数、同步星数的 3136 种组合。有限测试不能证明所有浮点输入符合实数模型。|

## 本地复现

使用 [Lean 4.7.0](https://github.com/leanprover/lean4/releases/tag/v4.7.0) 和 [Mathlib4 固定提交](https://github.com/leanprover-community/mathlib4/tree/a45ae63747140c1b2cbad9d46f518015c047047a)。首次运行需要 Git、网络、Cargo 和可在 formal 目录执行的 Lake。安装 elan 时会根据 lean-toolchain 选择版本。保持已提交的 lake-manifest.json，不执行依赖升级。

```text
cd formal
lake exe cache get
cd ..
cargo test --locked --no-default-features --test science --example verify_math
cargo run --locked --no-default-features --example verify_math
cargo test --locked
cargo test --locked --no-default-features --features mcp --test mcp
```

[CI](../.github/workflows/ci.yml) 只取所需模块的编译缓存。[Rust 校验器](../examples/verify_math.rs) 检查锁定依赖的 Git 提交与已跟踪文件、Lean 版本、清单与定理集合，再对临时副本逐条追加 `#print axioms`。警告视为错误。只允许 Lean 常规逻辑基础 `propext`、`Classical.choice`、`Quot.sound`，拒绝占位证明依赖 `sorryAx`、额外公理、缺报或重复报告。信任边界包括 Lean 内核、工具链、预编译依赖及其供应链。该过程没有对 Rust 编译器、IEEE 754 舍入或外部数据来源实施形式化验证。

新增算法须同时登记清单、给出带前提的定理、添加实际实现对照并更新证据边界。每条定理置于同名空间的单独段落，清单用不带命名空间的名称。CI 能发现漏登的源文件和定理，既有文件内新增算法的语义覆盖仍需代码审查。
