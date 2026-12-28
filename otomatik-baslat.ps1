# Kaynaktan çalıştıranlar için: Asistan'ı oturum açılınca arka planda başlatan görevi kurar.
#   powershell -ExecutionPolicy Bypass -File otomatik-baslat.ps1            kurar
#   powershell -ExecutionPolicy Bypass -File otomatik-baslat.ps1 -Kaldir    kaldırır
#
# Başlangıç klasörü yerine görev kullanılır: WinRust'ın kabuğu başlangıç öğelerini exe adına bakarak eler ve
# başka bir pythonw.exe açıksa Asistan'ı da açık sanıp hiç başlatmaz.
param([switch]$Kaldir)

$ErrorActionPreference = 'Stop'
if ($Kaldir) {
    Unregister-ScheduledTask -TaskName 'Asistan' -Confirm:$false
    Write-Host 'Asistan artık bilgisayarla birlikte başlamayacak.'
    return
}
$program = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
if (-not (Test-Path $program)) { throw 'Kurulum eksik: önce bu klasörde "uv sync" çalıştırın.' }
$kim = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$gorev = @{
    TaskName    = 'Asistan'
    Description = 'Sesli asistanı oturum açılınca penceresini göstermeden başlatır.'
    Action      = New-ScheduledTaskAction -Execute $program -Argument 'sunucu.py --kucuk' -WorkingDirectory $PSScriptRoot
    Trigger     = New-ScheduledTaskTrigger -AtLogOn -User $kim
    Principal   = New-ScheduledTaskPrincipal -UserId $kim -LogonType Interactive -RunLevel Limited
    # Varsayılan ayarlar uygun değil: 72 saat sonra kapatır, pilde başlatmaz, düşük öncelik sesi takıltır
    Settings    = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Priority 4
}
Register-ScheduledTask @gorev -Force | Out-Null
Write-Host 'Tamam: Asistan bundan sonra oturum açılınca arka planda başlayacak.'
