# 从实测载频偏移到定位误差

2026-12-19 · LeoSOP v0.1.49 · [数据清单](misko-sources.json) · [机器可读结果](misko-results.json) · [重算代码](../scripts/misko.py)

**两次五分钟的实测回放都没有达到厘米级。** 使用上游的轨迹关联、普通 TLE 和固定零椭球高，独立计算的非线性水平误差分别为 1,398 米和 5,646 米。两段均缺少与波形对齐的精密轨道和发射时钟产品。前端身份关联沿用上游，因此这些数字只衡量给定关联下的静态水平定位。

## 下载了哪些文件

锁定 [leo-tracker-reduxredux 的算法索引](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/algorithms.md) 和 [旧版窄带报告](https://github.com/misko/leo-tracker/blob/98b8f87691040d9cdf35fae089f2ad76e137fc1b/reports/doppler_signal_strength_20260817/REPORT.md)。本次核验全部 65 个发布附件、390 个选定的主仓库文件及旧仓库 5 个文件，共 460 个文件、2,149,405,394 字节。发布附件使用公开 SHA-256，仓库文件使用固定提交下的 Git blob ID。清单按下载用途分组。

| 分组 | 文件数 | 字节 | 用途 |
|---|---:|---:|---|
| `misko-core` | 12 | 66,294,689 | 足够复现本页全部统计和拟合 |
| `misko-reports` | 386 | 177,910,332 | 数据集索引、复核表、证据与方法说明 |
| `misko-releases` | 62 | 1,905,200,373 | 除核心三份外的其他发布附件，包括拟合数组、仿真和程序包 |

仅从已校验的指定文件读取数据，不运行上游二进制或脚本。合成样本、重复折次、图表、模型参数和清单均不计入实测观测数。[FULLSAMP07 的 IQ 要求](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/tools/fullsample_benchmark/FULLSAMP07-IQ.md)涉及采集服务器上的原始文件。此次没有取得该服务器上的连续原始 IQ。没有将其标称体积计入下载量，也没有声称从原始波形重跑了 DS30 或 FS03。

## 两段 DS24 的独立重算

[冻结输入和实验设计](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_10_25_ds24_fast_identifiability/README.md)与[扩展批次](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_10_24_ds24_extension/README.md)提供了接收机观测、轨迹、候选目录和截止时间。用观测 ID 绑定接收机、通道、实际载频、时间与频偏。核验每个频偏修正都是 250 MHz / 1100 的整数倍，只采用上游 c0 兼容曲线。逐条检查 TLE 的历元和首次收集时间不晚于该扫描的截止时间，另核对目录索引与 NORAD 映射。轨迹与卫星的关联依赖同段数据，身份未经独立证明。

| 检查项 | DS24-0087 | DS24-0095 |
|---|---:|---:|
| 接收机 1 / 2 频偏数 | 2,667 / 1,734 | 2,327 / 1,723 |
| 参与拟合的实测点 / 频偏总数 | 2,957 / 4,401 | 2,262 / 4,050 |
| 轨迹 / 卫星标签 / 轨道目录条目 | 73 / 22 / 1,459 | 58 / 15 / 1,393 |
| 不同时间戳 / 同时最多标签 | 2,155 / 2 | 1,669 / 2 |
| 至少四个标签的整秒窗 / 总窗 | 157 / 300 | 54 / 300 |
| 同一时间戳至少四个标签 | 0 | 0 |

整秒窗从录制相对零点向下取整，跨接收机合并同星。窗口统计反映时间邻近程度，不能据此断定四星硬件同步。两次录制共 8,451 个不同观测 ID，实际拟合 5,219 个，未把其他试验的同源派生行再次加入。

### 建模与独立评分

以区域中心起算。SGP4 传播后用 GMST 转到旋转地球系，UTC 近似 UT1，忽略极移。计算静止接收机几何多普勒 `−f·(p−r)·v/(c·|p−r|)`。对每条轨迹减去残差均值以消去常量偏差。在统一的 100 Hz 名义尺度和每星 1 秒轨道时间偏移先验下比较三种模型。第一种固定轨道，第二种用 ±50 毫秒的差分导数作一次线性化，第三种在半秒间隔的三次 Hermite 轨道上联合求解经纬度和各星偏移。轨道时间偏移仅表示沿轨位置误差的近似，不能用作信号钟差。

在所有拟合完成后才读取[用户确认的站址](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_10_23_ds24_fast10m/evaluation_reference.json)，按半径 6,371,008.8 米的球面距离评分。先用[已发表的 DS24 端点](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_11_01_ds24_plus_error_comparison/README.md)交叉检查坐标和距离约定。上游 c0 使用不同模型，仅作背景参照。

| 模型 | 0087 水平误差 | 0095 水平误差 | 0087 / 0095 拟合残差 RMS |
|---|---:|---:|---:|
| 固定 TLE | 9,842.57 m | 4,191.27 m | 350.06 / 668.75 Hz |
| 线性化 | 2,696.64 m | 487.90 m | 69.37 / 56.88 Hz |
| 非线性 | 1,397.55 m | 5,646.18 m | 68.73 / 68.94 Hz |
| 上游 ALGO05 c0 | 1,500.15 m | 324.05 m | 未在本地重跑 |

逐星移除该标签在两台接收机的全部轨迹再拟合。非线性位置相对全量解的最大移动达到 1,890 米和 2,737 米。推断对个别关联很敏感，拟合残差减小也不能保证位置改善。删除试验衡量敏感性，不能当作独立定位重复。未按真值挑选每段最优模型。站址没有厘米级测量不确定度说明，两段结果也不能外推到全星座。

## 复算上游验证结果

- [双接收机留出实验](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_10_25_ds24_fast_identifiability/README.md)按 24 段、154 个卫星分组逐一核对五种方法的同一锚点、插值权重与不超过 2 秒的间隙。28,620 行只代表 5,724 个 RX1 锚点，共用 5,372 个 RX2 端点。根据已投影的留出差分复算，零预测、原方向、反极性、移位 75 秒和仅先验的 RMS 依次为 88.996、88.411、90.076、88.820、88.996 Hz。19/24 段的 RMS 降低。上游 13/24 是预测密度改善，采用不同指标。未重新拟合其协方差模型。
- [DS30 单核配对评测](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/ALGO08/v3/ds30-full-successor/README.md)每次录制按物理内容摘要唯一计数，并核对请求和实际输入摘要。ALGO08v3 与后继候选分别在 455 次中得到 425、439 个 fitted-c 解，成功解中位误差分别为 814、967 米。以全部尝试为分母，1 公里内分别为 266、229 次，双方都命中 175 次，单方命中 91、54 次。两者均无 1 厘米内记录。候选总耗时加速比 1.61，未达到上游 2 倍目标。初始 100 条和其余 355 条分开统计，未将早期子集再次累加。
- [FS03 帧计时](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/datasets/FS03/results/RESULTS.md)共 159 组、477 次，其中 241 次没有时钟，33 次数据不足。二次计时增加 11,158 个帧起点，98 次录制新增 84,616 个 X/Y 读数。同时更换相位读出后少了 1,072 个读数。帧数与读数不同，不能作为新增独立卫星数。
- [屋顶轨道对比](https://github.com/misko/leo-tracker-reduxredux/blob/9f8a082aa20fc2c5c88aea57646197c4ed8cca16/reports/2026_12_08_rooftop_xyz_tle/README.md)有 34/46 个标签能与之后收集的 TLE 比较。30 个更接近后续 TLE，中位三维差异从 6.597 km 降为 1.167 km。后续 TLE 只作回顾性比较，不能提供独立的精密轨道真值。
- 旧版窄带表有 4,751 份报告，4,749 个不同录制 ID。10,152 行候选轨迹对应 10,143 个事件 ID。复核双接收机有效、至少三个共识样本、有斜率估计且较弱通道最大相关裕量至少 0.10 的条件后，保留 5,787 行、5,779 个事件 ID，覆盖 2,834 个录制 ID。按原表行加权的匹配滤波信噪比代理中位数为 −13.278 dB。重名 ID 无法独立证明物理重复，保留原始行数和保守统计。

## 复现

在仓库根目录使用 Python 3.11 或更新版本。第一次只需要核心组。其余两组用于核查更完整的上游材料。

```sh
python -m pip install numpy scipy sgp4 requests
python scripts/fetch-field.py misko-core
python scripts/test-misko.py
python scripts/misko.py --output target/misko-results.json
python scripts/fetch-field.py misko-reports misko-releases
python scripts/fetch-field.py misko-core misko-reports misko-releases --verify-only
cargo run --release --locked -- data-audit
```

重算脚本离线验证核心文件后才读取，最后一条命令显示仓库中存档的统计。不同平台的浮点优化结果末位可能不同。完整观测、上游程序和接收站坐标保留在本地下载目录，Git 仅保存出处、校验清单、分析代码与汇总结果。
