# Genera todo lo que se publica en una versión:
#   dist\Evaporadora\Evaporadora.exe          el programa (con firmware\*.hex dentro)
#   dist\Evaporadora-<ver>-portable.zip        la carpeta anterior comprimida
#   dist\Evaporadora-<ver>-instalador.exe      instalador (si está Inno Setup 6)
#   dist\evaporadora-firmware-<verFW>.hex      firmware del Arduino (si está arduino-cli)
#
# Uso (desde la carpeta del proyecto, en PowerShell):
#     powershell -ExecutionPolicy Bypass -File empaquetado\generar_exe.ps1
# Requisito: el entorno app\.venv creado (ver README, "Entorno de desarrollo").
# Este script NO sube nada al Arduino: solo compila el firmware a un .hex.

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz "app\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No existe $python. Crea antes el entorno (ver README)." }
$dist = Join-Path $raiz "dist"
$version = (Select-String -Path (Join-Path $raiz "app\evaporadora\rutas.py") -Pattern 'VERSION_APP = "(.+)"').Matches[0].Groups[1].Value
Write-Host "== Evaporadora $version =="

# 1) El .exe (la compilación intermedia va a la carpeta temporal: más rápido que en un pendrive)
$trabajo = Join-Path $env:TEMP "evaporadora_build"
& $python -m PyInstaller (Join-Path $PSScriptRoot "evaporadora.spec") `
    --noconfirm --clean --workpath $trabajo --distpath $dist
if ($LASTEXITCODE -ne 0) { throw "PyInstaller ha fallado" }

# 2) Firmware a .hex (opcional: solo si arduino-cli está instalado)
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
$ino = Join-Path $raiz "firmware\evaporadora\evaporadora.ino"
$versionFw = (Select-String -Path $ino -Pattern 'VERSION_FW\[\] = "(.+)"').Matches[0].Groups[1].Value
if (Get-Command arduino-cli -ErrorAction SilentlyContinue) {
    $salidaFw = Join-Path $env:TEMP "evaporadora_fw"
    arduino-cli compile --fqbn arduino:avr:uno --output-dir $salidaFw (Join-Path $raiz "firmware\evaporadora") | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo compilar el firmware" }
    $hex = "evaporadora-firmware-$versionFw.hex"
    $carpetaFw = Join-Path $dist "Evaporadora\firmware"
    New-Item -ItemType Directory -Force $carpetaFw | Out-Null
    Copy-Item (Join-Path $salidaFw "evaporadora.ino.hex") (Join-Path $carpetaFw $hex)
    Copy-Item (Join-Path $salidaFw "evaporadora.ino.hex") (Join-Path $dist $hex)
    Write-Host "Firmware $versionFw compilado: $hex"
} else {
    Write-Warning "arduino-cli no encontrado: no se incluye el .hex del firmware"
}

# 3) Zip portable
$zip = Join-Path $dist "Evaporadora-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $dist "Evaporadora") -DestinationPath $zip

# 4) Instalador (opcional: solo si Inno Setup 6 está instalado)
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc /Q "/DVersion=$version" (Join-Path $PSScriptRoot "instalador.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup ha fallado" }
} else {
    Write-Warning "Inno Setup 6 no encontrado: no se genera el instalador"
}

Write-Host "Listo. Archivos en $dist :"
Get-ChildItem $dist -File | ForEach-Object { Write-Host ("  {0}  ({1:N0} MB)" -f $_.Name, ($_.Length / 1MB)) }
