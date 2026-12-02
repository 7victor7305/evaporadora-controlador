# Genera dist\Evaporadora\Evaporadora.exe y un .zip portable.
# Uso (desde la carpeta del proyecto, en PowerShell):
#     powershell -ExecutionPolicy Bypass -File empaquetado\generar_exe.ps1
# Requisito: el entorno app\.venv creado (ver README, "Entorno de desarrollo").

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz "app\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No existe $python. Crea antes el entorno (ver README)." }

# La compilación intermedia va a la carpeta temporal (más rápido que en un pendrive)
$trabajo = Join-Path $env:TEMP "evaporadora_build"
$dist = Join-Path $raiz "dist"

& $python -m PyInstaller (Join-Path $PSScriptRoot "evaporadora.spec") `
    --noconfirm --clean --workpath $trabajo --distpath $dist
if ($LASTEXITCODE -ne 0) { throw "PyInstaller ha fallado" }

# Versión (se lee de app\evaporadora\rutas.py) para el nombre del .zip
$version = (Select-String -Path (Join-Path $raiz "app\evaporadora\rutas.py") -Pattern 'VERSION_APP = "(.+)"').Matches[0].Groups[1].Value
$zip = Join-Path $dist "Evaporadora-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $dist "Evaporadora") -DestinationPath $zip
Write-Host "Listo: $dist\Evaporadora\Evaporadora.exe"
Write-Host "       $zip"
