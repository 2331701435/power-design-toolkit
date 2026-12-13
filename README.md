# Power Design Toolkit — 电源设计工具箱

面向电力电子设计的开源工程工具，覆盖功率级、LLC、DAB、PFC、磁件、数字控制、频率响应分析（FRA）、C99 导出与可选开关仿真。桌面、命令行和已有 Web/MCP 接口复用确定性的 Python 计算内核。

**本页对应用户 fork 的 `feat/topology-expansion` 源码分支。** 本分支新增独立的 **T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激**；保留原 T01 二极管 Buck 和旧项目身份。上游仓库与 `main` 不在此次改动范围。本 fork 的 Windows 独立预发布使用 `desktop-v9.9.0-topology-alpha.2` 等单独标签；是否已有安装附件及其实际验证范围，以[发布页](https://github.com/2331701435/power-design-toolkit/releases)为准。预发布仍保留模型与硬件验证边界，macOS 本轮不提供新增安装包。也可按下方步骤安装此分支源码。

[中文文档索引](docs/README.md) · [英文 README](README.en.md) · [三种新增拓扑的审查与验证记录](docs/TOPOLOGY_EXPANSION_REVIEW.md) · [上游仓库](https://github.com/yangshuai2022-star/power-design-toolkit) · [GPL-3.0 许可证](LICENSE)

## Windows 独立运行包

[Windows x64 拓扑扩展版下载](https://github.com/2331701435/power-design-toolkit/releases/tag/desktop-v9.9.0-topology-alpha.2) · [安装与恢复说明](docs/FORK_WINDOWS_RELEASE.md)

- **安装版**　下载文件名以 `-Setup.exe` 结尾的安装程序。安装到当前用户的程序目录，可从开始菜单启动，可选桌面快捷方式。
- **便携版**　下载 `PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2.zip` 并完整解压，保留 `_internal` 目录，双击 `PowerDesignToolkit-Fork.exe`。两种方式都无需另装 Python。
- **恢复旧项目**　功率级设计覆盖保存时，在项目旁的 `文件名.json.backups` 文件夹中保留旧版本。选择“打开备份”重算，确认后再保存。损坏文件或未知版本请保留原件，将当前设计另存到新路径。

未签名的测试程序可能显示 Windows 来源提示。先核对来源及校验值；应用验证不代替电路实测。每次预发布的实际 Windows 版本、打包检查和仍未验证事项以对应发布说明为准。

## 从哪里开始

- **使用新增拓扑：** 阅读下面的模型范围，安装源码后打开内置算例；需要批量计算或报告时使用同一个命令行入口。
- **使用原有工具箱：** 从桌面启动器进入功率级设计、LLC、DAB、PFC、控制工具或 FRA 工作区。
- **核查结果：** 查看项目中的输入与器件来源、报告中的模型域和未知项，再参照对应验证文档。保存项目时保留输入与来源，重开后重新计算。

![Power Design Toolkit 桌面启动器](docs/assets/power-stage-launcher-720p.png)

*仓库保留的实际 Qt 开发界面截图。它展示桌面入口，不代表本分支的新安装包验证或硬件实测。*

## 新增拓扑与模型范围

三种新增拓扑都有独立编号、原理图、带符号的器件电压/电流波形、峰值与全周期 RMS、器件应力、独立开关数据记录，以及项目保存重开和 HTML 报告入口。器件损耗是独立后处理，不改变理想稳态波形、占空比或功率平衡。

| 拓扑 | 已实现内容 | 必须了解的边界 | 详细说明 |
| --- | --- | --- | --- |
| **T22 同步 Buck** | 理想互补 Q1/Q2、占空比、电感纹波、两管带符号波形与全周期 RMS、独立器件损耗记录 | `0 < Vout < Vin`，电感谷值电流严格为正的 CCM，零死区、零二极管压降；不支持 DCM、反向电流或有限开关过渡 | [T22 模型与算例](docs/T22_SYNCHRONOUS_BUCK.md) |
| **T23 四开关非反相 Buck-Boost** | Buck、Boost 和显式两状态 `buck_boost` 调制；四个开关分别计算，包含常导通支路 | 正电流 CCM、零死区、零压降；`auto` 在 Vin=Vout 时切换为两状态策略并提示，不模拟特定控制器的连续过渡区 | [T23 调制、方程与限制](docs/T23_FOUR_SWITCH_BUCK_BOOST.md) |
| **T24 有源钳位反激** | 互补驱动的初级谐振子模式；有限 Llk/Cclamp、实际初级电流与励磁电流、钳位环流、主开关开通时的次级换流重叠 | 仅第一谐振波瓣，要求钳位区间次级持续导通；零死区、零压降；不支持次级提前截止、其他谐振模式、启动、突发或特定控制器控制律 | [T24 电路、模型域与算例](docs/T24_ACTIVE_CLAMP_FLYBACK.md) |

T24 的 `inductance_h` 表示 Lm，必须显式提供正的初级漏感 Llk。`mode=auto` 允许模型域内的励磁电流过零并标为 `ACF`；`mode=ccm` 要求励磁电流始终为正。Q1/Q2 电流仍可能为负，不能用励磁电流代替实际器件电流。超出各拓扑声明范围的输入会被拒绝。

**兼容性：** T01 仍是原二极管 Buck；T23 不替代 T05 两开关 Buck-Boost；T24 不替代 T09 反激、T10 双管反激、T11 准谐振反激或 T12 有源钳位正激。旧项目无需新增器件字段；原 T01 算例的设计身份 `3999e680cbe7f7dc5c19` 和模拟环路保留。新增三种拓扑尚未接入模拟补偿器综合或元件参数建议功能。

### 公开数据手册与损耗计算

每个开关使用各自的公开数据手册记录或明确标注的合成测试数据，保存型号、来源 URL、参考页、温度、VGS、RG 和估算假设。公开算例使用 TI CSD17308Q3 / CSD17577Q3A 的参考电阻数据，不代表推荐器件方案。

- 导通损耗使用全周期 `Irms² × RDS(on)(T)`。温度改变时需要有依据的温度系数；门极电压与参考条件不匹配或参数缺失时，结果保持未知。
- 适用的正向硬开关支路可分别输入 Eon/Eoff，按实际事件电压和电流进行声明过的局部 V/I 比例估算；温度、VGS、RG 必须匹配参考条件。允许的比例范围是软件筛选边界，不是厂商精度保证。
- T22 低侧、T23 反向沟道换流与 T24 谐振过渡不能直接套用普通正向硬开关能量。缺少依据的开关损耗保持 `UNKNOWN`，不假定 ZVS/ZCS，不把未知项当作零。
- 不在导入的 Eon/Eoff 上重复叠加 Coss/Eoss/Qrr。报告中的“已知项小计”不等于完整损耗、效率、结温或安全工作区验证；驱动、磁件、ESR 和未解析换流等缺项会保留。

公开 MOSFET 算例未提供 Eon/Eoff，因此相应开关损耗为未知。合成算例用于独立算术验算，与商业器件数据分开标识。模型与方法来源见 [T22](docs/T22_SYNCHRONOUS_BUCK.md)、[T23](docs/T23_FOUR_SWITCH_BUCK_BOOST.md)、[T24](docs/T24_ACTIVE_CLAMP_FLYBACK.md) 及[汇总审查](docs/TOPOLOGY_EXPANSION_REVIEW.md)中的厂商引用。

### 可复算的输入

| 文件 | 用途 | 工作点 |
| --- | --- | --- |
| [synchronous-buck-datasheet.json](examples/power_stage_design/synchronous-buck-datasheet.json) | T22，公开数据手册记录 | 12 V → 5 V，3 A |
| [synchronous-buck-synthetic.json](examples/power_stage_design/synchronous-buck-synthetic.json) | T22，合成电阻与能量计算测试 | 12 V → 5 V，3 A |
| [four-switch-buck.json](examples/power_stage_design/four-switch-buck.json) | T23，自动选择 Buck | 12 V → 5 V，3 A |
| [four-switch-boost.json](examples/power_stage_design/four-switch-boost.json) | T23，自动选择 Boost | 5 V → 12 V，3 A |
| [four-switch-unity.json](examples/power_stage_design/four-switch-unity.json) | T23，显式两状态 Buck-Boost | 12 V → 12 V，3 A |
| [active-clamp-flyback.json](examples/power_stage_design/active-clamp-flyback.json) | T24，初级谐振子模式 | 12 V → 5 V，3 A，Np/Ns=1 |
| [buck-loop.json](examples/power_stage_design/buck-loop.json) | 原 T01 二极管 Buck 与 VMC 环路 | 12 V → 5 V，3 A |

新增算例使用 100 kHz、47 µH（T24 为 Lm）。T24 另有 Llk=1 µH、Cclamp=10 µF。它们是公开工程计算输入，没有实测波形或厂商硬件认证含义。

T22 独立验算：`D=5/12`，电感纹波 `0.620567375887 A pp`，Q1/Q2 全周期 RMS 分别为 `1.939941149 / 2.295369323 A`。采用合成的 25/12 mΩ 电阻时，两管导通损耗合计 `157.308935475 mW`。完整输入解释见[功率级算例目录](examples/power_stage_design/README.md)。

## 原有工具箱功能

| 工作区或模块 | 主要功能与输出 | 文档 |
| --- | --- | --- |
| **功率级设计** | Buck、Boost、反相 Buck-Boost、Fly-Buck、SEPIC、ZETA、Ćuk、反激、正激、半桥、推挽、全桥、PSFB、串联电容 Buck 等周期模型；波形、应力、参数建议、环路、角点扫描、项目/CSV/HTML | [功能与模型域矩阵](docs/PSD_FEATURE_MATRIX.md) |
| **LLC** | FHA、多谐波 HB、开关时域、增益/ZVS 地图；初级/SR 器件库、集成谐振磁件、交错、多层模型比较、数字电压环、两阶段候选优化 | [模型层级](docs/LLC_MODELING.md)、[两阶段算例](examples/llc_two_stage/README.md) |
| **DAB TPS** | L 或 L+Cp 周期波形、功率/回流/电容应力、PWM 计数、周期回放；正向功率指令电压环、离散极点、约束优化、控制器/C99 导出 | [DAB 工作区与边界](docs/DAB_CONTROL_WORKSPACE.md) |
| **单相图腾柱 PFC** | L/C 选值、器件/电容/热筛选、PF/THD、过零/最小脉宽、采样与双环、精确 H(z)、C99、可选 shared-ngspice 闭环 | [TTPL 工程流程](docs/PFC_ENGINEERING_WORKSPACE.md) |
| **三相两电平 PFC** | 六开关 SVPWM、dq 解耦双环、PLL、扰动、多速率稳定性、器件/磁件/电容应力与损耗 | [dq 控制契约](docs/THREE_PHASE_DQ_WORKSPACE.md) |
| **Vienna PFC** | ABC 电流环、母线电压与中点平衡、三电平调制、扇区/波形、PF/ITHD、两种中心开关结构及损耗筛选 | [Vienna 工作区与缺项](docs/VIENNA_LOOP_WORKSPACE.md) |
| **PLL 比较** | SRF、DDSRF、双 SOGI 正序 PLL 在相同输入下比较；锁相、相位/频率误差、CSV、框图与 C99 | [DAB/三相模型约定](docs/DAB_TPS_AND_THREE_PHASE_DQ.md) |
| **数字控制工具** | PI/PIF/PID、Type II/III、1P1Z/2P2Z/3P3Z、一般传函、离散化、Bode/阶跃/极零点、DF2T/SOS、float32 系数与 C99 | [数字控制架构](docs/DIGITAL_CONTROL_ARCHITECTURE.md) |
| **多谐波准 PR** | 1/3/5/7/9/11 次并联谐振支路、分支/总 Bode、系数与 C 函数 | [PR 与磁件](docs/MULTI_PR_AND_MAGNETICS.md) |
| **FRA 环路设计** | Bode100/SIMPLIS/CSV 导入、旧控制器去嵌入、Fc/PM/GM/Ms/Mt、自动设计、模型辨识、实测 PI 调参地图 | [FRA 契约](docs/FRA_LOOP_DESIGNER.md)、[调参地图](docs/FRA_TUNING_MAP.md) |
| **磁件与器件数据** | 磁芯/骨架与 CSC 来源目录、iGSE、Litz/Dowell、复阻抗拟合/SPICE、受限材料模型与持久用户器件库 | [工程数据策略](docs/ENGINEERING_DATA.md)、[扩展说明](docs/engineering-expansion.md) |
| **系统建模与设计** | 八步向导连接实际 LLC FM 电压环或 TTPL 双环；采样/时序、ADC 余量、候选显式应用与会话重算 | [向导验证范围](docs/GUIDED_LOOP_VALIDATION.md) |
| **Web / MCP** | FastAPI 和 Agent 接口调用共享 Python 内核；具体覆盖以各接口文档为准 | [Web](docs/WEB_DEPLOYMENT.md)、[MCP](docs/AGENT_MCP.md) |

功率级工具箱还包含 FET 损耗筛选、负载阶跃电容、电容均流、AC/DC 母线与保持时间电容、RCD/RC 吸收、优选值分压、模拟/GPIO 输出缩放、单位换算及带阻尼 LC/π 滤波器。原拓扑仍各有 CCM/BCM/DCM、复位、寄生参数和换流约束；拓扑名称不代表覆盖全部工作模式。

LLC 与 TTPL 控制结果可导出 MATLAB/Python 研究脚本，保留精确控制器系数和频率范围。MATLAB 运行验证与 Python 回归是分别记录的证据。DAB 的 Cp 路径是周期功率映射，当前电压环面向正向功率指令；Vienna 使用 ABC 控制，其时域链与频域延迟/损耗链仍有文档列出的差异。桌面新增功能不会自动扩展 Web/MCP 覆盖范围。完整原有说明保留在 [README.en.md](README.en.md)。

## 安装此分支并运行

源码要求 **Python 3.10+**，支持 Windows、macOS、Linux。桌面 GUI 额外使用 PySide6；可选 SPICE 路径需要单独安装 ngspice/libngspice。请在新目录和独立虚拟环境中操作。

### Windows PowerShell

```powershell
git clone --branch feat/topology-expansion https://github.com/2331701435/power-design-toolkit.git power-design-toolkit-topology
cd power-design-toolkit-topology
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui]"
.\.venv\Scripts\python.exe -m llc_design gui
```

### macOS / Linux

```bash
git clone --branch feat/topology-expansion https://github.com/2331701435/power-design-toolkit.git power-design-toolkit-topology
cd power-design-toolkit-topology
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[gui]"
power-design-gui
```

以下 `python` 命令均在上述虚拟环境中执行。Windows 可以继续使用 `.\.venv\Scripts\python.exe`，或先运行 `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。只需要无 GUI 报告时，安装 `python -m pip install -e .` 即可，无需 `[gui]`。

### 打开功率级界面与重新生成报告

```bash
# 功率级独立窗口
python -m power_stage_design

# 打开 T22、T23、T24 内置项目
python -m power_stage_design examples/power_stage_design/synchronous-buck-datasheet.json
python -m power_stage_design examples/power_stage_design/four-switch-boost.json
python -m power_stage_design examples/power_stage_design/active-clamp-flyback.json

# 不启动 Qt，重新计算并写出 HTML
python -m power_stage_design examples/power_stage_design/synchronous-buck-datasheet.json --report synchronous-buck.html
python -m power_stage_design examples/power_stage_design/four-switch-boost.json --report four-switch-boost.html
python -m power_stage_design examples/power_stage_design/active-clamp-flyback.json --report active-clamp-flyback.html

# 原 T01 的保存项目与环路仍可复算
python -m power_stage_design examples/power_stage_design/buck-loop.json --report buck-loop.html
```

安装后的 `power-stage-design` 接受相同参数。`--report` 必须带已保存的功率级项目 JSON，不接受 LLC/TTPL 会话文件。桌面入口省略 `--report`，打开项目后重新计算，选择各器件查看波形/应力，再保存项目或导出当前报告。修改参数会使旧结果失效；历史报告或保存的哈希不代替新计算。

根目录的 [LLC工具.bat](LLC工具.bat) 与 [LLC工具.command](LLC工具.command) 是 Python 源码启动脚本。上游[已发布版本](https://github.com/yangshuai2022-star/power-design-toolkit/releases)中的桌面包具有各自版本范围，**不能据此认为包含本分支的 T22/T23/T24**。

### 可选接口与开发环境

```bash
# Web：启动后访问 http://127.0.0.1:8000
python -m pip install -e ".[web]"
power-design-web

# MCP：默认本机 stdio
python -m pip install -e ".[agent]"
power-design-mcp

# 测试、GUI、Web、Agent 与可选研究依赖
python -m pip install -e ".[dev,gui,web,agent,research]"
python -m pytest
```

主命令还包括 `llc-design`、`pfc-design`、`pfc-control-lab`、`vienna-control-lab`、`power-control-tools` 和 `power-control-codegen`。接口和研究数据要求见[文档索引](docs/README.md)。缺少可选原始数据或外部模拟器时，对应功能有额外条件。

## 验证记录与工程边界

[拓扑扩展审查记录](docs/TOPOLOGY_EXPANSION_REVIEW.md)记载了此分支功能的既有软件验证：

- 独立公式、数值积分、KCL/KVL、周期性、电荷与能量平衡，以及越界拒绝检查。
- 实际 CLI/桌面入口、器件编辑后重算、保存重开、当前报告，以及原 T01/T22 的兼容回归。
- 在 Windows 11、Python 3.12.2、PySide6 6.11.2、原生 Windows Qt 平台下，相关回归集合 **647 passed、1 deselected**；另有 125%/150% 窄窗口检查。记录中也保留了 offscreen 字体差异与旧基线复现结果。

这是已记录的**相关拓扑扩展回归**，不是本次中文文档修改后重新运行的全仓测试，也不是新安装包、所有平台或硬件资格验证。Linux `QT_QPA_PLATFORM=offscreen` 检查不能替代 Windows 原生界面证据；同样，原生 GUI 检查不等于安装包验证。

| 证据类型 | 能说明什么 | 不能推出什么 |
| --- | --- | --- |
| 数值与软件回归 | 在给定模型域和误差容限内可复现 | 电路已实测、完整效率或安全性已验证 |
| 仿真器执行/模型对比 | 相应软件链已运行并可比较 | 厂商器件非线性模型或实物一致性 |
| 主机 C99 编译/运行 | 指定控制系数及软件执行语义的对照 | MCU 外设、ISR 时序或板级 PWM/ADC 驱动已验证 |
| 台架与示波器数据 | 需要独立原始测量和测试条件 | 没有测量时保持未知，不能用软件 PASS 替代 |

本分支的新增计算使用公开资料，不要求用户提供示波器波形，也不声称新增硬件实测。缺失损耗、热/EMI、保护和真实换流证据仍应按未知处理。软件验证不会扩大模型的声明工作域。

原有大型工具箱的各阶段测试、已知缺项和版本绑定结果分别见[功率级验证](docs/PSD_VALIDATION_REPORT.md)、[控制扩展验证](docs/CONTROL_FANOUT_VALIDATION.md)和[工程验证策略](docs/ENGINEERING_VALIDATION.md)。旧版本测试数字不能自动标注为当前源码的全量结果。

## 工程原则、数据与项目文件

1. **共享计算内核。** GUI、CLI 和已有 API 消费相同计算结果，避免波形、应力与报告各用一套方程。
2. **保留精确 H(z)。** 离散控制器使用实际 `b/a` 系数；后级不悄悄重新拟合 PI/PID 或再次离散化。
3. **模型域明确。** FHA、HB、开关时域、实测 FRA、频域小信号和 ngspice 回答的问题不同。
4. **来源与未知项可追踪。** 器件、材料、控制器、输入和结果有对应身份；改动后必须重新计算。

FRA 导入需要明确选择测量含义：被控对象响应或包含原控制器的完整环路。完整环路先去嵌入原控制器，原始复数测量点仍是交越频率与稳定性指标的依据，拟合模型不覆盖原始测量。磁件目录中的几何、可用性、材料公式和来源冲突也保持分开，不把参考记录当作已验证选型。

参见[项目来源契约](docs/PROJECT_PROVENANCE.md)、[工程数据策略](docs/ENGINEERING_DATA.md)、[参考设计与证据矩阵](reference_designs/README.md)。原始第三方资料是否随仓库提供，以各模块说明为准；不得把不存在的数据或未测条件补写为已知值。

## 目录导航

```text
power_stage_design/    功率级、波形、原理图、模拟环路、工具箱、项目与报告
dab_design/            DAB TPS、约束优化、采样电压控制及 GUI
llc_design/            LLC、磁件、器件、控制、GUI 与报告
pfc_design/            TTPL、Vienna、两电平 dq、PLL 与应力/损耗
power_control_tools/   通用控制器、滤波器与 FRA
power_codegen/         可移植 C99 控制代码
power_sim/             数字执行语义及 LLC/PFC SPICE 接口
power_agent/           确定性 Agent 包装与 MCP 服务
backend/、webapp/      共享 API 与 Web 前端
examples/              可复算输入与代码示例
engineering_data/      跨工作区工程数据目录
reference_designs/     可追踪工程案例与证据矩阵
docs/                  模型、架构、来源、验证与部署说明
```

现有 LLC/PFC/控制/FRA 界面与帮助支持中、英、日、韩；功率级新表单以简体中文及稳定的英文拓扑标识为主，未宣称完整多语言覆盖。`Bode`、`H(z)`、`C99`、`Kp`、`PM`、`GM` 等工程标识保留原名。

## 反馈与许可证

版权及修改记录见 [COPYRIGHT.md](COPYRIGHT.md)。

反馈问题时请提供分支/提交、工作区与拓扑、可复算输入、预期与实际结果，以及相关导出或截图。不要提交公司资料或其他无权公开的数据。

项目采用 **GNU GPL v3.0（GPL-3.0-only）**。完整许可原文见 [LICENSE](LICENSE)；原英文 README 见 [README.en.md](README.en.md)。本次中文说明不改动许可原文或第三方版权声明。
