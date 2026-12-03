# 离线计算运行时

原生应用内置现有 Python 计算源码和固定版本的 Pyodide 运行时。数值计算在模块化 Web Worker 中执行，不占用界面主线程。应用运行时不启动 Python HTTP 服务，也不使用 CDN。

## 重新构建

在本目录执行 `npm ci`，然后执行 `npm run build`。包装脚本在 Windows 上使用 `python`，其他系统使用 `python3`；可通过 `PYTHON` 指定 Python 3.10+ 可执行文件。构建所用宿主 Python 仅依赖标准库。

首次构建严格下载 `runtime-lock.json` 记录的依赖包和字体，逐项验证 SHA-256，再复制到 `public/runtime`、`public/fonts` 和 `public/licenses`。后续构建复用通过校验的本地资源。`python3 scripts/bundle_runtime.py --refresh-lock` 是显式维护依赖锁文件的操作，不属于普通构建步骤。

`public/python-source.zip` 包含计算包、公开数据库与算例、桥接源码、GPL 许可证和相关声明。ZIP 内的时间戳与文件顺序固定。`public/runtime-manifest.json` 记录源码归档哈希、构建来源提交/源码树，以及每个打包运行时资源的哈希和大小。生成的运行时资源不纳入 Git；`runtime-lock.json`、npm 锁文件、源码和构建脚本纳入版本管理。分发二进制时必须同时提供对应源码和声明。

## Worker 协议

创建 Worker：

```javascript
new Worker(new URL('worker.js', document.baseURI), {type: 'module'})
```

请求格式为 `{id, action, payload}`；回复格式为 `{id, ok, action, result, files, stdout, warnings, error?}`，不额外套一层结果对象。`init` 启动运行时；`catalog` 列出实际可用的本地操作与可编辑算例，且不加载数值库。进度事件格式为 `{type:'progress', message}`。

请求按顺序执行。用户项目和生成的报告位于 `/mobilefs`，通过 IndexedDB/IDBFS 持久保存。仅在持久化完成后返回响应；存储失败会返回错误。取消计算时终止 Worker 并创建新 Worker。启动后会恢复已完成保存的文件。原生应用的导出/分享由界面层调用 Capacitor filesystem/share 插件完成。

数值库按需从安装包资源加载。Worker 拒绝协议或主机与自身资源来源不同的 fetch 请求，不会退回到外部依赖下载。Node 测试将所有 fetch 替换为错误，并直接从磁盘读取实际打包资源。

## 验证命令与证据范围

- `npm run test:runtime`：检查运行时启动与模块目录。
- `npm run test:coverage`：逐项运行所有公开算例，每个请求使用独立 Worker，限时 60 秒；有限 Coss PSFB 求解器限时 600 秒。超时记录为“未验证”，随后继续执行其他算例。
- `node scripts/test-runtime.mjs --catalog-sweep`：通过与 WebView 相同的计算引擎运行所有公开算例，不设时间上限，并输出 JSON 结果摘要；也可改为传入一个包含请求对象的 JSON 文件。

浏览器测试另外覆盖 Worker 持久化、窄屏界面、报告与外部网络请求拦截。**Node/WASM 软件测试、浏览器检查、原生 WebView 测试和真实手机测试属于不同证据层级**，前一层通过不能替代后一层。具体已完成与未完成项目见[手机版验证记录](../docs/MOBILE_VALIDATION.md)。

## 功能边界

应用保留各工程模型的适用域及未知损耗项。数值计算结果不是物理测量。手机运行时不包含 gcc/ngspice 等宿主可执行程序或共享库；生成 C99 或网表不等于完成编译或开关仿真。Qt 桌面窗口、硬件/仪器连接、远程 MCP 服务和在线更新检查不属于离线数值运行时。

PDF 生成（`fpdf2`）、电子表格（`openpyxl`）和 PDF 文本提取（`pdfminer.six`）均在本地打包。所选官方 Pyodide 发行版不提供 `pdfplumber` 所需的原生 `pypdfium2` 页面渲染器，手机模块目录不得宣称该渲染器可运行。用于中文报告元数据的 Noto Sans SC 字体按 SIL Open Font License 随包分发。

官方参考：[Pyodide 部署](https://pyodide.org/en/stable/usage/downloading-and-deploying.html)、[模块 Worker](https://pyodide.org/en/stable/usage/webworker.html)、[加载自定义 Python 代码](https://pyodide.org/en/stable/usage/loading-custom-python-code.html)、[Capacitor](https://capacitorjs.com/docs)。
