# 离线手机版验证记录

当前交付为 Android **开发测试包**及 iOS 工程。计算核心与浏览器回归已通过；Android 原生计算/分享及 iPhone 构建/签名/真机验证尚未完成。不得把安装包构建成功当作手机运行通过。

桌面基线为 `5269d9697c965af2435c111591c6bb90e9ef314d`；移动分支为 `feat/mobile-offline`。原桌面计算源码未修改，新增代码位于 `mobile/`。安装包中的 Python 源归档 SHA-256 为 `133df994e698b7cd50a425c95454e0ff0ceb8fdb400273848b05ce0463f7923b`，测试和 APK 逐文件校验都绑定到此归档。归档清单中的 base_commit 记录桌面基线；实际适配源码以归档哈希及此分支对应源文件为准。

| 验证层 | 实际结果 | 范围 |
| --- | --- | --- |
| 原拓扑核心回归 | 145 项通过 | T22/T23/T24、损耗及项目；旧 T01 CLI HTML 报告另实际生成 |
| Python 移动适配 | 164 项通过 | 22 模块、项目/用户库、FRA、引导候选、类型传输及错误门禁 |
| 包内 Pyodide | 136 / 136 算例通过 | 禁止 fetch，全部依赖从本地文件读取；逐例记录见下方 JSON |
| 动态引导流程 | LLC/TTPL 两条通过 | 实际 candidate→JavaScript→Apply→replay；篡改目标仍拒绝 |
| 浏览器 Worker | 16 项通过 | 本地资源、数值、旧工程身份、保存及跨 Worker 重启恢复 |
| 手机尺寸浏览器界面 | 24 项通过 | 360/390/430/768px、计算、取消、保存重开、旧项目/建议导入、跨模块保存、原理图与许可证 |
| Android APK 封装 | 通过 | v2 签名、minSDK26/targetSDK37、无 INTERNET 权限，184 运行时资源与 193 网页文件逐项相同 |
| Android 原生运行 | **未通过验证** | 候选 APK 安装成功并接受启动请求；模拟器出现系统 ANR 及 WebView 渲染进程 SIGTRAP，原生计算和分享未验证 |
| iPhone | **工程已生成** | 无 Mac/Xcode 与签名环境，未编译、未签名 IPA、未真机测试 |

Android 测试环境为无 KVM 的 API35 Google APIs x86_64 软件模拟器，WebView 124.0.6367.219。独立最小 WebView 对照也未取得可靠结论，不能确认崩溃原因或泛化真机表现。最终重新打包的 APK 未再次装入此不稳定环境。后续应在真实 Android 手机或稳定的硬件加速模拟器上完成首次启动、断网计算、文件导入/分享和冷启动恢复验证。

浏览器导出检查验证了由实际按钮生成的 JSON/HTML 内容。此环境连最小下载示例也会取消，故没有据此宣称操作系统收到下载文件。手机系统分享同样尚未验证。

有限 Coss PSFB 在独立离线测试中完成约需 177 秒，最终并行负载下约 291 秒；最初 60 秒预算不足，扩展至 600 秒后通过。这不是手机耗时承诺，界面支持停止并重建计算线程。

原生 gcc/ngspice、硬件采集、在线检索/网络服务、Qt 窗口及 pdfplumber/pypdfium2 原生页面渲染不在本版离线实现内。代码/网表输出不等于编译或仿真验证；完整模型适用域和未知损耗仍保留。旧 PFC MOSFET CLI 使用原有内置库，用户参数通过独立库评估入口绑定原计算核。

- [机器可读总记录](../mobile/validation/summary.json)
- [136 个算例逐项记录](../mobile/validation/wasm-examples.json)
- [Python 测试命令与源文件哈希](../mobile/python/tests/validation_summary.json)
- [JSON 类型及旧工程身份兼容](../mobile/COMPATIBILITY.md)
- [安装及使用](../mobile/README.md)
- [重新构建、签名和平台要求](MOBILE_BUILD.md)
