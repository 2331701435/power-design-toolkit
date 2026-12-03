这是用户 fork 的 **Windows x64 拓扑扩展预发布**。基础应用版本仍为 `9.9.0`，独立发行标签为 `desktop-v9.9.0-topology-alpha.1`。原版 `main` 保持不变。

## 下载和运行

1. 下载 `PowerDesignToolkit-Fork-Windows-x64-topology-alpha.1.zip` 和 `SHA256SUMS.txt`，核对 SHA-256。
2. 完整解压，保留 `_internal` 文件夹，再运行 `PowerDesignToolkit-Fork.exe`。
3. 基础界面和数值计算无需另装 Python。这是未签名的免安装解压版，不是 MSI/EXE 安装向导；GitHub 自动生成的源码压缩包也不是可执行程序。

更新请手动从本 fork 的 Releases 下载；本入口停用了指向上游的自动更新。包内 `FORK_RELEASE.json` 记录完整源码提交、Git tree 和发行标识。

## 本版内容

- 独立 T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激，以及公开算例。
- 中文首页、文档索引和使用、发布说明。
- 原 T01 二极管 Buck 与旧项目兼容性回归。

## 本次 Windows 验证

- [Windows Actions 验证记录](https://github.com/2331701435/power-design-toolkit/actions/runs/47027673000)：853 项通过、1 项跳过，0 失败。跳过项为显式选择才执行的耗时 PSFB finite-Coss 联合尺寸测试，本版没有执行该项。
- 实际 Windows EXE 完成原有六工作区的完整冻结自测，并单独完成 Windows Qt 图形后端下的 T22/T23/T24 五个公开算例自测；器件编辑重算、波形数据、保存重开、HTML 报告及旧 T01 身份检查通过。
- 应用源码提交：`4df6e2f9f212776458086b742c91851d2b9c5739`；Git tree：`84753089fe7670f0ef4fa137c7969c782000dd5c`。本发行标签固定到该已测试应用提交。
- 原始 CI 包复核通过 ZIP CRC、EXE 摘要与 12 项内置资源摘要。发布时仅追加 Qt/PySide6 同版本上游许可文本和来源清单；原有全部 ZIP 成员内容、EXE、运行库、模型、`FORK_RELEASE.json` 与冻结测试证明保持原字节，重新生成归档证明与校验和。
- 许可整理和发布脚本提交：`{{PUBLISH_COMMIT}}`，位于独立 `release/windows-alpha1` 分支；这一步没有重新编译应用，也不算另一次 GUI 自测。
- 最终 Windows ZIP SHA-256：`{{ZIP_SHA256}}`。

文件选择器自动化使用真实 Qt widget 对话框和 Windows 图形后端，未验证 Windows 系统原生文件选择器。这些是软件与打包证据，不代表在用户电脑或硬件电路上完成实测。

## 使用范围

模型保留各自的适用域；缺失损耗保持未知，不按零计入完整效率；有源钳位反激不保证 ZVS。GCC、ngspice/libngspice 未内置，相关编译或电路仿真功能需要另装工具。

发行附件共五份：Windows ZIP、`bundle-proof-Windows.json`、`archive-proof-Windows.json`、`FORK_RELEASE.json`、`SHA256SUMS.txt`。本次不发布 macOS；[Android 离线测试版](https://github.com/2331701435/power-design-toolkit/releases/tag/mobile-v0.1.0-alpha.1) 单独提供；iPhone 仍无签名 IPA。

原作者杨帅。附项目 GPL 许可证；完整对应应用源码保存在同一发行标签下。追加的 `THIRD_PARTY_LICENSES` 目录保留同版本 Qt/PySide6/Shiboken 的上游许可文本、元数据和来源校验清单；商业许可文本本身不授予商业授权。
