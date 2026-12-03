# 文档索引

本目录收录 Power Design Toolkit **持续维护的工程文档**，说明当前功能、算法、模型边界、验证依据及使用方法。

## 快速入口

- [项目中文首页](../README.md)：功能总览、安装和启动方式。
- [离线手机版使用说明](../mobile/README.md)：Android/iPhone 工程范围、操作流程、保存与导出。
- [手机工程与构建](MOBILE_BUILD.md)：Android 构建、签名、权限及 iPhone 待完成步骤。
- [手机版验证记录](MOBILE_VALIDATION.md)：离线计算、浏览器检查与原生手机验证的实际范围。
- [桌面项目与手机 JSON 兼容](../mobile/COMPATIBILITY.md)：旧项目身份、数值类型和参数建议的兼容契约。
- [手机离线计算运行时](../mobile/RUNTIME.md)：依赖打包、Worker 协议、持久化和测试命令。

手机版的 Node/WASM 或浏览器测试通过，不等于 Android/iPhone 真机验证通过；安装包与签名状态以对应预发布说明为准。

## 文档组织

仓库曾在根目录积累版本快照、临时迁移说明、审计记录和补丁指引。这些材料有助于回顾某一版本，但不应混淆当前工程契约。现按以下用途组织：

- `README.md`：产品概览、快速开始和当前能力图谱。
- `CHANGELOG.md`：简明版本历史。
- `docs/`：当前工程架构、模型边界、验证、来源追踪、Agent 集成和部署。
- `reference_designs/`：可追溯工程算例与证据矩阵。
- `engineering_data/`：跨工作区的器件、材料、磁芯资料及数据质量目录。
- GitHub Issues / Pull Requests / Actions / Releases：开发历史、持续集成日志和二进制产物。
- `release_validation/`：作为回归证据维护的数值基线，不是叙述性文档。

## 持续维护的工程文档

| 文档 | 内容范围 |
| --- | --- |
| [独立同步 Buck（T22）](T22_SYNCHRONOUS_BUCK.md) | 正电流理想 CCM、上下管波形与应力、独立数据手册参数、损耗假设及旧 T01 兼容 |
| [四开关非反相 Buck-Boost（T23）](T23_FOUR_SWITCH_BUCK_BOOST.md) | 独立拓扑、工作模式、波形应力、器件参数和模型适用域 |
| [有源钳位反激（T24）](T24_ACTIVE_CLAMP_FLYBACK.md) | 独立拓扑、钳位与复位模型、器件应力、损耗和明确限制 |
| [工程能力扩展](engineering-expansion.md) | 磁件目录、测量验证与 AI 使用门槛，DAB 电压环与优化，PLL 对比，两电平/Vienna 应力、损耗及稳定性 |
| [DAB TPS 与三相 dq 约定](DAB_TPS_AND_THREE_PHASE_DQ.md) | DAB TPS 约定、两电平 dq 对象、周期波形与模型边界 |
| [多谐波准 PR 与磁件建模](MULTI_PR_AND_MAGNETICS.md) | 并联准 PR 的 1/3/5/7/9/11 次谐波、系数公式与 C99、利兹线优化及复阻抗拟合 |
| [数字控制架构](DIGITAL_CONTROL_ARCHITECTURE.md) | 精确 H(z)、混合域环路、采样/ADC、FM/PWM、时序和 C99 契约 |
| [LLC 模型层级](LLC_MODELING.md) | FHA、HB、开关时域及 shared-ngspice 模型层级和适用场景 |
| [PFC 工程工作区](PFC_ENGINEERING_WORKSPACE.md) | TTPL 从规格到硬件参数的计算、流程边界及 PFC V2 升级顺序 |
| [PFC 精确 H(z) 交接](PFC_EXACT_HZ_HANDOFF.md) | TTPL 电流/电压 H(z)、power_sim/C99 交接、实现语义及禁止二次离散化的契约 |
| [PFC shared-ngspice](PFC_SHARED_NGSPICE.md) | 完整开关 TTPL 联合仿真、精确 H(z) 的归属、事件/驱动语义和模型边界 |
| [FRA 环路设计器](FRA_LOOP_DESIGNER.md) | FRA 导入语义、控制器去嵌、稳定性指标、自动设计和模型辨识 |
| [ngspice 闭环架构](NGSPICE_CLOSED_LOOP.md) | 电路中间表示、批处理/共享库架构、精确数字控制执行和模型边界 |
| [工程验证政策](ENGINEERING_VALIDATION.md) | 证据层级，以及软件回归能证明和不能证明的事项 |
| [项目来源契约](PROJECT_PROVENANCE.md) | 通用项目 JSON 的来源/证据结构与可证伪规则 |
| [工程数据政策](ENGINEERING_DATA.md) | 器件、磁芯、材料数据库的来源与发布政策 |
| [Agent / MCP 接口](AGENT_MCP.md) | MCP v2 Agent 接口及确定性计算核心的职责边界 |
| [Web 部署](WEB_DEPLOYMENT.md) | FastAPI/Web 架构、本地运行和部署 |
| [桌面版发布流程](RELEASE.md) | 桌面版本更新、标签、CI 打包与 GitHub Release 发布流程；手机预发布范围以手机文档和对应 Release 为准 |
| [参考设计](../reference_designs/README.md) | 参考设计的证据契约与当前算例 |
| [变更记录](../CHANGELOG.md) | 当前简明版本历史 |

## 兼容文档

少量历史路径仍保留为简短跳转文件，因为 V9.2.2 应用内 Help/F1 系统仍引用它们。这些文件**不是独立的权威来源**。新增文档应直接链接到 `docs/` 下对应文件。

未来界面更新完成帮助链接迁移后，再移除这些兼容路径。

## 文档收录原则

持续维护的文档应回答至少一个问题：

1. 当前产品能够做什么？
2. 当前工程算法如何实现？
3. 有哪些假设和模型边界？
4. 当前功能如何安装、验证或部署？
5. 哪些可追溯证据能够支持或推翻一个工程结论？

单次版本调试日志、临时补丁、wheel 文件和 CI 结果快照不应混入源码文档目录。
