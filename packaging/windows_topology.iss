#ifndef Payload
  #error Pass the verified, extracted application directory as /DPayload=...
#endif
#define AppExe "PowerDesignToolkit-Fork.exe"
#define DisplayName "电源设计工具箱（拓扑扩展版）"

[Setup]
AppId=PowerDesignToolkit.Fork.Topology
AppName={#DisplayName}
AppVersion=9.9.0-topology-alpha.2
VersionInfoVersion=9.9.0.2
VersionInfoDescription={#DisplayName} 安装程序
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={localappdata}\Programs\PowerDesignToolkit-Topology
DisableDirPage=no
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
CloseApplications=no
RestartApplications=no
Compression=lzma2/fast
SolidCompression=yes
OutputBaseFilename=PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2-Setup

[Languages]
#ifdef ChineseMessages
Name: "zhcn"; MessagesFile: "{#ChineseMessages}"
#else
; Use our own Chinese wizard text even on compilers that only ship the English catalog.
Name: "zhcn"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装
SetupWindowTitle=安装 %1
UninstallAppTitle=卸载
UninstallAppFullTitle=卸载 %1
InformationTitle=提示
ConfirmTitle=确认
ErrorTitle=错误
SetupLdrStartupMessage=即将安装 %1。继续吗？
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成。现在退出将取消本次安装，你可以稍后重新运行安装程序。%n%n确定退出吗？
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonOK=确定
ButtonCancel=取消
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)…
ButtonWizardBrowse=浏览(&R)…
ButtonNewFolder=新建文件夹(&M)
ClickNext=点击“下一步”继续，或点击“取消”退出。
BrowseDialogTitle=选择文件夹
BrowseDialogLabel=从下方选择文件夹，然后点击“确定”。
NewFolderName=新建文件夹
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=本向导会为当前用户安装 [name/ver]。
WizardSelectDir=选择安装位置
SelectDirDesc=请选择 [name] 的安装目录。
SelectDirLabel3=[name] 将安装到以下文件夹。
SelectDirBrowseLabel=点击“下一步”继续。需要更改安装位置时，请点击“浏览”。
DiskSpaceGBLabel=至少需要 [gb] GB 可用磁盘空间。
DiskSpaceMBLabel=至少需要 [mb] MB 可用磁盘空间。
DirExistsTitle=文件夹已存在
DirExists=以下文件夹已存在，同名程序文件可能被替换。%n%n%1%n%n继续安装到这里吗？
DirDoesntExistTitle=文件夹不存在
DirDoesntExist=以下文件夹不存在。%n%n%1%n%n创建该文件夹吗？
WizardSelectTasks=选择其他选项
SelectTasksDesc=为当前用户设置快捷方式。
SelectTasksLabel2=安装 [name] 时会添加开始菜单入口。选择是否添加桌面图标，然后点击“下一步”。
WizardReady=准备安装
ReadyLabel1=即将安装 [name]。
ReadyLabel2a=点击“安装”继续，或点击“上一步”修改选项。
ReadyLabel2b=点击“安装”继续。
ReadyMemoDir=安装目录
ReadyMemoTasks=其他选项
WizardPreparing=准备安装
PreparingDesc=正在准备安装 [name]。
WizardInstalling=正在安装
InstallingLabel=正在安装 [name]，请稍候。
FinishedHeadingLabel=已安装 [name]
FinishedLabelNoIcons=[name] 已安装到本机。
FinishedLabel=[name] 已安装完成。今后可从开始菜单启动。
ClickFinish=点击“完成”退出安装向导。
StatusCreateDirs=正在创建文件夹…
StatusExtractFiles=正在解压文件…
StatusCreateIcons=正在创建快捷方式…
StatusCreateRegistryEntries=正在写入安装信息…
StatusSavingUninstall=正在保存卸载信息…
StatusRunProgram=正在完成安装…
StatusRollback=正在撤销更改…
ConfirmUninstall=确定卸载 %1 及其组件吗？
UninstallStatusLabel=正在从本机卸载 %1，请稍候。
UninstalledAll=已卸载 %1。
UninstalledMost=已卸载 %1。%n%n部分文件未删除，请确认是否需要保留。
WizardUninstalling=卸载进度
StatusUninstalling=正在卸载 %1…
#endif

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#DisplayName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{userdesktop}\{#DisplayName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "启动{#DisplayName}"; Flags: postinstall nowait skipifsilent
