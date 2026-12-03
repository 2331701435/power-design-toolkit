# 离线计算适配层

`mobile_bridge.catalog()` 返回实际注册的动作和算例，不导入数值库或 GUI 包。`dispatch(request)` 与 `dispatch_json(request_json)` 直接调用原有 Python 计算核心。请求使用 SI 单位和白名单中的 `action`，不会启动命令行外壳、HTTP 服务或 Qt 应用。

## 响应约定

```json
{"ok": true, "action": "powerstage.calculate", "result": {}, "files": [{"path": "exports/report.html", "mime": "text/html", "size": 123}], "stdout": "", "warnings": [], "elapsed_s": 0.1}
```

失败响应保留 `ok:false` 和 `error:{type,message}`；CLI 失败还保留退出码及原输出。`ok` 只表示调用完成，不表示设计可行、稳定性目标达成或硬件通过验证；这些状态仍在原计算结果中。

`catalog.modules[].examples[].request` 是可编辑、可执行的请求，各算例 ID 全局唯一。`result.plots` 使用 `{title,x,x_unit?,x_scale?,traces:[{name,y,unit?}]}`。原始计算结果保留在 `analysis` 或相应具名字段。非有限输出数值会变为 `null` 并附带明确警告；缺失量仍是 `null`，不会改成零。

## 文件、项目与命令

用户数据位于 `/mobilefs`，主机测试时可用 `MOBILE_FS_ROOT` 指定位置。`files.write` 接受 UTF-8 文本或 base64，`files.read` 支持两种编码，`files.list` 返回递归的相对路径。导入的 PSD 项目经过原有严格读取器并重新计算，报告调用桌面报告代码。持久化与系统分享由 JavaScript/原生宿主负责，本模块本身不会让 MEMFS 自动持久保存。

高级 `cli` 动作接受参数数组和目录中已注册的工具箱命令，使用 Click 进程内运行器。所有用户文件路径（含旧式字符串 `--csv` / `--save-plot` 参数）都限制在手机文件系统内。原生子进程被禁止，gcc/ngspice 探测明确返回不可用。生成 C99 文本不代表编译验证。独立 PSD CLI 只提供 `PROJECT --report OUTPUT.html` 形式。

`mobile_toolbox.py` 与 `mobile_engineering.py` 为工程计算器、FRA、磁件/数据、三相 PFC/PLL、DAB 控制/优化、准 PR、现有 LLC/TTPL/Vienna 会话以及数字执行运行时提供动作。运行时的一阶对象演示是调度验证用的近似对象，不是 SPICE。

## 回归与适用范围

在仓库根目录运行主机回归：

```sh
PYTHONPATH=mobile/python:. python -m pytest mobile/python/tests mobile/tests/test_toolbox.py
```

`tests/cpython_examples.json` 记录实际主机算例运行及修正。这些记录不构成 WebAssembly、Android、iOS、仪器或硬件验证。原生 ngspice、主机编译器执行、Qt 桌面窗口、在线目录检索和 pdfplumber/pypdfium2 渲染明确不属于此运行时。通过 fpdf2 生成 PDF 报告是另一项能力；Unicode 元数据需要随包的合适字体。

## 用户资料与旧项目兼容

`mobile_library.py` 沿用原有每用户 MOSFET/磁芯覆盖格式，保存在 `user-libraries/`，并独立保存来源记录。支持创建、读取、更新、删除、导入、导出及使用所选记录实际计算。LLC 选择通过已有环境覆盖传入普通 LLC 分析；PFC MOSFET 通过 TTPL 损耗核明确评估，旧 PFC CLI 仍使用其原内置 MOSFET 数据库。用户磁芯分析要求精确匹配材料拟合，不能用原有通用回退替代。

`mobile_transport.py` 的数字类型元数据保留数值为整数的 Python 浮点数跨 JavaScript JSON 传输后的类型，因此历史项目身份不变。原始桌面项目文本通过 `project.prepare` 导入，编辑时保留返回的请求元数据。这些元数据只恢复数值类型，不恢复旧数值，也不绕过过期结果检查。
