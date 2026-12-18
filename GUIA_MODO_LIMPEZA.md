# Guia de Integração — Modo Limpeza (sem formatar)

Hoje o RescueFormat tem dois modos: **Pré-formatação** (mapear e fazer backup) e **Pós-formatação** (restaurar). Este guia adiciona um terceiro: **Limpeza**, para quem quer deixar o PC mais rápido sem formatar.

O modo transforma em funcionalidade o diagnóstico manual feito neste PC em out–nov/2026: caches que se recriam, pastas grandes que podem mudar de disco, serviços e programas de inicialização pesados, e erros no Visualizador de Eventos.

> **Status (24/11/2026): fases A a E e G implementadas** na branch `feat/modo-limpeza`. Decisões tomadas: D1, caches 🟢 são apagados de vez e o resto vai para a Lixeira; D2, o app só guia, sem mudar configurações do Windows (a fase F não foi feita); D3, o modo se chama "Só limpar o PC". Diferenças em relação ao plano abaixo:
> - A Lixeira usa a API do Windows (`SHFileOperationW`), sem a dependência `send2trash`.
> - O script de administrador fica em `backend/cleanup_scripts/`, porque tudo que está em `backend/scripts/` é copiado para os backups.
> - Os textos ficam em `lib/cleanup.js` e os estilos em `src/cleanup.css`.
> - A tela mostra o arquivo de paginação. Ele cresce assim que a limpeza libera espaço com a memória no limite, e foi o que "comeu" parte da limpeza feita à mão neste PC.
> - Também avisa quando uma pasta não cabe inteira em nenhum outro disco.

Este documento era o plano: o código descrito aqui já existe.

---

## 0. Antes de tudo: bug no repositório (corrigir primeiro)

A linha `lib/` do `.gitignore` (bloco de Python, linha 14) também ignora **`frontend/src/lib/format.js`**. O arquivo existe no seu PC, mas **não está no Git**. Por isso:

- quem clonar o repositório não consegue compilar o frontend (`ScanDashboard`, `App.jsx` etc. importam `../lib/format`);
- o job `frontend` do CI (`npm run build`) falha.

**Correção:** trocar `lib/` e `lib64/` por `/lib/` e `/lib64/` (vale só na raiz) e depois rodar `git add frontend/src/lib/format.js`.
Confirmação: `git check-ignore -v frontend/src/lib/format.js` deve parar de responder.

---

## 1. Como o modo vai funcionar (visão do usuário)

1. Na tela inicial, a pessoa escolhe entre **Preparar formatação**, **Restaurar após formatar** e **Só limpar o PC**.
2. Em "Só limpar", o app faz uma **varredura somente leitura** e mostra:
   - **Barra de cada disco** com o espaço livre, em alerta abaixo de 15% e crítico abaixo de 10%.
   - **Espaço recuperável**, separado por nível de risco:
     - 🟢 **Seguro (recriado sozinho):** Temp, crash dumps, shaders da GPU, caches de navegador, npm, Yarn, pip e Gradle. Vêm marcados.
     - 🟡 **Revise:** imagens de emulador Android, `node_modules` de projetos antigos, pacotes do Arduino, instaladores em Downloads. Vêm desmarcados.
     - 🔵 **Mover, não apagar:** jogos do Steam no C:, Documentos/Vídeos grandes, pasta CrossDevice. O app só **guia**, porque mover é decisão do usuário.
   - **Saúde do sistema** (só diagnóstico, com tutorial e links de pesquisa como no resto do app):
     - programas que iniciam com o Windows, incluindo entradas mortas;
     - serviços pesados em modo automático;
     - erros recorrentes nos logs: desligamentos inesperados, Bluetooth, BitLocker, Inicialização Rápida;
     - saúde do disco, que já existe no projeto.
3. A pessoa marca o que quer limpar e clica em **"Simular limpeza"**. O app mostra exatamente o que vai sair e quanto espaço libera.
4. Ela confirma num diálogo. O app limpa e mostra o **relatório final**: antes e depois, itens que estavam em uso e foram pulados, e erros.

---

## 2. Backend

### 2.1 Novo módulo `backend/cleaner.py`
Segue o padrão do `scanner.py`: catálogo fixo + funções puras testáveis.

