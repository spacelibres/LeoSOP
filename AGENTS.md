# LeoSOP 项目约定

## 语言与工作边界

- Rust 是唯一的核心实现语言。定位、信号处理、轨道和钟差、坐标与高程、数据导入、数值实验、指标与验证、命令行工具、MCP 服务和新增自动化均用 Rust。优先复用现有 Cargo 包和模块。
- 算法放入 src 下的领域模块。CLI、MCP 和 WASM 适配层只转换参数、限制工作量、调用同一实现和序列化结果。MCP 用原生 Rust stdio，禁止调用外部脚本、解释器或任意命令处理计算。
- 浏览器按需使用 HTML、CSS 和 JavaScript 实现界面、输入、网络请求、存储、WASM 调用、绘制与交互。网页不得另写定位、轨道传播、坐标变换或统计求解器。浏览器集成测试允许使用现有 Playwright 路径。
- 不新建 Python、Node、Shell、PowerShell 等计算或服务实现。tests/legacy-scripts.txt 只记录已有的研究复现、构建与部署文件。保留独立对照和历史证据。功能变更时将对应逻辑迁到 Rust，验证等价后缩减清单，不扩大清单。配置、说明文档和原始数据不属于编程语言实现。
- 网站视觉遵循 spacelibre VI 的正式 SVG、主题色、连续轨道构图和字体规范。保持单色标志单一墨色。

## 统一接口与验证

- 新增或变更算法时，同步维护 docs/algorithms.json 的 Rust 文件、论文或标准、对照项目、假设、定理和未证范围。用 Mathlib4 证明与算法直接相关的数学性质，补充调用实际 Rust 实现的数值对照。新增模块不得漏登。没有完整证明时明确标注部分覆盖，禁止把局部恒等式当成实现等价或现场精度认证。
- Lean 仅限 formal/ 的证明和 Lake 配置。验证入口用 Rust 的 `cargo run --locked --no-default-features --example verify_math`，不得引入占位证明或附加公理。按 docs/verification.md 复现，保持 MCP 和 WASM 不依赖 Lean 运行时。
- 适合程序调用的能力应通过 Rust MCP 开放，并维护 .agents/skills/leosop/SKILL.md 和 docs/mcp.md 中的输入、单位、来源和限制。
- 合成试验、历史 TLE 演示与实测数据须分开报告。厘米级现场结论需要独立坐标真值、同步观测和完整失败统计。
- 运行对应的 Rust 测试、MCP stdio 集成测试、WASM 构建和受影响的浏览器回归。检查 Cargo.lock、功能隔离和版本化资源引用。
- 每完成一项通过验证的小改动，最小版本号加一，更新 CHANGELOG 和网页资源版本。遵循 scripts/release.sh 的现有流程提交并推送 GitHub，核对远端 main 和版本标签。
