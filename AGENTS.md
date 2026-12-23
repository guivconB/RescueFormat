# RescueFormat

Ferramenta local para Windows com três modos: **Só limpar o PC** (libera espaço e mostra o que deixa o Windows lento, sem formatar), **Preparar formatação** (mapeia pastas, programas, Wi-Fi, chave do Windows e saúde do disco e gera o backup) e **Restaurar após formatar**.

## Stack e comandos

- **Backend (`backend/`):** Python 3 + FastAPI + Uvicorn. Testes: `pip install -r backend/requirements-dev.txt` e `pytest` dentro de `backend/`.
- **Frontend (`frontend/`):** React 19 + Vite. `npm run dev`, `npm run build`, `npm run lint`, `npm test` (`node --test`, sem dependência extra; só funções puras de `src/lib/`).
- **Rodar tudo:** `Iniciar_RescueFormat.bat` na raiz (sobe a API e o Vite e abre o navegador).

## Como funciona

- **Pré-formatação:** `scanner.py` varre a pasta do usuário (`os.scandir`), lê programas do Registro e do `winget`, extrai Wi-Fi (`netsh`), chave do Windows e saúde do disco. O resultado vira `Format_Master_Plan.json`, mais os scripts de backup e restauração.
- **O que ficou de fora:** `find_uncovered` lista só o primeiro nível do perfil e do disco do Windows (fora do perfil, só `databases.py` lê mais alguma coisa) e classifica em `personal` (vem marcado), `config`, `partial`, `cloud`, `system_root` e `rebuildable` (só informa). `merge_extras` junta os escolhidos às gems sem copiar nada duas vezes; o que foi desmarcado dentro de um extra vai em `exclude`, respeitado por `backup.ps1` e `restaurar.ps1`. O plano guarda `not_included`.
- **Bancos de dados e WSL:** `databases.py` localiza as pastas de dados de MySQL, MariaDB, MongoDB, PostgreSQL, SQL Server e Docker pelos serviços do Windows e pelos locais padrão (`ProgramData`, `Program Files`, `AppData`). Só lê a linha de comando dos serviços, o `my.ini`/`mongod.cfg` e o tamanho das pastas; não conecta nos bancos. As distribuições do WSL vêm do Registro (`HKCU\...\Lxss`), sem as do Docker. Viram o grupo `database` de `uncovered`, que só informa: o app não copia arquivos de banco, ensina a exportar. Os textos ficam em `DATABASE_EXPORT` (`format.js`) e `DATABASE_IMPORT` (`offline_guide.py`).
- **Projetos Git:** `repos.py` procura `.git` no perfil, na raiz do disco e nas outras partições do disco do Windows, e conta alterações, commits sem push, stash e arquivos ignorados importantes (`.env`, chaves). Só leitura, sem `git fetch`. `/api/repos/check` confere de novo sem refazer a varredura, e `/api/repos/open` abre a pasta pelo ID. Os comandos para copiar ficam em `src/lib/repos.js`: o app nunca faz commit nem push.
- **Agentes de IA:** `agents.py` separa Claude Code e Antigravity em memória/configuração e conversas (`AGENT_GEMS`). Na pasta `.claude\projects`, o campo `projects` da gem diz se o `backup.ps1` copia só as subpastas `memory` ou o resto. Os servidores MCP vão só para o cofre (`mcp_files` e `mcp_servers`). A exportação grava `Memoria_dos_Agentes\*.md`, um por projeto. O `restaurar.ps1` renomeia as pastas de `projects` quando o nome de usuário muda e nunca troca o que já existe.
- **Outras partições:** `partition_items` (`scanner.py`) lista as unidades com arquivos no disco físico do Windows. Grupo `partition`, que também só informa.
- **FAT32:** `max_file` em cada destino (`drives.py`) é o maior arquivo aceito, e `largest` em cada item é o maior arquivo dele. A tela avisa antes, e a verificação explica a falha com `too_big`. Não bloqueia.
- **Favoritos:** `bookmarks.py` lê `Bookmarks` e `AccountBookmarks` de todos os perfis do Chrome e do Edge e gera `Favoritos/*.html` na exportação. O scan devolve só contagens.
- **Pós-formatação:** o app (ou `Restaurar_Tudo.bat`) lê o plano salvo e restaura sem precisar varrer de novo.
- **Modo Limpeza:** `cleaner.py` só lê (catálogo de caches baseado em variáveis de ambiente, imagens do Android, `node_modules` parados, jogos do Steam, pastas grandes, Lixeira e a saúde do sistema: discos, memória, arquivo de paginação, inicialização, serviços e eventos). `cleanup_actions.py` executa: `/api/cleanup/scan` → `/api/cleanup/preview` (simulação) → `/api/cleanup/run` (executa a simulação aprovada uma vez só e grava `Relatorio_Limpeza_*.json` em `Arquivos_de_Backup_Gerados/`). Tarefas de administrador usam o script fixo `backend/cleanup_scripts/limpeza_admin.ps1`, que lê `tarefas.json` (pasta separada de `backend/scripts/` para não ir para os backups).
- A lógica de backup e restauração fica em scripts PowerShell fixos (`backend/scripts/backup.ps1` e `restaurar.ps1`) que leem os dados do JSON. Os `.bat` são só atalhos de uma linha. **Não voltar a gerar `.bat` com dados do usuário embutidos** (foi a causa de injeção de comando e de quebra com acentos).

