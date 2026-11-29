#define AppVersion "0.7.5"
#define AppName "ClearMic"
[Setup]
AppId={{F6F6802E-6476-4117-908F-7758A74ED602}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UsePreviousGroup=no
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}-x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
PrivilegesRequired=admin
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\muter\assets\muter.ico
DisableProgramGroupPage=yes
InfoAfterFile=COMPONENTS.txt
UninstallDisplayIcon={app}\{#AppName}.exe
AppMutex=Local\Muter.Desktop
CloseApplications=yes
RestartApplications=no
[Files]
Source: "..\dist\v{#AppVersion}\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\vbcable\*"; DestDir: "{app}\components\vbcable"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\vbcable.zip"; DestDir: "{app}\components"; Flags: ignoreversion
Source: "COMPONENTS.txt"; DestDir: "{app}"; Flags: ignoreversion
[InstallDelete]
Type: files; Name: "{app}\Muter.exe"
Type: files; Name: "{autodesktop}\Muter.lnk"
Type: files; Name: "{autoprograms}\Muter\Muter.lnk"
Type: dirifempty; Name: "{autoprograms}\Muter"
[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
[Run]
Filename: "{app}\{#AppName}.exe"; Description: "启动 ClearMic"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: CableReady
[Code]
var RestartForCable, VerifiedCable: Boolean;

function CheckCable(AppExe: String): Integer;
var ReportFile: String;
begin
  ReportFile := ExpandConstant('{tmp}\clearmic-cable.log');
  if not Exec(AppExe, '--check-cable "' + ReportFile + '"', '', SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
  if Result <> 0 then
    Log(Format('ClearMic cable check returned %d. Report: %s', [Result, ReportFile]));
end;

function CableReady(): Boolean;
begin
  Result := VerifiedCable and not RestartForCable;
end;

function NeedRestart(): Boolean;
begin
  Result := RestartForCable;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Code, RestoreCode, CableStatus: Integer; AppExe, StateFile: String;
begin
  if CurStep <> ssPostInstall then
    exit;
  AppExe := ExpandConstant('{app}\{#AppName}.exe');
  CableStatus := CheckCable(AppExe);
  if (CableStatus = 2) and
     (not RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\VBAudioVACMME')) then begin
    StateFile := ExpandConstant('{tmp}\muter-audio.json');
    if not Exec(AppExe, '--snapshot-audio "' + StateFile + '"', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      RaiseException('无法保存 Windows 默认音频设备。虚拟驱动安装尚未开始。');
    try
      if not Exec(ExpandConstant('{app}\components\vbcable\VBCABLE_Setup_x64.exe'), '-i -h', ExpandConstant('{app}\components\vbcable'), SW_HIDE, ewWaitUntilTerminated, Code) or ((Code <> 0) and (Code <> 3010)) then
        RaiseException('内置 VB-CABLE 驱动安装失败。请检查管理员权限或联系电脑管理员。返回码：' + IntToStr(Code));
      RestartForCable := True;
    finally
      if not Exec(AppExe, '--restore-audio "' + StateFile + '"', '', SW_HIDE, ewWaitUntilTerminated, RestoreCode) or (RestoreCode <> 0) then
        RaiseException('无法恢复 Windows 默认音频设备。请保留安装日志。');
    end;
    CableStatus := CheckCable(AppExe);
  end;
  VerifiedCable := CableStatus = 0;
  if (not VerifiedCable) and (not RestartForCable) then
    SuppressibleMsgBox('ClearMic 文件已安装，但 Windows 的虚拟音频设备未通过检测。请确认 CABLE Input（播放）和 CABLE Output（录制）已启用。刚安装过驱动时请先重启；公司电脑受管控时，请联系管理员检查音频驱动策略。', mbError, MB_OK, IDOK);
end;
