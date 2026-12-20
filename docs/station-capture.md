# 多站同步接入与逐波束相位标定

当前采集程序支持[独立复位与起锁连续性检查](reset.md)和[跨站共同波形检查](field-waveform.md)。实测组合时使用 `--require-common-waveform` 强制检查逐站 IQ 和单独登记的发射事件。

> 以下为 v0.1.59 的历史实验和旧格式。自 v0.1.64 起，旧格式缺少换线与温度证据，只能使用浮点解。现行固定条件还包括[共源分路、换线与温漂标定](split-reference.md)、[最终输出检查](output-phase.md)和[独立起锁计数](startup-phase.md)。自 v0.1.70 起，还须提供[成对起锁的整周基准和控制器回执](phase-origin.md)，该页含完整采集示例。

这是接收机观测量接口。当前没有接入实体 Starlink 多站阵列。采集程序不从 IQ 猜测卫星、波束、硬件时间或参考相位。接收机或解调器必须能独立给出这些量。

## 实验布置

1. 每站记录天线、线缆、分配器、本振、下变频器和采样器的组合编号 `chain`。变更任一项、重调谐、失锁或重新上电都要重新标定并另起一段。每站记录外部频标锁定和 PPS 锁定，校正天线至时间戳的群延迟。用公共脉冲实测跨站定时误差，给出保守上界。程序只检查声明的上界，不能证明硬件真的同步。
2. 为基站和测试站每个卫星与波束建立已知相位、已知整周起点的参考通道。参考应经过被检链路，覆盖波束相关的处理延迟。用独立参考源或分路比对，记录带整周的观测值和参考值。禁止从待解双差、候选整数或测试站真值生成参考。只能测到模一周相位时保留浮点解。
3. 提前登记 `schedule_gps_ns`、站点和接收链、时间误差预算与初轨。时标全部为 GPS 纪元以来的整数纳秒。短弧最长 300 秒。跨站时间上界要计入误差预算，例如两站各 100 ns、相对速度上界 8 km/s 时，仅相对时差一项就可能引入 1.6 mm 的距离差。示例门限不代表仪器精度。
4. 每个通道在弧段前后各 600 秒内至少测四次，且在每个观测历元同步监测。记录站点真值的来源、参考框架、历元和天线参考点。测试站坐标单独保管，解算后再评分。

## 数据与复现

接收端每行输入一个 JSON 包。下例只展示一个通道，完整网络还需满足[短弧解算要求](network-arc.md)。`observations` 使用原有观测行格式，去掉站名和时间。相位行的 `phase.chain` 与包中编号一致。

```json
{"station":"R0","chain":"R0-rx","pps_locked":true,"frequency_locked":true,"pps_gps_ns":1400000001000000000,"sample_since_pps":0,"sample_rate_hz":2000000,"time_bound_ns":50,"observations":[{"satellite":"1","beam":"0","corrected_range_m":800000.0,"sigma_m":0.01,"phase":{"chain":"R0-rx","arc":"lock1","wavelength_m":0.02647,"cycles":30222900.4,"sigma_m":0.002}}],"phase_monitor":[{"satellite":"1","beam":"0","observed_cycles":2.02,"reference_cycles":2.0}]}
```

每站独立运行第一条命令。日志采用独占创建，末尾写入包数和 SHA-256 以检测截断及意外改动。散列不认证来源。亚纳秒非整数时间需先在接收端重采样。程序不按主机到达时间拼接，不内插丢失的站或历元。

```sh
python scripts/station_capture.py --station R0 --max-time-bound-ns 100 --out R0.ndjson < receiver.ndjson
python scripts/station_capture.py --plan plan.json --out observations.json
python scripts/network_arc.py --observations observations.json --fix --truth truth.json
python scripts/test-station-capture.py
python scripts/carrier_study.py --trials 100
```

汇集文件 `plan.json` 的 `captures` 是站名至相对日志路径的映射。顶层还需填写 `references`、`anchor`、`test_station`、`orbit0`、`orbit_gps_ns`、`schedule_gps_ns` 和 `max_time_bound_ns`。可选 `carrier` 沿用[双差配置](network-carrier.md)，并增加 `evidence` 数组。每项包含 `station, satellite, beam, chain, wavelength_m, unwrapped, reference_sigma_cycles, measurements`。每个采集前后样本包含 `gps_ns, observed_cycles, reference_cycles`。采集中样本只能由站点包提供。可运行的构造示例见[全链路回放](../scripts/test-station-capture.py)。

通道偏差取采集前观测减参考的中位数。标准不确定度按参考误差与拟合样本最大偏离的平方和开根号，作为整段相关误差传播。后测与弧内监测只负责拒绝，不改变估计值。任一偏离超过 0.05 周、静态表冲突、缺证、接收链不符都会禁止固定。门限属于研究参数，尚未做现场完整性认证。无证据时即使设置 `integer_calibrated=true` 也不能固定。

## 配对故障注入

[完整统计](carrier-study59.json)覆盖十组各 100 次，使用相同种子及码观测。0.90 周偏差施加在一个测试通道，不改变整数真值。

| 情况 | 获准固定 | 其中错固定 |
|---|---:|---:|
| 静态表遗漏偏差，外部参考测到偏差 | 0 | 0 |
| 已正确标定持续偏差 | 98 | 0 |
| 仅采集中有偏差，监测到异常 | 0 | 0 |
| 缺少弧内监测 | 0 | 0 |
| 偏差绕过参考监测路径 | 95 | 95 |

最后一组中仍有 72 次位置误差在 1 cm 以内。单看定位误差会漏掉错误整数。现场验收必须用真实链路注入已知延迟，检验监测覆盖范围，并同时报告拒绝率、整数错误率与独立位置误差。所有结果仅为合成对照。
