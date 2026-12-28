# Starlink 八信道录波回放与双站误差试验

从[宽带下行监测](https://www.leosop.com/downlink.html)进入。桌面端选择「录波混播」和「全屏」可以查看按参考视频布局制作的仪表。按 Esc 或点击右上角返回操作界面。点击任意通道固定详情，点击「固定」恢复轮显。拖动进度条会暂停，前后按钮按帧移动。回放设置支持选择衰减通道、本地导入和导出当前 JSON。

## 四个入口的含义

| 模式 | 横轴和输入 | 读数的含义 |
|---|---|---|
| 录波混播 | 视频时轴 0–31.868 s，另有 60 s 预卷 | 按视频调度 2472 与 31848 两个不同时间的录波。在合成中频中回收 H1，读取对应归档的卫星状态。 |
| 八路满载 | 319 个时刻，间隔 100 ms | 8 个频带同时注入归档资源，支持分路衰减。重复使用帧，不增加独立卫星、接收站或样本数。 |
| Qin 1009 帧 | 原始 TOA 起算约 7.605335 s，逻辑映射至 CH 06 | 只显示这一信道的 SINR、均衡符号相对谱、星座和广播。其他七路没有录波。 |
| 本地 IQ | 每块 2048 个复数，块间隔 1–1000 ms | 只做中频 FFT、峰值保持和分带功率。不会用功率推测卫星或填入归档广播。 |

中频图按视频标尺覆盖 228.8–2228.8 MHz。8 个中频槽中心从 353.8 MHz 到 2103.8 MHz，间隔 250 MHz。模拟载波波长按 [Humphreys 等的 Ku 下行结构](https://radionavlab.ae.utexas.edu/wp-content/uploads/starlink_structure.pdf)设置，射频中心为 10825.1171875 + 250 i MHz，i 从 0 到 7。显示中频槽位不是原录波本振标定。全屏的 IW 48DR、J11 和 PL 1024 是视频参考标识，未连接该设备。

视频开始时 CH 05 对齐 Qin 第 254 帧，GPS 标签 1421546979.286465766 s。第 11 s 从 CH 05、08 切换到 CH 01、03、06，第 26 s 所有信道静默。混播中 Qin 循环使用第 250–256 帧。日期不同的源允许在同一显示时刻出现，GPS 标签仍属于各自原记录。混播的「当前」有效期为 100 ms，Qin 为 250 ms。历史计数含预卷，峰值保持为过去 15 s。SEQ 是源记录序号，CW 是 H1 分配的码字数。星下点是卫星 ECEF 转 WGS84 的结果。波束中心和区域来自视频标注，缺乏独立测量。

## Rust 接收链与数据

- [离线生成器](../src/receiver/downlink/pack.rs)先比对完整文件 SHA-256。Qin 的 MATLAB v7.3 复数软符号由纯 Rust HDF5 读取器提取。跳过 SSS，取前 20 个数据符号，复用项目的 H1/H2、Viterbi、MCS-5 LDPC、目录 CRC 和状态解析。Legacy 走 480 MS/s 自适应 PSS 跟踪和均衡。两条路径只输出需要的卫星信息，不使用可疑的地面字段。
- 每帧保存 256 个去扰归一化复数点（每轴 1/64，饱和有符号 8 位），前 228 个是 H1。另存 Qin 的 1024 个频点，各自对 20 个符号的模平方取均值，以 0.25 dB 量化。绝对射频增益已从均衡符号中消失。Qin 模式逐帧再次核验 H1，不将相对谱解释为 dBFS。
- [中频回环](../src/receiver/downlink/bank.rs)在 2.4576 GS/s 复数采样标尺上做两个 2048 点块。每路占 200 个正交频点，第二块补足 256 点后循环填充。加入固定种子复高斯噪声，逆 FFT、CI16 量化，再用正向 FFT 除以 2048 还原。两块在线性功率域平均，按 240 MHz 半开窗口求和。门限为 −65 dBFS。每块所有频带均被分析，能量触发后做 H1 Viterbi 与 CRC-8 并同注入记录比对。未触发的注入计漏读，触发但未匹配的计拒收。接收尝试等于有效、漏读与拒收之和。
- 回环使用已知资源边界和标称增益。H1 可重复，不能唯一标识卫星。广播由调度表关联到通过离线整帧解码的记录。此处没有生成完整空口帧、连续 2 GHz 原始采样或独立八路 PSS 搜索。相同的录波反复回放不能估计现场误固定概率。
- 本地文件为无头 CI16LE，I 后接 Q，满量程 32768。每块 8192 字节，最多 600 块。第 0 个频点是 0 Hz，频率沿 FFT 原始顺序增加。块间隔由用户从采集元数据提供。每块仅约 0.833 µs，不能解出完整广播。不可直接导入以其他采样率或文件布局保存的原始数据。

### 数据复现

准备以下本地文件。生成器整数组读取约 4.98 GB 的软符号，还需为输入映射和缓存保留内存。浏览器和 MCP 只读约 1.82 MB 的派生包。

| 本地输入 | SHA-256 |
|---|---|
| data/field/qin/decodedExemplarFrames_20251019T2214.mat | 86ca4b20970e79d4ab5b6612262b1dc0a1335f4e6e54bf8b381aedcc6054c77b |
| data/field/legacy/Starlink_Downlink_IQ.npy | a218fc9d307b7c0f3acb8263529ab5a690618119604adbcc4847ea87e6272abf |

Qin 数据 © 2026 Wenkai Qin、Mark L. Psiaki、John R. Bowman、Todd E. Humphreys。[原始资料](https://rnl-data.ae.utexas.edu/datastore/supplementaryMaterial/qin-starlink-pilots/)、[论文](https://doi.org/10.1038/s44459-026-00075-6)、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。本项目对数据做了提取、量化、重新解码及回放。2472 来自仓库已有的独立 Legacy 录波路径，此署名与许可仅针对 Qin 部分。视频与原始 IQ 均不随项目发布。

```sh
cargo run --release --locked --no-default-features --features recordings --example downlink_pack -- --check
cargo test --locked --release --no-default-features --test downlink
cargo test --locked --no-default-features --features mcp --test mcp
cargo run --locked --no-default-features --example verify_math
```

去掉第一条命令的 `-- --check` 可重新生成 data/downlink.bin。原生 MCP 的调用方式见 [MCP 文档](mcp.md)。浏览器构建使用现有 WASM 流程。

## 双站可辨识性与验证

[双站注入](../src/receiver/downlink/pair.rs)用每条广播做独立的瞬时几何试验。A 站假设位于视频标注的候选中心，B 站沿东向切线平移，默认 3010 m。忽略大气、接收机运动、传播期间卫星运动和相对论修正。若真实几何距离差为 d、授时偏差为 dt 秒、共模偏移为 k 周，模拟到达时差是 d/c + dt，相位距离误差为 c dt + k λ。一次距离差不足以确定三维位置。默认基线只借鉴[双站实验](https://radionavlab.ae.utexas.edu/wp-content/uploads/sMorganNavicon.pdf)的尺度。

两站各模拟主链 +1 周、见证链 0 周的指令和 11 次间隔 1 ms 的锁存，局部相位变化按距离率线性外推，误差界设为 0.02 周。B 站共模偏差加到两条计数链。使用已有的复位检查器核对日志。预测和计数来自同一模型，只有逻辑故障注入意义。无法证明实体独立性或传播整周。

| 对照 | v0.1.104 结果 |
|---|---|
| 原始录波 | Qin 1009 帧，993 个不同状态。Legacy 17 帧。 |
| 同一显示毫秒 | Qin 第 655、656 帧相隔 0.886761520 ms。时间游标 4921 ms 取后一帧，逐帧索引可分别取出。 |
| 独立构造的 8 个时域单音及 478.8 MHz 保护带干扰 | 各路与解析功率差小于 0.002 dB。 |
| 混播，含预卷 | 1200 次注入全部通过，11 个视频抽帧时刻的轮显信道相符。 |
| 八路满载 | 2552 次注入全部通过。衰减 CH 02 和 CH 08 后 1914 次通过、638 次漏读、0 次拒收。 |
| 双站仿真 | +0.1 ns 对应 +29.9792458 mm。B 站注入 +1 周时拒绝其复位。未注入时本地复位一致，绝对整周仍未验证。 |

[Lean 证明](../formal/LeoSOP.lean)中 downlink_guard、downlink_bins、downlink_power 和 downlink_pair 分别覆盖频带间隔、频点计数、功率归一化和双站误差恒等式。对照项目 [leo-tracker-reduxredux](https://github.com/misko/leo-tracker-reduxredux) 与 [GNSS-SDR](https://github.com/gnss-sdr/gnss-sdr) 仅作方法参考。没有执行它们的八路并行对照。未证明整个浮点实现、硬件等价或定位精度。所有模式都保持 receiver_fix 为空。
