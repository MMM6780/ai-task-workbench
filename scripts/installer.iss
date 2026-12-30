; AI 任务工作台 Inno Setup 安装包脚本（需要本机安装 Inno Setup 6+）
; 用法：先运行 scripts\release.ps1 生成 ..\AI任务工作台 目录，再用 ISCC 编译本文件：
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" scripts\installer.iss
; 或运行 scripts\release.ps1 -BuildInstaller（自动查找 ISCC）。
; 说明：默认使用内置英文界面（Default.isl）以保证任何 Inno Setup 版本都能编译；
;       如需中文安装界面，把 ChineseSimplified.isl 放进 Inno Setup 的 Languages 目录后
;       将下面 [Languages] 段的 english 换成 chinesesimplified。

#define MyAppName "AI任务工作台"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "AI 任务工作台"
#define MyAppExeName "AI任务工作台.exe"

[Setup]
AppId={{8E3B6C2A-5D4F-4E8A-9B1C-7A2F3D6E9C01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\release\installer
OutputBaseFilename=AI任务工作台-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
Source: "..\AI任务工作台\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
