# 低轨卫星导航算法综述与 LeoSOP 验证路线

2026-12-19 · [91 条厘米指标核查](leo-pnt-centimeter-audit.md) · [候选文献目录](leo-pnt-catalog.tsv) · [检索与筛选程序](../scripts/leo_literature.py) · [外场回放](field.md) · [现有网络估计器](network-pnt.md)

**当前公开证据尚未验证普通 Starlink 下行能让本项目在真实环境稳定达到 1 cm 三维绝对定位。** 最值得先复现的是同星同波束识别、跨站轨钟联合估计、轨道协方差投影和独立站盲测。只用窄带频偏的方案仍值得做，可先衡量卫星关联、可用率和较粗定位。载波相位的毫米分辨率、星上定轨的厘米误差和地面用户的三维误差各有不同的真值。

## 哪些数字能回答定位问题

| 证据 | 论文实际比较了什么 | 对当前项目的含义 |
|---|---|---|
| [Morgan 等，Starlink 伪距，预印本](https://arxiv.org/abs/2611.13655) | 正文。现场 Ku 下行加模拟第三方改正服务，给出水平 95% 椭圆长半轴 2.33 m、垂向界 3.37 m、授时界 11.19 ns | 这些是误差界。不能当成大批独立外场误差的经验 P95，也不能省略分波束的改正服务。 |
| [Mooseli 等，Starlink DTC](https://www.ion.org/publications/abstract.cfm?articleID=20899) | 摘要。5.55 km 基线，10 min 内跟踪 12 颗直连手机卫星，以差分多普勒做批量非线性最小二乘，报告水平 2.7 m | 1,000 次蒙特卡洛改变初值，共享实测数据。DTC 波形、基站与 Ku 单站条件有别。 |
| [Kassas 团队，差分相位与星历修正](https://people.engineering.osu.edu/media/document/2026-05-26/kassas_modeling_and_compensation_of_leo_ephemeris_errors_in_differential_ranging_measurements_for_enhanced_pnt_accuracy.pdf) | 正文。静态测试站，基线 6.92 km，10 颗 Starlink、4 颗 OneWeb、2 颗 Orbcomm。三维误差从直接使用 TLE 的 2,752 m 到差分的 31.3 m，再到几何修正的 5.3 m | 差分仍留下两站视线不同产生的星历误差。混合星座结果无法直接归给 Starlink。 |
| [OneWeb 网络辅助伪距](https://www.ion.org/publications/abstract.cfm?articleID=20138) | 摘要。稀疏参考网提供卫星轨钟模型，跨波束检验，现场实验报告亚米量级 | 值得复现改正架构。需先用同一时段的 Starlink 不同波束验证公共钟模型。 |
| [Yu、El-Mowafy、Allahvirdi-Zadeh，OUCA，第 4 节](https://doi.org/10.33012/navi.793) | 正文。静态仿真，3 档轨道质量 × 3 种基线 × 3 种观测模式 × 100 次。10 km 基线、TLE 级误差时，相位和多普勒联合末端三维误差从 56.232 m 降至 4.581 m | 在仿真中由 SGP4 生成真值，再注入轨道误差。高精度轨道条件下的厘米结果依赖输入轨道质量。 |
| [Dureppagari 等，6G 时延与载波相位](https://arxiv.org/abs/2603.18360) | 正文，预印本。差分静态仿真，参考站位置完全已知，有参考星，10 ms 观测历元，展示秒级收敛到厘米量级的条件 | 给出设计方向。仍需验证真实发射相位连续性、时钟、模糊度固定和周跳恢复。 |
| [SBASOLEO 多站定轨](https://www.ion.org/publications/abstract.cfm?articleID=20900) | 摘要。双站顺次实测多普勒，卫星位置初始化误差从约 24 km 降至约 4 km。扩展到九站得到米级的是仿真 | 被定位的对象是卫星。不能把顺次跟踪当成同步伪距，也不能据此承诺地面精度。 |
| [北斗三号与微厘空间联合定轨](https://link.springer.com/article/10.1186/s43020-026-00212-0) | 正文。LEO 轨道精度优于 5 cm，钟差平均标准差 0.22 ns。12 站检验中加入两颗 LEO 后北斗动态 PPP 浮点解收敛由 22.4 min 缩至 10.8 min | 前两项属于卫星产品，后一项是收敛时间。增强 GNSS 的链路与纯机会信号定位分别评价。 |

## 逐层研读

下表用“正文”表示核过方法、实验或结果章节中的相关段落，“摘要”表示只使用论文摘要或出版元数据中的作者表述。“机构”和“代码”按其公开材料解读。预印本及会议论文保留原链接。没有把任何作者报告的精度记成本项目复现成绩。

### 一、从信号中提取可复用的观测

| 来源与核读范围 | 方法、限制及可执行的验证 |
|---|---|
| [Qin 等的帧时序](https://arxiv.org/abs/2501.05302) · [导频与帧结构](https://doi.org/10.1038/s44459-026-00075-6) · 摘要及[本地回放](qin-timing.md) | 分开跟踪帧边界、码时钟和载波频率。以 1,009 帧做向前预测，保留跳变、失锁和缺帧。新增的 17 个广播状态都来自编号 31848。单星插值不能检验多星绝对定位。 |
| [全帧最大似然估计](https://www.ion.org/publications/abstract.cfm?articleID=20067) · 摘要 | 对比仅导频的互模糊函数、导频最大似然和全帧估计。以同一波形下时延和多普勒偏差、方差、失锁率与计算量为指标。全帧利用率依赖可恢复符号，不能套用到截带窄信标。 |
| [点波束功率聚类](https://doi.org/10.1109/tvt.2026.3757756) · 摘要 | 根据信噪密度分组更新卡尔曼滤波。在一组四信道静态实测中，多普勒 WNLS 末端二维误差由 24.53 m 降至 6.16 m。应同时报告筛选损失的历元和几何。 |
| [同星多波束的频偏差异](https://www.ion.org/publications/abstract.cfm?articleID=20898) · 摘要 | 常量与锯齿状频率修正可以因信道不同而异。文中普通差分在所测 10.2 km 内有效，同步簇可延伸到 31 km。两者均是实验条件，不能写成普遍基线门限。 |
| [时空聚类辨星](https://doi.org/10.1109/taes.2026.3715440) · 摘要 · [英国盲多普勒关联](https://arxiv.org/abs/2611.02377) · 正文，预印本 | 前者以 Iridium NEXT 实测检查错配。后者联合时间平移和斜率一致性筛选，单个三小时窗三维误差 104.2 m，缺独立时间偏差和逐段卫星标签。必须分别评价时间、身份与位置。 |
| [全球星扩频导频捕获](https://bhxb.buaa.edu.cn/bhzk/cn/article/doi/10.13700/j.bh.1001-5965.2023.0013) · [5G 低轨 PSS 联合时频同步](https://journal.bit.edu.cn/zr/article/doi/10.15918/j.tbit1001-0645.2024.135?viewType=HTML) · 摘要 | 全球星利用平方交谐项与并行码相位搜索，两星实测水平优于 100 m。PSS 工作在大多普勒条件下仿真。两者都要先检查频偏搜索范围及捕获概率。 |
| [Starlink 单星合成孔径](https://journal.bit.edu.cn/jbit/article/doi/10.15918/j.jbit1004-0579.2026.033?viewType=HTML) · 摘要 | 实测 STARLINK-32494，3 s 孔径，方位约 0.4 m、距离约 8 m。单星时序提供的两个方向约束高度不均衡，应报告误差椭圆和垂直弱方向。 |
| [STARE 多制式接收机](https://doi.org/10.1109/navitec202669090.2026.11692532) · [5G NR SSB 定位](https://arxiv.org/abs/2607.00967) · 摘要及后一篇正文 | 跟踪软件可以共享观测接口，波形有各自的频率参考、发射时标和信道参数。SSB 仿真中的小于 10 m 量级依赖所设噪声和星座。 |

### 二、多普勒单站、几何与动态估计

| 来源与核读范围 | 方法、限制及可执行的验证 |
|---|---|
| [TRANSIT 历史资料](https://timeandnavigation.si.edu/satellite-navigation/reliable-global-navigation/first-satellite-navigation-system/transit-satellites) · [Psiaki，2021](https://onlinelibrary.wiley.com/doi/abs/10.1002/navi.438) · 机构、摘要 | 传统方案在一次过境内累积几何。瞬时多星方案同时求三维位置、速度、钟差和钟漂，至少八个独立标量观测才可能满秩。已知高度、静止或跨历元动力学会改变自由度。 |
| [中文机会信号综述](https://doi.org/10.11959/j.issn.2096-8930.2024034) · [多普勒传播时间外循环](https://link.springer.com/article/10.1186/s43020-026-00189-w) · 正文 | 测码与测频对发射时刻的要求不同。外循环随估计位置更新信号传播时间，内循环重新计算发射时刻几何。应用到每条观测，保留地球自转和时间系统变换。 |
| [八状态钟差耦合](https://arxiv.org/abs/2609.11296) · [轨道面多样性](https://arxiv.org/abs/2606.09496) · 正文，预印本 | 按模型白化并缩放雅可比，检查最小奇异值与弱方向。不同高度壳层和轨道面可能改善条件数。可见星数相同的时窗应按几何分层，不能只挑最好时窗。 |
| [Iridium NEXT 自差分多普勒](https://doi.org/10.1109/tim.2026.3671909) · [独立伪距](https://doi.org/10.1109/tim.2026.3754172) · 摘要 | 前者再联合伪距报告 13 m 以内，后者对广播信息做滑窗轨道误差拟合，约 120 s 达到三维优于 30 m。自差分要传播共享样本的噪声协方差。 |
| [Orbcomm 与 Iridium 联合频率观测](https://doi.org/10.33012/2026.20575) · 摘要 | 连续信号与突发信号先对齐各自频率跟踪和卫星标识，再比较 EKF 和 UKF。星座频标偏差、接收本振和重捕获状态要分开建模。 |
| [地面车辆四种框架比较](https://people.engineering.osu.edu/media/document/2025-09-26/kassas_leo_pnt_frameworks_for_non_cooperative_satellites_with_poorly_known_ephemerides_open_loop_sgp4_tracking_and_differential.pdf) · [星历时间及空间误差](https://people.engineering.osu.edu/media/document/2025-07-23/kassas_modeling_and_compensation_of_timing_and_spatial_ephemeris_errors_of_non_cooperative_leo_satellites_with_application_to_pnt.pdf) · 正文 | 开环 SGP4、跟踪与差分需要不同辅助信息。后一工作用 3 颗 Starlink、2 颗 OneWeb，修正后相位和多普勒分别报告 3.18 m、7.91 m。需保留初始误差与轨道来源。 |
| [在线星历估计与粒子滤波](https://doi.org/10.1109/plans61210.2025.11028338) · 摘要 | 6 颗 Starlink、7 颗 OneWeb 的热启动实验联合估计接收机与星历误差，给出 57.6 m。适合处理多假设初值，需单独计入初始化失败与计算开销。 |
| [串行观测因子图](https://doi.org/10.1088/1742-6596/3350/1/012041) · [GNSS/LEO PPP 因子图](https://link.springer.com/article/10.1186/s43020-026-00218-8) · 摘要、正文 | 前者用切星累积几何，仿真比较周期与信息增益调度。后者以真实车载 GNSS 配合模拟 LEO。图优化可以连接稀疏时段，但不能创造缺失的绝对时间基准。 |
| [无源九维导航](https://arxiv.org/abs/2605.20394) · [双天线 Iridium 相位与 MEMS](https://doi.org/10.1109/taes.2026.3710459) · 正文、摘要 | 多普勒率约束运动状态，天线间相位差约束航向。后者有本地参考站，实车报告航向 1.40°、三维 18.9 m。进行纯 LEO、加 IMU 和加 GNSS 的独立消融。 |
| [城市多径估计](https://arxiv.org/abs/2610.07871) · 正文，预印本 · [学习式轨道预报](https://doi.org/10.1109/maes.2024.3432105) · 摘要 | 检验多径假设、分离相关峰与稳健滤波。学习模型作为动力学残差对照，按卫星、日期和城市留出，防止相邻轨迹泄漏到训练集。 |

### 三、从多站同步到轨道、波束和钟差

| 来源与核读范围 | 方法、限制及可执行的验证 |
|---|---|
| [差分 STAN](https://www.ion.org/publications/abstract.cfm?articleID=18669) · [三颗共视卫星快照](https://arxiv.org/abs/2603.15908) · 摘要、正文 | 前者 1 km 基线、3 颗 Starlink 实测，水平 5.6 m、三维 33.4 m。后者检验短快照的相对改进。应报告三维绝对误差、共视时长和连续跟踪对照。 |
| [Iridium NEXT 多站定轨](https://www.mdpi.com/1424-8220/26/18/5932) · 正文 | 动力学约束批处理，先按仰角赋权，再考虑卫星速度误差在视线上的投影。下游二维定位 RMSE 41.30 m。对比等权、仰角权和自适应权，轨道另设独立检核。 |
| [两颗 Orbcomm 长基线相位差分](https://doi.org/10.1109/jsen.2025.3538567) · 摘要 | 估计卫星位置误差并平滑电离层变化。最后一刻三维误差小于 5 m，全程三维 RMSE 10.8 m。末次收敛结果不能替代全程统计。 |
| [铱星载波差分](https://www.ion.org/publications/abstract.cfm?articleID=20329) · [LEO 模糊度策略](https://doi.org/10.1109/plans61210.2025.11028483) · 摘要 | 前者参考站用实测、用户用仿真，显式处理不同波长和不平行视线。后者采用 LAMBDA。未证明整周性、相位偏差稳定性和参考星切换可靠性时只报浮点解。 |
| [异步卫星时钟](https://arxiv.org/abs/2606.21621) · [改正数延迟与振荡器](https://www.ion.org/publications/abstract.cfm?articleID=20698) · 摘要 | 参考站与用户分离，区分观测时间、改正生成时间和到达时间。以 Allan 方差约束时钟过程，按改正龄期、振荡器、几何和基线分层，评估过期改正的风险。 |
| [Starlink 钟差补偿](https://doi.org/10.1109/plans61210.2025.11028277) · [小波与 LSTM 钟差预测](https://doi.org/10.1007/s10291-026-02110-z) · 摘要 | 二次项可描述频率老化。先与常频、二状态随机钟和分段跳变模型对比，再评估学习预测。按未来时段评分，检验遇到波束重调度时能否及时切断外推。 |
| [地面导航节点与星间链路](https://doi.org/10.33012/2026.20531) · [星间测距和磁测约束](https://cjss.ac.cn/cn/article/doi/10.11728/cjss2018.03.402) · [HAS 加星间链路](https://doi.org/10.1016/j.geog.2026.09.001) · 摘要 | 用外部基准解除星座整体旋转或时间基准自由度。后一仿真假设星间测距精度 3 cm，在特定建链策略下得到 4.4 cm 三维轨道误差。本项目没有这些星载输入。 |
| [位置速度联合星历拟合](https://chwz.cbpt.cnki.net/portal/journal/portal/client/paper/93f84a81ab05f4e2574634386ef9b48d) · [星载 GNSS 间断处理](https://www.cas.cn/syky/202508/t20250829_5080781.shtml) · 摘要、机构 | 前者在 1,100 km 高度实测中将实时定轨条件下的 5 min 预报三维误差从 11.5 m 降至 3.4 m。后者按间断与恢复时长切换策略。对广播状态应分别测内插、外推和断档恢复。 |
| [轨道产品分级](https://doi.org/10.3390/s20205806) · [批最小二乘与短期预报](https://doi.org/10.3390/rs15010133) · 摘要 | 把轨道估计、预报与参数压缩拆开评价。拟合稠密广播点只反映表达误差，需要独立高精轨道检查系统偏差，并随预报时长放大协方差。 |

### 四、专用导航、GNSS 增强、授时与完好性

| 来源与核读范围 | 方法、限制及可执行的验证 |
|---|---|
| [LEO PNT 架构综述](https://link.springer.com/article/10.1186/s13634-023-01022-1) · [通信与定位联合设计](https://www.nature.com/articles/s44459-026-00087-2) · 摘要 | 分为专用导航信号、协作通信星座、非合作机会信号和 GNSS 增强。比较时逐项注明有无外部轨钟、同步参考站和地面改正链路。 |
| [欧洲 Celeste IOD1](https://www.ion.org/publications/abstract.cfm?articleID=20813) · [SynchroCube](https://doi.org/10.1117/12.3134399) · [Xona Pulsar](https://www.xonaspace.com/news/achieving-native-centimeter-level-positioning-from-space) · 摘要、厂商材料 | 专用载荷可设计发射时标、测距码和播发信息。首次在轨发射、同步演示和厂商精度目标均需地面独立检验。 |
| [ESAT1 双频实测 PPP](https://www.sciencedirect.com/science/article/pii/S0273117724000358) · [在轨微厘空间增强](https://doi.org/10.1088/1361-6501/ad98af) · 摘要 | 星载 GNSS 和地面站网分别支持精密轨道与钟差，几何快速变化有利于分离模糊度与位置。对浮点解、固定解、首次收敛和重收敛分别计时。 |
| [大范围电离层浮点 PPP-RTK](https://doi.org/10.1061/jsued2.sueng-1414) · [码偏差的影响](https://english.cas.cn/newsroom/research-news/202602/t20260210_1150388.shtml) · 摘要、机构 | 低仰角和误建模偏差可能放大坐标误差。中国科学院研究采用真实 GNSS 与模拟 LEO 混合数据。对接收机和信号组合分别标定码偏差。 |
| [RTK from space](https://doi.org/10.1007/s10291-025-01837-5) · 摘要 | 实际 GRACE-FO-C 与 4 个 IGS 站的平均东、北、天向误差分别为 2.4、2.6、5.3 cm。它在处理 GNSS 参考信息，不能代替 Starlink 下行的独立三维检验。 |
| [Sentinel-6A 星上同步](https://elib.dlr.de/216764/1/ASR_257144_Montenbruck_LEOTFT.pdf) · [实时 ODTS 硬件在环](https://doi.org/10.1007/s10291-026-02168-9) · 正文、摘要 | 前者 10 日对 Galileo 时标的钟差 RMS 0.75 ns，对精密轨迹的三维位置 RMS 约 9 cm。后者提示浮点模糊度与接收钟差相关，应保留交叉协方差。 |
| [GRACE-FO 相对时间传递](https://doi.org/10.33012/navi.659) · [NIST 铱星 STL 接收机测量](https://www.nist.gov/publications/measuring-timing-accuracy-satellite-time-and-location-stl-receivers) · [跨洲比较](https://www.nist.gov/publications/common-view-comparison-using-two-iridium-stl-satellite-time-and-location-receivers) · 摘要、机构 | 星间相对钟、地面 UTC 偏差和频率稳定度是三个量。NIST 的一款 OCXO 接收机平均偏差约 10 ns，最大值低于 200 ns。跨洲站缺共视时采用全视比较。 |
| [级联故障的用户距离精度界](https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Min_ION_GNSS_2026_URA_LEO_PNT.pdf) · [星上完好性跨任务实验](https://doi.org/10.33012/2026.20807) · 正文、摘要 | 由星载 GNSS 误差向下游 LEO 用户传播，模拟漏告警风险。分开报告误差分位数、保护级、实际超限和告警延迟。低 RMS 无法给出完整性保证。 |

## 如何把这些方法接到 LeoSOP

以下是研究建议。当前版本没有换掉定位器，也没有用论文数字代替回放。

### 先明确可辨识量

取接收机到卫星的单位向量 u，几何距离 ρ，沿视线的距离变化率 ρ̇。以米和秒为单位，钟差都已乘光速。使用到达时刻的地固系，在光行时内回推卫星发射状态并补偿地球自转。一阶近似为

```text
站 i、星 s、波束 b、弧段 a
P = ρ + Bᵢ − Cₛᵦ + T + I + hP + εP
L = ρ + Bᵢ − Cₛᵦ + T − I + hL + Fₐ + εL
D = −ρ̇ − Ḃᵢ + Ċₛᵦ + εD        （正值表示接近，已扣传播和硬件变化率）
δρ = uᵀ δXₛ
δρᵢ − δρⱼ ≈ (uᵢ − uⱼ)ᵀ δXₛ
```

- B 是接收钟，C 是该波束等效发射时延，T、I 是对流层与一阶电离层延迟，h 为硬件与信号偏差，F 为浮点相位偏置。P、L、D 共用 C 的前提是三者时频关系经过验证。若帧时钟与载波不同步，需分开建模。无法分离星上振荡器与波束硬件时，只发布可辨识的等效量。
- 仅在两站看到同一个发射事件、同一修正状态且时标匹配时，共模项才会在差分中抵消。若站间距 10 km、斜距 1,000 km，视线差量级可达 0.01，1 m 横向轨道偏差便可能留下约 1 cm 差分残差。方向、基线和卫星高度都会改变结果。
- 1 cm 单程光程约合 33.36 ps。这个换算用于分析未消除的相对时延。公用钟差可估计或差分抵消，接收机绝对授时无需一律好于 33 ps。整数纳秒时间标签本身也不能表达亚纳秒残差。
- [现有网络模型](network-pnt.md)每历元求 3S + K + M − 1 个量，其中 S 为卫星数，K 为星与波束组合数，M 为参考站数。一个钟基准只消掉一个自由度。参考钟断开、共享波束不足或几何病态时应报不可解。

### 建议优先做的四个对照实验

1. **辨星与波束配对**。冻结输入散列、天线位置、频率和时标。先比较按卫星编号配对、按信道配对、按频偏跳变和漂移同步簇配对。用不同波束及故意错开一帧做负对照。划分训练、标定和测试时按日期、站点及卫星过境切分，同段 IQ 的重叠窗不能跨集合。
2. **轨道与等效钟差分离**。从 TLE 开环、单历元网络解依次加入跨历元位置速度动力学、时钟过程与换束断点。用多个已知站联合求解，检查白化雅可比秩、弱方向、参考钟连通和改正龄期。以未参与拟合的轨道、时钟产品分别报告径向、切向、法向和时间误差，另测预测 1、10、60 s 后的误差。
3. **轨道协方差投影**。对同一批观测比较固定权、仰角权、分波束权和 OUCA。令 Σ 为轨道位置速度与相关钟参数的协方差，J 为观测对这些参数的导数，A 为差分矩阵。对已经独立估计的改正量，可用 R = A(R₀ + JΣJᵀ)Aᵀ。保留相位与多普勒、共用参考星和同星多站之间的相关项。若已把这些误差作为状态联合估计，则按联合信息矩阵消元，避免重复加权。时间相关项也不能当作独立白噪声重复计数。
4. **留出站验收**。冻结算法和所有坐标估计后才打开独立测量的测试天线相位中心真值。主指标沿用[精度研究](precision.md)中“全部尝试至少 95% 的三维误差 ≤ 0.010 m”，无解计失败。另报全程可用率、水平和垂向、三维 RMS 与 P95、最大误差、首次收敛、周跳恢复、误固定和告警。按独立站日或过境成组给出不确定区间，禁止将同一次过境的密集采样当成独立试验。真值不确定度足以影响判定时，结果标为未决。

## 数据和复现边界

| 数据或工具 | 当前能验证什么 | 不能据此判定什么 |
|---|---|---|
| [Misko 算法索引](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/algorithms.md) · [本地结果](misko.md) | 保持同一关联和样本做成对比较。两次五分钟固定高度水平误差 1,398 m 和 5,646 m | 原始关联算法独立准确率、垂向精度、盲测厘米达标 |
| [StarLoc 论文](https://arxiv.org/abs/2604.21147) · [实测](starloc.md) | 11 段互不重叠，156,663 个时间点，同一时刻至多 3 个卫星标签。固定 TLE 水平差中位数 3,554.84 m，增加沿轨调整后 8,792.16 m | 三阵元不等于三个独立站。补齐长录波可检验跟踪连续性，无法补出跨站同步。增加自由度还可能使坐标更差。 |
| [Qin 录波与广播状态](qin-timing.md) · [相关布局研究](https://doi.org/10.5281/zenodo.24422801) | 核实帧预测、时间跳变、广播状态重复性和留一内插 | 公布字段的相互一致性不足以证明绝对轨道和发射钟已标定。 |
| [Orbcomm 十天数据论文](https://doi.org/10.1016/j.dib.2026.113387) · [CORA 数据 DOI](https://doi.org/10.34810/DATA3383) · [数据说明](https://b2find.eudat.eu/dataset/837d970f-f38e-5b5a-86ce-55ff5d002a0e) | 可用于检验多普勒、TLE 龄期与跨日泛化。发布的关联用到接收机位置、测量时间和 TLE，应区分给定关联与盲关联 | 本次只核到数据说明，未回放。它不提供 Starlink 同步多站真值。 |
| [SOOPEX](https://github.com/h-shiono/soopex) · [LEO-SPINE](https://github.com/xyangll/LEOSPINE) · [时差与频差原型](https://github.com/przemyslawpiekarski/starlink-leo-pnt) | 代码说明。分别可参考多普勒数据交换、星座仿真和 TDOA/FDOA 求解。时差比较需同一发射事件，频差需处理本振和发射频率变化 | 尚未做跨实现数值验证。工具的功能清单不构成定位精度证据。 |
| [本项目 400 次网络仿真](network-pnt.md) | 14 个参考站、7 星、每星 2 束。1 mm 观测噪声组中三维 RMS 9.57 mm，P95 20.78 mm，75/100 达标。测试站一条观测增加 10 cm 偏差后变成 0/100 | 即使 RMS 低于 1 cm，达标比例仍不够。这组结果没有独立外场真值。 |

## 检索方法、覆盖和局限

截至 2026-12-19，这是范围综述。先用[程序内检索式](../scripts/leo_literature.py)生成候选，再按观测类型、是否实测、改正来源、指标对象以及与 LeoSOP 的关系重点核读。另从 ION、中文院校期刊、研究机构、数据仓库和代码项目补查，手工补查来源不并入以下批量计数。

| 来源 | 检索数 | 每次上限 | 原始返回 |
|---|---:|---:|---:|
| OpenAlex | 30 | 100 | 2,843 |
| Crossref | 21 | 100 | 2,100 |
| arXiv | 4 | 150 | 169 |
| 合计 | 55 | | 5,112 |

- 标题必须同时包含平台与导航相关线索。过滤超期、缺日期、已知撤稿和若干明显无关主题。以相同 DOI **或** 去标点和空格的规范化标题合并，保留检索编号与链接。生成 **903 条候选**，其中 **707 条带摘要**，196 条仅有题录。68 条保留多个链接。首条日期指合并组已收录的最早日期，精度可能只到年。
- 仅对题名和可用摘要进行规则标注，不批量发布摘要。标题主题可重叠，如多普勒 185 条、轨道 120 条、时间 106 条、相位 36 条。正文提到而标题没写的主题会漏检。标题与摘要共 91 条提及厘米，其中 46 条同时出现仿真线索，10 条同时出现实测线索。两组可能重叠，且均包括星上任务与背景陈述。这些计数不表示通过验证的数量。
- 目录字段 `queries` 对应程序内检索编号，`topics` 为标题主题，`mentions` 是题名或摘要中出现的方法或证据词，`-` 表示没有命中。方法词可能仅描述比较对象。仅保留题录和词项，无法据此判定论文质量。上文按资料可获得程度选读，**没有逐篇通读 903 篇全文**。
- 数据库排序和收录会变化。本次按返回上限取首批，未遍历所有分页。中英文检索对其他语言及早期文献覆盖较弱。中文检索词未在最终自动目录中留下中文题名，故上表另附中文原文。题名相同可能误合并，题名改变且无相同 DOI 可能重复。未公开、机构内和无可访问摘要的结果仍有缺口。

从项目根目录运行，Python 3.10+，仅使用标准库。首条命令只补齐缺失响应，默认输出至 target 目录，不改动发布快照。换用全新缓存可重新联网检索，不能保证检索引擎给出相同排序。原始响应只存本地。

```sh
python scripts/leo_literature.py --fetch
python scripts/leo_literature.py
python scripts/test-leo-literature.py
```

在已发布目录中筛选提到载波相位和差分的题名，可直接使用以下命令。

```sh
python -c "import csv; rows=csv.DictReader(open('docs/leo-pnt-catalog.tsv', encoding='utf8'), delimiter='\t'); print(*[r['links'] for r in rows if {'phase','network'} <= set(r['topics'].split(','))], sep='\n')"
```
