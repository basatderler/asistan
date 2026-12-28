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
MinVersion=10.0.17134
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
; AppUserModelID webpencere.py içindeki KIMLIK ile aynı: görev çubuğu pencereyi bu kısayolla eşler
Name: "{autoprograms}\Asistan"; Filename: "{app}\Asistan.exe"; AppUserModelID: "basatderler.Asistan"
Name: "{autodesktop}\Asistan"; Filename: "{app}\Asistan.exe"; AppUserModelID: "basatderler.Asistan"; Tasks: masaustu

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Asistan"; ValueData: """{app}\Asistan.exe"" --kucuk"; Flags: uninsdeletevalue; Tasks: baslangic

[Run]
Filename: "{app}\Asistan.exe"; Description: "Asistan'ı aç"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Asistan.exe"; Parameters: "--kapat"; RunOnceId: "Kapat"

[Code]
const
  WebView2Kaydi = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Adresi = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

function WebView2Surumu(Kok: Integer): String;
begin
  if not RegQueryStringValue(Kok, WebView2Kaydi, 'pv', Result) or (Result = '0.0.0.0') then
    Result := '';
end;

function WebView2Var: Boolean;
begin
  Result := (WebView2Surumu(HKLM32) <> '') or (WebView2Surumu(HKCU) <> '');
end;

// Windows 11'de hazır gelir, Windows 10'da eksik olabilir. Microsoft'un kendi kurucusu indirilir.
procedure WebView2Kur;
var
  Kod: Integer;
begin
  WizardForm.StatusLabel.Caption := 'Microsoft WebView2 indirilip kuruluyor...';
  try
    DownloadTemporaryFile(WebView2Adresi, 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, Kod);
  except
    Log('WebView2 indirilemedi: ' + GetExceptionMessage);
  end;
  if not WebView2Var then
    SuppressibleMsgBox('Microsoft WebView2 kurulamadı. Asistan yine çalışır, ama penceresi varsayılan tarayıcınızda sekme olarak açılır.' + #13#10#13#10 +
      'Sonradan şu adresten kurabilirsiniz:' + #13#10 + 'https://developer.microsoft.com/microsoft-edge/webview2', mbInformation, MB_OK, IDOK);
end;

procedure CurStepChanged(Adim: TSetupStep);
begin
  if (Adim = ssPostInstall) and not WebView2Var then
    WebView2Kur;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Kod: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\Asistan.exe')) then
    Exec(ExpandConstant('{app}\Asistan.exe'), '--kapat', '', SW_HIDE, ewWaitUntilTerminated, Kod);
end;
