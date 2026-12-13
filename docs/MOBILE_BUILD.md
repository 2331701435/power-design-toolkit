# 离线手机工程与构建

手机工程位于 `mobile/`，Android 与 iOS 使用相同的本地网页、Python 源码和 Pyodide/WASM 计算环境。安装后不需要 Python 服务或 CDN。构建时需要下载公开依赖；运行时的资源由安装包提供。功能覆盖和仍需外部工具的边界以手机模块目录及移动版验证记录为准，不以“已打包”代替计算验证。

## 固定版本与应用标识

- 应用名：电源设计工具箱；应用标识：`io.github.user2331701435.powerdesign`。
- Capacitor core/CLI/Android/iOS：9.0.0，插件版本锁在 `mobile/package-lock.json`。
- Android：最低 API 26（Android 8.0），编译/目标 API 37，AGP 实际选用构建工具 36.0.0（另用 37.0.0 做 APK 签名/清单核验），AGP 9.4.1，Gradle Wrapper 9.8.2，JDK 21。
- WebView：Android System WebView/Chrome 112 及以上；低版本显示本地升级提示页。
- iOS：部署目标 16.4；Capacitor 9 官方要求 macOS + Xcode 27.0 及其命令行工具，工程使用 Swift Package Manager。
- 图标和启动画面为本工程绘制的电感标记；`mobile/android/generate_icons.py` 是可选的资源再生成脚本（Pillow）。

