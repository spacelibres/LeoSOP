# 在冻结参考前核对载波整周计数

[接收机输出检查](output-phase.md) · [实现](../scripts/startup_phase.py) · [仿真结果](startup-study.json) · [采集计划](../scripts/station_capture.py)

如果设备偏差在第一条历史记录之前就已存在，当前值与冻结均值相减会消除这项偏差。v0.1.66 的 100 个配对样本中，有 93 次固定了错误的整数。v0.1.67 增加两项独立于定位拟合的否决条件，专门检验初始参考。真实性和硬件独立性仍需实机验证。

[v0.1.70 的整周起点约束](phase-origin.md)补充了下述检查。历史试验的回放请使用 v0.1.67 标签。

## 采集约定

- 在主机导出相位之前，分别锁存主机和旁路接收机的有符号整周数与相干复相量。计数起点、符号、延迟改正和时间对齐必须与各自的未取模输出一致。要求自起锁以来连续跟踪，失锁、切换波束或更换链路后重新建立参考。仅有复数录波无法还原未知起始整周数。
- `plan.counter_files` 按基准站和测试站分别指定 `path` 与 `sha256`，相对路径以计划所在目录为准。每个 JSON 文件为数组。每条记录沿用 `output_history` 的站、星、波束、两条接收链、两个锁定弧及波长，另含独立的 `recorder_id`、`continuous_from_lock=true` 和 `samples`。每个样本含与历史逐条一致的整数 `gps_ns`，以及 `dut`、`witness` 两个读数，各含整数 `turns`、归一化 `i`、`q` 与 `locked=true`。至少 30 条。
- 采集程序检验文件摘要并保留在 `counter_sha256`，将读数合并为 `carrier.startup_counters`。摘要不匹配时停止组装。旧计划缺少计数文件时仍可求浮点解。新检查只否决固定，不修改轨道、钟差、浮点解或候选整数。可从 `carrier.startup_checks` 和 `carrier.calibration_issue` 检查原因。不同标识和文件摘要只能检查一致性，不能证明物理独立。

## 计算和假设

1. 由 `turns + atan2(q, i)/(2π)` 恢复相位。两台接收机各自计算导出值减锁存值，保留完整周数。逐样本绝对差上限 0.55 周，均值绝对值上限取 0.20 周和 `0.05 + 4s/√n` 中的较小值，s 为样本标准差。参考星也做同样检查。
2. 对锁存读数应用逐波束偏差和温度改正，作接收机间、卫星间双差。设双差均值为 m，检查 `|m − round(m)| + 3σ ≤ 0.075` 周。σ 由样本均值标准误与两星标定不确定度平方和开根号得到。标定误差不随样本数缩小。此项以标定后的双差应接近整数为假设。时间相关噪声、链间相关及未标定的硬件偏差可能使判断失效。门限为研究设置，未经完整性认证。

## 配对试验

14 组各 100 次，种子 0 至 99。沿用同样的天空、真实模拟整数及接收机噪声，用独立随机流在相同振荡器状态下生成锁存读数。主机、旁路和锁存噪声标准差分别为 2、0.2、0.2 mm。仅评分时使用真值。下表保留全部尝试，厘米列包含浮点解。

| 注入条件 | 新检查否决 | 固定 | 与原始整数真值不符 | 三维误差 ≤ 1 cm |
|---|---:|---:|---:|---:|
| 正确标定 | 0 | 96 | 0 | 78 |
| 锁存之后，参考和观测同时偏移 0.90 周 | 98 | 0 | 0 | 49 |
| 同位置偏移 1 周 | 98 | 0 | 0 | 49 |
| 锁存和导出一起偏移 0.90 周 | 98 | 0 | 0 | 49 |
| 锁存和导出一起偏移 1 周 | 0 | 96 | 96 | 78 |
| 缺少锁存记录 | 98 | 0 | 0 | 49 |

新检查否决数按实际触发的检查计，另外两次先被既有检查拦截。所有注入均为仿真。完整一周的共同偏移与更换未知整数基准在这些观测中等价。此时原始整数标签改变，坐标误差仍可很小，不能把整数标签错误等同于位置超限。现场未验证独立起锁计数、接线和参考路径时应保持 `integer_calibrated=false`。

## 复现

```sh
python scripts/test-startup-phase.py
python scripts/split_study.py --trials 100
python scripts/split_study.py --sample target/start-demo
python scripts/station_capture.py --plan target/start-demo/plan.json --out target/start-demo/input.json
python scripts/network_arc.py --observations target/start-demo/input.json --truth target/start-demo/truth.json --fix
```
