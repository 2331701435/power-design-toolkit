# 中文文档索引


Windows 独立预发布的下载、源码绑定与真实 EXE 检查见 [本 fork 的 Windows 发布说明](FORK_WINDOWS_RELEASE.md)。

这里收录 Power Design Toolkit 当前维护的工程说明，帮助查找功能、模型边界、数据来源和可复现证据。本索引对应 `feat/topology-expansion` 源码分支，包含 T22/T23/T24；原 T01 和旧项目保持兼容。本次整理只更新中文入口，详细模型文档保留各自原语言。

[返回中文首页](../README.md) · [原英文 README（完整保留）](../README.en.md)

## 拓扑扩展：先读模型范围，再运行算例

| 文档 | 内容 |
| --- | --- |
| [T22：同步 Buck](T22_SYNCHRONOUS_BUCK.md) | 正电流 CCM、Q1/Q2 波形和周期 RMS、独立数据手册记录、温度电阻与开关能量边界；T01 二极管 Buck 不变 |
| [T23：四开关非反相 Buck-Boost](T23_FOUR_SWITCH_BUCK_BOOST.md) | 四支路及带符号电流、Buck/Boost/显式两状态调制、Vin=Vout 的策略、越界拒绝与损耗限制 |
| [T24：有源钳位反激](T24_ACTIVE_CLAMP_FLYBACK.md) | 互补初级谐振子模式、Llk/Cclamp、换流重叠、周期性与能量平衡；不宣称 ZVS/ZCS 或完整控制器 |
| [拓扑扩展审查与软件证据](TOPOLOGY_EXPANSION_REVIEW.md) | 独立验算、旧项目兼容、实际 CLI/GUI 保存重开和报告路径、既有 Windows 相关回归与未验证范围 |
| [功率级可复算输入](../examples/power_stage_design/README.md) | 原 T01 与 T22/T23/T24 项目、公开器件来源、合成测试输入及运行命令 |

这些是有明确工作域的计算模型。数据手册缺少的损耗项保持未知，已知项小计不等于效率或结温。软件 PASS、原生界面验证和硬件实测是不同证据；本分支没有新增经过资格验证的 Windows/macOS 安装包。

## 功率级、控制与各工作区

| 文档 | 内容 |
| --- | --- |
| [功率级功能矩阵](PSD_FEATURE_MATRIX.md) | 原有拓扑、模拟补偿器、计算器、参数建议和寄生参数的支持范围 |
| [功率级验证报告](PSD_VALIDATION_REPORT.md) | 与具体源码绑定的回归、模型/消费者一致性及打包证据 |
| [功率级开发状态](PSD_DEVELOPMENT_STATUS.md) | 已完成项、限制与后续验证门槛 |
| [LLC 模型层级](LLC_MODELING.md) | FHA、多谐波 HB、开关时域与 shared-ngspice 的适用问题 |
| [LLC 物理模型 V2](LLC_PHYSICS_MODEL_V2.md) | 包络、ZVS、FHA/TD、损耗来源、热与优化基础 |
| [LLC 模型验证范围](LLC_MODEL_VALIDATION_REPORT.md) | 已验证模型路径、消费者覆盖和限制 |
| [集成谐振磁件流程](magnetics/integrated_llc_workflow.md) | 两绕组矩阵、开短路测量、物理/APR 参数与磁件约束 |
| [LLC 两阶段优化算例](../examples/llc_two_stage/README.md) | FHA 候选与 TD 复核、显式应用、拒绝案例及复现步骤 |
| [DAB TPS 与三相 dq 约定](DAB_TPS_AND_THREE_PHASE_DQ.md) | DAB 符号/调制、两电平 dq 被控对象、周期波形和模型边界 |
| [DAB 电压环工作区](DAB_CONTROL_WORKSPACE.md) | 正向功率指令、采样控制、候选优化、项目/报告与不支持的控制方式 |
| [单相 TTPL PFC 工程流程](PFC_ENGINEERING_WORKSPACE.md) | L/C 选值、器件/电容/热、PF/THD、过零、控制和升级边界 |
| [PFC 精确 H(z) 交接](PFC_EXACT_HZ_HANDOFF.md) | 电流/电压环系数、power_sim/C99 语义与不再次离散化的契约 |
| [PFC shared-ngspice](PFC_SHARED_NGSPICE.md) | 四开关 TTPL 闭环、事件/门极语义及模拟器范围 |
| [三相两电平 dq 工作区](THREE_PHASE_DQ_WORKSPACE.md) | 多速率控制、采样模型、保留工作点、项目与导出身份 |
| [Vienna 环路工作区](VIENNA_LOOP_WORKSPACE.md) | ABC 控制、中点平衡、有效频带及频域/时域链的已知差异 |
| [磁件、DAB、PLL 与三相扩展](engineering-expansion.md) | 来源目录、磁模型独立验证、DAB 优化、PLL 比较和三相应力/损耗 |
| [多谐波准 PR 与磁件](MULTI_PR_AND_MAGNETICS.md) | 1/3/5/7/9/11 次并联准 PR、系数/C99、Litz 优化和复阻抗拟合 |
| [数字控制架构](DIGITAL_CONTROL_ARCHITECTURE.md) | 精确 H(z)、混合域环路、采样/ADC、FM/PWM、时序与 C99 契约 |
| [系统建模向导验证](GUIDED_LOOP_VALIDATION.md) | 已接通的 LLC/TTPL 路径、修复与尚未覆盖的拓扑适配器 |
| [控制工作区能力矩阵](CONTROL_FANOUT_MATRIX.md) | DAB、两电平 PFC、Vienna 等控制功能的具体覆盖 |
| [控制扩展验证](CONTROL_FANOUT_VALIDATION.md) | 各阶段源码身份、验证状态、待补证据与限制 |
| [Smart Control、公共工况与会话](smart_control_common_corners.md) | 条件候选、统一 PI 多点检查、保存重开与显式重新应用 |
| [FRA 环路设计契约](FRA_LOOP_DESIGNER.md) | 数据导入含义、旧控制器去嵌入、稳定性指标、自动设计与辨识 |
| [实测 PI 调参地图](FRA_TUNING_MAP.md) | 实测扫描、控制器/工作点绑定及与预测结果的区分 |
| [研究模型导出](RESEARCH_MODEL_EXPORT.md) | MATLAB/Python 脚本、精确系数、频率范围和软件自检 |
| [ngspice 闭环架构](NGSPICE_CLOSED_LOOP.md) | 电路 IR、batch/shared 路径、离散控制执行与模型边界 |

