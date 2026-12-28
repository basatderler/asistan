; Inno Setup tarifi: dist\Asistan klasöründen kurulum dosyası üretir. Doğrudan değil, paketle.ps1 ile çalıştırın.
#ifndef Surum
  #error Surum verilmedi: paketle.ps1 ile çalıştırın
#endif

[Setup]
AppId={{7E0B2C61-5B0E-4C0B-9B53-0D5C4B7A1F2E}
AppName=Asistan
AppVersion={#Surum}
AppPublisher=basatderler
AppPublisherURL=https://github.com/basatderler/asistan
AppSupportURL=https://github.com/basatderler/asistan/issues
VersionInfoVersion={#Surum}
; Yönetici izni istemez: yalnızca bu kullanıcı için, %LOCALAPPDATA%\Programs\Asistan içine kurar
PrivilegesRequired=lowest
DefaultDirName={autopf}\Asistan
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=force
RestartApplications=no
SetupIconFile=..\web\simge.ico
UninstallDisplayIcon={app}\Asistan.exe
OutputDir=..\dist
OutputBaseFilename=Asistan-Kurulum-{#Surum}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "baslangic"; Description: "Bilgisayar açılınca arka planda başlat"
Name: "masaustu"; Description: "Masaüstüne kısayol koy"; Flags: unchecked

[InstallDelete]
; Eski sürümden kalan kütüphaneler yenisiyle karışmasın
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Asistan\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Asistan"; Filename: "{app}\Asistan.exe"
Name: "{autodesktop}\Asistan"; Filename: "{app}\Asistan.exe"; Tasks: masaustu

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Asistan"; ValueData: """{app}\Asistan.exe"" --kucuk"; Flags: uninsdeletevalue; Tasks: baslangic

[Run]
Filename: "{app}\Asistan.exe"; Description: "Asistan'ı aç"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Asistan.exe"; Parameters: "--kapat"; RunOnceId: "Kapat"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Kod: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\Asistan.exe')) then
    Exec(ExpandConstant('{app}\Asistan.exe'), '--kapat', '', SW_HIDE, ewWaitUntilTerminated, Kod);
end;