参考：[Capacitor 环境要求](https://capacitorjs.com/docs/getting-started/environment-setup)、[Capacitor 9 升级说明](https://capacitorjs.com/docs/updating/9-0)、[Pyodide 浏览器要求](https://pyodide.org/en/stable/usage/index.html)。

## 公共资源与独立工具目录

本次 Linux 构建把工具放在仓库旁的 `../mobile-tools/`，没有更改系统 JDK 或 Android SDK：

- `android-sdk/`：官方 Android SDK command-line tools 15859902，归档 SHA-256 `4e4c464f145a7512b57d088ac6c278c03c9eea610886b35a5e0804e74eedf583`，来源 [Google 官方下载](https://dl.google.com/android/repository/commandlinetools-linux-15859902_latest.zip)。安装的平台包名为 `platforms;android-37.0`。
- `jdk-21.0.13.1+2/`：Eclipse Temurin 21.0.13.1+2，归档 SHA-256 `bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e`，来源 [Adoptium 官方发布](https://github.com/adoptium/temurin21-binaries/releases/tag/jdk-21.0.13.1%2B2)。
- `gradle-home/`：独立 Gradle 下载和编译缓存；`android-user/`：本次开发调试密钥与模拟器用户配置，均不提交 Git。

Android SDK 许可位于 SDK 的 `licenses/`，JDK 许可位于 JDK 目录，应用随包提供的第三方许可由离线资源打包脚本生成。不要将私有签名密钥或账号信息放入仓库。

## Android 构建

在具备 Node 24、Python 3、JDK 21 和 Android SDK 37.0 的电脑上：

```sh
cd mobile
npm ci
npm run build
CAP_TELEMETRY_DISABLED=1 npx cap sync android
cd android
./gradlew --no-daemon :app:assembleDebug
```

以上同步命令关闭 Capacitor 开发工具遥测。Windows PowerShell 先执行 `$env:CAP_TELEMETRY_DISABLED="1"`，再执行 `npx cap sync android`。Windows 使用 `gradlew.bat :app:assembleDebug`，并按实际安装位置设置 `JAVA_HOME`、`ANDROID_HOME`；Node/Python 命令需在 PATH 中。SDK 可以在 Android Studio 安装，或使用官方 command-line tools 安装 `platform-tools`、`platforms;android-37.0`、`build-tools;36.0.0`（APK 核验可另装 `build-tools;37.0.0`）。在受代理管理的环境中，Gradle 和 Java 下载器可能需显式设置本机代理和受信任证书，不要把这些机器专用参数提交到工程。

生成文件：`mobile/android/app/build/outputs/apk/debug/app-debug.apk`。这是开发调试签名的测试安装包，不是商店发布包。第一次安装需允许系统安装该来源的 APK；后续同一签名可以覆盖安装。不同电脑的默认调试密钥可能不同，若需连续覆盖安装，应安全保留对应调试密钥。

核验与安装：

```sh
$ANDROID_HOME/build-tools/37.0.0/apksigner verify --verbose --print-certs app-debug.apk
$ANDROID_HOME/build-tools/37.0.0/aapt dump badging app-debug.apk
$ANDROID_HOME/build-tools/37.0.0/aapt dump permissions app-debug.apk
adb install -r app-debug.apk
# 从仓库根目录验证全部离线依赖及当前网页是否原样打包
python3 mobile/android/verify_apk.py mobile/android/app/build/outputs/apk/debug/app-debug.apk \
  --sdk "$ANDROID_HOME" --web-dir mobile/dist --output apk-validation.json
```

最终合并 manifest 明确移除 `android.permission.INTERNET`，无账户、广告或云同步。WebView 通过 Capacitor 的本地资源拦截读取安装包内容，并不连接网络服务器。项目保存于应用本地；Android 自动备份关闭，卸载应用会删除本地项目，需先导出保留。

## iPhone 工程与待完成步骤

`mobile/ios/App/App.xcodeproj` 已生成；共享前端和本地运行时会在 `npx cap sync ios` 时复制进原生工程。Filesystem 使用的文件时间戳 API 声明在 `App/PrivacyInfo.xcprivacy` 中。

在 Mac 上：

```sh
cd mobile
npm ci
npm run build
npx cap sync ios
npx cap open ios
```

在 Xcode 中选择 App target、自己的 Team 与真机或模拟器，再 Build/Run。若要分发安装包，需使用自己的 Apple 签名与配置文件，通过 Xcode Archive/Export 产生 IPA 或经 TestFlight 安装。此工程没有预置账号、签名证书或发布设置。

**本次环境为 Linux，用户尚无 Mac/Apple 开发者账号：未运行 Xcode、未在 iPhone 上测试、未生成已签名 IPA。** iOS 工程与共享网页通过静态检查不等同于 iOS 原生编译成功。后续必须在实际 Mac/iPhone 上验证首次离线启动、计算、文件导入/分享、存储恢复、后台恢复与内存占用。

## 本次原生验证结果

最终 Android 调试 APK 已在 Linux 上通过 Gradle 离线构建、APK v2 签名验证、最低/目标 SDK 与权限检查，以及 184 个离线清单资源和 193 个当前网页构建文件的逐项哈希比较。FileProvider 的最终范围只有应用缓存目录 `exports/`。具体校验值保存在交付的 `apk-validation.json`，后续重建应重新生成该记录。

曾将候选 APK 成功安装到本任务的 API 35 Google APIs x86_64 模拟器（WebView 124.0.6367.219），启动请求被系统接受，但**未完成原生界面的持续运行、计算、保存重开和文件分享验证**。该云机没有 KVM，TCG 软件仿真期间出现 SystemServer 重启、System UI/Pixel Launcher 无响应，随后 WebView 渲染进程 SIGTRAP 导致工具箱进程退出。独立的极小静态 HTML WebView 对照也未得到可靠绘制结论，不能据此确定是环境或应用单方面导致。模拟器已停止；这些高负载软件仿真结果不能当作真实手机表现。

最后一次源代码更新后的最终 APK 完成了封装与签名校验，没有再安装到上述不稳定模拟器。应在实际 Android 手机或具备硬件加速的稳定 Android 模拟器上继续验证，尤其确认首次离线启动、Web Worker 本地资源读取、T22 算例、项目重开和系统文件分享。没有观察到网络权限拒绝错误，因此未凭推测改变应用的无网络权限配置。
