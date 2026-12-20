# 独立授时记录与 StarLoc 星历核查

[时标检查](../scripts/pps_evidence.py) · [波形输入](field-waveform.md) · [整周复位](reset.md) · [星历查询结果](starloc-ephemeris.json)

## 实测可用性

按 StarLoc 每条轨迹的中间采样点换算 UTC 和儒略日，从同场 TLE 解析 NORAD 编号。逐条调用 [IAU CPS SatChecker](https://satchecker.readthedocs.io/en/latest/tools_data_access.html) 的单星星历接口。2024 年 11 场共 81 次查询，均返回有效的空 ZIP。另查同一编号 55467 在 2026-12-06 00:00 UTC 时的数据，返回 55467.csv。该对照只检验服务可返回记录，不能跨年传播代用。此结果限定于该接口、本次查询的时刻和数据版本，不能排除其他档案。无强制重查选项，复查服务可另建数据目录并提供原始 StarLoc 文件。

本轮未取得带独立授时、发射事件身份和外部坐标真值的跨站同波束录波。本机未发现可用的实体接收机。以下验证均为软件回放。

## 采集约定

在每台采样器上保留从开机起不回绕的连续硬件计数。观测包增加整数 `sample_counter`，逐波束 IQ 片段增加首样本的 `first_sample_counter`。两者必须等于对应整秒锁存值加秒内偏移。设备本振应分别受控，以独立的时间间隔计量设备测量本地 PPS 相对 GPS 时标的残差。先测链路延迟，使用改正后的偏差和包含残余校准误差的上界。

计划的 `pps_files` 以站名为键，值含相对路径 `path` 和内容摘要 `sha256`。每站单独记录 `station`、`chain`、`sample_rate_hz`、`oscillator_id`、`monitor_id`、`pulses`。逐秒行例如

```json
{"gps_ns":1400000001000000000,"counter":2000000,"locked":true,"offset_ns":-4,"uncertainty_ns":10,"wander_ns":5}
```

当前支持每秒整定采样数稳定的设备。严格检查连续脉冲、锁定状态、每秒样本增量、站间设备标识分离及时间覆盖。至少从首历元前一秒开始，覆盖起锁记录，持续至末历元后的整秒以及所有 IQ 结束。以各脉冲偏差绝对值、计量不确定度上界及秒内最大漂移界之和的最大值检查整弧最严时间预算。保守要求可能拒绝可用数据。缺证和不一致时严格组合失败。标识和摘要不能验证物理独立性，未接入计量仪器前不得把仿真日志用作硬件验收。

## 复现

模拟 15 站各 35 个连续秒脉冲，70 个发射事件共 525 段波形，验证计数与波形的关联后执行独立复位检查和相位解算。另测漏脉冲、失锁、共享时钟编号、计数错一、漂移超预算、首尾截断及文件替换。起锁偏差和共模故障试验见[复位实验](reset.md)。

```sh
python scripts/test-pps-evidence.py
python scripts/waveform_sample.py target/pps-demo
python scripts/station_capture.py --plan target/pps-demo/wave-plan.json --require-pps-log --require-common-waveform --out target/pps-demo/arc.json
python scripts/network_arc.py --observations target/pps-demo/arc.json --truth target/pps-demo/truth.json --fix
python scripts/starloc_ephemeris.py --out target/starloc-ephemeris.json
```
