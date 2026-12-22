# RescueFormat - Limpeza de administrador (Modo Limpeza)
# Script fixo: lê as tarefas escolhidas em tarefas.json, na mesma pasta.
# Não usa Remove-Item -Recurse: no PowerShell 5.1 ele pode seguir junctions e apagar o destino.

$ErrorActionPreference = 'Continue'
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $pasta 'Relatorio_Admin.txt'

function Escrever([string]$texto, [string]$cor = 'Gray') {
    Write-Host $texto -ForegroundColor $cor
    Add-Content -LiteralPath $log -Value ("[{0:HH:mm:ss}] {1}" -f (Get-Date), $texto) -Encoding UTF8
}

function Limpar-Conteudo([string]$Alvo, [int]$HorasMinimas = 0) {
    # Apaga arquivos dentro de $Alvo sem entrar em links/junctions. Devolve os bytes liberados.
    if (-not (Test-Path -LiteralPath $Alvo)) { return 0 }
    $limite = (Get-Date).AddHours(-$HorasMinimas)
    $liberado = 0
    $pilha = New-Object System.Collections.Stack
    $pilha.Push($Alvo)
    while ($pilha.Count -gt 0) {
        $atual = $pilha.Pop()
        foreach ($item in @(Get-ChildItem -LiteralPath $atual -Force -ErrorAction SilentlyContinue)) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
            if ($item.PSIsContainer) { $pilha.Push($item.FullName); continue }
            # A criação também conta: um arquivo recém-extraído pode trazer a data antiga do pacote
            if ($item.LastWriteTime -gt $limite -or $item.CreationTime -gt $limite) { continue }
            try {
                $tamanho = $item.Length
                Remove-Item -LiteralPath $item.FullName -Force -ErrorAction Stop
                $liberado += $tamanho
            } catch { }  # em uso: fica para depois
        }
    }
    return $liberado
}

function Livre-C { (Get-PSDrive -Name ($env:SystemDrive.TrimEnd(':'))).Free }

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Este script precisa ser aberto como administrador.' -ForegroundColor Red
    Read-Host 'Pressione Enter para fechar'
    exit 1
}

$tarefas = (Get-Content -LiteralPath (Join-Path $pasta 'tarefas.json') -Raw -Encoding UTF8 | ConvertFrom-Json).tasks
$inicio = Livre-C
Escrever "=== Limpeza de administrador: $($tarefas -join ', ') ===" 'Cyan'

foreach ($tarefa in $tarefas) {
    switch ($tarefa) {
        'restore_point' {
            Escrever 'Criando ponto de restauração...' 'Cyan'
            try {
                Enable-ComputerRestore -Drive "$env:SystemDrive\" -ErrorAction SilentlyContinue
                Checkpoint-Computer -Description 'RescueFormat - antes da limpeza' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop
                Escrever 'Ponto de restauração criado.' 'Green'
            } catch {
                Escrever "Não foi possível criar o ponto de restauração: $($_.Exception.Message)" 'Yellow'
                Escrever '(O Windows só permite um a cada 24 h. Sem espaço livre ele também falha.)' 'Yellow'
            }
        }
        'windows_temp' {
            Escrever 'Limpando a pasta Temp do Windows (arquivos com mais de 24 h)...' 'Cyan'
            $bytes = Limpar-Conteudo (Join-Path $env:SystemRoot 'Temp') 24
            Escrever ("Temp do Windows: {0:N2} GB liberados." -f ($bytes / 1GB)) 'Green'
        }
        'update_download' {
            Escrever 'Limpando downloads antigos do Windows Update...' 'Cyan'
            Stop-Service -Name wuauserv, bits -Force -ErrorAction SilentlyContinue
            $bytes = Limpar-Conteudo (Join-Path $env:SystemRoot 'SoftwareDistribution\Download')
            Start-Service -Name bits, wuauserv -ErrorAction SilentlyContinue
            Escrever ("Windows Update: {0:N2} GB liberados." -f ($bytes / 1GB)) 'Green'
        }
        'component_cleanup' {
            Escrever 'Limpando versões antigas de componentes do Windows (DISM). Pode levar vários minutos...' 'Cyan'
            Dism.exe /Online /Cleanup-Image /StartComponentCleanup
            Escrever "DISM terminou com código $LASTEXITCODE." 'Green'
        }
        'system_check' {
            Escrever 'Verificando arquivos do sistema (só verificação, nada é alterado)...' 'Cyan'
            sfc.exe /verifyonly
            Escrever "SFC terminou com código $LASTEXITCODE (0 = nenhum problema encontrado)." 'Green'
            Dism.exe /Online /Cleanup-Image /ScanHealth
            Escrever "DISM ScanHealth terminou com código $LASTEXITCODE." 'Green'
            Escrever 'Se algum problema foi encontrado, rode depois: DISM /Online /Cleanup-Image /RestoreHealth e sfc /scannow.' 'Yellow'
        }
    }
}

$fim = Livre-C
Escrever ("=== Fim. Espaço livre no {0}: {1:N2} GB (antes {2:N2} GB) ===" -f $env:SystemDrive, ($fim / 1GB), ($inicio / 1GB)) 'Cyan'
Escrever "Relatório salvo em $log" 'Gray'
Read-Host 'Pressione Enter para fechar'