```python
# id: definição. Caminhos sempre a partir de variáveis de ambiente (regra do AGENTS.md).
CLEANUP_TARGETS = {
    "user_temp":     {"path": "%TEMP%",                                "risk": "safe",   "group": "sistema",   "method": "contents"},
    "crash_dumps":   {"path": r"%LOCALAPPDATA%\CrashDumps",            "risk": "safe",   "group": "sistema",   "method": "contents"},
    "amd_shaders":   {"path": [r"%LOCALAPPDATA%\AMD\DxcCache", r"%LOCALAPPDATA%\AMD\DxCache", r"%LOCALAPPDATA%\AMD\OglCache"], "risk": "safe", "group": "gpu", "method": "contents"},
    "nvidia_shaders":{"path": r"%LOCALAPPDATA%\NVIDIA\DXCache",        "risk": "safe",   "group": "gpu",       "method": "contents"},
    "d3d_cache":     {"path": r"%LOCALAPPDATA%\D3DSCache",             "risk": "safe",   "group": "gpu",       "method": "contents"},
    "edge_cache":    {"glob": r"%LOCALAPPDATA%\Microsoft\Edge\User Data\*\{Cache,Code Cache}", "risk": "safe", "group": "navegador", "method": "contents", "close_first": "msedge.exe"},
    "chrome_cache":  {...}, "brave_cache": {...},
    "npm_cache":     {"command": ["npm", "cache", "clean", "--force"], "measure": r"%LOCALAPPDATA%\npm-cache", "risk": "safe", "group": "dev"},
    "yarn_cache":    {"command": ["yarn", "cache", "clean"],           "measure": r"%LOCALAPPDATA%\Yarn\Cache", "risk": "safe", "group": "dev"},
    "pip_cache":     {"command": ["python", "-m", "pip", "cache", "purge"], "measure": r"%LOCALAPPDATA%\pip\cache", "risk": "safe", "group": "dev"},
    "gradle_caches": {"path": r"%USERPROFILE%\.gradle\caches",         "risk": "safe",   "group": "dev",       "method": "contents"},
    "android_tmp":   {"path": r"%LOCALAPPDATA%\Android\Sdk\.downloadIntermediates", "risk": "safe", "group": "dev", "method": "contents"},
    "android_images":{"discover": "android_system_images",             "risk": "review", "group": "dev"},  # uma linha por imagem
    "arduino_staging":{"path": r"%LOCALAPPDATA%\Arduino15\staging",    "risk": "review", "group": "dev",       "method": "contents"},
    "downloads_installers": {"discover": "downloads_installers",       "risk": "review", "group": "pessoal"},
    "recycle_bin":   {"discover": "recycle_bin",                       "risk": "review", "group": "sistema"},  # esvaziar é permanente
    "windows_update":{"guide": "cleanmgr",                             "risk": "safe",   "group": "sistema",   "admin": True},
}
```

**Descobertas dinâmicas** (só leitura, com uma linha por item encontrado):
- `android_system_images`: cada pasta em `Sdk\system-images\<api>\<tipo>\<abi>`, com o tamanho.
- `downloads_installers`: `.exe`, `.msi`, `.zip`, `.iso` na pasta Downloads real (`get_known_folders`). Isso corrige o bug 4.4 do `"Downloads" in current_path`.
- `steam_games_on_system_drive`: ler `steamapps\libraryfolders.vdf` + `appmanifest_*.acf` e listar os jogos instalados no C: e as outras bibliotecas com espaço livre. Só guia: "Propriedades → Arquivos instalados → Mover".
- `large_known_folders`: Documentos, Vídeos e Downloads acima de 5 GB + discos com espaço (`drives.list_drives`). Só guia.
- `orphan_appdata`: pastas grandes em AppData/ProgramData sem programa instalado correspondente (reusa `get_installed_apps`). Só informativo e marcado como "verificar": dá falso positivo (ex.: `npm-cache`, `Claude-Data`).
- `project_node_modules`: `node_modules` de projetos sem modificação há mais de 90 dias, com tamanho (`npm install` traz de volta).

**Diagnóstico do sistema** `system_health()`, só leitura, via `_powershell_json`:
- volumes (`Get-Volume`): livre e % livre;
- memória comprometida (`Win32_OperatingSystem`);
- inicialização: `HKCU/HKLM\...\Run` + `StartupApproved` (habilitado/desabilitado) + **entradas mortas** (executável inexistente ou valor vazio, como `GalaxyClient`, `AF_*` e o antigo Orbit);
- serviços automáticos de terceiros rodando (`Win32_Service`, fora de `System32`), com sugestão de "Manual" para os conhecidos (MySQL, MongoDB, `chromoting`...);
- eventos dos últimos 14 dias agrupados por fonte/ID, com explicação para os conhecidos: Kernel-Power 41, BTHUSB 5, BitLocker 24641, Kernel-Boot 29, Volsnap 25;
- Inicialização Rápida (`HiberbootEnabled`).