## 数据来源、验证与复现

| 文档 | 内容 |
| --- | --- |
| [工程验证策略](ENGINEERING_VALIDATION.md) | 软件复现、模型对比、模拟器与硬件证据各自能证明什么 |
| [项目来源契约](PROJECT_PROVENANCE.md) | 公共 JSON 来源/证据封装、身份匹配与失效规则 |
| [工程数据策略](ENGINEERING_DATA.md) | 器件、磁芯、材料数据质量、来源与发布要求 |
| [参考设计索引](../reference_designs/README.md) | 可追踪工程案例、证据矩阵和缺失项 |
| [扩展回归范围](benchmarks/regression.md) | 磁件、控制与优化扩展的回归记录 |
| [控制数值基准](benchmarks/control_validation.json) | 保留的机器可读控制验证记录 |
| [磁模型独立测试](benchmarks/magnetic_ai.json) | 材料模型测试边界、基准与结果 |
| [DAB 优化比较](benchmarks/dab_optimization.json) | 约束搜索与优化比较数据 |

旧版本、其他提交或不同环境的记录只证明其自身范围，不自动证明当前分支全仓或新安装包合格。历史曲线、保存的 PASS 与哈希也不替代重新计算。

## 接口、部署与版本

| 文档 | 内容 |
| --- | --- |
| [中文首页安装步骤](../README.md) | 此 fork 的拓扑扩展分支、独立虚拟环境、桌面与无 GUI 报告入口 |
| [Agent / MCP](AGENT_MCP.md) | MCP v2 接口与确定性计算内核边界 |
| [Web 部署](WEB_DEPLOYMENT.md) | FastAPI/Web 架构、本地执行、部署和具体 API 范围 |
| [发布流程](RELEASE.md) | 原项目版本、CI 打包与发布规范；不是本分支已执行发布的声明 |
| [版本记录](../CHANGELOG.md) | 保留的简明版本历史 |

## 文档组织约定

- 根目录 `README.md`：中文产品概览、源码安装和当前分支功能导航；`README.en.md` 原样保留本次整理前的英文首页。
- `CHANGELOG.md`：版本历史；`docs/`：当前工程架构、模型域、验证、来源和部署。
- `reference_designs/`：工程案例与证据矩阵；`engineering_data/`：器件/材料/磁芯数据质量目录。
- `release_validation/`：参与回归的数值基线；GitHub Issues/PR/Actions/Releases：开发讨论、CI 日志与实际发布产物。

少量旧路径因应用内 Help/F1 兼容性而保留为跳转说明，不是独立事实来源；新增链接应直接指向当前文档。维护文档应回答功能、算法、假设、安装/验证/部署，或可证实/证伪工程结论的证据问题。临时调试日志和过期补丁说明不应代替这些契约。

许可原文与第三方版权声明保持不变，见 [LICENSE](../LICENSE)。
