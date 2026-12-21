# Compila o frontend React e gera o executável único dist\RescueFormat.exe via PyInstaller.
param(
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not $SkipFrontendBuild) {
    Write-Host '[1/3] Compilando frontend React (Vite)...' -ForegroundColor Cyan
    Push-Location (Join-Path $root 'frontend')
    try {
        if (-not (Test-Path 'node_modules')) {
            npm ci
        }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao compilar o frontend.' }
    } finally {
        Pop-Location
    }
}

Write-Host '[2/3] Conferindo PyInstaller e dependências Python...' -ForegroundColor Cyan
python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Instalando PyInstaller...' -ForegroundColor Yellow
    python -m pip install -r backend\requirements.txt pyinstaller
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar PyInstaller.' }
}

Write-Host '[3/3] Gerando dist\RescueFormat.exe...' -ForegroundColor Cyan
python -m PyInstaller --clean --noconfirm RescueFormat.spec
if ($LASTEXITCODE -ne 0) { throw 'Falha no PyInstaller.' }

$exe = Join-Path $root 'dist\RescueFormat.exe'
$mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host "Pronto! Executável gerado em: $exe ($mb MB)" -ForegroundColor Green