## Regras de segurança (não regredir)

- A API só aceita `localhost`/`127.0.0.1`, a origem do Vite e o token do header `x-rescueformat-token` (`backend/security.py`; o token fica em `.rescueformat_token`, ignorado pelo Git).
- Senhas de Wi-Fi e chave do Windows nunca são gravadas em texto puro: vão para o cofre `Segredos.enc` (`backend/vault.py`, PBKDF2-SHA256 + Fernet). O formato v2 foi escolhido porque o PowerShell consegue abrir o cofre sem Python no PC recém-formatado. Manter compatibilidade com a v1 (scrypt).
- Nunca usar caminho fixo de usuário: sempre `os.path.expanduser("~")` ou variáveis de ambiente.
- **Exportação:** o navegador manda só IDs (`excluded_gems`, `included_extras`, `excluded_bookmarks`); os caminhos vêm sempre da última varredura no servidor.
- Senhas do navegador (`Login Data`) nunca são lidas; o app só avisa que elas não entram no backup.
- Login de agente de IA nunca é copiado: `CREDENTIAL_FILES` (`agents.py`) vira o campo `credentials` de qualquer item que contenha esses arquivos, inclusive uma pasta marcada por inteiro. `backup.ps1` não copia e apaga a sobra de um backup antigo, e `restaurar.ps1` não devolve. Ao incluir outro agente, acrescente os arquivos de login dele.
- O Git só roda em caminhos da última varredura, nunca nos de um plano lido do disco, e sempre com `--no-optional-locks` e `core.fsmonitor=false`. Não mexer em `safe.directory`.
- `ready` em `/api/backup/verify` exige cópia completa **e** destino fora do disco **físico** do Windows (`windows_disk` em `drives.py`; `None` = não deu para saber, e também não dá o selo). Comparar só a letra não basta: a instalação do Windows pode apagar todas as partições do disco. Não voltar a dar o selo só pela cópia.
- O selo também cai quando algo marcado na tela não está no pacote: o plano guarda `selection` (só IDs), e `src/lib/selection.js` compara com o que está marcado agora. É calculado a cada tela; não voltar a guardar um "já verificado". Plano sem `selection` é de versão antiga e nunca fica pronto.
- O selo cai também com `repos_at_risk`: projeto com trabalho pendente, ou que o Git não conseguiu ler, fora do pacote. Dentro do pacote ou em outra partição, só avisa. `is_covered` (`scanner.py`) e `isCovered` (`selection.js`) têm a mesma regra: mude as duas.
- Toda saída com dados pessoais vai para `Arquivos_de_Backup_Gerados/` (ou o destino escolhido na interface), que está no `.gitignore`. Nada gerado pode ir para o repositório.
- **Limpeza:** o navegador manda só IDs; caminhos e ações vêm da última análise guardada no servidor. Antes de apagar, `check_path` exige que o caminho real esteja dentro do perfil/AppData/Temp/Downloads e não seja a própria pasta principal. Nunca entrar em symlinks/junctions (atributo de reparse point). Na pasta Temp, arquivos e pastas mexidos ou criados há menos de 24 h ficam (pode haver uma instalação em andamento). Caches `safe` são apagados de vez; o resto vai para a Lixeira (`SHFileOperationW` com `FOF_ALLOWUNDO`). Itens `move` e `admin` nunca são executados pela API: o app só guia. Não usar `Remove-Item -Recurse` em PowerShell 5.1 (segue junctions). O app não muda configurações do Windows (serviços, inicialização): só ensina.

