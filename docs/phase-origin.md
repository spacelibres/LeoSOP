# 成对起锁的整周基准与设备偏差

[控制器回执检查](../scripts/phase_origin.py) · [配对仿真](origin-study.json) · [原有整周锁存检查](startup-phase.md) · [GPS 零基线敏感性](startup-grid.md)

## 可识别的量

在单一波长的双差观测中，给某一通道整个连续弧加一个整数，同时给该弧的未知整数加相同的量，残差不变。仅从这些相位记录不能区分这两种解释。频率、卫星几何和比值检验都无法单独恢复起始整数标签。背景可参见 [MIT 载波观测方程](https://geoweb.mit.edu/gg/docs/latest/intro/gnss/obs.html)和[共天线接收机双差实验](https://pmc.ncbi.nlm.nih.gov/articles/PMC7412238/)。

本项目提出一个需实机验证的采集约定。在同站共天线下，让主机和旁路跟踪器对同一时刻、同一波束、同一载波的相位建立共同的整周起点。接收机对任意一个卫星通道的相对整周数由控制器预先指定。每站按卫星和波束字符串字典序排列，从第一条开始交替指定 +1、−1 周。该序列是人工测试约定，目的是让错接和符号翻转可检测。它没有给出两站间的未知整数。

接收链需实际支持共同相位原点和预置计数。共用 PPS 或频率源本身不能建立该关系。无法控制内部计数器、延迟未校准、不能独立确认同一波前时，保持 `integer_calibrated=false`。不得把两路观测的均值四舍五入后作为指令或回执。

设同站校准后两接收机的差为 d，预置值为 u，卫星及参考星下标为 s、p。冻结期逐时刻计算 d，再构造

```
r = mean(d_s − d_p) − (u_s − u_p)
```

保留完整周数，要求 `|r| + 3σ ≤ 0.075` 周。σ 沿用起锁锁存检查的统计量和两星系统误差项。门限沿用上轮研究设置。同一站的任意公共整周原点在星间相减时消去。此项只否决固定，不调整卫星轨道、波束钟差、用户坐标或浮点估计。缺证或异常时仍可返回浮点解。报告保存在 `carrier.origin_checks` 和 `carrier.calibration_issue`。

## 采集

- 控制器在首个起锁样本之前下发命令。在第一条锁存记录的同一 GPS 纳秒，由硬件确认成对预置。每条回执包括 `station`、`satellite`、`beam`、`chain`、`reference_chain`、`arc`、`reference_arc`、`wavelength_m`、`controller_id`、`command_gps_ns`、`gps_ns`、`relative_turns` 和 `paired_reset=true`。两站控制器分别独立编号，不能复用接收机、计数记录器、导频源和测温设备的标识。
- 在计划的 `origin_files` 中按基准站与测试站分别指定 JSON 数组文件路径 `path` 以及摘要 `sha256`。原计数文件继续由 `counter_files` 指定。采集器禁止将回执内嵌在采集计划中，核验摘要后将 `origin_sha256` 和 `carrier.origin_receipts` 写入解算输入。文件和标识检查无法证明设备在物理上相互独立，现场需留存实际布线和硬件事件记录。
- 与旧版保持相同的接收机时标、相位改正及失锁要求。新增或移除通道时重新制定序列并重建参考。首条历史记录已被污染时，不能通过更改计划去迁就该记录。

## 配对试验

20 种情形各 100 次，种子 0 至 99。所有观测均为仿真。沿用 v0.1.67 的几何、主机原始整数、噪声及共源标定。改变的是旁路接收机初始化模型。每站的旁路整数等于同波前主机整数加该站未知公共整数，再减去预置值。控制器回执只含预定的相对值，求解器不读取主机整数真值。**本次引入了新的物理约束，不能在缺少该约束的旧录波上重建独立整周证据。**

| 每组 100 次 | 新检查否决 | 固定 | 与原整数标签不符 | 固定后误差大于 1 cm | 所有解中误差 ≤ 1 cm |
|---|---:|---:|---:|---:|---:|
| 正确标定 | 0 | 96 | 0 | 20 | 78 |
| 主接收机及其锁存同时偏移 +1、−1、+0.99、−0.99、+2 周，各组分别 | 98 | 0 | 0 | 0 | 49 |
| 缺少控制器回执 | 98 | 0 | 0 | 0 | 49 |
| 同一颗星在两台接收机和两套锁存上同时偏移 +1 周 | 0 | 96 | 96 | 20 | 78 |

前述 98 次计数只包含直接触发新检查的情况，另两次已被既有检查拦下。2,000 次尝试均获得解。主机与计数器一起偏移的情况比[上一轮](startup-study.json)增加了独立的初始条件。任一星在两台接收机同时偏移相同整数时，同站差不变，整周标签错误仍可通过。公共整数移位可以保持几何解不变。另一方面，正确标定组 96 次固定中仍有 20 次三维误差超过 1 cm。整数一致性与定位精度须分别评分。

## 复现

```sh
python scripts/test-phase-origin.py
python scripts/split_study.py --trials 100
python scripts/split_study.py --sample target/origin-demo
python scripts/station_capture.py --plan target/origin-demo/plan.json --out target/origin-demo/observations.json
python scripts/network_arc.py --observations target/origin-demo/observations.json --truth target/origin-demo/truth.json --fix
```
