# Guia de Implementação de Melhorias — RescueFormat

Análise feita em 24/10/2026 sobre o commit `6bfbe2b`. Arquivos lidos: `backend/main.py`, `backend/scanner.py`, `frontend/src/App.jsx`, `Iniciar_RescueFormat.bat` e configs.

As melhorias estão em ordem de prioridade. Cada item diz **o problema**, **onde está** e **como implementar**.

---

## Fase 1 — Segurança ✅ implementada

> Implementada: token de acesso + checagem de Host/Origin (`backend/security.py`), exportação só com dados do último scan e escape dos `.bat` (`backend/batscript.py`), cofre criptografado `Segredos.enc` com senha (`backend/vault.py`), scan limitado ao perfil do usuário. Testes em `backend/tests/`.

### 1.1 Qualquer site aberto no navegador consegue ler suas senhas de Wi-Fi
**Onde:** `backend/main.py:10-16` (`allow_origins=["*"]`) e as rotas sem autenticação.

**Problema:** enquanto o backend está rodando, qualquer página que você abrir no navegador pode chamar `http://localhost:8000/api/scan` ou `/api/load` e receber a chave do Windows, todas as senhas de Wi-Fi e a lista de programas. O CORS liberado para `*` permite isso.

**Como implementar:**
1. Restringir o CORS à origem do frontend:
   ```python
   allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"]
   allow_credentials=False
   ```
2. Melhor ainda (ver Fase 4.1): servir o frontend pelo próprio FastAPI, na mesma porta, e remover o CORS.
3. Gerar um token aleatório na inicialização (`secrets.token_urlsafe(32)`), entregá-lo ao frontend pela URL de abertura e exigir o header `X-RescueFormat-Token` em todas as rotas `/api/*` (via `Depends`).
4. Iniciar o uvicorn explicitamente com `--host 127.0.0.1`.

### 1.2 Injeção de comandos nos `.bat` gerados
**Onde:** `backend/main.py:57-58` e `77-78`.

**Problema:** nomes de programas e caminhos são escritos direto no `.bat`. Um programa chamado `Foo & del /q C:\*` ou um caminho com `%`, `&`, `|`, `^`, `"` vira comando. Pior: `/api/export` aceita **qualquer JSON** (`plan: dict`) e, com o CORS aberto, um site malicioso pode gravar um `Realizar_Backup.bat` que você mesmo vai executar depois.

**Como implementar:**
1. Trocar `plan: dict` por um modelo Pydantic tipado (`ExportPlan` com `gems: list[Gem]`, `installed_apps: list[str]` etc.).
2. Não montar comandos a partir de texto livre. Opções:
   - Gravar os dados num JSON e fazer o script (preferencialmente **PowerShell**, `.ps1`) **ler** esse JSON, em vez de embutir os valores no código.
   - Se continuar com `.bat`, escapar `%` → `%%` e `^ & | < > "`, e rejeitar caminhos que não existam ou que não estejam dentro do perfil do usuário.
3. Validar no backend que cada `gem.path` veio do scan (guardar o último resultado em memória e comparar), não do cliente.

### 1.3 Senhas e chave do Windows salvas em texto puro no pen drive
**Onde:** `Format_Master_Plan.json`, gravado em `main.py:48-49`.

**Como implementar:**
- Separar os segredos (Wi-Fi + chave) num arquivo próprio, criptografado com senha escolhida pelo usuário (`cryptography` → `Fernet` com chave derivada por `Scrypt`/`PBKDF2`).
- No Modo Sobrevivência, pedir a senha para mostrar esses dados.
- No mínimo: avisar na interface que o arquivo contém senhas e não deve ser compartilhado.

### 1.4 `/api/scan` aceita qualquer caminho
**Onde:** `main.py:18-26`. Limitar `path` ao perfil do usuário (ou a uma lista de unidades) e limitar `max_depth` (ex.: `Field(5, ge=1, le=10)`).

---

## Fase 2 — Bugs que fazem funções não funcionarem ✅ implementada

