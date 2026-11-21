# RescueFormat

Ferramenta local para Windows que mapeia o PC antes de formatar (pastas importantes, programas, Wi-Fi, chave do Windows, saúde do disco), gera backup e, depois da formatação, guia a restauração.

## Stack e comandos

- **Backend (`backend/`):** Python 3 + FastAPI + Uvicorn. Testes: `pip install -r backend/requirements-dev.txt` e `pytest` dentro de `backend/`.
- **Frontend (`frontend/`):** React 19 + Vite. `npm run dev`, `npm run build`, `npm run lint`.
- **Rodar tudo:** `Iniciar_RescueFormat.bat` na raiz (sobe a API e o Vite e abre o navegador).

## Como funciona

- **Pré-formatação:** `scanner.py` varre a pasta do usuário (`os.scandir`), lê programas do Registro e do `winget`, extrai Wi-Fi (`netsh`), chave do Windows e saúde do disco. O resultado vira `Format_Master_Plan.json`, mais os scripts de backup e restauração.
- **Pós-formatação:** o app (ou `Restaurar_Tudo.bat`) lê o plano salvo e restaura sem precisar varrer de novo.
- A lógica de backup e restauração fica em scripts PowerShell fixos (`backend/scripts/backup.ps1` e `restaurar.ps1`) que leem os dados do JSON. Os `.bat` são só atalhos de uma linha. **Não voltar a gerar `.bat` com dados do usuário embutidos** (foi a causa de injeção de comando e de quebra com acentos).

## Regras de segurança (não regredir)

- A API só aceita `localhost`/`127.0.0.1`, a origem do Vite e o token do header `x-rescueformat-token` (`backend/security.py`; o token fica em `.rescueformat_token`, ignorado pelo Git).
- Senhas de Wi-Fi e chave do Windows nunca são gravadas em texto puro: vão para o cofre `Segredos.enc` (`backend/vault.py`, PBKDF2-SHA256 + Fernet). O formato v2 foi escolhido porque o PowerShell consegue abrir o cofre sem Python no PC recém-formatado. Manter compatibilidade com a v1 (scrypt).
- Nunca usar caminho fixo de usuário: sempre `os.path.expanduser("~")` ou variáveis de ambiente.
- Toda saída com dados pessoais vai para `Arquivos_de_Backup_Gerados/` (ou o destino escolhido na interface), que está no `.gitignore`. Nada gerado pode ir para o repositório.

## Frontend

- `src/App.jsx` só orquestra as telas. Chamadas à API ficam em `src/services/api.js`; nomes amigáveis, tutoriais e formatação em `src/lib/format.js`.
- Componentes em `src/components/`: `ScanDashboard` (colunas + `ScanSkeleton`), `ExportPanel`, `RecoveryView`, `PathLine` (caminho + botão copiar) e `Toast`.
- Avisos ao usuário usam `useToast()`; não usar `alert()`. Ícones vêm do `lucide-react`; não usar emojis na interface.
- A interface não menciona "IA": o projeto não usa inteligência artificial.

## CI

`.github/workflows/ci.yml`: `pytest` no Windows (o backend usa APIs do Windows) e `oxlint` + build do frontend. Dependências Python fixadas em `backend/requirements*.txt`.

## Roadmap

`GUIA_DE_MELHORIAS.md` é a fonte de verdade: as Fases 1 a 3 e o item 4.5 estão feitos. Pendências:

- **4.1:** guia HTML offline para o PC recém-formatado (sem precisar de Python nem Node).
- **4.3:** a varredura não mostra progresso e o JSON fica gigante.
- **4.4:** a seção "Lixo" é só informativa (não limpa nada).
- Busca/filtro nas listas longas (programas, lixo).
- Distribuição: executável único (PyInstaller com o front compilado) publicado no GitHub Releases.
