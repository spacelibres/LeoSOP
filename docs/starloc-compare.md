# StarLoc 录波扩充与逐窗核对

[核对程序](../scripts/starloc_compare.py) · [新增样本统计](starloc-compare73.json) · [新录波清单](starloc-long73.json) · [全部场次覆盖](starloc-coverage73.json) · [实测共同采样点](starloc-common73.json)

## 先核对旧样本，再单列增量

- 固定上次和本次的完整录波快照，核查每个旧通道的文件摘要仍一致。直接从原始录波重新计算本次多标签共同采样点。按场次识别旧样本，以便支持插入顺序改变的新增场次。
- 用新回放的逐窗明细重建两份集合摘要，包含场次、采样序号、按标签排序的频率和三个通道的 IQ 摘要。拒绝重复 IQ 摘要和同场倒序时刻。重新计算不重叠时窗选择、每场统计和合计，通过后才单独统计增量。历史摘要只覆盖输入集合。数字统计复核不能认证设备、卫星身份、真实波束或测站时间同步。
- 由 20 路扩大到 24 路，保留 28,488 个既有单通道窗口，增加 558 个。obs_1 和 obs_9 成为完整三通道场次，obs_9 没有多标签时刻。详见[首次扩充](starloc-compare71.json)。
- 由 24 路扩大到 25 路，重新核对 29,046 个既有单通道窗口，增加 348 个。完整三通道场次增至 8 场。完整录波的独立频谱抽样统计为 1,782 个窗口，其中 1,597 个原频点强于错频对照。该抽样与多标签观测可能重叠，不合并计数。

## obs_10 的新增结果

同场同一采样序号有 116 个双标签时刻，均为不重叠窗口。33 个时刻所有标签在三路上的频谱都强于错频对照。没有一个时刻通过 0.05 周相位变化检查。独立按各半窗的复相量比值及直接 FFT 重新计算这 116 个时刻，结论一致。

[新增单标签数字注入](starloc-phase73.json)另含 56 个非中点三通道窗口。受影响且原先稳定的 26 个通道对中，第 1 路全窗恒定旋转 0.90 周后仍有 26 个通过，中点切换后有 0 个通过，最后四分之一开始时切换后有 10 个通过。

[连续积分复验](starloc-coherence73.json)中，新增场次最长仅有两个连续的 14 ms 时窗。无新增完整块，不能把原 16 块的结果算作新样本。全部累计 9,798 个多标签时刻，其中 5,709 个不重叠，仍只有 90 个不重叠时刻同时通过频谱和相位检验。其余 2,396 个已知多标签时刻在尚未收齐三路的 obs_3 中。全部 11 场跟踪表里仍没有四标签同时出现的时刻。

本次没有独立的多站 Starlink 同步载波或真实逐波束轨钟产品。单阵列频谱和相位统计无法给出厘米定位结论。

## 复现

```sh
python scripts/test-starloc-compare.py
python scripts/starloc_common.py --snapshot docs/starloc-long73.json --out common.json --windows windows.json
python scripts/starloc_compare.py --previous docs/starloc-common71.json --current docs/starloc-common73.json --windows windows.json --out additions.json
python scripts/starloc_common.py --coverage docs/starloc-long73.json --out inventory.json
python scripts/starloc_phase.py --holdout obs_10 --out phase.json
python scripts/starloc_coherence.py --snapshot docs/starloc-long73.json --out coherence.json
```

第三条读取两份存档报告旁边的快照。下一次更换数据集时，将各自的多标签报告和对应长录波清单放在同一目录。原始文件和逐窗明细仅保存在本地。