> Implementada: Wi-Fi via `netsh wlan export` (XML), saúde do disco via `Get-PhysicalDisk` com estado "desconhecido", backup por `gem_id`, gems por caminho exato (com OneDrive e sem pastas aninhadas), `chcp 65001` nos `.bat`. O item 2.6 foi resolvido junto com a Fase 1. Testes em `backend/tests/test_phase2.py`.

### 2.1 Extrator de Wi-Fi retorna lista vazia em Windows em português ✅ confirmado neste PC
**Onde:** `scanner.py:36-46`.

**Problema:** o código procura `"Perfil de Todos os Usuários"`, mas o Windows 11 PT-BR escreve **`"Todos os Perfis de Usuários"`**. Além disso, decodifica com `cp1252` enquanto o console usa outra página de código (850 / UTF-8), então o `á` nunca bate. Resultado: nenhum perfil é encontrado. Também `line.split(":")[1]` corta SSIDs que tenham `:`.

**Como implementar (recomendado):** parar de interpretar texto e usar a exportação nativa em XML, que ainda permite restaurar automaticamente:
```python
subprocess.run(["netsh", "wlan", "export", "profile", "key=clear", f"folder={wifi_dir}"], check=True)
# cada arquivo XML tem <SSIDConfig><SSID><name> e <sharedKey><keyMaterial>
```
Ler os XML com `xml.etree.ElementTree` para mostrar na tela, e no PC novo restaurar com:
```bat
for %%f in ("%~dp0Wifi\*.xml") do netsh wlan add profile filename="%%f" user=all
```

### 2.2 Saúde do disco sempre mostra "ALERTA" ✅ confirmado neste PC
**Onde:** `scanner.py:55-65` e `App.jsx:184-185`.

**Problema:** o `wmic` foi removido do Windows 11 (não existe neste PC). O backend cai no `except` e devolve `"unknown"`; o frontend trata tudo que não é `ok` como **"Disco falhando!"**. Ou seja, o usuário sempre recebe um alerta falso.

**Como implementar:**
1. Backend — usar PowerShell:
   ```python
   cmd = ["powershell", "-NoProfile", "-Command",
          "Get-PhysicalDisk | Select FriendlyName,HealthStatus,OperationalStatus,MediaType | ConvertTo-Json"]
   ```
   Opcional (precisa de admin): `Get-PhysicalDisk | Get-StorageReliabilityCounter` para temperatura, desgaste e erros de leitura.
2. Frontend — tratar três estados: `ok` (verde), `warning` (vermelho) e `unknown` (cinza, "Não foi possível verificar").
3. Ajustar o texto: o status atual não é S.M.A.R.T completo, é o resumo do Windows.

### 2.3 Backups do Chrome e do Edge se sobrescrevem
**Onde:** `main.py:76-78`.

**Problema:** o destino usa só o último nome da pasta. `chrome_sessions` e `edge_sessions` terminam ambos em `Sessions` → o segundo apaga o primeiro. O mesmo acontece com qualquer par de pastas de mesmo nome.

**Como implementar:** usar o `gem_id` (ou o caminho relativo ao perfil) como nome do destino: `BKP_RESCUEFORMAT\{gem_id}`.

### 2.4 Toda pasta `.vscode` de projeto vira "Ouro"
**Onde:** `scanner.py:150-155`.

**Problema:** `endswith(".vscode")` casa com `Documentos\projeto-x\.vscode`, `Desktop\y\.vscode` etc. Isso gera dezenas de itens repetidos que já estão dentro de Documentos/Desktop (copiados duas vezes).

**Como implementar:** comparar caminhos **absolutos** a partir do perfil, não por substring:
```python
home = Path(start_path)
GEM_PATHS = {gid: (home / rel).resolve() for gid, rel in HIDDEN_GEMS.items()}
for gid, p in GEM_PATHS.items():
    if p.exists(): results["gems"].append({"path": str(p), "gem_id": gid})
```
Isso também elimina a necessidade de varrer o disco inteiro para achar as gems. Depois, remover gems que estejam dentro de outra gem já selecionada.

### 2.5 Pastas padrão erradas quando há OneDrive ou pasta movida
**Onde:** `scanner.py:113-117`.

