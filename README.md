# 电源设计工具箱 · Power Design Toolkit

[简体中文](README.md) · [保留的英文说明](README.en.md) · [文档目录](docs/README.md) · [手机版使用说明](mobile/README.md)

本仓库是 [2331701435 的开发分支](https://github.com/2331701435/power-design-toolkit/tree/feat/mobile-offline)，基于 [杨帅的公开上游项目](https://github.com/yangshuai2022-star/power-design-toolkit)。工具箱面向电源功率级设计、器件和磁件评估、波形与损耗分析、模拟与数字控制、FRA 数据分析及 C99 参考代码生成。桌面、命令行、Web/API、MCP 和手机适配尽量复用同一套确定性 Python 计算核心。

> **手机版预发布标识：`mobile-v0.1.0-alpha.1`。** [预发布入口](https://github.com/2331701435/power-design-toolkit/releases/tag/mobile-v0.1.0-alpha.1)用于交付 Android 开发测试包及对应源码，是否已发布以该页面为准。Android 使用调试签名，原生运行和系统分享尚未验证通过；iPhone 当前只有工程，没有已签名的 IPA。请以发行页面实际列出的附件、校验值和验证记录为准。

**版本请分开理解：**本分支包含 T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激，以及离线手机版适配。上游桌面版 `v9.9.0` 是另一条已发布产品线；其 Windows/macOS 安装包不包含本分支新增功能，也不是此次手机版附件。英文说明保留了本次中文整理前的完整历史内容，不作为手机版最新交付状态。

Windows 桌面安装包采用单独的桌面预发布，请查看[本 fork 的发行列表](https://github.com/2331701435/power-design-toolkit/releases)。是否已有可下载 Windows 附件及其验证范围，以对应发行说明为准；手机版标签不代替桌面包。

## 快速开始

- **Android：**从手机版预发布页面下载 APK，按系统提示允许该来源安装。计算核心、依赖、公开算例和数据随包提供，首次启动也不需要联网下载。要求 Android 8.0/API 26 及以上、WebView/Chrome 112 及以上；先阅读[安装与使用](mobile/README.md)及[平台验证边界](docs/MOBILE_VALIDATION.md)。
- **iPhone：**源码包含 `mobile/ios/App/App.xcodeproj`。需要 Mac、Xcode 和自己的 Apple 签名配置才能构建与分发；当前不能直接安装工程文件。
- **桌面与命令行：**从本分支安装，见下方[源码安装与运行](#源码安装与运行)。原 T01 二极管 Buck 与已有项目保持兼容，新增拓扑使用独立标识。
- **查看模型或适用域：**先查[文档目录](docs/README.md)、[功率级功能矩阵](docs/PSD_FEATURE_MATRIX.md)和所选拓扑说明。得到数值不代表模型适用于所有工况，也不代表已做硬件实测。

## 当前能力

| 模块 | 主要能力 | 入口与说明 |
| --- | --- | --- |
| 功率级设计 | 周期稳态波形、原理图元件联动、峰值/平均/总 RMS/交流 RMS、器件损耗、参数建议、模拟环路、工作角扫描、项目与报告 | [功率级功能矩阵](docs/PSD_FEATURE_MATRIX.md) |
| 新增拓扑 | 独立 T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激；保存重算、桌面入口与报告 | [T22](docs/T22_SYNCHRONOUS_BUCK.md) · [T23](docs/T23_FOUR_SWITCH_BUCK_BOOST.md) · [T24](docs/T24_ACTIVE_CLAMP_FLYBACK.md) |
| LLC 谐振变换器 | FHA、多谐波 HB、开关时域、增益/ZVS 图、原边/SR 器件、磁件、数字电压环、交错与可选 ngspice 对照 | [LLC 模型层级](docs/LLC_MODELING.md) |
| DAB TPS | L 或 L+Cp 周期解、功率/回流/电容应力、PWM 计数、周期回放、电压环与约束优化 | [DAB 工作流](docs/DAB_CONTROL_WORKSPACE.md) |
| 单相图腾柱 PFC | L/C 选型、器件/电容/热估算、PF/THD、过零和最小脉宽、采样与双环、精确 H(z)、C99 与 shared-ngspice 闭环 | [TTPL 工程工作区](docs/PFC_ENGINEERING_WORKSPACE.md) |
| 三相两电平 PFC | 六开关 SVPWM、解耦 dq 双环、PLL、多速率稳定性、频率/相位/负载扰动、应力与损耗 | [dq 工作流](docs/THREE_PHASE_DQ_WORKSPACE.md) |
| Vienna PFC | ABC 电流控制、母线及中点平衡、三电平调制、扇区/波形、PF/ITHD、两种中间开关实现及损耗分项 | [Vienna 工作流与缺口](docs/VIENNA_LOOP_WORKSPACE.md) |
| PLL 对比 | SRF、DDSRF、双 SOGI 正序 PLL 在相同扰动下比较锁定、相位误差和频率纹波，导出 CSV/C99 | [三相模型约定](docs/DAB_TPS_AND_THREE_PHASE_DQ.md) |
| 数字控制与准 PR | PI/PIF/PID、Type II/III 等；并联 1/3/5/7/9/11 次准 PR、模拟/离散/float32 Bode、系数和 C99 | [准 PR 与磁件说明](docs/MULTI_PR_AND_MAGNETICS.md) |
| 磁件与材料库 | 磁芯/骨架检索、来源与缺失项、iGSE、Litz/Dowell 损耗、复阻抗拟合、集成 LLC 谐振磁件、CSC 来源目录 | [磁件扩展与验证](docs/engineering-expansion.md) |
| FRA 环路设计 | Bode100/SIMPLIS/CSV 导入、旧控制器去嵌入、Fc/PM/GM/Ms/Mt、自动设计、实测 PI 调参图与研究脚本 | [FRA 工程约定](docs/FRA_LOOP_DESIGNER.md) |
| 引导系统设计 | LLC FM 电压环及 TTPL 双环的八步配置、采样/时序/余量检查、Fc–PM 候选、显式应用及专家会话 | [引导流程验证](docs/GUIDED_LOOP_VALIDATION.md) |
| 离线手机端 | 22 个计算模块入口、本地算例/参数/项目/文件、波形与报告、用户器件/材料库、受控 CLI | [手机版](mobile/README.md) · [离线运行时](mobile/RUNTIME.md) |
| Web / Agent | FastAPI/Web 与 MCP 共用确定性核心；新增桌面功能不会自动成为 Web/MCP 接口 | [Web](docs/WEB_DEPLOYMENT.md) · [MCP](docs/AGENT_MCP.md) |

桌面启动器包含功率级、LLC、DAB、PFC、数字控制、FRA 六个工作区，以及引导系统设计。手机通过表单、JSON、算例和 CLI 复用计算能力，不表示每个桌面窗口都已原样移植。

![实际 Qt 启动器中的功率级设计入口](docs/assets/power-stage-launcher-720p.png)

*上图是开发源码在 Linux/offscreen Qt 环境中的真实截图，分辨率 1280×720、缩放 100%。它不属于 Android 截图，也不证明 Windows/macOS 原生显示缩放已验证。*

## 工程工作流

```mermaid
flowchart TD
    A["设计指标与已有数据"] --> B["功率级、器件和磁件模型"]
    A --> C["FRA 数据与旧控制器去嵌入"]
    B --> D["被控对象与控制器"]
    C --> D
    D --> E["Bode、裕度与离散极点"]
    E --> F["精确 H(z) 与 C99"]
    E --> G["闭环软件验证"]
    G --> H["可选电路仿真对照"]
    F --> I["实物测量与证据归档"]
    H --> I
```

例如 LLC 可以依次完成 `400 V → 53 V / 3 kW` 指标、Lr/Cr/Lm、器件比较、FHA/HB/TD 对照、数字电压环、精确 H(z)、稳定性指标、C99 和可选 shared-ngspice 对照。单相 TTPL 则从输入/母线/功率/频率出发，依次完成 Lboost/Cbus、损耗与热估算、PF/THD、过零、采样和双环、精确控制器及闭环运行时。

首个维护中的参考项目为 [LLC_400V_53V_3kW](reference_designs/LLC_400V_53V_3kW/README.md)。其台架状态仍为 `UNKNOWN`，不能把软件结果改称硬件验收。

## 功率级、拓扑与报告

在启动器选择“功率级设计”，或运行 `python -m power_stage_design`。选择拓扑、编辑工况，然后点击原理图器件查看其电压、电流与应力；求解器、波形视图、CSV 和 HTML 报告共享同一份计算结果。

- **原有直接模型：**Buck、Boost、反相 Buck-Boost、Fly-Buck、双开关 Buck-Boost、SEPIC、ZETA、Ćuk、反激、双开关反激、准谐振反激、有源钳位正激、正激、双开关正激、半桥、推挽、全桥、移相全桥和串联电容 Buck。LLC 半桥/全桥进入已有 LLC 计算核心。
- **新增独立模型：**T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激。T01 仍为原二极管 Buck；新模型不覆盖旧标识。
- **适用域：**各拓扑保留自己的 CCM/BCM/DCM、复位、负载、纹波和换流限制。部分 Buck/Boost/反激路径支持理想周期 CCM/BCM/DCM 及有限二极管压降；这不意味着其他拓扑支持相同模式。高级 Coss/Ron、绕组动态、QR 谷底/延迟/电荷曲线和有限 Coss PSFB 均为显式选择的模型，不能据拓扑名称推断 TI 控制策略一致或硬件 ZVS 成立。
- **参数建议：**按纹波、占空比或反射电压目标生成 L/Lm/匝比建议，先查看达到值，再显式应用并重算。建议保存目标和结果来源；单工况建议不代替工作角扫描。半桥分压电容保留固定总母线及单电容纹波限制；未指定的磁化参数和物理选项由用户提供。
- **模拟环路：**包含 Buck VMC，以及峰值电流型 Buck/Boost/反相 Buck-Boost/正激/反激的严格 CCM 模型；支持 Type II/III、跨导 Type II 和隔离补偿网络。目标 Fc/PM 与实际 R/C 网络达到的结果分开保存；放大器、光耦及斜坡补偿假设保持可见。
- **器件与损耗：**器件参数、参考条件和缩放依据独立保存。未知项保持 `null`/`UNKNOWN`，不能当作零；缺失器件或热数据不会被理想功率关系补齐。高级模型的损耗范围及 Coss/Qrr 是否已包含，必须按所选模型解释。
- **项目与报告：**保存完整输入、模型修订、参数来源和建议身份；重开后重算。输入变化、过期异步结果或不匹配的证据不能继续导出为当前结果。

T22 首版限定理想稳态正电流 CCM。公开算例 `12 V → 5 V、3 A、100 kHz、47 µH` 在零死区/零压降下，`D = 5/12`、纹波约 `0.620567 App`，Q1/Q2 周期 RMS 约 `1.939941/2.295369 A`；合成 `25/12 mΩ` 的导通损耗合计约 `157.309 mW`。这是独立数值验算，不是效率或热设计实测。详见 [T22 模型域和损耗说明](docs/T22_SYNCHRONOUS_BUCK.md)。

功率级历史功能矩阵中的 T05/T11/T18 TI 对照仍为部分完成，TI 可执行程序的精确策略仍有未验证项；不能把矩阵中的“已在声明范围验证”升级为完整拓扑、原生安装包或硬件认证。更多信息见[功能矩阵](docs/PSD_FEATURE_MATRIX.md)、[验证记录](docs/PSD_VALIDATION_REPORT.md)和[开发状态](docs/PSD_DEVELOPMENT_STATUS.md)。

![Buck 原理图、Q1 波形与 RMS 的实际 Qt 视图](docs/screenshots/power_stage_designer.png)

*这张 Linux/offscreen 截图来自重新打开并计算的 [Buck + VMC 环路项目](examples/power_stage_design/buck-loop.json)，不属于原生 Windows/macOS 安装包验收。*

## LLC、磁件与器件库

LLC 保留不同精度层级：FHA 用于快速设计基线，多谐波 HB 描述选定奇次谐波与整流换流耦合，内部开关时域求解器寻找周期稳态，shared-ngspice 提供可选电路级开关对照。另有多负载增益图、理论/工程 ZVS 区、工作轨迹、波形重建、同步整流时序/损耗以及固定两相/三相交错分析。

原边和 SR 器件库支持内置参考记录及独立用户记录，提供创建、编辑、克隆、删除、JSON 导入导出和当前工况比较。导通、关断、栅极、Coss/死区和 ZVS 余量仅在模型及输入数据支持时估算；通用器件记录不等于厂商实物验证。

数字电压环链路包括 `C(z) → PCMD 限幅 → PCMD/频率或 TBPRD 映射 → PWM/ZOH/时序 → Gvf → 输出 → 模拟采样 → ADC/多 SOC/递归平均`，报告交越、PM/GM、敏感度、延迟包络、离散极点、命令余量和极性问题。

磁件相关能力包括：

- 可检索的 **46 组完整磁芯/骨架预设**（含 44 组可追溯 TDK 配对）及 **137 条历史参考记录**。磁芯窗口面积与骨架可用绕线面积分开，缺失值和几何冲突保持可见。
- 波形 iGSE、Litz/Dowell 绕组损耗、正弦实测损耗 CSV 对照、复阻抗拟合及 SPICE 导出。可选 3C90 残差模型有明确材料和适用域，不替代 PC40/PC44 或其他材料。
- **集成 LLC 谐振磁件：**输入双绕组电感矩阵或一致的开短路测量，由同一模型推导 Lr、APR Lm 和有效电气变比；物理磁通/几何/损耗使用实际匝比，不重复计入外置谐振电感损耗和热节点。绝缘间距、绕组厚度及不可达漏感目标均保留限制。见[集成谐振磁件工作流](docs/magnetics/integrated_llc_workflow.md)。
- **CSC 来源目录：**保留 630 个印刷料号、318 条来源几何、1,294 条可用性记录及 44 条偏磁/损耗公式；这些计数不能互相当作实际产品数量。目录可追溯页码、缺失项和冲突，原始 PDF 不作为应用附件提供。缺少损耗磁通定义、波形或适用范围时，完整估算要求显式用户声明；默认仍为未知，不静默借用旧 High Flux 系数。见[来源目录工作流](docs/magnetics/source_catalog_workflow.md)。

LLC 两阶段优化先进行 Stage-A FHA，再对候选进行 Stage-B TD 检查。可选择仅标称或关键工况验证，必须检查损耗/来源范围并显式 Apply；重开记录只是历史。CLI 示例：

```sh
llc-design optimize --config project.json --profile current --two-stage --verification-scope nominal --top-n 1 --max-candidates 1 --output new-run-directory
```

输出目录必须是新目录，拒绝或未知候选返回证据和非零退出码，不回退成已接受的 FHA 报告。没有 `--two-stage` 的原命令保留 Stage-A 行为。参见[可复现输入示例](examples/llc_two_stage/README.md)。

ngspice 当前用于开关模型对照，不是厂商半导体签核模型；不能据此宣称非线性 Coss 换流、Qrr、开关损耗、振铃或 SR 应力达到实物精度。

## DAB、PFC 与 PLL

### DAB TPS 与电压环

DAB 支持工况自动计算、L/L+Cp 周期波形、100 ms 帧间隔回放、功率/回流/应力及约束搜索。回放展示一个已算出的稳态周期，不制造瞬态结果。

电压环使用 `PI 或精确导入 C(z) → 正向功率命令 → TPS/SPS → 电容与负载 → Vout`，包括局部功率图线性化、匹配的离散母线能量更新、采样延迟、Bode/极点、参考/负载阶跃、PWM 计数检查、候选显式应用、保留工况、会话及报告/研究脚本/C99。

输入命令仍为瓦特，SPS 相位通过功率反解获得；未实现原始相位命令控制器或反向功率环。可选 Cp 路径是周期功率图，不是完整 L/Cp 瞬态状态空间。优化器不声称全局最优或 ZVS 证明。见 [DAB 工作流](docs/DAB_CONTROL_WORKSPACE.md)。

### 单相图腾柱 PFC

TTPL 工作流依次为：功率级选型、器件损耗、电容与热、工频/PF/THD、开关与过零、采样/Bode 双环、精确 H(z)/C99、闭环验证。

核心计算包含低线输入 RMS/峰值、半周占空比轨迹、升压电感纹波、二倍工频及保持时间电容、真实电容组和 ESR。时域结果区分有符号电网电流与整流电感电流，提供稳态工频周期、PF/位移与畸变因数、整数谐波 THD、母线纹波、电容 RMS、选定工作点开关波形以及最小脉宽/过零状态机。

高频主动/同步管和工频桥臂支持器件筛选与用户库。非线性厂商 Coss/Qrr/Eon/Eoff 曲面、详细散热器和气流仍是独立精度层级；损耗和热结果属于工程估算。

`PFCControlHandoff` 保存精确归一化 `b[]/a[]`、采样率、限幅、来源及非线性实现语义，下游直接使用这些系数，不重建 Kp/Ti，也不再次 S-to-Z 离散化。shared-ngspice 闭环包含 float32 控制器、抗积分饱和、2P2Z 历史状态、模拟采样极点、ADC 量化、多 SOC 平均、PWM 影子更新、八态过零逻辑及连续电感/电容状态。

这属于与固件语义关联的软件联合仿真，不宣称 C2000 指令级位一致。板级 ADC 共模/削顶、完整外设寄存器、厂商非线性器件、布局寄生和硬件保护相关性仍不包含。参见[TTPL 工作区](docs/PFC_ENGINEERING_WORKSPACE.md)、[精确 H(z) 交接](docs/PFC_EXACT_HZ_HANDOFF.md)、[shared-ngspice](docs/PFC_SHARED_NGSPICE.md)。

### Vienna 与三相两电平 dq

Vienna 使用静止坐标系 ABC 电流环，配合母线电压外环、中点平衡、共模/三次谐波调制、工频扇区与三电平波形。模型区分背靠背 MOSFET 与“二极管桥 + 单 MOSFET”中间开关，输出器件/电感/电容峰值与 RMS、PF/ITHD 和损耗分项；效率只包含已配置的损耗。

Vienna 电压对象考虑电感能量、升压 RHP 零点、铜损和 R/CPL 负载斜率。载波重建是局部 CCM 筛选模型，不覆盖过零 DCM、完整寄生或硬件对照；工频波形尚未应用所有 Bode 延迟和完整母线能量损耗链。修改频域设置不自动构成相应时域验证，TTPL 的 ngspice 支持也不等于 Vienna 闭环已覆盖。见[明确的模型缺口](docs/VIENNA_LOOP_WORKSPACE.md)。

六开关两电平模型具有 abc RL 与母线能量动态、测量电压 PLL、dq 解耦电流环、电压 PI、限幅/斜率及 SVPWM；源角度只用于生成电网和评价误差，不作控制反馈。模型包含 `Gi(s)=1/(Ls+R)`、电流到母线能量对象、PWM 延迟、多速率提升电压环、裕度与离散极点。原生内环前向 Euler、外环后向 Euler 与时域运行时一致，导入的精确控制器、采样和导出身份使用同一模型。

SRF/DDSRF/DDSOGI 对比使用相同的频率/相位阶跃、负序、谐波和跌落；这里 DDSOGI 指双 SOGI 正序 DSOGI-PLL，不是 MSOGI 谐波组。输出 abc、估计相位、误差、锁定标志、正序 α/β、框图和 C99。主机 C 一致性不代表 TI 目标执行时序或硬件验收。

## 数字控制、FRA 与引导设计

### 控制器和准 PR

共用 `power_control_tools` 支持积分器、PI/PIF/PID/PIDF、Type II/III、Modified PI、超前/滞后、1P1Z/2P2Z/3P3Z、通用结构及并联多谐振准 PR。提供 Tustin、预畸变 Tustin、后向 Euler、精确离散频响、阶跃/冲激、零极点、DF2T/SOS、float32 系数和 C99。存在 C 编译器时，可执行生成代码与 Python 参考值的比较。

准 PR 可选 1/3/5/7/9/11 次谐波，各支路独立设置 Kr 和带宽，共用 Kp 只加入一次；这是并联谐振组而非级联，控制器自身 Bode 不证明功率级闭环稳定。

```text
H(z) = (b0 + b1 z^-1 + ...)/(1 + a1 z^-1 + ...)
y[k] = Sum(bi*x[k-i]) - Sum(aj*y[k-j])
```

LLC、Control Tools、FRA 的精确 C99 路径在主机 float32 编译/运行通过后才给出可用头文件，失败或未运行输出带阻断的诊断文件。PFC 语义模板分别标注配置检查、数值检查和硬件状态。手机不提供原生 gcc；生成 C99 文本不表示完成编译或 MCU 验证。

### FRA 测量数据

支持 Bode100 CSV、SIMPLIS TXT 及通用频率/增益/相位文本。必须明确输入属于对象响应（Plant TS），还是包含旧控制器的完整环路（Complete Loop TS）；不会仅凭列名猜测物理意义。

```text
L_meas(jw) = C_old(jw) * G_rest(jw)
G_rest(jw) = L_meas(jw) / C_old(jw)
L_new(jw)  = C_new(jw) * G_rest(jw)
```

原始复数频响点是交越和稳定性指标的依据，低阶有理拟合是可选项，不替换测量。实测 PI 调参图把每轮扫描绑定到实际控制器和工况，在稀疏 Kp×Ti 图上比较并规划下一次局部扫描；预测与实测分开，也不会自动向硬件写参数。见 [FRA](docs/FRA_LOOP_DESIGNER.md)及[调参图](docs/FRA_TUNING_MAP.md)。

### 引导系统设计与会话

八步流程为“拓扑 → 功率级 → 采样 → ADC → 调制器 → 时序 → 控制器 → 检查”，当前实际接入 LLC FM 和 TTPL 双环。Fc–PM 解图生成 Tustin PI 候选，由用户在专家工作区显式 Apply；其他拓扑适配占位保持禁用。

- 余量依据当前控制器限幅、FM LUT 可达范围与实际 0–1 限幅交集计算；缺少绝对输出限幅契约的外部 H(z) 仍为未知。
- `FEASIBLE` 只表示配置检查在已分析频带内通过。缺少 Fsw 衰减或 GM 等证据可能为 `CONDITIONAL`；允许有条件应用也不会把缺失证据变成通过。未知候选和已知约束失败仍阻止 Apply。
- “保留当前工况”用于比较同一控制器在实际已采集工作点的表现。未收集的电压/负载/温度/容差条件仍未验证。
- LLC 项目 JSON 和 TTPL 会话保存精确输入、隐藏的采样/时序参数、控制器、约束、保留工况及历史候选身份；旧 LLC 文件仍可读。
- 重开恢复输入和历史，不把旧曲线/PASS 变成新证据。必须重算模型、重新生成候选并显式 Apply；无法重建的保留工况会阻止生成候选，直到成功计算或明确移除。

完成的 LLC/TTPL 控制分析可导出含精确系数、采样时间、频带边界和数值自检的独立 MATLAB `.m` / Python `.py` 研究脚本。Python 路径有回归记录，MATLAB 运行未验证。见[研究脚本导出](docs/RESEARCH_MODEL_EXPORT.md)、[会话与公共工况](docs/smart_control_common_corners.md)及[引导验证](docs/GUIDED_LOOP_VALIDATION.md)。

## 离线手机版范围与验证

手机端内置固定 Pyodide/Python 运行时，以 Web Worker 执行计算，不启动 Python HTTP 服务。项目和文件保存在设备本地；支持表单、嵌套 JSON、单位显示、公开算例、器件/材料库、CLI、曲线、报告和项目重开。旧桌面数字表示由专用传输元数据保留，避免 `100000.0` 经 JavaScript 往返变成 `100000` 后改变历史项目身份；详见[兼容性说明](mobile/COMPATIBILITY.md)。

此前已冻结的手机版源码和资源记录了以下软件验证，完整归档身份和命令见[移动版验证记录](docs/MOBILE_VALIDATION.md)：

| 验证 | 已有记录 | 不能据此推断 |
| --- | --- | --- |
| 原拓扑回归 | 145 项通过；另生成旧 T01 CLI HTML 报告 | 新安装包或硬件验收 |
| Python 手机适配 | 164 项通过 | Android/iOS 原生运行 |
| 包内 Pyodide | 22 模块、136/136 离线算例通过 | 真机性能或内存保证 |
| 动态候选流程 | LLC/TTPL 的 candidate → Apply → replay 通过 | 所有工况都可行 |
| 浏览器 Worker / 界面 | 16 项 / 24 项通过，含保存重开、旧 T01 身份和手机尺寸布局 | 系统文件下载/分享已成功 |
| Android 原生 | 候选包曾安装并接受启动请求；出现系统 ANR 与 WebView SIGTRAP | 原生计算和分享已通过 |
| iPhone | 工程已生成 | 已编译、已签名或已在手机运行 |

**上述结果绑定其记录的源码与归档哈希。此次文档整理或重建 APK 不得直接套用旧 APK 的校验值；新附件身份及重建检查以预发布附件为准。** 无 KVM 的 Android 软件模拟器未能给出可靠运行结果，不能确认故障仅来自环境或应用，也不能推广到真实手机。浏览器导出验证了实际按钮生成的 JSON/HTML 内容，但环境会取消下载，未验证操作系统最终收件。

以下能力不在离线手机运行时内：原生 gcc 编译/运行、原生 ngspice 仿真、仪器采集、在线厂商检索、网络/MCP 服务、Qt 桌面窗口，以及所选 Pyodide 未提供的 `pdfplumber/pypdfium2` 原生页面渲染。PDF 生成、XLSX 和 `pdfminer.six` 文本提取已作为本地依赖提供。C99/网表导出不等于编译或仿真通过。

有限 Coss、浮动节点、多工况扫描和时域求解可能耗时较长；已有环境中的有限 Coss PSFB 算例约 177–291 秒，这不是手机耗时承诺。停止任务会重建计算线程，不续算中断结果。卸载应用或清除数据前应先导出项目。

## 证据与工程边界

软件回归、模型对照、仿真器执行、固件语义关联和硬件实测是不同层级。`verified_for_hardware=false` 不会因成功生成报告而改变，未知损耗项也不会因报告完整而变为零。

上游曾在特定提交上记录 4,512 项或 4,140 项完整回归及部分 wheel/frozen 检查；这些是历史源码身份的证据，不能移用到当前分支或当前手机 APK。较新的 Guided/control fan-out 有独立范围及待补验收，参见[当前控制阶段验证](docs/CONTROL_FANOUT_VALIDATION.md)和[历史功率级验证](docs/PSD_VALIDATION_REPORT.md)。软件检查均不扩大物理适用域，也不证明热、EMI 或高压安全。

| 独立基准 | 已记录结果 | 限定范围 |
| --- | --- | --- |
| 3C90 残差模型，70°C 样本全部留出测试 | MAPE 3.95%，拟合 iGSE 为 23.26% | 单材料参考数据，不是跨材料或台架证明 |
| PC40/PC44 曲线拟合对留出厂家表格点 | +12.76% / +8.28% | 2002 年目录的近似拟合，差异保留 |
| DAB 代理辅助与直接约束搜索 | 中位在线速度约 0.78× | 未证明收益，未用于生产优化器 |
| 早期 Litz 计算优化 | 记录的微基准约 2.09× | 缓存/重复计算优化，不是 AI 加速 |

复现脚本、数据哈希、训练/测试边界见[工程扩展](docs/engineering-expansion.md)。工程判断还应阅读[验证政策](docs/ENGINEERING_VALIDATION.md)、[项目来源契约](docs/PROJECT_PROVENANCE.md)及[器件/磁件数据政策](docs/ENGINEERING_DATA.md)。

## 源码安装与运行

### 本分支桌面与 CLI

需要 Python 3.10+；Windows/macOS/Linux 均有源码入口。桌面 GUI 额外需要 PySide6，可选 SPICE 路径另外需要 ngspice/libngspice。建议使用独立虚拟环境：

```sh
git clone --branch feat/mobile-offline https://github.com/2331701435/power-design-toolkit.git
cd power-design-toolkit
python -m venv .venv
```

激活环境后安装核心。Windows PowerShell 使用 `.venv\Scripts\Activate.ps1`，macOS/Linux 使用 `source .venv/bin/activate`。

```sh
python -m pip install -e .
```

桌面 GUI：

```sh
python -m pip install -e ".[gui]"
power-design-gui
# 等价源码入口
python -m llc_design gui
```

根目录的 [LLC工具.bat](LLC工具.bat) 与 [LLC工具.command](LLC工具.command) 启动同一桌面应用，并可安装缺失的 GUI 依赖；它们是源码启动脚本，不是打包的可执行文件。

功率级 GUI 与无 GUI 报告：

```sh
python -m power_stage_design
python -m power_stage_design examples/power_stage_design/buck-loop.json
python -m power_stage_design examples/power_stage_design/buck-loop.json --report buck-loop-report.html
```

已安装的 `power-stage-design` 接受相同参数。`--report` 使用保存的功率级项目 JSON 并重新计算，不依赖 Qt；不能用 LLC/TTPL 会话文件代替 PSD 项目。

### Android / iOS 工程

在具备 Node 24、Python 3、JDK 21 和 Android SDK 的环境构建 Android：

```sh
cd mobile
npm ci
npm run build
npx cap sync android
cd android
./gradlew --no-daemon assembleDebug
```

Windows 使用 `gradlew.bat`。APK 默认输出到 `mobile/android/app/build/outputs/apk/debug/app-debug.apk`。构建时会下载公开依赖，安装后使用包内资源；调试签名和工具版本以[手机构建说明](docs/MOBILE_BUILD.md)为准。iOS 需要在 Mac 上执行 `npx cap sync ios`、`npx cap open ios`，在 Xcode 配置 Team、签名及设备后构建。

### Web、Agent 与开发环境

```sh
# Web：打开 http://127.0.0.1:8000
python -m pip install -e ".[web]"
power-design-web

# Agent / MCP：官方 Python SDK v2，默认本地 stdio
python -m pip install -e ".[agent]"
power-design-mcp

# 完整开发依赖与测试
python -m pip install -e ".[dev,gui,web,agent,research]"
pytest
```

无显示器 Linux 的 GUI 回归可使用 `QT_QPA_PLATFORM=offscreen python -m pytest`；offscreen 检查不是原生安装包验收。可选研究和目录导入工具：

```sh
python -m pip install -e ".[research]"
python tools/benchmark_magnetic_physics.py
OPENBLAS_NUM_THREADS=1 python tools/benchmark_controls.py
OPENBLAS_NUM_THREADS=1 python tools/benchmark_dab_optimization.py
```

可选 3C90 模型重训需要单独取得参考数据，原始用户 PDF/XLS 和第三方数据集不随源码打包。普通应用推理不要求 scikit-learn。见[来源与复现](docs/engineering-expansion.md#复现和参考来源)。

安装后的命令包括：

```text
llc-design            pfc-design             pfc-control-lab
vienna-control-lab    power-control-tools    power-control-codegen
power-design-gui      power-stage-design     power-design-web
power-design-mcp
```

### 上游桌面安装包

如需上游原版的桌面包，可前往 [上游 v9.9.0](https://github.com/yangshuai2022-star/power-design-toolkit/releases/tag/v9.9.0)：Windows x64 ZIP 解压后运行 `PowerDesignTool/PowerDesignTool.exe`，macOS arm64 运行 `PowerDesignTool.app`。保留完整目录并核对上游附件的 `SHA256SUMS.txt`；无需另装 Python。**这些是上游附件，不是本 fork 的手机或新增拓扑安装包。** 原版发布时间和平台验收记录保留在英文历史说明及上游发行页面中。

## Web/API 与 Agent 原则

Web 页面通过 FastAPI 调用共享核心，不另写一套工程方程。LLC 接口包括：

```text
GET  /api/health
GET  /api/llc/defaults
POST /api/llc/analyze
GET  /api/llc/cores
POST /api/llc/optimize
POST /api/llc/report
POST /api/llc/report.xlsx
GET  /docs
```

控制接口由 `backend.api.control` 挂载。桌面新增入口不表示 Web/API 已自动覆盖，详见 [Web 部署](docs/WEB_DEPLOYMENT.md)。

Agent 负责需求解释与操作编排，工程数值由确定性核心计算。初始 MCP 工具提供 LLC 默认值/分析、能力查询和数据来源信息；不能把语言模型生成的描述当成电气计算证据。见 [MCP 接口](DC/power_design_codex_mcp.md)。

## 发布与验证记录

上游桌面发布流程是版本更新、匹配的 `vX.Y.Z` 标签、CI 打包与 GitHub Release；`build-release` 检查回归、版本契约及真实 frozen 应用 `--self-test`，`ngspice-smoke` 使用实际 ngspice/libngspice 验证 LLC/TTPL。完整规则见[桌面发布流程](docs/RELEASE.md)。

本 fork 的手机预发布采用独立 `mobile-v0.1.0-alpha.1` 标签，保留 Android 测试性质、原生验证未完成和 iPhone 无 IPA 的状态，不冒用桌面版号或其平台验收。发布说明应绑定附件 SHA-256、对应源码及实际测试范围。生成目录、打包成功、签名有效和运行正确分别核验。

可复现的桌面截图命令：

```sh
python scripts/capture_readme_screenshot.py docs/assets/power-design-toolkit-overview.png --language en
```

截图须来自真实运行界面，不能用设计示意图代替验证。

## 目录与文档

```text
mobile/                Android/iOS 工程、本地界面、离线运行时与适配层
power_stage_design/    周期功率级、原理图、模拟环路、计算器、项目与报告
dab_design/            DAB TPS、约束优化、电压环与 GUI
llc_design/            LLC、磁件、控制、GUI 与报告
pfc_design/            TTPL/Vienna/两电平 dq、PLL、损耗与控制
power_control_tools/   控制器、滤波器与 FRA 核心
power_codegen/         可移植 C99 float32_t 参考代码
power_sim/             数字运行时与 LLC/PFC SPICE 接入
power_agent/           确定性 Agent 包装和 MCP v2
backend/、webapp/      共享后端、FastAPI 与浏览器界面
reference_designs/     可追溯参考设计和证据矩阵
engineering_data/      跨工作区器件、材料和磁芯目录
schemas/               项目和来源数据契约
release_validation/    版本控制中的数值回归基线
tools/                 可复现目录、磁件/AI 与控制基准
docs/                  工程说明、模型边界、构建与验证
.github/workflows/     CI、桌面发布与 ngspice 检查
```

从[中文文档目录](docs/README.md)进入维护文档，也可查看[更新记录](CHANGELOG.md)。应用的离线帮助/F1 保留实现说明和已知限制；深层工程文档可能仍为英文，文件名、命令、模型标识和原始许可文本保持稳定。

## 语言、作者与许可

现有 LLC/PFC/Control/FRA 桌面界面及帮助支持英语、简体中文、日语、韩语；功率级表单主要使用简体中文及稳定的英文拓扑标识，不宣称所有界面已完整翻译。`Bode`、`H(z)`、`C99`、`Kp`、`PM`、`GM`、`FRA` 及器件/模型名称保持原有工程含义。

**上游作者：杨帅（Yang Shuai）**，研究方向为电力电子、数字电源、嵌入式控制和控制算法。

- 上游 GitHub：[`yangshuai2022-star`](https://github.com/yangshuai2022-star/power-design-toolkit)
- 邮箱：`maileyang@qq.com`
- 微信：`maileyang`
- 技术公众号：**开关电源仿真与实用设计**

![上游作者公众号二维码](llc_design/data/wechat_official_account.jpg)

本 fork 的拓扑扩展与手机版修改由当前分支的 Git 历史记录。反馈问题时请提供分支/版本、平台、拓扑或模块、输入参数、预期和实际结果，以及相关日志或导出文件，避免将旧包问题与新源码混为一谈。

项目采用 **GNU GPL v3.0**，见 [LICENSE](LICENSE)；第三方来源和许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。分发修改后的安装包时应同时保留对应源码和必要声明，原作者、上游来源及第三方许可不因中文整理而改变。
