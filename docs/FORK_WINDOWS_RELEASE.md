# 本 fork 的 Windows 拓扑预发布

这是 `2331701435/power-design-toolkit` 的独立 Windows x64 预览构建流程。
它不修改上游 `build-release.yml`、不恢复上游自动发布、不改 `main`，也不改变
基础应用版本 `9.9.0`。手机项目版本与这个桌面构建无关。

发行标识采用 **`desktop-v9.9.0-topology-alpha.2`**，与上游 `v9.9.0` 区分。
应用显示的基础版本用于原项目兼容性；下载资产、包内 `FORK_RELEASE.json` 和
机器验证记录同时列出 fork 仓库、独立发行标识、完整源码提交和 Git tree。
不能仅依据界面中的 `9.9.0` 判断这个包的来源。

## 下载和使用

在[本次 Windows 预发布页](https://github.com/2331701435/power-design-toolkit/releases/tag/desktop-v9.9.0-topology-alpha.2)下载一种发行文件和 `SHA256SUMS.txt`。在 PowerShell 中用 `Get-FileHash -Algorithm SHA256 文件名` 核对下载内容。

**安装版**　运行 `PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2-Setup.exe`，按向导安装至当前用户的程序目录。开始菜单会出现“电源设计工具箱（拓扑扩展版）”，桌面图标可选。需要移除时，在 Windows 设置的“已安装的应用”中卸载。

**便携版**　完整解压 `PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2.zip` 到新目录，保留 `_internal`，双击 `PowerDesignToolkit-Fork.exe`。旧版解压目录可独立保留。旧项目可直接打开，建议把自己的文件存放在文档目录。

## 覆盖保护与恢复

功率级设计的“保存项目”会先校验拟覆盖的内容。假设项目是 `电源.json`，每次成功覆盖前都会在同目录的 `电源.json.backups` 下保存按时间命名的原始 JSON，写入后逐字节回读核对。备份保留在本机，应用不会自动清理，需随项目一起归档。

点击“打开备份”，选中历史文件后应用会校验并重算。确认结果再另存或覆盖原项目。打开操作本身不会回写。如果旧项目损坏、版本不支持、备份失败或检测到保存期间目标变化，原文件保留，当前设计可以换一个文件名保存。该保护适用于功率级桌面项目。命令行、报告导出和其他工作区沿用原来的文件操作。

## 使用范围

包未签名，Windows 可能显示 SmartScreen 提示。fork 启动入口停用指向上游的
自动更新；后续更新请手动从本 fork Releases 获取。原源码启动入口的更新策略不变。
基础界面和数值计算无需另外安装 Python。GCC、ngspice/libngspice 不属于此 ZIP 的内置工具；使用相应编译或电路仿真功能时，仍需另装并配置。生成 C99 文本或 SPICE 网表不等于在使用者电脑上完成编译或仿真；本次 CI 的相关证据绑定其 Windows runner 环境。

公开算例在 `_internal/fork_examples/power_stage_design`，模型说明与许可在
`_internal/fork_docs`，安装目录和便携版根目录包含中文使用说明、版权、GPL-3.0 及第三方许可。

## 构建与审查

`.github/workflows/fork-windows-preview.yml` 仅允许本 fork 的
`feat/topology-expansion` 分支相关路径 push 触发。提交应包含 workflow、打包脚本
和这份说明。Actions 若首次被 fork 禁用，先在仓库 Actions 页面启用；启用后推送
实际构建提交。失败可从作业页面 **Re-run failed jobs** 重试同一 SHA；修复源码后应
提交新的 SHA，不能继续引用旧提交的证明。

作业只具备 `contents: read` 权限，输出 artifact，**不会创建 tag、Release 或 PR**。
同一次运行包含三组 Windows 回归，以及独立的打包与安装测试。发布时核对全部作业状态、三份测试报告和以下七份发行文件。

- Windows x64 安装程序和便携 ZIP
- `installer-proof-Windows.json`、`bundle-proof-Windows.json` 和 `archive-proof-Windows.json`
- `FORK_RELEASE.json` 和 `SHA256SUMS.txt`

安装验收使用一次性的 Windows 环境，逐项比对文件及快捷方式，启动安装后的程序运行原生图形自测，再卸载并检查额外保存的用户文件仍在。发布脚本仅处理对应提交的预发布，保留已有版本。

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
全部回归和安装测试成功后才发布。

这些是软件/打包证据。T22/T23 的理想正电流 CCM 与 T24 的受限稳态模型仍有明确边界，
未做硬件实测；缺失损耗保持未知，有源钳位反激不保证 ZVS。