**Problema:** com OneDrive, Documentos/Área de Trabalho ficam em `~\OneDrive\Documentos`, e a pasta `~\Documents` pode estar vazia. Também falta `pasta_music` nos nomes amigáveis.

**Como implementar:** ler os caminhos reais em `HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders` (expandindo `%USERPROFILE%` com `os.path.expandvars`) ou via `SHGetKnownFolderPath`.

### 2.6 Botão "Gerar Scripts" mostra sucesso mesmo quando dá erro
**Onde:** `App.jsx:67-70`. O backend devolve HTTP 200 com `{"status": "error"}`; o frontend só olha `res.ok`.

**Como implementar:** no backend, usar `raise HTTPException(500, detail=...)` em vez de devolver 200 com erro. No frontend, checar `payload.status === 'success'` e mostrar a mensagem de erro.

### 2.7 Acentos quebram os `.bat`
**Onde:** `main.py:52-79`. Os arquivos são gravados em UTF-8, mas o `cmd` lê na página de código 850. Usuários como `C:\Users\João` quebram o `xcopy`.

**Como implementar:** adicionar `chcp 65001 >nul` logo após `@echo off` (ou migrar para `.ps1`, que lida melhor com UTF-8).

---

## Fase 3 — Backup e restauração mais confiáveis ✅ implementada

> Implementada: programas via `winget list`/`winget export` com lista "baixar manualmente" e seleção; backup e restauração em scripts PowerShell fixos (`backend/scripts/`) com `robocopy`, resumo e log; escolha do destino com checagem de espaço; `Restaurar_Tudo.bat` (drivers → Wi-Fi → pastas → programas); drivers só com administrador; chave OEM da placa-mãe e tipo de licença; 9 novas gems (arquivos e pastas) e opcionais desmarcadas. O cofre passou a usar PBKDF2 para o PowerShell conseguir abri-lo. Também adiantou parte do 4.2 (seleção de pastas e programas). Testes em `backend/tests/test_phase3.py`.

### 3.1 Reinstalação de programas: usar `winget export`/`import`
**Onde:** `main.py:55-58`, `scanner.py:67-89`.

**Problema:** o `DisplayName` do registro raramente bate com o nome no winget (ex.: `Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.38.33130`). A maior parte dos `winget install --name` vai falhar ou pedir escolha. A lista também inclui componentes de sistema, drivers e runtimes.

**Como implementar:**
1. Antes de formatar: `winget export -o "%~dp0programas.json" --include-versions` — gera IDs exatos (`Google.Chrome`, `Microsoft.VisualStudioCode`).
2. No PC novo: `winget import -i programas.json --accept-package-agreements --accept-source-agreements --ignore-unavailable`.
3. Mostrar na interface **duas listas**: "Reinstala sozinho (winget)" e "Você precisa baixar manualmente" (o que está no registro mas não no export).
4. No registro, ignorar entradas com `SystemComponent = 1`, `ParentKeyName` preenchido ou `ReleaseType` em (`Update`, `Hotfix`, `Security Update`).
5. Permitir que o usuário desmarque programas.

### 3.2 Trocar `xcopy` por `robocopy`
**Onde:** `main.py:78`.

```bat
robocopy "%ORIGEM%" "%DESTINO%\%GEM_ID%" /E /COPY:DAT /R:1 /W:1 /XJ ^
  /XD node_modules .cache __pycache__ .venv venv /LOG+:"%DESTINO%\backup.log" /NP /TEE
if %ERRORLEVEL% GEQ 8 echo [ERRO] Falha ao copiar %GEM_ID% & set FALHAS=1
```
Vantagens: retoma de onde parou, pula caches (`/XD`), ignora junctions (`/XJ`, evita loops em `AppData`), gera log e informa erro pelo código de saída. No final, mostrar resumo "X pastas copiadas, Y falharam".

### 3.3 Escolher o destino (pen drive/HD) e checar espaço
**Problema:** o script grava em `BKP_RESCUEFORMAT` na pasta onde foi executado, e o usuário precisa arrastar tudo depois — o dobro do tempo e do espaço.

