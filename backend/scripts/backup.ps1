# RescueFormat - Backup (gerado pelo RescueFormat; não precisa editar)
# Lê o Format_Master_Plan.json desta pasta e copia cada item para "Pastas\<id>".
# Os dados vêm do JSON e nunca são executados como comando.
param(
    [switch]$NoElevate,   # não pede permissão de administrador (pula os drivers)
    [switch]$Yes          # não faz perguntas (para testes/automação)
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$plan = Get-Content -LiteralPath (Join-Path $root 'Format_Master_Plan.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$log = Join-Path $root 'backup.log'
$excludeDirs = @('node_modules', '.cache', '__pycache__', '.venv', 'venv', 'Arquivos_de_Backup_Gerados', 'RescueFormat_Backup', $root)

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Pause-End {
    if (-not $Yes) { Read-Host 'Pressione Enter para fechar' | Out-Null }
}

function Wait-AppsClosed {
    $names = 'chrome', 'msedge', 'firefox', 'Code'
    while (-not $Yes) {
        $open = @(Get-Process -Name $names -ErrorAction SilentlyContinue | Select-Object -ExpandProperty ProcessName -Unique)
        if ($open.Count -eq 0) { return }
        Write-Host "Feche estes programas para copiar as configurações sem erro: $($open -join ', ')" -ForegroundColor Yellow
        $answer = Read-Host 'Pressione Enter depois de fechar (ou digite P para continuar assim mesmo)'
        if ($answer -eq 'P' -or $answer -eq 'p') { return }
    }
}

if (-not (Test-Admin) -and -not $NoElevate) {
    try {
        Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        exit
    } catch {
        Write-Host 'Sem permissão de administrador: os drivers não serão exportados.' -ForegroundColor Yellow
    }
}

Write-Host '=== RescueFormat: Caminhão de Mudança (Backup) ===' -ForegroundColor Cyan
Write-Host "Destino: $root"
Wait-AppsClosed

$ok = 0
$failed = @()
foreach ($gem in $plan.gems) {
    $src = ([string]$gem.path).TrimEnd('\')
    $dst = Join-Path $root ('Pastas\' + $gem.gem_id)
    Write-Host "Copiando $($gem.gem_id)..." -NoNewline

    if (-not (Test-Path -LiteralPath $src)) {
        Write-Host ' origem não existe' -ForegroundColor Yellow
        $failed += "$($gem.gem_id) (origem não existe)"
        continue
    }

    if ($gem.kind -eq 'file') {
        try {
            New-Item -ItemType Directory -Force -Path $dst | Out-Null
            Copy-Item -LiteralPath $src -Destination $dst -Force
            $ok++
            Write-Host ' ok' -ForegroundColor Green
        } catch {
            $failed += $gem.gem_id
            Write-Host " falhou: $($_.Exception.Message)" -ForegroundColor Red
        }
        continue
    }

    # /E subpastas, /R:1 /W:1 não trava em arquivo bloqueado, /XJ ignora junções (evita loops)
    $rcArgs = @($src, $dst, '/E', '/COPY:DAT', '/R:1', '/W:1', '/XJ', '/NP', '/NFL', '/NDL', "/LOG+:$log", '/XD') + $excludeDirs
    & robocopy @rcArgs | Out-Null
    if ($LASTEXITCODE -ge 8) {
        $failed += $gem.gem_id
        Write-Host " falhou (veja backup.log)" -ForegroundColor Red
    } else {
        $ok++
        Write-Host ' ok' -ForegroundColor Green
    }
}

Write-Host ''
if (Test-Admin) {
    Write-Host 'Exportando drivers do Windows...' -NoNewline
    $drivers = Join-Path $root 'Drivers'
    New-Item -ItemType Directory -Force -Path $drivers | Out-Null
    & dism /online /export-driver "/destination:$drivers" | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host ' ok' -ForegroundColor Green
    } else {
        $failed += 'drivers'
        Write-Host " falhou (código $LASTEXITCODE)" -ForegroundColor Red
    }
} else {
    Write-Host 'Drivers NÃO exportados (precisa executar como administrador).' -ForegroundColor Yellow
}

Write-Host ''
Write-Host "Resumo: $ok item(ns) copiado(s), $($failed.Count) com falha." -ForegroundColor Cyan
if ($failed.Count -gt 0) { Write-Host "Falharam: $($failed -join ', ')" -ForegroundColor Red }
Write-Host 'Backup concluído. Guarde esta pasta inteira em local seguro antes de formatar.'
Pause-End
if ($failed.Count -gt 0) { exit 1 }