### 2.2 Reaproveitar o que já existe
| Reuso | De onde |
|---|---|
| `folder_size()` | `scanner.py`, chamada com `exclude_names=()`: na limpeza o tamanho tem de ser o real |
| `_run`, `_powershell_json`, `_decode` | `scanner.py` |
| `get_known_folders`, `get_installed_apps`, `check_disk_health` | `scanner.py` |
| `list_drives` | `drives.py` |
| `ThreadPoolExecutor` para medir em paralelo | mesmo padrão de `find_gems`/`fast_scan` |
| Middleware de token/origem | `security.py`, já cobre as rotas `/api/*` novas |

> Sugestão: mover `_run`/`_powershell_json` para `backend/winutil.py`, para `cleaner.py` não importar funções "privadas" do `scanner.py`.

### 2.3 Rotas novas em `main.py`
| Rota | O que faz |
|---|---|
| `POST /api/cleanup/scan` | Roda a varredura e guarda em `_last_cleanup` (como `_last_scan`). Devolve itens `{id, label, group, risk, size, paths, admin, close_first, guide}` + `system_health` + `drives` |
| `POST /api/cleanup/preview` `{item_ids}` | Simulação: devolve o que seria apagado, o total e os processos que precisam estar fechados (ex.: Edge aberto). Gera um `preview_id` |
| `POST /api/cleanup/run` `{preview_id}` | Executa **exatamente** a simulação aprovada. Devolve o relatório e grava `Relatorio_Limpeza_<data>.json` em `Arquivos_de_Backup_Gerados/` (já no `.gitignore`) |

### 2.4 Regras de segurança (somam-se às do AGENTS.md)
1. **O navegador só envia IDs**, nunca caminhos. Os caminhos vêm do catálogo do servidor e da última varredura, como já acontece em `/api/export`. ID desconhecido → 400. Sem varredura → 409.
2. **Pasta-raiz permitida:** antes de apagar, `os.path.realpath(alvo)` precisa estar dentro do caminho do catálogo, que fica dentro de `%USERPROFILE%`/`%LOCALAPPDATA%`/`%TEMP%`. Itens de admin (`C:\Windows\Temp`, Windows Update) **não** são apagados pela API.
3. **Nunca seguir links:** pular symlinks **e junctions** (`os.path.isjunction`, Python 3.12+) ao apagar. Uma junction dentro de um cache pode apontar para Documentos.
4. **Apagar o conteúdo, não a pasta:** o app recria a pasta, e alguns quebram se ela some.
5. **Arquivo em uso → pula e conta**, não aborta (`PermissionError` é normal no Temp).
6. **Processo aberto:** se `close_first` estiver rodando (`tasklist`), o item fica bloqueado com o aviso "feche o Edge".
7. **Nada pessoal é apagado direto:** instaladores, `node_modules` e imagens Android vão para a **Lixeira** (`send2trash`). Caches 🟢 são apagados de vez (ver decisão D1).
8. Comandos (`npm`/`yarn`/`pip`) via lista de argumentos, com timeout e nunca com `shell=True`.

### 2.5 Itens de administrador
O app não pede elevação sozinho. Seguindo a regra de "scripts fixos que leem JSON", entra um `backend/scripts/limpeza_admin.ps1` fixo. Ele lê a lista escolhida de um JSON e oferece:
- `cleanmgr /sageset` + `/sagerun` (Windows Update e arquivos de sistema);
- `DISM /Online /Cleanup-Image /AnalyzeComponentStore` e `/StartComponentCleanup`;
- `sfc /verifyonly` e `DISM /ScanHealth` (só verificação);
- `C:\Windows\Temp`;
- **criação de ponto de restauração antes de tudo** (`Checkpoint-Computer`).

A interface gera o JSON e mostra o botão "Abrir limpeza de administrador", que chama o `.bat` de uma linha com `-Verb RunAs` e mostra o UAC.

### 2.6 Dependência
`send2trash==<versão fixa>` em `requirements.txt`.

---

## 3. Frontend

### 3.1 Estrutura (o `App.jsx` continua só orquestrando)
| Arquivo | Papel |
|---|---|
| `App.jsx` | Estado `mode`: `'home' | 'format' | 'recovery' | 'cleanup'` |
| `components/HomeView.jsx` **(novo)** | 3 cartões grandes com ícones Lucide (`HardDrive`, `RotateCcw`, `Sparkles`/`Gauge`) |
| `components/FormatView.jsx` **(novo)** | Sai de dentro do `App.jsx` (o fluxo atual de pré-formatação) |
| `components/CleanupView.jsx` **(novo)** | Discos, total recuperável, grupos por risco e botão "Simular limpeza" |
| `components/CleanupGroup.jsx` **(novo)** | Lista com checkbox, tamanho, `PathLine`, busca/filtro (pendência da 4.5) |
| `components/SystemHealthPanel.jsx` **(novo)** | Inicialização, serviços e eventos, com tutorial offline + links de pesquisa (Google/YouTube), como no Pós-formatação |
| `components/ConfirmDialog.jsx` **(novo)** | Lista do preview, total, "Caches são apagados de vez; o resto vai para a Lixeira" e foco preso no diálogo (a11y) |
| `components/CleanupReport.jsx` **(novo)** | Antes/depois, pulados e erros |
| `lib/cleanup.js` **(novo)** | Nomes amigáveis, explicações e tutoriais por ID (como `format.js`) |
| `services/api.js` | `scanCleanup()`, `previewCleanup(ids)`, `runCleanup(previewId)` |

