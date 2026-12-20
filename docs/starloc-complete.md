# StarLoc 全部多标签采样时刻核验

[11 场跟踪表清单](starloc-coverage74.json) · [长录波快照](starloc-long74.json) · [IQ 复验](starloc-common74.json) · [新增场次](starloc-compare74.json) · [逐场统计](starloc-complete.json) · [程序](../scripts/starloc_complete.py)

**现有 11 场跟踪表中，全部 12,194 个多标签采样时刻都已取得对应三路 IQ。** 在当前规则下，最长连续通过时长为 42 ms。尚未形成可供多站整数固定验证的 Starlink 数据。

## 覆盖的定义

- 读取上游每场的跟踪表，按星合并同一采样点的重复记录。将同一场次、同一整数采样序号上至少有两个不同卫星标签的时刻列为待复核集合。单独重建这个集合，逐项核验时间、标签及其对应频率。只要某个时刻缺失、重复、错序或混入其他频率，就停止出具完整覆盖报告。
- 28/33 路长文件已完成，9 场有完整三通道。长文件的独立频谱抽样中，1,953 个窗口有 1,758 个目标峰值强于错频对照。尚未收齐的 obs_4 和 obs_6 在公开跟踪表内没有共同采样时刻。已收齐的 obs_9 也是零。这个结论只适用于发布的标签，不能推断其他时段没有可观测信号。
- 本次实际从三路读取 36,582 个单通道 IQ 窗口，覆盖全部标注的多标签时刻。包括仅 1 个三标签时刻，没有四标签同时出现的时刻。原始文件仍有未下载部分，未对所有采样点作盲搜。上游卫星标签未经本系统独立认证。
- 复用[固定的频谱、时窗选择和相位门限](starloc-common.md)，不按质量重新挑选时刻。取得不重叠子集后，若前后中心间隔恰好为 28,000 点、标签集合相同且两端都通过两项检查，才记为连续。单个时窗长 14 ms。遇到空档、标签变化或拒绝即重新计数。时窗相邻也不等于硬件持续锁定。

## 分场结果

| 场次 | 多标签时刻 | 不重叠时窗 | 同时通过两项 | 最长连续通过窗数 |
|---|---:|---:|---:|---:|
| obs_0 | 1369 | 789 | 48 | 3 |
| obs_1 | 186 | 159 | 0 | 0 |
| obs_2 | 2630 | 1580 | 13 | 1 |
| obs_3 | 2396 | 1338 | 53 | 2 |
| obs_4 | 0 | 0 | 0 | 0 |
| obs_5 | 3419 | 1944 | 20 | 2 |
| obs_6 | 0 | 0 | 0 | 0 |
| obs_7 | 2037 | 1082 | 9 | 1 |
| obs_8 | 41 | 39 | 0 | 0 |
| obs_9 | 0 | 0 | 0 | 0 |
| obs_10 | 116 | 116 | 0 | 0 |
| 合计或全局最大值 | 12194 | 7047 | 143 | 3 |

不重叠时窗中，3622 个通过三路全标签频谱检查，173 个通过原频点相位变化检查，143 个同时通过。全样本包含重复覆盖时间的窗口，不能把两套计数相加。在未按频谱筛选的同一批不重叠时窗中，仅原频点通过相位检查 172 个，仅错频通过 61 个，两者都通过 1 个，两者都未通过 6813 个。相同场次与标签可能相互相关，错频结果不能作为独立虚警率。

新增 obs_3 覆盖 2,396 个共同采样时刻。另用直接 FFT 与半窗复相量的比值，逐项核对这批原始窗口的摘要、峰值比较结果和最大相位变化差。[单标签相位实验](starloc-phase74.json)另增 48 个非中点三通道时窗。第 1 路注入 0.90 周后，原本稳定的 27 个受影响通道对分别有 27 个在全窗恒定偏移时仍通过，0 个在中点切换时通过，15 个在最后四分之一开始时切换后通过。

[固定分界的连续积分实验](starloc-coherence74.json)增加 3 个完整块，合计 19 个。每侧 420 ms 时 1 个同时通过频谱与相位检查。该实验选取连续的原始采样位置后才比较前后积分量，和要求每个 14 ms 窗口都通过的连续时长定义不同。

## 科学边界

单阵列三通道无法替代不同站点。不同场次缺少时间交集，不能拼接成同步多站。缺少独立波束标识、硬件时间对齐、完整载波起锁和真值，不能将这些样本计为定位成功。更多站址的同历元同星同波束观测和独立测地参考仍是必要的现场工作。

## 复现

```sh
python scripts/test-starloc-complete.py
python scripts/starloc_common.py --snapshot docs/starloc-long74.json --out common.json --windows windows.json
python scripts/starloc_common.py --coverage docs/starloc-long74.json --out inventory.json
python scripts/starloc_compare.py --previous docs/starloc-common73.json --current docs/starloc-common74.json --windows windows.json --out additions.json
python scripts/starloc_complete.py --current docs/starloc-common74.json --windows windows.json --out complete.json
python scripts/starloc_phase.py --holdout obs_3 --out phase.json
python scripts/starloc_coherence.py --snapshot docs/starloc-long74.json --out coherence.json
```
