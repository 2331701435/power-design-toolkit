# 本 fork 的 Windows 拓扑预发布

这是 `2331701435/power-design-toolkit` 的独立 Windows x64 预览构建流程。
它不修改上游 `build-release.yml`、不恢复上游自动发布、不改 `main`，也不改变
基础应用版本 `9.9.0`。手机项目版本与这个桌面构建无关。

发行标识采用 **`desktop-v9.9.0-topology-alpha.1`**，与上游 `v9.9.0` 区分。
应用显示的基础版本用于原项目兼容性；下载资产、包内 `FORK_RELEASE.json` 和
机器验证记录同时列出 fork 仓库、独立发行标识、完整源码提交和 Git tree。
不能仅依据界面中的 `9.9.0` 判断这个包的来源。

## 下载和使用

预定发行资产是 `PowerDesignToolkit-Fork-Windows-x64-topology-alpha.1.zip`。
**只有对应 Windows Actions 作业成功后，才有可发布的文件。** 不能用历史源码
测试或已有 Windows GUI 截图替代新包的运行证据。

这是完整的**免安装解压版**，不是 MSI/EXE 安装器：

1. 在本 fork 的 GitHub Releases 下载 ZIP 和 `SHA256SUMS.txt`。
2. 用 PowerShell `Get-FileHash -Algorithm SHA256 <下载文件>` 核对摘要。
3. 将整个 ZIP 解压到可写目录，双击 `PowerDesignToolkit-Fork.exe`。
4. 保留同目录中的 `_internal`，不能只复制一个 exe。

包未签名，Windows 可能显示 SmartScreen 提示。fork 启动入口停用指向上游的
自动更新；后续更新请手动从本 fork Releases 获取。原源码启动入口的更新策略不变。
基础界面和数值计算无需另外安装 Python。GCC、ngspice/libngspice 不属于此 ZIP 的内置工具；使用相应编译或电路仿真功能时，仍需另装并配置。生成 C99 文本或 SPICE 网表不等于在使用者电脑上完成编译或仿真；本次 CI 的相关证据绑定其 Windows runner 环境。

公开算例在 `_internal/fork_examples/power_stage_design`，模型说明与许可在
`_internal/fork_docs`，ZIP 根目录另附中文使用说明和 GPL-3.0 许可。

## 构建与审查

`.github/workflows/fork-windows-preview.yml` 仅允许本 fork 的
`feat/topology-expansion` 分支相关路径 push 触发。提交应包含 workflow、打包脚本
和这份说明。Actions 若首次被 fork 禁用，先在仓库 Actions 页面启用；启用后推送
实际构建提交。失败可从作业页面 **Re-run failed jobs** 重试同一 SHA；修复源码后应
提交新的 SHA，不能继续引用旧提交的证明。

作业只具备 `contents: read` 权限，输出 artifact，**不会创建 tag、Release 或 PR**。
发布者应下载成功作业的 `fork-windows-x64-<完整 SHA>` artifact，核对内部五个发行文件：

- Windows ZIP；
- `bundle-proof-Windows.json`；
- `archive-proof-Windows.json`；
- `FORK_RELEASE.json`；
- `SHA256SUMS.txt`。

确认源码提交与待发布 tag 指向一致后，再手动创建本 fork 的 GitHub **Pre-release**，
上传这五个文件，说明它是未签名的 Windows 预览解压版。不要将这个 tag 标记为上游
正式发布，也不要将未完成的 macOS、iOS 或硬件验证写成已通过。

## 实际门禁与证据范围

Windows runner 使用现有 Python 3.11、PySide6 6.11.2 基线，并记录完整依赖版本。
原生数值、GUI、C99、工程数据和打包合约测试使用 `QT_QPA_PLATFORM=windows`。
文件选择器自动化使用真实 Qt widget 对话框与 Windows 图形后端；未验证 Windows 系统原生文件选择器。
保留原发布流程的原生优先测试集合，同时加入 T22、T23、T24、项目和损耗专项回归。
这是明确列出的 Windows 预发布资格检查，不等同于上游 Linux/macOS/Windows 全量发布。

随后用 PyInstaller 构建真实 exe。`--self-test` **完整执行原冻结自测**，包括六个工作区、
旧拓扑、环路、磁件和工程数据；再通过真实控件打开包内五份拓扑算例，校验所有分支波形、
独立数值、器件编辑失效与重算、保存重开、报告一致性、域外拒绝和旧 T01 隔离。
原冻结自测保留现有 offscreen backend；另一次 `--fork-self-test` 明确使用 Windows
原生 backend。两次都在源码目录之外运行，并检查导入来源在冻结包内。

ZIP 只有在上述程序真正成功退出并产生新证明后才生成。归档门禁重新检查 CRC、exe
摘要、公开算例/模型说明/许可摘要、工程品牌数据和完整源码绑定，再输出 SHA-256 清单。
所有结果保存在本次 Actions artifact；失败作业不提供“已验证包”。

这些是软件/打包证据。T22/T23 的理想正电流 CCM 与 T24 的受限稳态模型仍有明确边界，
未做硬件实测；缺失损耗保持未知，有源钳位反激不保证 ZVS。
