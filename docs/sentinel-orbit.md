# 短弧重力模型与真实低轨轨道对照

[模型代码](../scripts/arc_orbit.py) · [复现实验](../scripts/sentinel_orbit.py) · [逐弧误差](sentinel-study.json) · [输入清单与 SHA-256](sentinel-sources.json)

## 模型与使用

在 [network_arc](network-arc.md) 单弧对象或[多站采集计划](station-capture.md)顶层指定 `"gravity_model":"egm2008_70"`。默认仍为 `j2`，以便复现早期结果。选择高阶模型时必须安装对应依赖，缺失或拼写错误会中止计算。结果记录所用模型。

重力场在地固坐标系中计算。设 R 将地固坐标旋转至本弧惯性坐标，惯性位置为 p。先对 Rᵀp 求 EGM2008 的 70 阶 70 次加速度 g 和梯度 H，再将 Rg 和 RHRᵀ 用于积分和变分方程。信号传播时间迭代和距离率偏导使用相同模型。另用旋转地固系 RK45 模拟数据，与惯性系 DOP853 求解交叉检查。二者共用同一套重力系数。

## 轨道产品留出实验

使用 [Copernicus Sentinel-1 轨道镜像](https://registry.opendata.aws/s1-orbits/)中 Sentinel-1A 的三份快速产品和一份后处理精密产品，日期为 2026-06-19 UTC。每个快速产品从第一个状态起每隔 600 秒取一次位置和速度，每次传播 300 秒。共 60 段互不重叠的预测，两个模型共用初值，途中不重置、不估参。所有预测完成后才解析精密轨道状态。检查任务、时间系统、坐标框架、单位、质量标识和 10 秒连续采样。按位置和速度做三次 Hermite 插值，禁止外推。隔点留出后以 20 秒采样预测中间节点，最大三维误差 4.21 mm，该检查不能给出产品的绝对精度。

| 预测时长 | J2 三维 RMS | EGM2008 三维 RMS | EGM2008 三维 P95 |
|---:|---:|---:|---:|
| 0 s | 0.02461 m | 0.02461 m | 0.03864 m |
| 30 s | 0.07184 m | 0.02486 m | 0.03986 m |
| 60 s | 0.27232 m | 0.02569 m | 0.04139 m |
| 120 s | 1.08270 m | 0.03241 m | 0.04884 m |
| 300 s | 6.55138 m | 0.11927 m | 0.15652 m |

起始差异保留在总误差中。快速与精密产品可能共享底层定轨观测，后者是独立留出的比较产品，没有独立传感器真值。此对照不测量接收机位置、波束钟差或 Starlink 定轨能力。模型采用常速地球自转，尚未纳入逐历元极移、阻力、姿态、辐射压、日月引力及机动。不能直接外推到有推力的卫星或长弧段。

## 复现

```sh
python -m pip install numpy scipy requests satkit==0.25.0
python scripts/test-orbit-control.py
python scripts/sentinel_orbit.py --fetch --out result.json
python scripts/sentinel_orbit.py --fetch --archived-seeds --out replay.json
```

首个实验从原始快速产品重新提取并核对[60 个初始状态](sentinel-seeds.json)。镜像采用滚动保留策略，如果快速产品过期，第二条实验命令只需精密产品和归档初值。初值各行按 UTC 当日秒、地固 XYZ 米、地固速度 XYZ 米每秒排列。请求过的原始产品存放在 `data/field/controls/sentinel`。若产品内容被替换，程序会拒绝读取。

Contains modified Copernicus Sentinel data (2026). Orbit products provided by the Copernicus POD Service.
