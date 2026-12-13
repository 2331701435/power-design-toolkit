**Windows x64 拓扑扩展版 9.9.0 alpha.2** 新增中文安装向导、功率级项目备份和恢复。原来的免安装 ZIP 继续提供。

## 下载与使用

- **安装版** 下载 `{{SETUP}}`，为当前用户安装。安装向导可选桌面快捷方式，安装后可从开始菜单启动，在 Windows 应用列表中卸载。
- **免安装版** 下载 `{{ARCHIVE}}`，完整解压到可写目录，保留 `_internal` 文件夹，运行 `PowerDesignToolkit-Fork.exe`。
- 两种方式均未签名。请用 PowerShell 的 `Get-FileHash -Algorithm SHA256 文件名` 对照 `SHA256SUMS.txt`。基础界面和计算无需另装 Python。后续更新请从本仓库的 Releases 下载。

## 本次变化

- 功率级窗口覆盖保存前校验原项目，上一版存入同目录的 `项目文件名.backups` 文件夹。点击“打开备份”可重算旧版本。目标文件损坏、版本无法识别、保存期间检测到文件被改动或备份失败时，停止本次覆盖。
- 桌面启动器、工具栏、F1 帮助、“关于”及导出报告不再展示个人署名、联系方式和推广二维码。版权和许可说明保留在发行文件中。
- 保留 T22 同步 Buck、T23 四开关非反相 Buck-Boost、T24 有源钳位反激和旧 T01 二极管 Buck 的项目兼容性。模型缺少的数据仍标为未知，有源钳位反激不保证 ZVS。

## 验证和源码

[Windows 构建与回归记录](https://github.com/2331701435/power-design-toolkit/actions/runs/{{RUN}}) 共 {{TOTAL}} 项，{{PASSED}} 项通过，0 失败，{{SKIPPED}} 项跳过。{{SKIP_NOTE}}

Windows runner 运行了六个工作区的完整打包自测及五个扩展拓扑算例的图形界面自测。自动安装后逐一核验 {{INSTALLED}} 个文件、开始菜单与桌面快捷方式，运行安装目录中的程序，确认卸载后保留额外创建的测试项目。以上为软件验证，未在电路硬件上实测。安装流程采用静默自动测试，未逐页操作安装向导。GCC、ngspice 和 libngspice 需另行安装。

[对应源码](https://github.com/2331701435/power-design-toolkit/tree/{{SOURCE}}) 固定在本次应用提交 `{{SOURCE}}`。基础应用版本保持 9.9.0，发行标签为 `desktop-v9.9.0-topology-alpha.2`。许可证与依赖说明见 `LICENSE` 和 `THIRD_PARTY_LICENSES`。附件中另有构建身份、应用自测、归档校验、安装验证记录及校验和。

- 安装包 SHA-256 `{{SETUP_SHA}}`
- ZIP SHA-256 `{{ZIP_SHA}}`
