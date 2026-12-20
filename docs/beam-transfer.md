# 从星载接收钟到逐波束帧钟的独立测量

[解算器](../scripts/network_arc.py) · [仪器观测](../scripts/beam_transfer.py) · [试验生成](../scripts/transfer_study.py) · [100 个种子的结果](transfer-study.json)

**本节数据为仿真和软件回放。尚未取得真实的星地同步钟差测量。** [Qin 等的下行授时研究](https://arxiv.org/abs/2501.05302)讨论了时钟级联和逐波束帧时标。星载 GPS 接收机的钟差、波束帧的发射时间偏差、射频载波相位需要分别建模。不能从接收钟单独推定任一波束的发射时标。STARLINK-30178 的 GPS 文件缺少同步比较仪记录，故未直接用来约束 Ku 下行。

## 物理量与观测

约定正号代表本地时钟超前。以同一物理发射事件为准，记录 R 为星载接收钟减基准站时标，D 为帧钟减星载接收钟，B 为独立标定的比较仪读数偏差。已把电缆、触发和天线参考面延迟折算至同一事件。帧钟等效距离为 c × (R + D − B) × 10⁻¹² 米。地面码观测对该项取负号。绝对授时必须另有可追溯基准。没有加入载波整周的伪约束。

采集计划以 `clock_transfer_file` 的 `path`、`sha256` 锁定独立文件。文件给出 `source_id`、`comparator_id`、`anchor`、`time_scale` 为 GPS、`observable` 为 frame_clock、`samples` 和 `joint_covariance_ps2`。单项示例如下。

```json
{"satellite":"0","beam":"1","tx_gps_ns":1400000001000000000,"burst_id":"sim-1","receiver_minus_anchor_ps":20140,"frame_minus_receiver_ps":-3010,"comparator_bias_ps":1200}
```

每个受约束的波束至少需要两个不同发射历元。仅适用于经检查无跳变、可用常数及一次漂移描述的短弧，发生帧调整需另分弧。N 条记录对应 2N × 2N 联合协方差，按 R、D−B 交错排列，允许同时刻的多个波束共享接收机误差及跨时刻标定偏差。先按相加关系投影再白化。径向来源与授时来源之间假定独立，禁止复用同一个来源标识。若实际同源或共用参考，不能套用此处的独立模型。

采集链路要求独立的发射事件目录包含 `tx_gps_ns`，按发射事件、卫星、波束和发射时间逐项关联，并检查各站实测 IQ 窗口与 0 至 50 ms 传播区间有交集。同时核对 PPS 计数、波形匹配及设备身份。文件校验与粗时间窗无法证明硬件独立性或皮秒精度。

## 先核查再更新

先用地面多站数据和可选外部半径估计轨道、波束钟和站钟。将该独立解投影到比较仪时刻，以完整预测协方差和仪器噪声之和白化新息。总显著性 0.001 均分给全局卡方和方向检验，后者按同星共模、逐波束模式数做 Bonferroni 校正。超限时整弧拒绝，避免新观测融入状态后掩盖误差。通过时才联合重估。输出包含每波束的径向轨道与钟差相关系数。启用 `--integrity` 时，传播持续帧钟偏差对待测站位置的影响。

## 配对试验

14 个参考站、1 个待测站、7 星各 2 波束、5 历元。码噪声 10 mm，未使用载波固定。接收钟的逐历元与持续误差分别为 12 ps、15 ps，逐波束持续标定与白噪声分别为 8 ps、10 ps。属于假设的高精度仪器。独立半径误差由逐星公共 8 mm 和逐点 6 mm 分量组成。每个场景均为同一组 100 个种子。

| 场景 | 不一致拒绝 | 有解 | 位置 ≤ 1 cm | 三维位置 RMS mm | 轨道 RMS mm | 帧钟 RMS mm |
|---|---:|---:|---:|---:|---:|---:|
| 地面解 | 0 | 100 | 16 | 32.01 | 279.36 | 248.29 |
| 加时标传递 | 0 | 100 | 21 | 28.93 | 103.66 | 5.43 |
| 加时标传递及半径 | 0 | 100 | 20 | 28.70 | 23.10 | 5.08 |
| 仅一个波束偏 10 cm | 100 | 0 | 0 | — | — | — |
| 同星两波束共同偏 10 cm | 1 | 99 | 23 | 28.44 | 113.15 | 38.03 |
| 同一共模错误并加独立半径 | 95 | 5 | 1 | 29.00 | 71.36 | 35.76 |

RMS 仅对有解者统计，不能比较故障组被不同门限筛选后的 RMS 来认定安全性。半径帮助发现了大部分共模错误，但漏检的 5 组里仍有 4 组位置超限。无故障时，轨道和帧钟改善未按相同比例转化为位置增益。

## 复算与设备回放

```sh
python scripts/transfer_study.py --trials 100 --out target/transfer.json
python scripts/test-beam-transfer.py
python scripts/waveform_sample.py target/transfer-demo --with-transfer
python scripts/station_capture.py --plan target/transfer-demo/wave-plan.json --require-common-waveform --require-pps-log --out target/transfer-demo/captured.json
python scripts/network_arc.py --observations target/transfer-demo/captured.json --fix --integrity --truth target/transfer-demo/truth.json
```

使用空目录生成一次独立的模拟回放，含 15 站、70 个发射事件、525 段 IQ、455 次波形比对及 14 路复位检查。该样本使用仿真载波数据，三维误差 0.96 mm，位置风险筛查包络 62.07 mm，绝对整周和位置均未通过可信筛查。不能作为实体接收机验收结果。
