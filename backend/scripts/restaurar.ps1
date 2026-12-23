# RescueFormat - Restauração no PC formatado (gerado pelo RescueFormat; não precisa editar)
# Ordem: drivers -> Wi-Fi -> pastas -> programas (o Wi-Fi precisa do driver de rede,
# e o winget precisa de internet).
param(
    [switch]$NoElevate,   # não pede permissão de administrador
    [switch]$Yes,         # não faz perguntas (para testes/automação)
    [switch]$DryRun,      # só mostra o que faria, sem alterar nada
    [string]$Password     # senha do cofre (para testes); se vazia, é perguntada
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$plan = Get-Content -LiteralPath (Join-Path $root 'Format_Master_Plan.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$log = Join-Path $root 'restauracao.log'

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
        Write-Host "Feche estes programas antes de restaurar as configurações: $($open -join ', ')" -ForegroundColor Yellow
        $answer = Read-Host 'Pressione Enter depois de fechar (ou digite P para continuar assim mesmo)'
        if ($answer -eq 'P' -or $answer -eq 'p') { return }
    }
}

function Step($text) { Write-Host ''; Write-Host "=== $text ===" -ForegroundColor Cyan }

function Convert-FromBase64Url([string]$text) {
    $s = $text.Replace('-', '+').Replace('_', '/')
    switch ($s.Length % 4) { 2 { $s += '==' } 3 { $s += '=' } }
    return [Convert]::FromBase64String($s)
}

