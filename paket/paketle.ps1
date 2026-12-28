# Kurulum dosyasını üretir: dist\Asistan-Kurulum-<sürüm>.exe
# Gerekenler: uv, Inno Setup 6 (winget install JRSoftware.InnoSetup) ve ses modeli (README, "Kaynaktan çalıştırma").
param([string]$Model = "$env:USERPROFILE\.asistan\model")

$ErrorActionPreference = 'Stop'
$kok = Split-Path $PSScriptRoot
$iscc = "$env:LOCALAPPDATA\Programs", ${env:ProgramFiles(x86)}, $env:ProgramFiles | ForEach-Object { "$_\Inno Setup 6\ISCC.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 bulunamadı: winget install JRSoftware.InnoSetup' }
if (-not (Test-Path "$Model\final.mdl")) { throw "Ses modeli bulunamadı: $Model" }
$surum = [regex]::Match([IO.File]::ReadAllText("$kok\pyproject.toml"), '(?m)^version = "([\d.]+)"').Groups[1].Value

# Çalışan Asistan'ın kullandığı .venv'e dokunmamak için ayrı ortam
$env:UV_PROJECT_ENVIRONMENT = "$PSScriptRoot\.venv"
$env:ASISTAN_PAKET_MODEL = $Model
Push-Location $kok
try {
    uv sync --locked --no-default-groups --group paket
    if ($LASTEXITCODE) { throw 'Paketleme ortamı kurulamadı' }
    & "$PSScriptRoot\.venv\Scripts\pyinstaller.exe" --noconfirm --clean --log-level WARN --distpath dist --workpath build paket\asistan.spec
    if ($LASTEXITCODE) { throw 'PyInstaller başarısız' }
    & $iscc /Qp "/DSurum=$surum" paket\kurulum.iss
    if ($LASTEXITCODE) { throw 'Inno Setup başarısız' }
}
finally { Pop-Location }
Get-Item "$kok\dist\Asistan-Kurulum-$surum.exe" | Select-Object FullName, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
