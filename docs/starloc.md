# StarLoc 单阵列实测复验

最新的[33 路长录波与连续相位报告](beam-track.md)覆盖全部 11 场。下文的早期下载数量保留作历史对照。

[多站轨道与波束钟差解算](network-pnt.md)另列输入条件、可辨识性检查和合成对照结果。

[逐组数据](starloc.json) · [原始 IQ 中点](starloc-mid.json) · [长录波快照](starloc-long.json) · [下载来源](field-sources.json)

**本批没有验证厘米级定位。** 所有 11 段录制的时间区间互不重叠。每段只提供一个站址、三根天线和独立记录的 GNSS/IMU 日志。同一采样时刻最多 3 个卫星标签。缺少跨站共同观测、校准伪距、波束标识及匹配的精密轨道和钟差真值。

## 观测与时标

[StarLoc 论文](https://arxiv.org/abs/2604.21147)研究单阵列定位发射卫星。[作者配置](https://github.com/GiddaZhang/Starloc/blob/fc010f950dfac5ac6d7a345db24513217fbb81d5/Starloc_generate_results.py)给出的阵元间距为 13.25 cm。使用 [Zenodo](https://zenodo.org/records/19043854) 和 [Box](https://uofi.box.com/s/viph8qs4xdleb3nvngjl6yyw77rlakd8) 的 2 MS/s、11.325 GHz 原始数据，以及[固定版本跟踪表](https://github.com/GiddaZhang/Starloc/tree/fc010f950dfac5ac6d7a345db24513217fbb81d5/data)。按文件中的 Unix 起点和实际字节数确定区间，未将标称 900 秒当作实长。各路相同时间标记只声明名义同步，没有测得跨接收机的绝对时延。

读取 main_tone_dict，将时间换成整数样点。每星每样点先去除重复频率，再取中位数。81 条记录内的卫星轨迹共产生 168,858 个星与样点组合，覆盖 156,663 个不同录制内时刻，其中 12,194 个有至少两星，四星及以上为零。没有跨录制拼接，也没有把三路相位当作三条独立伪距。

## 独立拟合与 GNSS 对照

对每星的 100 ms 时间窗分别取时刻和频率中位数，得到 19,803 个拟合点。用给定标签关联同组 TLE，以各轨迹卫星位置均值的方向初始化。使用 SGP4、GMST 近似和固定零椭球高，拟合静态经纬度。每星消去常量频偏。第二个模型允许每星轨道沿时间平移，沿用 [DS24 复验](misko.md) 的 100 Hz 名义散布与 1 秒先验。这个偏移不能解释为发射钟差，常量频偏还混有振荡器、音调选择和信号源误差。

[上游配置表](https://github.com/GiddaZhang/Starloc/blob/fc010f950dfac5ac6d7a345db24513217fbb81d5/utils/helper.py)前两项引用同一 IMU 文件。本程序要求每组有且只有一个在采集前 60 秒内启动的对应日志。所有候选拟合完成后才读取该组坐标，截取重合区间，先按秒再按整段取位置中位数。按球面距离比较水平位置。该参考对本地求解器保密，关联标签仍来自上游，不能保证全流程盲测。GNSS 每秒位置相对段中位数的水平散布 P95 介于 1.27 和 6.50 米。这是离散度，无法给出独立的厘米级绝对精度保证。

| 轨道选择和模型 | 成功 / 尝试 | 水平差中位数 | 最小水平差 |
|---|---:|---:|---:|
| 全部 TLE，固定 | 11 / 11 | 3,554.84 m | 2,348.69 m |
| 全部 TLE，沿轨调整 | 11 / 11 | 8,792.16 m | 2,974.34 m |
| 只保留不晚于开录的历元，固定 | 10 / 11 | 3,429.34 m | 2,348.69 m |
| 只保留不晚于开录的历元，沿轨调整 | 10 / 11 | 8,374.74 m | 2,974.34 m |

12 条轨迹的 TLE 历元晚于开录。移除后 obs_6 只剩两颗，按预设四标签门槛记为未解。历元筛选不能证明实际发布时刻，原始轨道缺少独立的逐条获取凭证。以上分别为同一批录制的敏感性测试，不能合计为 42 次独立定位。

## 频谱复验和长录波

选每条轨迹有序样点的中点，每路取同一时刻 14 ms 复数样本。Hann 窗 FFT 后，在目标频率与向上偏移 40 个频点的对照频率附近各取五个频点内的最大功率，两者都除以同一 141 点局部功率中位数。243 个窗口中有 225 个目标强于对照，中位数为 12.062 和 3.952 dB。目标来自同源跟踪表，这个检查只验证频谱一致性。

v0.1.52 快照中，已完整接收 10/33 路，覆盖 3 组完整三通道及另外一组的一路。每条轨迹在已完成的通道上另选 9 个等计数分位点，774 窗中有 690 个目标强于对照。含中点，两个样本量不相加。采样测试只覆盖选定窗口。Box 采用全长、单独请求的 32 ms 见证窗口和首次完成时记录的本地 SHA-256，不能宣称作者提供了整文件哈希。obs_0 的 ZIP 用 Zenodo MD5，并核对 Box 见证窗口。每次新文件完成后可刷新本地统计，未完成文件不计入长录波分母。

## 复现

```sh
python -m pip install numpy scipy sgp4 requests
python scripts/fetch-field.py starloc
python scripts/test-starloc.py
python scripts/starloc.py
python scripts/starloc_iq.py --fetch-probes
python scripts/starloc-windows.py
python scripts/starloc_transfer.py --files 4 --workers 2
python scripts/fetch-field.py starloc-raw box --verify-only
python scripts/starloc_iq.py --long --out target/starloc-long.json
```

下载时可在另一终端运行 `python scripts/starloc_iq.py --follow --out target/starloc-follow.json`，每两分钟检查一次完成标记，全部 33 路通过后退出。下载器和复验器相互独立。同一目录只运行一个下载器。断线后重新运行下载命令，按 4 MiB 块检查未完成文件是否有零填充，并向数据源复查续传边界。仅回退未校验的工作文件。检查边界不能代替全文件摘要。原始数据留在本地。
