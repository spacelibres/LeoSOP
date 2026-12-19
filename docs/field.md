# Starlink 公开录波与定位复验

后续的 [Misko 专项复验](misko.md) 单列 8,451 条载频偏移、两段独立重算与 455 组配对成绩，避免与下表的原始录波重复计数。

[Qin 时间留出试验](qin-timing.md)另从两份 IQ 复核了 17 个示例集未收录的同星广播状态。

[StarLoc 全批复验](starloc.md)按同一样点统计多星，分别列出三路原始 IQ 切片、完整长录波和 GNSS 对照结果。

2026-12-18 至 2026-12-19 · LeoSOP v0.1.48 · [文件索引](field-sources.json) · [多星结果](starangle.json) · [观测统计](field-audit.json)

**本次没有验证出厘米级绝对定位。** 在具备同秒多星标注的 StarAngle 录波上做了有条件的多普勒变化率定位。4 组中没有一组达到 1 cm。没有获得与这些录波同站、同时、同信号匹配的精密轨道、逐波束钟差、连续伪距与相位以及独立测站真值，故完整三维厘米级试验的有效样本数为 0。两个分母不可混用。

## 观测与证据

| 公开来源 | 本次实际处理 | 可以回答的问题 |
|---|---|---|
| UT Austin [Qin 等](https://doi.org/10.1038/s44459-026-00075-6) | 全部 1009 帧的判决前符号及 50 ms 原始 IQ | 广播身份、状态、重叠帧与插值一致性 |
| UT Austin [课程数据](https://rnl-data.ae.utexas.edu/datastore/spaceSystemsSigProcCourse/) | 100 MB，250 MS/s，录波本身覆盖 100 ms | 扫描 72 候选，30 个状态均为 31848，15 个与 Qin 完全重合 |
| [StarAngle AE](https://zenodo.org/records/13881520) | 32.06 GB 全包，52 组双天线录波的实测变化率，选窗复验第一路 IQ | 在作者给出的卫星关联下，普通 TLE 与实测多普勒变化率的定位误差 |
| [StarLoc](https://zenodo.org/records/19043854) | 全部 11 组[处理后记录](https://github.com/GiddaZhang/Starloc/tree/fc010f950dfac5ac6d7a345db24513217fbb81d5/data)，每组另从公开 Box 取三路原始 IQ 同步窗口 | 不同卫星标签的时间重合程度和三路信号相关性 |
| UCSD [被动检测](https://github.com/ece257b/starlink-passive-detection/tree/0708de99f7343cc5e1956d2cbd237e1c35076177/data) | 下载信号片段、5 份包络和检测数据库，检查 500 万个复数样点及毫秒功率 | 单通道数据完整性 |
| [21CMA](https://zenodo.org/records/23309576) | 两份完整的 8.192 GB VHF 电压录波，每份抽取 427 个 1 ms 频谱窗 | 137.000–137.110 MHz 能量随时间的变化 |
| [Grigg 等](https://zenodo.org/records/15089853) | 3,601,088 条检测记录，按时标、图号和中心频率分组，合并同星各频点与极化 | 70,334 个图像组中 702 个包含至少 4 个编号，最多 7 个，缺少码距与信号钟差 |

以上 7 组清单共 60 个完整文件，约 55.08 GB。原始文件留在本地，Git 保存出处、校验值、代码和派生统计。StarLoc 的完整原始长录波与英国 [Altrincham 监测记录](https://zenodo.org/records/8400658) 属于扩展下载清单，不进入上表的完整文件数和本次定位分母。StarLoc 的 obs_0 在 Zenodo 与 Box 有重叠，默认仅下载一份长录波。不同通道、不同处理版本和不同目录不能直接当作独立卫星或独立实验。

## 有条件的实测定位

[作者程序](https://github.com/raghavrathi10/StarAngle/blob/b9e8706c9a79158d6f92ca10d7368f0ea010a628/stana/stana_match_cal_sat.m)用已知纬经度创建地面站并把实测变化率与预测值匹配。这个先验已进入卫星标签。本项目保留这种关联，用记录的秒号、实测变化率和目录编号重新计算，舍弃作者的预测位置、预测变化率和时间拟合值。配置文件中的站址在拟合之后读取用于评分。参考站的测量精度未验证，不能当成独立厘米级真值。

- 总计 147 条轨迹，3219 个带标签的变化率观测。在每个一秒窗内按卫星目录编号去重。25 个一秒窗有四个编号，1 个有五个。窗口内同时检出不意味着各发射机的帧起点同步。
- [信号复核](starangle.json)使用所有四星以上窗口，其他录波各取一处星数最多的窗口。从天线 1 的 int16 IQ 重新消除线性调频相位，计算作者峰值所在频点的复数投影。223/223 个幅度与作者值在相对误差 10⁻⁶ 内吻合。使用作者选定的频点与斜率，这项检查没有独立验证卫星身份。
- 解算用随录波发布的 TLE 做 SGP4 传播。将配置时间按 UTC 解释，以 UTC 近似 UT1，按 GMST 转到地固系。忽略极移。按作者的 [11.950 GHz 设置](https://github.com/raghavrathi10/StarAngle/blob/b9e8706c9a79158d6f92ca10d7368f0ea010a628/stana/stana_init.m)，计算相邻一秒的预测多普勒之差。联合估计纬度、经度、±3 秒内的公共时间偏移和公共频率斜率，使用 soft-L1 损失，尺度 10 Hz/s。初值由各卫星位置的均值产生。每组用整段 40 秒的所有可用观测求一个静态点。
- 估计点与参考点的椭球高都设为 0 m，评分采用两个椭球面点的 ECEF 弦长。95 分位数取排序后第 ceil(0.95 n) 项。10/52 次触及时间搜索边界，四星以上子集中有 2/4 次触界，全部保留。
- 所有 52 次均数值收敛。中位误差 7.77 km，P95 为 35.89 km，最小约 361 m。四星以上子集的中位误差 8.22 km。相同站点和时段可能重复，不能把比例当作长期成功概率。

| 含至少四星同秒窗的录波 | 窗数 | 固定高度位置偏差 |
|---|---:|---:|
| 06-16-gaines / angle210 / sig1 | 4 | 3.45 km |
| 06-25-spirit / angle111 / sig7 | 4 | 4.08 km |
| 06-27-amol / angle330 / sig6 | 8 | 28.69 km |
| 06-29-gaines2 / angle35 / sig6 | 10 | 12.37 km |

## 同步与去重

[Qin 逐帧复验](qin-replay.json)得到 993 个不同状态时刻，16 次重复。991 个留出点的三维插值 RMS 为 0.686 mm，最大为 5.50 mm。同源轨道的共同误差在这种检查中可能完全不可见。50 ms 切片中完整的第 250 至 256 帧与归档吻合。课程文件使用实际文件长度计算时长，未把元数据中的请求样点数当成文件长度。

[StarLoc 的主音轨](https://github.com/GiddaZhang/Starloc/blob/fc010f950dfac5ac6d7a345db24513217fbb81d5/data/README.md)共有 81 条会话内标签轨迹、79 个不同标签。按每次采集内的原始时间戳精确分组，同一编号只计一次。156663 个历元中，12193 个有两星，1 个有三星，无四星。三路接收机同时测量一颗星只贡献一个卫星编号。

每次采集选择标签最多时刻的中位序号，在其前后各取 16 ms。33 个窗口逐一校验响应的字节范围、长度和三路样点，保存[窗口 SHA-256 与归一化相关幅度](starloc-windows.json)。零时延下三对接收通道的相关幅度合并中位数为 0.0243，循环错移 10 ms 为 0.00348。窗口经过标签筛选，这些值仅用于数据检查，不能表征绝对授时误差。

## 精密轨道和时钟缺口

核查了 [UT Austin 数据目录](https://rnl-data.ae.utexas.edu/datastore/)、[Morgan 等 2026 年预印本](https://arxiv.org/abs/2611.13655)、StarAngle、StarLoc 及 [SpaceX Space Safety](https://space-safety.starlink.com/docs/)。本轮未取得能与录波一一匹配的独立精密星历和逐信号发射钟差。论文中的改正实验、空间安全用途的星历、广播位置和 TLE 都不能替代对应录波的定时产品。没有用测站真值反推改正，也没有把普通 GNSS 星钟套用到 Starlink。

后续完整试验需把同一站的校准伪距、连续载波相位、频移和频移变化率接入 [solve-session](session.md)，同时提供同一时基下的卫星轨道、信号钟差、天线和传播改正及独立测站测量。冻结参数后在独立站点和时段统计三维误差、失败率和不超过 10 mm 的比例。

## 复现

Python 3.11 以上，安装 numpy、scipy、h5py、requests、sgp4。完整核心档案约需 55 GB，另需临时文件与编译空间。下列命令在项目根目录运行。

```sh
cargo build --release --locked
python scripts/fetch-field.py qin course starloc starangle ucsd 21cma grigg
python scripts/replay-qin.py
python scripts/field-inventory.py
python scripts/starloc-windows.py
python scripts/test-starangle.py
python scripts/starangle.py --verify-iq
cargo run --release --locked -- data-audit
```

计算输出到 `target/`。最后一条命令展示随版本提交的报告。再次下载会校验已有文件，附加 `--verify-only` 可离线复核。Zenodo 使用发布方的 MD5，GitHub 使用固定提交下的 Git blob 哈希，UT 文件使用本次归档的 SHA-256。

额外长录波约 497.8 GB。先运行窗口复验，再按需运行 `python scripts/fetch-field.py starloc-raw uk` 和 `python scripts/fetch-field.py box`。中断后可重跑同一命令，从 `.partial` 文件续传。Box 未公开整文件校验值，完成后核对文件长度和预取窗口，保存本地 SHA-256 供以后复核。不要让两个下载进程同时写同一组文件。数据归各发布方所有，具体使用条件见所列来源。