# Abre o Segredos.enc (versão 2: PBKDF2-SHA256 + Fernet). Devolve $null se a senha estiver errada.
function Open-Vault([string]$path, [string]$pass) {
    $vault = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($vault.kdf.name -ne 'pbkdf2-sha256') { throw 'Cofre de versão antiga: abra o RescueFormat para ver as senhas.' }

    $salt = [Convert]::FromBase64String($vault.kdf.salt)
    $kdf = New-Object Security.Cryptography.Rfc2898DeriveBytes(
        [Text.Encoding]::UTF8.GetBytes($pass), $salt, [int]$vault.kdf.iterations,
        [Security.Cryptography.HashAlgorithmName]::SHA256)
    $key = $kdf.GetBytes(32)
    $signKey = [byte[]]$key[0..15]
    $encKey = [byte[]]$key[16..31]

    $token = Convert-FromBase64Url $vault.data
    if ($token.Length -lt 57 -or $token[0] -ne 0x80) { throw 'Arquivo de senhas corrompido.' }
    $body = [byte[]]$token[0..($token.Length - 33)]
    $mac = [byte[]]$token[($token.Length - 32)..($token.Length - 1)]

    $hmac = New-Object Security.Cryptography.HMACSHA256(, $signKey)
    $expected = $hmac.ComputeHash($body)
    $diff = 0
    for ($i = 0; $i -lt 32; $i++) { $diff = $diff -bor ($expected[$i] -bxor $mac[$i]) }
    if ($diff -ne 0) { return $null }

    $aes = [Security.Cryptography.Aes]::Create()
    $aes.Mode = [Security.Cryptography.CipherMode]::CBC
    $aes.Padding = [Security.Cryptography.PaddingMode]::PKCS7
    $aes.Key = $encKey
    $aes.IV = [byte[]]$token[9..24]
    $cipher = [byte[]]$token[25..($token.Length - 33)]
    $plain = $aes.CreateDecryptor().TransformFinalBlock($cipher, 0, $cipher.Length)
    return ([Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json)
}

function Read-Password([string]$prompt) {
    $secure = Read-Host $prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

function Get-RestoreTarget($gem) {
    switch ($gem.gem_id) {
        'pasta_documents' { return [Environment]::GetFolderPath('MyDocuments') }
        'pasta_desktop'   { return [Environment]::GetFolderPath('Desktop') }
        'pasta_pictures'  { return [Environment]::GetFolderPath('MyPictures') }
        'pasta_videos'    { return [Environment]::GetFolderPath('MyVideos') }
        'pasta_music'     { return [Environment]::GetFolderPath('MyMusic') }
        'pasta_downloads' { return (Join-Path $env:USERPROFILE 'Downloads') }
    }
    if ($gem.relative) { return (Join-Path $env:USERPROFILE $gem.relative) }
    return $null
}

# O Claude Code dá a cada projeto uma pasta com o caminho dele no nome, trocando o que não é letra
# ou número por "-". Se o usuário mudou, a pasta antiga não corresponde a nenhum projeto.
function Get-ProjectFolderName([string]$Name, [string]$OldHome) {
    $old = [regex]::Replace($OldHome, '[^a-zA-Z0-9]', '-')
    $new = [regex]::Replace($env:USERPROFILE, '[^a-zA-Z0-9]', '-')
    # Acima de 200 caracteres o nome termina com um código calculado do caminho: não dá para refazer aqui
    if ($Name.Length -gt 200) { return $Name }
    if ($Name -eq $old) { return $new }
    if ($Name.StartsWith("$old-", [StringComparison]::OrdinalIgnoreCase)) { return $new + $Name.Substring($old.Length) }
    return $Name
}

# Devolve o pior código do robocopy. /XC /XN /XO: só acrescenta, sem trocar o que já existe no PC novo.
function Restore-ClaudeProjects([string]$From, [string]$To, [string]$OldHome) {
    $worst = 0
    foreach ($project in @(Get-ChildItem -LiteralPath $From -Directory -Force)) {
        $dest = Join-Path $To (Get-ProjectFolderName $project.Name $OldHome)
        $rcArgs = @($project.FullName, $dest, '/E', '/COPY:DAT', '/XC', '/XN', '/XO', '/R:1', '/W:1', '/XJ', '/NP', '/NFL', '/NDL', "/LOG+:$log")
        & robocopy @rcArgs | Out-Null
        $worst = [Math]::Max($worst, $LASTEXITCODE)
    }
    return $worst
}

if (-not (Test-Admin) -and -not $NoElevate -and -not $DryRun) {
    try {
        Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        exit
    } catch {
        Write-Host 'Sem permissão de administrador: drivers e redes Wi-Fi podem falhar.' -ForegroundColor Yellow
    }
}

Write-Host '=== RescueFormat: Restauração ===' -ForegroundColor Cyan
if ($DryRun) { Write-Host '(simulação: nada será alterado)' -ForegroundColor Yellow }
Write-Host "Backup em: $root"
if (-not $Yes) {
    $go = Read-Host 'Isto vai instalar drivers, redes Wi-Fi, copiar suas pastas e reinstalar programas. Continuar? (S/N)'
    if ($go -ne 'S' -and $go -ne 's') { exit }
}
$failed = @()

# 1. Drivers
Step 'Drivers'
$drivers = Join-Path $root 'Drivers'
if (Test-Path -LiteralPath $drivers) {
    if ($DryRun) { Write-Host "Instalaria drivers de $drivers" }
    else {
        & pnputil /add-driver (Join-Path $drivers '*.inf') /subdirs /install | Out-Null
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 3010) { $failed += 'drivers'; Write-Host "Alguns drivers falharam (código $LASTEXITCODE)." -ForegroundColor Yellow }
        else { Write-Host 'Drivers instalados.' -ForegroundColor Green }
    }
} else { Write-Host 'Nenhum driver no backup.' }

# 2. Wi-Fi e chave do Windows
Step 'Redes Wi-Fi e chave do Windows'
$vaultPath = Join-Path $root 'Segredos.enc'
$secrets = $null
if (Test-Path -LiteralPath $vaultPath) {
    for ($try = 1; $try -le 3 -and -not $secrets; $try++) {
        $pass = $Password
        if (-not $pass) {
            if ($Yes) { break }
            $pass = Read-Password 'Senha do backup (Enter vazio para pular)'
            if (-not $pass) { break }
        }
        try { $secrets = Open-Vault $vaultPath $pass } catch { Write-Host $_.Exception.Message -ForegroundColor Red; break }
        if (-not $secrets) { Write-Host 'Senha incorreta.' -ForegroundColor Red; if ($Password) { break } }
    }
    if ($secrets) {
        if ($secrets.windows_key) { Write-Host "Chave do Windows: $($secrets.windows_key)" -ForegroundColor Yellow }
        $added = 0
        foreach ($wifi in @($secrets.wifi_passwords)) {
            if (-not $wifi.profile_xml) { continue }
            if ($DryRun) { $added++; continue }
            $tmp = [IO.Path]::Combine([IO.Path]::GetTempPath(), "rf_wifi_$([guid]::NewGuid()).xml")
            try {
                [IO.File]::WriteAllText($tmp, $wifi.profile_xml, (New-Object Text.UTF8Encoding($false)))
                & netsh wlan add profile "filename=$tmp" user=all | Out-Null
                if ($LASTEXITCODE -eq 0) { $added++ } else { $failed += "Wi-Fi $($wifi.ssid)" }
            } finally { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
        }
        $verb = 'restaurada(s)'
        if ($DryRun) { $verb = 'seriam restaurada(s)' }
        Write-Host "$added rede(s) Wi-Fi $verb." -ForegroundColor Green
    } else { Write-Host 'Wi-Fi não restaurado (sem senha).' -ForegroundColor Yellow }
} else { Write-Host 'Nenhuma senha salva no backup.' }

# 3. Pastas
Step 'Pastas e configurações'
if (-not $DryRun) { Wait-AppsClosed }
foreach ($gem in $plan.gems) {
    $src = Join-Path $root ('Pastas\' + $gem.gem_id)
    $target = Get-RestoreTarget $gem
    $label = if ($gem.name) { [string]$gem.name } else { [string]$gem.gem_id }
    if (-not (Test-Path -LiteralPath $src)) { Write-Host "${label}: não está no backup, pulando." -ForegroundColor Yellow; continue }
    if (-not $target) { Write-Host "${label}: sem destino automático (ficava em $($gem.path)), copie à mão de $src" -ForegroundColor Yellow; continue }

    if ($DryRun) { Write-Host "${label}: $src -> $target"; continue }
    Write-Host "Restaurando $label..." -NoNewline
    if ($gem.kind -eq 'file') {
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
            Copy-Item -LiteralPath (Join-Path $src (Split-Path $gem.path -Leaf)) -Destination $target -Force
            Write-Host ' ok' -ForegroundColor Green
        } catch { $failed += $label; Write-Host ' falhou' -ForegroundColor Red }
    } else {
        if ($gem.projects) {
            $oldHome = ([string]$gem.path).Substring(0, ([string]$gem.path).Length - ([string]$gem.relative).Length).TrimEnd('\')
            if ((Restore-ClaudeProjects $src $target $oldHome) -ge 8) { $failed += $label; Write-Host ' falhou (veja restauracao.log)' -ForegroundColor Red }
            else { Write-Host ' ok' -ForegroundColor Green }
            continue
        }
        # Sem /MIR: nunca apaga nada que já exista no PC novo
        $rcArgs = @($src, $target.TrimEnd('\'), '/E', '/COPY:DAT', '/R:1', '/W:1', '/XJ', '/NP', '/NFL', '/NDL', "/LOG+:$log")
        # Partes desmarcadas podem ter sobrado de um backup anterior na mesma pasta: não restaurar
        $base = ([string]$gem.path).TrimEnd('\')
        $skip = @(@($gem.exclude) + @($gem.credentials) | Where-Object { $_ } | ForEach-Object { $src + ([string]$_).TrimEnd('\').Substring($base.Length) })
        if ($skip.Count -gt 0) { $rcArgs += @('/XD') + $skip + @('/XF') + $skip }
        & robocopy @rcArgs | Out-Null
        if ($LASTEXITCODE -ge 8) { $failed += $label; Write-Host ' falhou (veja restauracao.log)' -ForegroundColor Red }
        else { Write-Host ' ok' -ForegroundColor Green }
    }
}

# Servidores MCP dos agentes de IA: estavam no cofre porque podem ter chaves
if ($secrets) {
    foreach ($file in @($secrets.mcp_files | Where-Object { $_ })) {
        if ($file.relative -ne '.gemini\config\mcp_config.json') { continue }  # só o caminho conhecido
        $target = Join-Path $env:USERPROFILE $file.relative
        if ($DryRun) { Write-Host "Servidores MCP do Antigravity -> $target"; continue }
        if (Test-Path -LiteralPath $target) { Write-Host 'Servidores MCP do Antigravity: já há uma configuração neste PC, mantida.' -ForegroundColor Yellow; continue }
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
            [IO.File]::WriteAllText($target, [string]$file.content, (New-Object Text.UTF8Encoding $false))
            Write-Host 'Servidores MCP do Antigravity restaurados.' -ForegroundColor Green
        } catch { $failed += 'servidores MCP do Antigravity' }
    }
    $claudeMcp = @($secrets.mcp_servers | Where-Object { $_ })
    if ($claudeMcp.Count -gt 0) {
        Write-Host "$($claudeMcp.Count) servidor(es) MCP do Claude Code no cofre. Copie a configuração pelo Guia_de_Sobrevivencia.html ou pelo RescueFormat, em Restaurar." -ForegroundColor Yellow
    }
}

# 4. Programas
Step 'Programas (winget)'
$programs = Join-Path $root 'programas.json'
if (-not (Test-Path -LiteralPath $programs)) { Write-Host 'Nenhuma lista de programas no backup.' }
elseif (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host 'winget não encontrado. Atualize o "Instalador de Aplicativo" na Microsoft Store e rode Instalar_Tudo.bat.' -ForegroundColor Yellow
    $failed += 'programas'
} elseif ($DryRun) { Write-Host "Rodaria: winget import -i $programs" }
else {
    & winget import -i $programs --ignore-unavailable --ignore-versions --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { $failed += 'alguns programas'; Write-Host 'Alguns programas não foram instalados.' -ForegroundColor Yellow }
}

Write-Host ''
if ($failed.Count -gt 0) { Write-Host "Terminou com falhas em: $($failed -join ', ')" -ForegroundColor Red }
else { Write-Host 'Restauração concluída!' -ForegroundColor Green }
Pause-End