Padrões do projeto: `useToast()` (sem `alert`), ícones `lucide-react` (sem emoji), `ScanSkeleton`-like durante a varredura, nada de "IA" na interface.

### 3.2 Integração com o modo Pré-formatação
A coluna **"Para o Lixo"** do `ScanDashboard` passa a mostrar o **total recuperável** e o botão **"Limpar antes do backup"**, que abre o modo Limpeza. Isso resolve a 4.4 e diminui o backup.

---

## 4. Testes (`backend/tests/test_cleanup.py`)
- O catálogo expande para caminhos dentro das raízes permitidas, e nenhum é fixo com nome de usuário.
- `run` com ID desconhecido → 400; sem scan → 409; sem token → 401 (já coberto pelo middleware, mas vale um caso).
- Árvore falsa em `tmp_path`: o preview soma certo, e o run apaga só o conteúdo e mantém a pasta.
- **Junction/symlink dentro do cache não é seguido** (cria com `mklink /J` no Windows; o CI já roda em `windows-latest`).
- Arquivo aberto (lock) é pulado e contado.
- Itens "review" vão para a Lixeira (`send2trash` mockado).
- `parse_libraryfolders_vdf` / `parse_appmanifest` com amostras fixas.
- Entradas de inicialização mortas são detectadas (valor vazio / exe inexistente).

Frontend: `npm run lint` + `npm run build`. O CI já faz os dois e volta a passar depois da correção 0.

---

## 5. Ordem de implementação (cada fase com a sua autorização)
| Fase | Entrega | Risco |
|---|---|---|
| **A** | Correção do `.gitignore` (item 0) + branch `feat/modo-limpeza` | Nenhum |
| **B** | `cleaner.py` só leitura + `/api/cleanup/scan` + testes | Nenhum (não apaga nada) |
| **C** | `HomeView`, `FormatView` extraído e `CleanupView` só relatório | Nenhum. **Aqui o app já entrega o diagnóstico que fizemos à mão** |
| **D** | Preview + confirmação + `/run` para itens 🟢 e 🟡 + relatório + testes de segurança | Médio (primeira vez que apaga) |
| **E** | Guias de "mover" (Steam, pastas, CrossDevice) + `limpeza_admin.ps1` | Baixo |
| **F** (opcional) | Ajustes de sistema: serviços para Manual, remover entradas mortas, desativar Inicialização Rápida | Alto. Ver D2 |
| **G** | Atualizar `AGENTS.md` (modo novo + regras 2.4), `README.md` e `GUIA_DE_MELHORIAS.md` (marcar 4.4 como resolvida) | Nenhum |

Depois da fase D, você mesmo usa o app para fazer a limpeza que ficou pendente no seu PC.

---

## 6. Decisões para você
- **D1 — Caches apagados de vez ou para a Lixeira?** Recomendo **de vez** só para os 🟢. Mandar 6 GB de shader para a Lixeira não libera espaço até ela ser esvaziada. Todo o resto vai para a Lixeira.
- **D2 — O app deve mudar configurações do Windows (serviços, inicialização, Inicialização Rápida)?** Recomendo **só guiar** na primeira versão, com passo a passo e link para a tela certa (`ms-settings:startupapps`, `services.msc`). Alterar o sistema exige admin, ponto de restauração e testes que o CI não cobre bem. Vale como fase F depois.
- **D3 — Nome do modo na interface:** "Só limpar o PC", "Otimizar sem formatar" ou outro?

---

## 7. Melhorias extras notadas na revisão
- `walk_files` marca **todo `node_modules`** como "Pode apagar", mas apagar de um projeto ativo quebra o projeto. No modo limpeza ele vira 🟡 com a data da última modificação.
- `files_by_category` continua guardando todos os arquivos (4.3). A varredura de limpeza **não** deve repetir isso: guardar só contagens e totais.
- As duas varreduras demoram (o tamanho do perfil inteiro levou minutos neste PC). Vale fazer junto a parte da 4.3 de progresso (`/api/cleanup/status` ou SSE) e dar a ela a mesma barra de progresso.
- `Iniciar_RescueFormat.bat` ainda sobe o backend com `--reload` (só serve em desenvolvimento).
