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

# Resultado de cada item, lido pelo botão "Verificar se o backup terminou".
# É gravado a cada passo: se o script for interrompido, "finished" continua falso.
$resultPath = Join-Path $root 'Resultado_Backup.json'
$result = @{ backup_id = [string]$plan.backup_id; finished = $false; items = @(); drivers = 'skipped' }

function Save-Result {
    [IO.File]::WriteAllText($resultPath, ($result | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))
}

function Add-Result([string]$GemId, [string]$Status) {
    $result.items += @{ gem_id = $GemId; status = $Status }
    try { Save-Result } catch { Write-Host " (não foi possível gravar o resultado: $($_.Exception.Message))" -ForegroundColor Yellow }
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Pause-End {
    if (-not $Yes) { Read-Host 'Pressione Enter para fechar' | Out-Null }
}

function Wait-AppsClosed {
    $names = 'chrome', 'msedge', 'firefox', 'Code', 'Antigravity', 'agy'
    while (-not $Yes) {
        $open = @(Get-Process -Name $names -ErrorAction SilentlyContinue | Select-Object -ExpandProperty ProcessName -Unique)
        if ($open.Count -eq 0) { return }
        Write-Host "Feche estes programas para copiar as configurações sem erro: $($open -join ', ')" -ForegroundColor Yellow
        $answer = Read-Host 'Pressione Enter depois de fechar (ou digite P para continuar assim mesmo)'
        if ($answer -eq 'P' -or $answer -eq 'p') { return }
    }
}

# Copia uma pasta e devolve o código do robocopy (8 ou mais = falha).
# /E subpastas, /R:1 /W:1 não trava em arquivo bloqueado, /XJ ignora junções (evita loops),
# /FFT aceita 2 s de diferença: FAT32 e exFAT arredondam a data, e sem isso tudo seria copiado de novo
function Copy-Folder([string]$From, [string]$To, [string[]]$Skip) {
    $rcArgs = @($From, $To, '/E', '/COPY:DAT', '/R:1', '/W:1', '/XJ', '/FFT', '/NP', '/NFL', '/NDL', "/LOG+:$log", '/XD') + $excludeDirs
    if ($Skip.Count -gt 0) { $rcArgs += $Skip + @('/XF') + $Skip }
    & robocopy @rcArgs | Out-Null
    return $LASTEXITCODE
}

# Pasta "projects" do Claude Code: uma subpasta por projeto, com a memória em "memory" e as conversas no resto.
function Copy-ClaudeProjects([string]$From, [string]$To, [string]$Mode) {
    $worst = 0
    foreach ($project in @(Get-ChildItem -LiteralPath $From -Directory -Force)) {
        if ($project.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
        $memory = Join-Path $project.FullName 'memory'
        $dest = Join-Path $To $project.Name
        if ($Mode -eq 'history') { $code = Copy-Folder $project.FullName $dest @($memory) }
        elseif (Test-Path -LiteralPath $memory) { $code = Copy-Folder $memory (Join-Path $dest 'memory') @() }
        else { continue }
        $worst = [Math]::Max($worst, $code)
    }
    return $worst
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
Save-Result  # invalida o resultado de uma execução anterior
foreach ($gem in $plan.gems) {
    $src = ([string]$gem.path).TrimEnd('\')
    $dst = Join-Path $root ('Pastas\' + $gem.gem_id)
    $label = if ($gem.name) { [string]$gem.name } else { [string]$gem.gem_id }
    Write-Host "Copiando $label..." -NoNewline

    if (-not (Test-Path -LiteralPath $src)) {
        Write-Host ' origem não existe' -ForegroundColor Yellow
        $failed += "$label (origem não existe)"
        Add-Result $gem.gem_id 'source_missing'
        continue
    }

    if ($gem.kind -eq 'file') {
        try {
            New-Item -ItemType Directory -Force -Path $dst | Out-Null
            Copy-Item -LiteralPath $src -Destination $dst -Force
            $ok++
            Add-Result $gem.gem_id 'ok'
            Write-Host ' ok' -ForegroundColor Green
        } catch {
            $failed += $label
            Add-Result $gem.gem_id 'failed'
            Write-Host " falhou: $($_.Exception.Message)" -ForegroundColor Red
        }
        continue
    }

    # Logins e chaves nunca são copiados. Um backup de versão antiga na mesma pasta pode ter levado: apaga a cópia.
    $credentials = @($gem.credentials | Where-Object { $_ } | ForEach-Object { [string]$_ })
    foreach ($file in $credentials) {
        $old = $dst + $file.Substring($src.Length)
        if (Test-Path -LiteralPath $old -PathType Leaf) { Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue }
    }
    # Partes que o usuário desmarcou, ou que são copiadas como item separado
    $skip = @($gem.exclude | Where-Object { $_ } | ForEach-Object { ([string]$_).TrimEnd('\') }) + $credentials
    if ($gem.projects) { $code = Copy-ClaudeProjects $src $dst ([string]$gem.projects) }
    else { $code = Copy-Folder $src $dst $skip }
    if ($code -ge 8) {
        $failed += $label
        Add-Result $gem.gem_id 'failed'
        Write-Host " falhou (veja backup.log)" -ForegroundColor Red
    } else {
        $ok++
        Add-Result $gem.gem_id 'ok'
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
        $result.drivers = 'ok'
        Write-Host ' ok' -ForegroundColor Green
    } else {
        $failed += 'drivers'
        $result.drivers = 'failed'
        Write-Host " falhou (código $LASTEXITCODE)" -ForegroundColor Red
    }
} else {
    Write-Host 'Drivers NÃO exportados (precisa executar como administrador).' -ForegroundColor Yellow
}

$result.finished = $true
try { Save-Result } catch { Write-Host "Não foi possível gravar o resultado: $($_.Exception.Message)" -ForegroundColor Yellow }

Write-Host ''
Write-Host "Resumo: $ok item(ns) copiado(s), $($failed.Count) com falha." -ForegroundColor Cyan
if ($failed.Count -gt 0) { Write-Host "Falharam: $($failed -join ', ')" -ForegroundColor Red }
Write-Host 'Backup concluído. Guarde esta pasta inteira em local seguro antes de formatar.'
Pause-End
if ($failed.Count -gt 0) { exit 1 }
