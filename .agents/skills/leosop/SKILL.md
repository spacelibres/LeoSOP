---
name: leosop
description: 用 LeoSOP 的 Rust MCP 回放 Starlink 八路中频与 Qin 帧，模拟双站偏差，查询算法、论文和 Mathlib4 证明，核验整周起点，开展单站定位仿真、配对比较、历史轨道可见性查询，核查 Qin 与 StarLoc 实测证据。
---

# LeoSOP

先看项目根目录的 AGENTS.md。用 leosop 服务器的工具列表核对参数和版本。若当前会话没有该服务，可在仓库内按 docs/mcp.md 构建并验证，单次实验也可直接运行 Rust CLI。保持计算在同一 Rust 核心中。

## 编译后只留最新成品

在项目根目录用 `cargo latest build` 构建原生程序、`cargo latest web` 构建网页包、`cargo latest test` 运行测试。临时编译目录自动回收。直接运行 Cargo 专项验证后，即使失败也要执行 `cargo latest clean` 和 `cargo latest preview`。保留录波、校准结果、研究证据和运行中的服务，禁止清空整个 target。

## 先核对算法依据

调用 `leosop_algorithms`，传入 `{}` 查看清单，传入 `{"family":"clock"}` 查看选定族的定理原文。参数是无单位的精确 ID。按 refs 查询 references，区分论文、数据、参考项目和实际执行的对照。逐项引用 Rust 路径、定理名称、物理单位、前提和 limitations。清单来自 docs/algorithms.json，证明来自 formal/LeoSOP.lean。

live_verification 为 false。要报告通过情况，应按 docs/verification.md 运行 Rust 验证器或核对同一提交的 CI。单独列出模型证明、浮点回归、独立对照和现场证据，绝不能从清单推断实测精度。修改算法时同步更新证明、数值对照与清单。

## 回放下行录波

先查询 downlink 族。按 docs/downlink.md 调用 `leosop_downlink`。例如 `{"mode":"qin","snapshot":655,"baseline_m":3010,"skew_ns":0.1,"turns":1}`。单路 qin 用原始 TOA，video 混播和 all 八路满载用仿真时间。snapshot 从 1 计数，video 的前 600 项仅供历史显示。也可以改用 elapsed_ms。weak 是混播衰减掩码，最低位代表 CH 01。列出输入来源、IF 与 RF（MHz）、帧序号、GPS 标签和漏读、拒收、接受总数。核对 tested = missed + rejected + accepted。

东向基线单位米，B 减 A 钟差单位纳秒，B 站共模偏差单位整周。报告模拟距离差、误差毫米值和双链检查。不得将跨年份混播、视频中的区域和波束标注、虚拟站锁存或卫星星下点解释为现场同步、硬件复位或接收机坐标。

## 检查整周候选

先查 `leosop_algorithms` 的 phase 族。对 1 至 64 个目标调用 `leosop_phase_check`。输入 float_cycles（周）、variance_cycles2（独立目标项，周²）和 ratio_threshold（无量纲且大于 1）。单一共享参考星时另给正的 reference_variance_cycles2（周²），目标方差不能重复包含参考项。若还有其他相关误差则不能使用此模型。

可选 anchors 按通道给出同一整周基准的独立 center_cycles 和 max_error_cycles（均为周，绝对误差上界小于 0.5）。不要把标准差、解算残差或本次候选当独立基准。报告 ratio_passed、anchor_status 和从 0 开始的冲突通道编号。缺少基准或基准冲突时不报告绝对整数。即使 anchored_candidate 有值，也要说明独立性和上界由调用方提供，不能宣称现场精度。

有独立复位日志时按 docs/origin-example.json 提供 origin。先核对观测站、GPS 纳秒字符串、目标通道及最后的参考通道。检查指令、双链锁存、累计预测和首个失败索引。缺日志或 local_reset_consistent 为假时，不能报告硬件核验成功。示例仅为仿真。本地寄存器置零不能确定传播整周。

## 估计径向改正与逐束钟差

查 clock 族，按 docs/clock-example.json 调用 `leosop_orbit_clock`。每次给出同一颗卫星、同一 GPS 纳秒的 1 至 256 条站束观测。输入站钟和传播延迟已改正的距离残差、标准差（米）和径向投影（无量纲）。只可将独立、同星同历元的地心半径改正作为 radial。报告米制径向与钟差、外部信息占比、相关系数、自由度。几何不可辨识时不得用零改正冒充估计结果。区分 docs/reference-clock.md 中的真实 GPS 换参考试验、合成注入和现场证据。

## 选择数据来源

- 需要判断实际定位能力时，先调用 `leosop_evidence`，传入 `{}`。列出资料路径、同步站数、独立波束身份、硬件锁定证据和独立真值。Qin 帧计时与 StarLoc 多标签窗口不能直接作位置精度证据。
- 查看历史几何时用 `leosop_visibility`。传入 WGS84 的 lat、lon（度，北纬东经为正）、alt（椭球高米）和 elapsed_s（0 至 4800 整秒）。保留返回的 UTC 与仰角门限。几何可见性不能证明实际收到了信号。
- 单方法用 `leosop_experiment`，同观测对照用 `leosop_compare`。输入示例只用于复现。用户测站须使用其给定或确认的坐标，并标明高度基准。不得用服务器 IP 代替访问者位置。

```json
{"lat":31.23,"lon":121.47,"alt":19.5,"n_sats":8,"n_epochs":80,"seed":42,"trials":10,"scenario":"combined","wls":false,"wnbls":true}
```

## 检查与报告

读取返回的 config 确认实际方法。wnbls 开启时 arc_drift 控制是否拟合弧段漂移。wls 与 wnbls 不能同时开启。配对工具在同一批观测上运行四种方法。单次调用最多 100 次试验，卫星数 × 历元数 × 试验次数不超过 256000。大批量实验使用仓库的 Rust CLI。

核对 solved + failed 等于 trials。按全部尝试计算 within_1cm_3d / trials，RMSE、P95 与 coverage 的样本为收敛子集。若 statistics 为空，说明无收敛解。保留方法、种子区间、版本、单位和失败数。分别说明合成结果、历史星历与实测证据。
