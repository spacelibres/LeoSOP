# Swarm 双程激光测距与独立站留出

[原始来源与摘要](swarm-sources.json) · [数据读取](../scripts/swarm_data.py) · [轨道估计](../scripts/swarm_slr.py) · [全部残差与分组](swarm-study.json)

**真实低轨激光测距对照。** 测距卫星为 Swarm A 和 C，未使用 Starlink 信号。目标是检验无需卫星发射钟的独立物理观测能否改进轨道预测。误差量为测站到反射器的等效单程斜距残差。不能把该量当成三维轨道差、接收机坐标差或波束相位。

## 资料与范围

从德国 DGFI-TUM 的 EUROLAS 数据中心 [Swarm A](https://edc.dgfi.tum.de/en/satellites/swarma/npt2/) 和 [Swarm C](https://edc.dgfi.tum.de/en/satellites/swarmc/npt2/) 近期记录选择 2026 年 10 月 6 至 7 日两星可查的有效记录，以及 10 月 26、27 日和 12 月 12 日欧洲站有交叠的部分过境。该集合为便利样本。感谢 ILRS、各测距站及 EDC 提供数据。逐条链接见清单，摘要针对网页中 CRDv2 数据块逐行压缩空白后的 ASCII。站坐标采用 [SLRF2020](https://ilrs.gsfc.nasa.gov/network/site_information/index.html) 的 2026-02-05 解，逐项匹配系统、占用号、活动解，并从 2015.0 按速度外推。共 14 站、38 份日志、451 个正常点、22 条短弧。9 条弧含多站，允许异步观测。单站双波长仍算一个测站。

[SatChecker](https://satchecker.readthedocs.io/en/latest/tools_data_access.html) 提供相邻 TLE。以较早历元的元素通过 SGP4 初始化，旋转至地固系，UTC 近似 UT1，未计极移。元素入库时间可能晚于过境。只做事后对照，未证明实时可用性。每星按 UTC 小时取初轨，跨越 600 秒的记录另起弧段。

## 量测与估计

[CRD 2.01](https://ilrs.dgfi.tum.de/docs/2022/crd_v2.01e3.pdf) 的事件 2 表示地面发射时刻。要求双程飞行时间，已施加系统延迟改正，未施加质心及大气改正。分别迭代上行与下行光行时，在每一段使用对应时刻的测站旋转位置。预测函数不输入实测飞行时间。实测值为 c 乘双程飞行时间的一半。采用 [ILRS 中期质心及反射器参数](https://ilrs.gsfc.nasa.gov/missions/satellite_missions/current_missions/swma_com.html)，假定沿迹、负轨道法向、天底构成星体轴。按测站气压线性插值，用 532 和 1064 nm 对应的近似干延迟系数 2.416 和 2.305 mm/hPa 及仰角正弦映射。未建模实测姿态、反射器入射角、潮汐位移、站时偏、完整光学折射、相对论或大气阻力。[Swarm 测距系统误差研究](https://doi.org/10.1007/s10291-022-01289-1)讨论了这些观测的系统偏差。附带的指向记录尚未作为独立测角介入。

使用 EGM2008 70 阶传播。先验位置和速度标准差分别设为每轴 1 km、1 m/s，斜距工程权重为 0.30 m。权重不代表仪器认证精度。非线性最小二乘估计六维初值，至少八个正常点用于训练。每个留出方案均从同一未修正初值重算。全程没有将斜距当作地心半径。

## 独立检验

| 方案 | 有解 / 尝试 | 留出点 | 改善组数 | 初始 RMS m | 修正后 RMS m | 修正后绝对值中位数 m | P95 m |
|---|---:|---:|---:|---:|---:|---:|---:|
| 按时间跨度保留最后 30% | 16/22 | 157 | 16 | 354.58 | 3.03 | 0.241 | 6.32 |
| 逐站留出该站全部波长 | 20/22 | 240 | 19 | 325.12 | 85.28 | 13.426 | 248.07 |

八次无解均因训练点不足，误差按有解的留出点汇总。两种留出样本重叠，不能合并计数。短弧、相似视线与站点系统误差会限制轨道可辨识性。单站预测的改善不能证明跨站轨道或定位达到厘米级。

```sh
python scripts/swarm_slr.py --fetch --out target/swarm.json
python scripts/test-swarm-slr.py
```

需要 NumPy、SciPy、sgp4、requests、satkit 0.25.0。来源内容变化时使用本地校验通过的原件，不能静默替换。
