# 全部 StarLoc 长录波的差分相位跟踪

[长文件校验记录](starloc-long78.json) · [三路覆盖](starloc-coverage78.json) · [逐轨迹结果](beam-track.json) · [独立 FFT 复验](beam-verify.json) · [多标签回放](starloc-common78.json) · [覆盖审计](starloc-complete78.json) · [前后比对](starloc-compare78.json)

**11 场、33 路长录波均已下载并参与测试。** 公开标签中找不到第二站在相同时间的观测。没有可独立核验的波束标识，也没有与这些录波逐星逐波束匹配的精密轨道钟差和厘米级测地真值。本次无法验证真实 Starlink 厘米级定位。

## 数据完整性

按[清单](field-sources.json)计算，33 路原始 IQ 共 466,269,655,488 字节。obs_0 的三路在 [Zenodo](https://zenodo.org/records/19043854) 原始 ZIP 内，按存档公布的 MD5 校验。其余 30 路来自 [Box](https://uofi.box.com/s/viph8qs4xdleb3nvngjl6yyw77rlakd8)，检查文件长度、独立范围探针并重新读取全文件计算 SHA-256，与下载时保存的本地摘要全部一致。这些本地摘要能检测后续文件变化，无法证明上游发布内容的真实性。原始录波保留在本机，仓库提交复现程序、清单和统计结果。

每条标签轨迹选取 9 个等计数分段的中心做稀疏频谱检查。共 2,187 个单通道窗口，1,962 个目标峰强于错频对照。独立运行和下载跟踪器输出完全相同。连续跟踪实验另行按时间选窗，两组数字不能相加。

## 逐轨迹跟踪

[跟踪器](../scripts/beam_track.py)接收站点、卫星及波束组成的键。键变化、缺窗、强度不足或相位创新超过门限时重新起弧。实测只能把场次、发布的卫星标签和未知波束作为代理，未独立识别星号和波束，无法排除标签内切换。

使用[上游跟踪表](https://github.com/GiddaZhang/Starloc/tree/fc010f950dfac5ac6d7a345db24513217fbb81d5/data)的 81 条轨迹和 168,858 个星与样点组合。每条轨迹从最早的标签开始向前选择不重叠的 28,000 点窗口，步长至少 14 ms，选窗不使用幅度或相位。得到 98,509 个三通道窗口。不同轨迹的窗口可以共用时间或原始样本，不能当作独立试验。没有在未标注时段进行全频盲搜。

1. 在标签频率与上移 40 个频率格的对照频率分别用 Hann 窗作复数投影，不追踪局部最高峰。三个通道的目标幅度都严格高于各自对照才接纳。交换两组频点重复检查。
2. 对通道对 01、02、12 形成复共轭乘积。前后窗口中心恰好相隔 28,000 点，且三对主值相位增量的绝对值均不超过 0.05 周时才累积增量。每条弧从其首窗的主值相位开始。三个通道对仅有两个独立相位差。
3. 统计片段内完整窗口的总覆盖时长。单个孤立窗口不算已建立连续跟踪。相邻窗口主值检查无法观察恰好整数周的跳变，也不能证明接收机硬件持续锁定。

| 频点 | 三路幅度通过 | 连续相邻窗对 | 最长片段 |
|---|---:|---:|---:|
| 标签频点 | 53,850 | 7,489 | 22 窗，308 ms |
| 上移 40 格对照 | 4,971 | 3 | 2 窗，28 ms |

两组的幅度入选率不同，邻窗对数之比不能解释为检出概率或虚警率。

## 新完成的两场

| 场次 | 轨迹 | 选窗 | 三路幅度通过 | 连续相邻窗对 | 最长 |
|---|---:|---:|---:|---:|---:|
| obs_4 | 7 | 8,725 | 5,921 | 1,362 | 308 ms |
| obs_6 | 4 | 5,559 | 2,552 | 264 | 140 ms |

[独立复核程序](../scripts/beam_verify.py)重新从原文件读取以上 14,284 个三通道窗口，只混频不足一格的频偏，再用完整 FFT 取两个整数频点。批量展开交叉相位，独立重建分段。每个时刻的接纳、弧序号、累计窗数和接纳后的三对相位都与在线跟踪一致，相位比较容差为 1e−8 周。

最长片段在 obs_4 的 STARLINK-3451 标签，中心样点从 1,537,004,001 到 1,537,592,001。相邻最大变化 0.04160 周，段内最大跨度 0.07929 周，超过单步门限。持续时间描述的是满足逐步约束的片段，不给出绝对载波相位稳定性或定位误差。

## 与多标签检验的区别

新增两场的已发布轨迹没有同采样点多标签记录。全量重跑时，原来 36,582 个单通道窗口的有序摘要未变。12,194 个多标签时刻中，去除时间重叠后 7,047 个时窗，143 个同时通过[频谱和跨标签半窗相位检查](starloc-complete.md)，最长连续通过 42 ms。该实验同时要求多个标签满足另一套条件，不能把单标签的 308 ms 当作多星改进。单阵列三根天线不提供跨站观测。

## 复现

先按[采集说明](starloc.md)取得全部原始文件和跟踪表，然后从项目根目录运行。下列命令把大型中间记录保留在本地。

```sh
python scripts/starloc_iq.py --long --out target/starloc-long78.json
python scripts/starloc_common.py --coverage target/starloc-long78.json --out target/coverage.json
python scripts/starloc_common.py --snapshot target/starloc-long78.json --out target/common.json --windows target/windows.json
python scripts/starloc_complete.py --current target/common.json --windows target/windows.json --out target/complete.json
python scripts/starloc_compare.py --previous docs/starloc-common74.json --current target/common.json --windows target/windows.json --out target/compare.json
python scripts/beam_track.py --series target/beam-series.jsonl --out target/beam-track.json
python scripts/beam_verify.py --series target/beam-series.jsonl --report target/beam-track.json --out target/beam-verify.json
python scripts/test-beam-track.py
```
