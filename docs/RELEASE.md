# 桌面正式版发布流程

> 本文件保留原上游 **桌面 `v*` 正式版**的发布规范，要求 Windows x64 和 macOS Apple Silicon 双平台完整验收。用户 fork 按明确范围制作的独立预发布，不冒用该双平台正式版结论：手机版见[手机预发布说明](https://github.com/2331701435/power-design-toolkit/blob/feat/mobile-offline/docs/MOBILE_RELEASE.md)，Windows 独立预发布见[拓扑扩展分支的 Windows 发布说明](https://github.com/2331701435/power-design-toolkit/blob/feat/topology-expansion/docs/FORK_WINDOWS_RELEASE.md)。各独立预发布的可用附件、源码身份和未验证项，以对应发行页面为准。

Power Design Toolkit 的桌面正式版使用版本标签，并在完整 GitHub Release 中同时提供 Windows x64 与 macOS Apple Silicon 安装包。版本修改必须先通过候选评审，再进入 `main`。已经公开的标签不得移动。

<a id="version-and-source-contract"></a>
## 版本与源码约定

| 项目 | 权威来源 |
| --- | --- |
| 产品版本 | `pyproject.toml` 中的 `[project].version` |
| 运行时版本 | `llc_design.__version__`，必须与产品版本一致 |
| 版本回归 | `llc_design/tests/test_version.py` |
| 正式版标签 | `v{version}` |
| 发行内容 | 已评审的源码树、`CHANGELOG.md` 和两个通过验证的平台安装包 |

<a id="mandatory-release-scope-preflight"></a>
## 发布范围的必做预检

构建通过却使用了错误的源码树，不能算发布完成。

1. 固定当前 `main` 和本次发布必须包含的功能分支提交。查看实际差异，不根据分支名称猜测，也不把无关分支全部合入。
2. 确认候选包含全部预期功能。合并后检查提交祖先关系；采用 squash/cherry-pick 时，检查补丁或文件内容等价性。
3. 对该候选执行完整回归和规定的仿真器/GUI 检查。候选变化后，需要新的证据。
4. 打标签前，在候选中统一安装包、运行时、测试、README 和 CHANGELOG 的版本。
5. 确认最终标签指向已评审的合并提交，且两个平台附件均来自对应的构建运行。

V9.4 的历史必需功能提交 `ae58161b11c4246e7a81e25b25a9260ec065030d` 通过 PR #22 集成；PR #23 修复打包和发布验证，没有改变功率或控制算法。已公开的 v9.3.x、v9.4.0 标签保持不变。v9.4.0 是由 9.4.1 修正版接替的不完整发行，不能通过覆盖原标签纠正。

以上预检是持续维护的人或 Agent 的职责；CI 无法自行推断用户希望发布哪个功能分支。

<a id="supported-publish-path"></a>
## 支持的正式发布路径

工作流：[build-release.yml](../.github/workflows/build-release.yml)。

```text
已评审、版本元数据一致的 PR
  → 完整 PR 测试及要求的真实 ngspice 检查
  → 合入 main
  → main 完整回归及实际仿真器验收
  → Windows 与 macOS 平台回归及 PyInstaller 打包
  → 两个平台的实际打包可执行程序验证
  → 创建带注释的 vX.Y.Z 标签并触发标签工作流
  → 对标签源码再次执行回归、原生构建和打包程序验证
  → 检查归档、资源与校验值
  → 把两个平台安装包及证据上传到草稿发行
  → 核对远端附件名称、大小与 SHA-256 摘要
  → 发布完整发行
```

原生 `build` 矩阵任务既用于 PR/main 验收，也用于标签和手动触发；main 自动打标签任务必须等待两个原生构建均成功。`build` 矩阵只有仓库只读权限，不能发布 Release。唯一的 `publish` 任务依赖 `test` 成功和完整 `build` 矩阵成功；任何平台失败或被跳过，都阻止该正式版发布。

<a id="frozen-executable-verification"></a>
## 打包可执行程序验证

GUI 扩展依赖把 PySide6 固定为 **6.11.2**，同时使用版本匹配的 Shiboken、Essentials 和 Addons。这是文档记录的上次成功发布的 Qt 基线（v9.7.0）。失败的 9.8 候选曾因依赖未限定上界而选中 6.12.0：Python 3.11 完成全部断言后，在垃圾回收期间因 `none_dealloc` 中止。Python 3.12 单独通过，不能证明该组合合格。

在独立 Python 3.11 探针中，保留 500 个 `QObject.property()` 返回的缺失属性结果时，6.12.0 没有对应增加 `None` 引用计数，释放结果及解释器退出时中止；6.11.2 则正确计数并正常退出。原生对象所有权回归故意采用子进程，并保留 Python 3.11 CI 通道，因为 Python 3.12 的永久存活 `None` 可能掩盖此故障。只有支持平台的完整原生生命周期和打包可执行程序检查通过后，才可更新该版本固定值；不得关闭 GC 或忽略退出码来取得构建通过结果。

`packaging/verify_bundle.py` 通过 `subprocess.run` 启动**实际可执行程序**，带超时等待其结束，同时要求退出码为零，并生成一份新的 JSON 自检报告。检查在仓库工作目录之外运行，防止源码目录中的数据掩盖安装包资源缺失。

报告必须确认：预期运行时版本、打包进程状态、平台、六个工作区（LLC、PFC、Control Tools、FRA、DAB 和 Power Stage Designer）的构造/显示/隐藏，引导系统设计的构造，以及包内品牌分类数据的 SHA-256。功率级设计证据必须包含实际启动器按钮、独立验算的 Buck/Boost/Flyback 结果、Buck VMC 频率曲线，以及保存/编辑/重开/重算/HTML 报告身份。仅提供“PSD 已导入”的布尔值不够。校验值必须与检出的发布源码一致。子进程只在完成全部检查后写入成功证据。

启动可能发起真实的异步更新检查。自检会在写入成功证据前等待这些工作线程结束，正常父进程/应用退出也采用相同清理。GUI 断言完成后因仍存活的 QThread 中止，不算启动检查通过。网络检查保留规定超时，不能为取得构建证据而禁用。

验证窗口型 EXE 时，不依赖 PowerShell 启动表达式或已有的 `$LASTEXITCODE`。不得用默认值填补缺失数据，也不得关闭自检来取得构建通过结果。

共享 `engineering_data` 必须通过 PyInstaller `--add-data` 明确纳入。macOS ZIP 保留最外层 `.app` 目录。公开前，两个归档均需检查 CRC 错误、可执行文件路径和实际品牌分类数据字节。

<a id="required-public-assets"></a>
## 正式版必须公开的附件

- `PowerDesignTool-Windows-x64.zip`
- `PowerDesignTool-macOS-arm64.zip`
- `bundle-proof-Windows.json`
- `bundle-proof-macOS.json`
- `SHA256SUMS.txt`

发布从草稿状态开始。上传失败时保留草稿，不公开缺少附件的发行。重跑不能覆盖已公开的发行。历史修正版 v9.4.1 公开后，不完整的 v9.4.0 条目标记为预发布/已被替代；标签和附件仍保留以便追溯。

<a id="recovery"></a>
## 失败恢复

公开前若构建失败，通过已评审补丁修正源码；如果旧标签已经公开，使用新版本。只有无需改变检出的源码时，才适合重跑已有标签。

```bash
gh workflow run build-release.yml --ref vX.Y.Z
```

同标签重试可以替换已有草稿中的附件，但不能覆盖已公开发行，也不能绕过缺失平台、资源或摘要检查。不得为了避开失败的 CI，把本规范定义的双平台正式版手动改为只有一个平台的公开发行。用户明确选择的独立 Windows 预发布应遵循文首所链接的专用流程，并如实保留其平台范围和状态。

<a id="engineering-boundary"></a>
## 工程证据边界

回归、打包 GUI 检查和仿真器检查通过，建立的是软件证据，不是硬件验收。模型限制与 `UNKNOWN` / `APPROXIMATION` / `PARTIAL` 分类必须保持可见。见[工程验证政策](ENGINEERING_VALIDATION.md)。

<a id="power-stage-designer-990-scope"></a>
## Power Stage Designer 9.9.0 的范围

新增工作区和共享计算结果修复保留各自的拓扑、损耗和测量边界，见[功能矩阵](PSD_FEATURE_MATRIX.md)、[验证记录](PSD_VALIDATION_REPORT.md)和[剩余工作](PSD_DEVELOPMENT_STATUS.md)。集成前的 Linux 回归不能替代发布提交的原生平台证据。公开附件包含应用、新生成的验证 JSON 和校验值，不包含大型迭代开发仿真归档。
