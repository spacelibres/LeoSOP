# 跨站采集与共同波形检验

[采集程序](../scripts/station_capture.py) · [相关检验](../scripts/waveform.py) · [StarLoc 逐场结果](starloc-waveform.json) · [独立整周起点](reset.md)

**目前有同阵列实测对照和多站仿真，尚无可独立核查的跨站同波束 Starlink 观测。** 本检查用于发现站间时间、发射事件和信号内容不一致。相同导频、公共干扰或仪器串扰都可能产生相关峰。输出始终保留 `physical_beam_verified=false` 和未完成亚采样时延验证的状态。它不从 IQ 自动推断卫星、波束、距离或绝对整周。

## 真实录波对照

沿用 [33 份已下载的三通道录波及其回执](starloc-long78.json)。[回放程序](../scripts/starloc_waveform.py)核对录波回执与跟踪文件，按每个跟踪标签的时间序列取九个等分段的中点附近样本，计算同阵列三对通道的相关。以 2 MHz 采样，每段 16,384 点，负对照将第二通道向后或向前错开 28,000 点（14 ms），两窗口不重叠。逐场输出还包含实际读取窗口的汇总 SHA-256。

| 11 场合计 | 通道对次数 | 通过 | 通过中零延迟 | 两半较弱峰的中位数 |
|---|---:|---:|---:|---:|
| 同一时刻 | 2,187 | 102 | 102 | 0.02420 |
| 错开 14 ms | 2,187 | 0 | 0 | 0.02230 |

在 `obs_4` 的 STARLINK-3451 上预看过四个示例窗口。本次阈值和结果属于探索性分析。不同标签可能取到重叠样本，通道对共享天线和时钟，相关结果也没有逐窗的发射端真值。不能据此估计独立检出率或虚警率。零采样差无法证明厘米级时延，在 2 MHz 下一采样周期约合 150 m 光程。

## 外场输入

从 v0.1.82 开始，外场组合同时指定 `--require-pps-log` 和 `--require-common-waveform`。见[授时与外部星历核查](pps.md)。旧数据未提供逐秒记录时，不具备该项证据。

1. 按[站点采集要求](station-capture.md)布置独立接收链，校准 PPS、采样时钟、链路群延迟和逐波束相位。另行保管待测坐标及其不确定度。每个历元使用同一 GPS 纳秒时标，片段允许按各站实际到达时间起采。
2. 在计划文件中声明全网基线长度上界 `max_baseline_m` 和 `burst_file` 的相对路径 `path`、文件摘要 `sha256`。文件给出独立登记方 `source_id` 和 `events` 数组。每项包含 `gps_ns`、`satellite`、`beam`、唯一的 `burst_id`、整数 `center_hz` 和至少两个参加站的 `stations`。应从独立发射记录或可核查的独立解调获得分配信息。标识分离、文件散列都不能证明来源独立。
3. 每个接收包在 `observations` 之外提供 `waveforms` 数组，每个星和波束组合恰好一段。除星、波束、事件 ID 和中心频率外，记录频偏 `frequency_offset_hz`、整秒脉冲 `start_pps_gps_ns`、其后的样本计数 `start_sample_since_pps` 和 `continuous_lock=true`。使用包内采样率，所有站同速，片段起点距该观测历元不超过 10 ms。必须从设备读取计数和连续锁定指示，主机收包时间不参与对齐。
4. 每段是 16,384 个小端 complex64 样本。可传入 `samples_b64`，程序在站日志旁独占创建 `.c8` 文件并登记 SHA-256。已有片段可提供日志目录下的相对路径 `path` 和 `sha256`。拒绝重复使用相同字节、文件变化、覆盖不全和计划不符。旧计划缺少波形时标记 `not_provided`，使用严格选项可直接拒绝。

## 相关与时延

逐站消除声明的频偏，分别对前后 8,192 点去均值并计算归一化线性互相关。在 ±32 点内寻找峰值，两半须在同一有符号滞后达到峰值，边界峰拒绝。较小峰须至少为 0.10，且至少为两个半段最大旁瓣与交叉半段最大相关值的两倍。旁瓣排除主峰左右各两点。同一中心频率上，若与比对站的其他事件也匹配则拒绝。各站需提前按粗传播时间选择重叠的信号段，超出搜索范围的真实事件可能被拒绝。

以事件中的基站或首个参考站为基准。第二站起始计数减基准站起始计数，再加相关峰滞后，得到含整秒差的到达时延样本数 d。用采样率 f、两站残余定时上界 u₁ 和 u₂（秒）检查

```
|d| / f ≤ B / c + u₁ + u₂ + 1 / f
```

参考站间用已知坐标距离 B，涉及待测站时仅用预先声明的上界。该检验只排除超出物理范围的观测，未估计亚采样时延。定位仍使用接收机提供的校准观测量。

## 复现

以下示例需空目录。多站[模拟器](../scripts/waveform_sample.py)生成 15 站、70 个事件、525 段带噪声和站间频偏的 IQ，完成 455 次基准站到参加站的比对。模拟到达时间根据生成的距离设置，只检验数据链路。最后一条命令独立回放本地 StarLoc 数据。

```sh
python scripts/test-waveform.py
python scripts/waveform_sample.py target/wave-demo
python scripts/station_capture.py --plan target/wave-demo/wave-plan.json --require-common-waveform --out target/wave-demo/arc.json
python scripts/network_arc.py --observations target/wave-demo/arc.json --truth target/wave-demo/truth.json --fix
python scripts/starloc_waveform.py --out target/starloc-waveform.json
```