**Como implementar:**
- No backend, calcular o tamanho de cada gem (soma de `st_size`, com `os.scandir`).
- No frontend, listar unidades removíveis (`GetDriveTypeW == DRIVE_REMOVABLE` ou `Get-Volume`) com espaço livre, e deixar o usuário escolher.
- Bloquear a exportação se o total for maior que o espaço livre.

### 3.4 Gerar script de **restauração** (`Restaurar_Tudo.bat`)
**Problema:** hoje a restauração é manual, seguindo textos na tela. E o "Caminho Alvo" mostra o caminho antigo (`C:\Users\NomeAntigo\...`), que pode não existir se o nome de usuário mudar.

**Como implementar:**
- Salvar cada gem com caminho **relativo ao perfil** (`AppData\Roaming\Code`) além do absoluto.
- Gerar `Restaurar_Tudo.bat` que copia de volta usando `%USERPROFILE%\<relativo>` com `robocopy`, restaura Wi-Fi (item 2.1) e chama `winget import` (item 3.1).
- Pedir para fechar Chrome/Edge/VS Code antes (checar com `tasklist`).

### 3.5 Exportação de drivers precisa de administrador
**Onde:** `main.py:68-71`. O script imprime "Drivers exportados com sucesso!" mesmo quando o DISM falha.

**Como implementar:**
```bat
net session >nul 2>&1 || (echo Execute como Administrador & pause & exit /b 1)
dism /online /export-driver /destination:"%DESTINO%\Drivers"
if errorlevel 1 (echo [ERRO] Falha ao exportar drivers) else (echo Drivers exportados)
```
E gerar a restauração: `pnputil /add-driver "%~dp0Drivers\*.inf" /subdirs /install`.

### 3.6 Chave do Windows mais confiável
**Onde:** `scanner.py:22-30`. `BackupProductKeyDefault` costuma ser uma chave genérica, não a sua.

**Como implementar:** primeiro tentar a chave OEM da placa-mãe:
```powershell
(Get-CimInstance SoftwareLicensingService).OA3xOriginalProductKey
```
Mostrar também o tipo de licença (licença digital vinculada à conta Microsoft dispensa chave) — e explicar isso na tela.

### 3.7 Mais "gems" úteis
Sugestões de pastas a detectar (se existirem): `.ssh`, `.gitconfig`, perfis completos de navegador (favoritos: `...\User Data\Default\Bookmarks`), `AppData\Roaming\Mozilla\Firefox\Profiles`, saves de jogos (`Saved Games`, `Documents\My Games`), `AppData\Roaming\Microsoft\Windows\Start Menu`, configurações do Windows Terminal, OBS, Discord.

E questionar: `android_sdk` tem vários GB e pode ser baixado de novo — talvez classificar como "opcional".

---

## Fase 4 — Experiência de uso

### 4.1 O Modo Pós-Formatação exige Python e Node no PC recém-formatado
**Problema principal de UX:** depois de formatar, o PC não tem Python nem Node. O README manda abrir o `Iniciar_RescueFormat.bat`, que não vai funcionar. E o lançador também não roda `npm install` / `pip install`.

**Como implementar (escolher uma ou combinar):**
1. **Guia offline em HTML** (mais simples e de maior impacto): no export, gerar `Guia_de_Sobrevivencia.html` autossuficiente (CSS e dados embutidos) dentro da pasta de backup. Abre com duplo-clique em qualquer Windows, sem instalar nada.
2. **Um único executável:** `npm run build` no frontend → FastAPI serve `frontend/dist` com `StaticFiles` → empacotar com PyInstaller (`--onefile`). Resultado: `RescueFormat.exe` roda sem Python/Node e elimina o CORS (item 1.1).
3. Corrigir o lançador atual: checar se `python`/`npm` existem, rodar `pip install -r requirements.txt` e `npm install` na primeira vez, e tirar o `--reload` (só serve para desenvolvimento).

### 4.2 Deixar o usuário escolher o que entra no backup
Hoje a tela diz "o robô fará backup destas pastas" sem opção. Adicionar checkbox em cada gem e cada programa, tamanho de cada pasta e total selecionado. Enviar ao `/api/export` só os IDs escolhidos.

