#ifndef AppVersion
  #error Pass AppVersion from the Tauri configuration.
#endif
#ifndef Payload
  #error Pass the staged payload directory.
#endif
#ifndef ReleaseDir
  #error Pass the installer output directory.
#endif
#ifndef ClearMicAppId
  #define ClearMicAppId "{F6F6802E-6476-4117-908F-7758A74ED602}"
#endif

[Setup]
AppId={{#ClearMicAppId}
AppName=ClearMic
AppVersion={#AppVersion}
DefaultDirName={autopf}\ClearMic
DefaultGroupName=ClearMic
OutputDir={#ReleaseDir}
OutputBaseFilename=ClearMic-Setup-{#AppVersion}-x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.19041
PrivilegesRequired=admin
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\..\muter\assets\muter.ico
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\ClearMic.exe
AppMutex=Local\Muter.Desktop
CloseApplications=yes
RestartApplications=no

[Files]
Source: "{#Payload}\prerequisites\VC-redist-x64.exe"; Flags: dontcopy nocompression
Source: "{#Payload}\prerequisites\WebView2-x64.exe"; Flags: dontcopy nocompression
Source: "{#Payload}\ClearMic.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\engine\*"; DestDir: "{app}\engine"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\vendor\vbcable.zip"; DestDir: "{app}\components"; Flags: ignoreversion
Source: "..\..\vendor\vbcable\*"; DestDir: "{app}\components\vbcable"; Flags: ignoreversion recursesubdirs createallsubdirs

#ifndef ValidationBuild
[InstallDelete]
Type: files; Name: "{app}\Muter.exe"
Type: files; Name: "{autodesktop}\Muter.lnk"
Type: files; Name: "{autoprograms}\Muter\Muter.lnk"
Type: dirifempty; Name: "{autoprograms}\Muter"

[Icons]
Name: "{group}\ClearMic"; Filename: "{app}\ClearMic.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\ClearMic"; Filename: "{app}\ClearMic.exe"; WorkingDir: "{app}"
#endif

[Run]
Filename: "{app}\ClearMic.exe"; Description: "启动 ClearMic"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: ReadyToLaunch

[Code]
const
  WebViewKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  VcKey = 'Software\Microsoft\VisualStudio\14.0\VC\Runtimes\x64';
  CableService = 'SYSTEM\CurrentControlSet\Services\VBAudioVACMME';

var RestartRequired, VerifiedCable: Boolean;

function HasWebView(): Boolean;
var Version: String;
begin
  // Setup is elevated and may have been started with another user's credentials.
  Result := RegQueryStringValue(HKLM32, WebViewKey, 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function HasVcRuntime(): Boolean;
var Installed, Major, Minor: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, VcKey, 'Installed', Installed) and (Installed = 1)
    and RegQueryDWordValue(HKLM64, VcKey, 'Major', Major)
    and RegQueryDWordValue(HKLM64, VcKey, 'Minor', Minor)
    and ((Major > 14) or ((Major = 14) and (Minor >= 51)));
end;

function RunPrerequisite(Name, Params: String): Integer;
begin
  ExtractTemporaryFile(Name);
  if not Exec(ExpandConstant('{tmp}\' + Name), Params, '', SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
  Log(Format('%s returned %d', [Name, Result]));
  if (Result = 3010) or (Result = 1641) then
    RestartRequired := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer;
begin
  Result := '';
  if not HasVcRuntime() then begin
    Code := RunPrerequisite('VC-redist-x64.exe', '/install /quiet /norestart');
    if (Code <> 0) and (Code <> 3010) and (Code <> 1641) and not HasVcRuntime() then begin
      Result := Format('无法安装内置的 Microsoft Visual C++ 运行时（%d）。', [Code]);
      exit;
    end;
  end;
  if not HasWebView() then begin
    Code := RunPrerequisite('WebView2-x64.exe', '/silent /install');
    if (Code <> 3010) and (Code <> 1641) and not HasWebView() then
      Result := Format('无法安装内置的 Microsoft WebView2 运行时（%d）。', [Code]);
  end;
end;

function Engine(Args: String): Integer;
begin
  if not Exec(ExpandConstant('{app}\engine\ClearMicEngine.exe'), Args,
      ExpandConstant('{app}\engine'), SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
  Log(Format('ClearMic audio engine returned %d', [Result]));
end;

function ReadyToLaunch(): Boolean;
begin
  Result := VerifiedCable and not RestartRequired;
end;

function NeedRestart(): Boolean;
begin
  Result := RestartRequired;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var CableStatus, DriverCode: Integer;
    Report, Snapshot: String;
begin
  if CurStep <> ssPostInstall then
    exit;
  Report := '--check-cable "' + ExpandConstant('{tmp}\clearmic-cable.log') + '"';
  CableStatus := Engine(Report);
  if (CableStatus = 2) and not RegKeyExists(HKLM, CableService) then begin
    Snapshot := '"' + ExpandConstant('{tmp}\clearmic-audio-before.json') + '"';
    if Engine('--snapshot-audio ' + Snapshot) <> 0 then
      RaiseException('无法保存 Windows 默认音频设备，VB-CABLE 安装尚未开始。');
    try
      if not Exec(ExpandConstant('{app}\components\vbcable\VBCABLE_Setup_x64.exe'), '-i -h',
          ExpandConstant('{app}\components\vbcable'), SW_HIDE, ewWaitUntilTerminated, DriverCode) then
        DriverCode := -1;
      if (DriverCode <> 0) and (DriverCode <> 3010) then
        RaiseException(Format('内置 VB-CABLE 驱动安装失败（%d）。请确认工作电脑的驱动安装权限。', [DriverCode]));
      RestartRequired := True;
    finally
      if Engine('--restore-audio ' + Snapshot) <> 0 then
        RaiseException('无法恢复 Windows 默认音频设备。');
    end;
    CableStatus := Engine(Report);
  end;
  if (CableStatus <> 0) and (CableStatus <> 2) and (CableStatus <> 3) and not RestartRequired then
    RaiseException(Format('ClearMic 音频引擎未能启动（%d）。', [CableStatus]));
  VerifiedCable := CableStatus = 0;
  if (not VerifiedCable) and (not RestartRequired) then
    SuppressibleMsgBox('ClearMic 已安装，但 VB-CABLE 暂时不可用。请确认 Windows 已启用 CABLE Input 和 CABLE Output，且设备未被独占。', mbError, MB_OK, IDOK);
end;