## Frontend

- `src/App.jsx` só orquestra as telas (`home`, `cleanup`, `format`, `recovery`). Chamadas à API ficam em `src/services/api.js`; nomes amigáveis, tutoriais e formatação em `src/lib/format.js` (backup) e `src/lib/cleanup.js` (limpeza). Estilos da tela inicial e da limpeza em `src/cleanup.css`.
- Componentes em `src/components/`: `TopBar` (navegação global), `HomeView`, `FormatView` (pré-formatação com stepper e barra de resumo), `ScanDashboard` (grid 2×2 com busca/filtro + `ScanSkeleton`), `UncoveredPanel` (o que ficou de fora) + `DatabaseGroup` (bancos de dados e WSL) + `PartitionGroup` (outras partições), `ReposPanel` (projetos Git), `AgentsPanel` (memória e conversas dos agentes), `ExportPanel`, `BookmarksPanel`, `BeforeFormatChecklist`, `RecoveryView`, `CleanupView` (+ `CleanupGroup`, `MoveGuides`, `AdminPanel`, `SystemHealthPanel`, `ConfirmDialog`, `CleanupReport`), `PathLine` (caminho + botão copiar) e `Toast`.
- A varredura (`scanData`) e o plano lido do backup (`savedPlan`) são estados separados no `App.jsx`: abrir "Restaurar" não pode trocar os dados da tela de formatação.
- Fontes vêm do `@fontsource-variable`; a interface e o guia offline não carregam nada da internet.
- Avisos ao usuário usam `useToast()`; não usar `alert()`. Ícones vêm do `lucide-react`; não usar emojis na interface.
- O app não tem inteligência artificial própria e não deve dizer que tem. A interface pode citar os agentes que a pessoa já usa (Claude Code, Antigravity).

## CI

`.github/workflows/ci.yml`: `pytest` no Windows (o backend usa APIs do Windows) e `oxlint`, `npm test` e build do frontend. Dependências Python fixadas em `backend/requirements*.txt`.

## Roadmap

`GUIA_DE_MELHORIAS.md` é a fonte de verdade: as Fases 1 a 4 (incluindo guia HTML offline, progresso em tempo real e verificador de backup), o Modo Limpeza (`GUIA_MODO_LIMPEZA.md`) e a base de distribuição em executável único (`backend/launcher.py`, `RescueFormat.spec`, `build_exe.ps1` e `.github/workflows/release.yml`, com o FastAPI servindo `frontend/dist` e injetando o token via `<meta name="rf-token">`) estão implementados. A v1.1 (`GUIA_V1.1.md`) e a v1.2 (seção 1 do `GUIA_PROXIMAS_VERSOES.md`) também estão implementadas; o plano das próximas versões está em `GUIA_PROXIMAS_VERSOES.md`. Para publicar uma release, basta criar e enviar uma tag `v*` (ex.: `v1.0.0`).