### 4.3 Varredura lenta, sem progresso e com JSON gigante
**Onde:** `scanner.py:103-108, 174-177`.

**Problema:** `files_by_category` guarda **todos** os arquivos encontrados (centenas de milhares de entradas), mas a interface não usa isso. Esse JSON trafega para o navegador e vai para o `Format_Master_Plan.json`. A rota também trava até terminar, sem feedback.

**Como implementar:**
- Guardar só contagem e tamanho total por categoria.
- Rodar o scan em segundo plano (`BackgroundTasks` ou thread) e expor `/api/scan/status` com progresso (pastas visitadas, item atual), ou usar Server-Sent Events.
- Com o item 2.4, as gems não dependem mais da varredura recursiva; a varredura serve só para lixo e arquivos grandes.

### 4.4 A seção "Lixo" não faz nada ✅ implementada
**Feito:** virou o Modo Limpeza (`GUIA_MODO_LIMPEZA.md`), com simulação, confirmação e Lixeira para o que não é cache. A coluna "Para o Lixo" tem o botão "Limpar antes do backup", `node_modules` aparece como "revise antes de apagar" e a checagem de Downloads passou a usar a pasta real do Windows, sem diferenciar maiúsculas.

Mostrar tamanho total recuperável e, opcionalmente, um botão para limpar (com confirmação e enviando para a Lixeira via `send2trash`, nunca apagando direto). Corrigir também `"Downloads" in current_path` (`scanner.py:171`), que diferencia maiúsculas e pega qualquer caminho com "Downloads" no meio.

### 4.5 Detalhes do frontend ✅ quase toda implementada (falta busca/filtro nas listas)
- Remover a URL fixa `http://localhost:8000`: usar `server.proxy` no `vite.config.js` e chamar `/api/...`.
- Remover `axios` do `package.json` (não é usado).
- Quebrar `App.jsx` em componentes (`ScanView`, `RecoveryView`, `GemList`, `HealthBadge`) e mover os dicionários `friendlyNames`/`tutorials` para um arquivo `gems.js` — hoje são recriados a cada render e ficam dessincronizados (`pasta_music` falta nos dois, `android_sdk` falta nos tutoriais).
- Trocar `alert()` por mensagens na própria tela.
- Listas longas (programas, lixo): adicionar busca/filtro.
- Usar chaves estáveis (`g.path`) em vez de índice no `.map`.
- `index.html`: `lang="pt-BR"`.

---

## Fase 5 — Qualidade do código (dependências fixadas, testes e CI já feitos)

| Item | O que fazer |
|---|---|
| Dependências sem versão | Fixar em `requirements.txt` (`fastapi==x.y.z`, etc.) |
| Sem testes | `pytest` para `scanner.py` usando `tmp_path` (estrutura fake de pastas), e para a geração de scripts (validar escaping) |
| `import` no meio do arquivo | Mover `winreg`/`subprocess` para o topo de `scanner.py` |
| Funções só-Windows | Proteger com `if sys.platform == "win32"` para permitir testes em CI |
| `except Exception` silencioso | Registrar com `logging` num arquivo `rescueformat.log` |
| Caminho da exportação repetido | Centralizar `EXPORT_DIR` numa constante/config |
| README | Remover "IA" (não há IA no projeto), atualizar requisitos e o fluxo novo |
| CI | GitHub Actions com `oxlint`, `ruff` e `pytest` |

---

## Ordem sugerida de execução

1. **Fase 1 inteira** (segurança) — 1 a 2 dias.
2. **2.1, 2.2, 2.3, 2.4, 2.6** — bugs confirmados que afetam o uso hoje.
3. **3.1 (winget export/import) + 3.2 (robocopy) + 3.4 (restauração)** — onde está o maior ganho de confiabilidade.
4. **4.1 (guia HTML offline)** — resolve o problema do PC formatado sem Python/Node.
5. **4.2 e 4.3** — seleção de itens e progresso.
6. Resto da Fase 3, 4 e 5 conforme o tempo.
