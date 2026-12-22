# Guia de Implementação: RescueFormat v1.1

Plano escrito em 22/12/2026 sobre o commit `5c4d97b` (tag `v1.0.0`). **As fases A, B e C estão implementadas** na branch `feat/v1.1`.

**Objetivo:** ninguém perder dados por algo que o app deixou de fora sem avisar. O redesign e as features maiores ficam para depois (seção 6).

| Fase | Branch | Entrega | Risco |
|---|---|---|---|
| **A** | `fix/avisos-e-visual` | Selo de "pronto para formatar" correto, defeitos visuais, fontes locais, Vite atualizado | Baixo |
| **B** | `feat/o-que-ficou-de-fora` | Lista do que não será salvo, com opção de incluir | Médio: muda o que entra no backup |
| **C** | `feat/favoritos-e-senhas` | Favoritos de todos os perfis e aviso sobre senhas do navegador | Baixo |
| **D** | `docs/v1.1` | Documentação, teste em máquina virtual e release | Nenhum |

Cada fase vira um PR, nesta ordem, e só começa com a sua autorização.

---

## 1. Fase A: avisos e visual

### A1. "Pronto para formatar" com o backup no disco do Windows
**Onde:** `backend/main.py` (`verify_backup`, linha 424) e `ExportPanel.jsx`.

**Problema:** `ready` não considera `system_disk`. Com o backup no `C:`, a tela mostra o selo verde, e a formatação apagaria o backup.

**Como implementar:**
1. Devolver `copy_complete` (a regra atual) e `ready = copy_complete and not dest["system_disk"]`.
2. Incluir um item em `checks`: "Backup fora do disco do Windows".
3. Na tela, quando só esse item falhar: "A cópia terminou, mas está no disco que será formatado. Gere o backup em outro disco."

**Testes:** adaptar `test_verify_backup_lifecycle` e `test_verify_backup_needs_successful_copy`, que usam a pasta do projeto. Criar um caso com `system_disk` verdadeiro e outro com falso.

### A2. Defeitos visuais
**Onde:** `frontend/src/App.css`.

| Defeito | Causa | Correção |
|---|---|---|
| Seletor de destino com 200 px de altura | `.password-input` usa `flex: 1 1 200px`, e o pai é uma coluna | `flex: 0 0 auto` em `.destination-select` |
| Avisos e erros sem cor | `.secure-box p` vence `.warning-msg` e `.error-msg` | Regras `.secure-box .warning-msg` e `.secure-box .error-msg` |
| Barra do topo cobre o painel ao rolar | Falta margem de rolagem | `scroll-margin-top` em `#export-panel` |
| Texto aparece por trás da barra do topo | Fundo translúcido | Usar `--surface-solid` |
| Página de mapeamento com 976 px de largura numa tela de 375 px | `1fr` não encolhe abaixo do conteúdo | `minmax(0, 1fr)` no `@media (max-width: 960px)` |

**Conferir:** 1366×768 e 375×812, sem rolagem horizontal.

### A3. Fontes locais e limpeza de arquivos
1. Instalar `@fontsource-variable/inter` e `@fontsource-variable/space-grotesk`, importar em `main.jsx` e ajustar `--font-sans` e `--font-display`.
2. Remover os três `<link>` do Google em `index.html`.
3. Apagar os arquivos sem uso: `hero.png`, `react.svg`, `vite.svg`, `icons.svg` e `favicon.svg`.
4. Reduzir o `favicon.jpg` (647 KB) para um PNG de 64 px.

**Conferir:** a aba de rede não mostra nenhum pedido fora de `127.0.0.1`.

### A4. Vite
Rodar `npm audit fix` e repetir `npm run lint` e `npm run build`.

---

## 2. Fase B: "O que ficou de fora"

### B1. Backend: encontrar o que não está coberto
**Onde:** nova função `find_uncovered(home, gems)` em `backend/scanner.py`, chamada em `fast_scan`.

Lê só o primeiro nível do perfil e do disco do Windows. Cada item recebe um grupo:

| Grupo | Exemplo | Na tela |
|---|---|---|
| `personal` | `curseforge`, `MeusProjetos` | **Vem marcado** |
| `config` | `.docker`, `.arduinoIDE`, `.config` | Desmarcado, "configuração de programa" |
| `partial` | `.gemini` (só `antigravity` é salvo) | Desmarcado, "salvo em parte" |
| `cloud` | `OneDrive` | Desmarcado, "confira se sincronizou" |
| `rebuildable` | `.gradle`, `.cache`, `.expo` | Só informa, recolhido |
| `system_root` | `C:\flutter`, `C:\XboxGames` | Desmarcado, "restauração manual" |

Regras:
- Pular symlinks, junctions e as pastas do próprio Windows (`Windows`, `Program Files`, `ProgramData`, `Users`, `Recovery` e parecidas).
- Incluir arquivos soltos na raiz do perfil, menos os `NTUSER*`.
- Calcular tamanhos com `folder_size`, no mesmo pool das outras consultas.
- `AppData` não é listado: um aviso fixo explica que só os programas reconhecidos são salvos.

Cada item tem `gem_id`, `name`, `path`, `kind`, `relative`, `size` e `group`. O `gem_id` é gerado no servidor como `extra_<hash do caminho>`, seguro para virar nome de pasta em `Pastas\<id>`.

### B2. Novo item reconhecido: Claude Code
Adicionar `claude_code` (`.claude`) a `HIDDEN_GEMS`, com nome e tutorial em `format.js` e em `offline_guide.py`. Ver a decisão D2.

### B3. Exportação
**Onde:** `ExportRequest` e `export_plan` em `backend/main.py`.

1. Novo campo `included_extras: list[str]`, **só com IDs**. Os caminhos vêm de `_last_scan`, como manda o `AGENTS.md`. ID desconhecido devolve erro 400.
2. Os extras escolhidos entram em `plan["gems"]`, então `backup.ps1`, a verificação e o cálculo de espaço funcionam sem mudança.
3. Se o extra contém uma gem já escolhida (`.gemini` e `antigravity`), a gem interna sai da lista para não copiar duas vezes.
4. Gravar `not_included` no plano: o que ficou de fora, com nome e tamanho.

**Restauração:** itens do perfil têm `relative` e voltam sozinhos. Itens da raiz do `C:` não têm, e o `restaurar.ps1` já orienta a copiar à mão.

### B4. Frontend
1. Novo componente `UncoveredPanel.jsx`, logo abaixo das pastas de backup, com o título "O que ficou de fora".
2. `includedExtras` no `formatState`, somado ao tamanho selecionado e à barra de resumo.
3. `friendlyName` passa a aceitar a gem inteira e usar `gem.name` quando houver. Sem isso, a tela mostraria `EXTRA_A1B2...`. O mesmo vale para o guia offline e para os problemas da verificação.
4. No painel de exportação, uma linha antes do botão: "7 itens (12 GB) não serão salvos. Ver lista".
5. No guia offline, a seção "Não foi salvo neste backup".

### B5. Testes
- Pasta desconhecida aparece; pasta já coberta não aparece; `.gemini` aparece como `partial`.
- Junction é ignorada.
- `gem_id` igual entre varreduras e sem caracteres inválidos.
- Exportação com extra válido, com ID inventado e com extra que contém uma gem.
- Ciclo completo com `backup.ps1` e `restaurar.ps1`, usando um extra com acento e espaço no nome.
- Guia offline escapa nomes de pasta com HTML.

---

## 3. Fase C: favoritos e senhas

### C1. Favoritos do Chrome e do Edge
**Problema:** com a conta conectada, o Chrome guarda favoritos em `AccountBookmarks`. O app só procura `Bookmarks`, e só no perfil `Default`.

**Como implementar:**
1. Novo módulo `backend/bookmarks.py`: percorre `Default` e `Profile *` do Chrome e do Edge e lê os dois arquivos (são JSON).
2. Na exportação, gerar `Favoritos\Chrome - <perfil>.html` no formato padrão de importação, aceito por qualquer navegador.
3. Mostrar na tela quantos favoritos foram achados por perfil, com opção de desmarcar.
4. Tutorial: "Gerenciador de favoritos > Importar favoritos".

Gerar HTML é mais seguro que copiar `AccountBookmarks` de volta: esse arquivo é controlado pela sincronização da conta. As gems atuais de `Bookmarks` continuam como estão.

**Testes:** só `Bookmarks`, só `AccountBookmarks`, os dois, vários perfis, JSON corrompido e título com `<script>`.

### C2. Aviso sobre o que o app não consegue salvar
Caixa "Antes de formatar, confira" no painel de exportação e no guia offline:
- **Senhas do navegador:** não entram no backup, porque são criptografadas para este Windows. Confirme que a sincronização está ligada ou use um gerenciador de senhas.
- **Autenticador em duas etapas:** garanta acesso aos códigos por outro aparelho.
- **Conta Microsoft e BitLocker:** tenha a senha e a chave de recuperação.

É só texto. O app não lê nem exporta senhas do navegador.

---

## 4. Fase D: fechamento
1. Atualizar `AGENTS.md` (listagem do primeiro nível do `C:`, `included_extras` só com IDs, `UncoveredPanel`, `bookmarks.py`), `README.md` e o roadmap.
2. No README, trocar "S.M.A.R.T." por "saúde do disco segundo o Windows", que é o que o app consulta.
3. **(Pendente)** **Teste de ponta a ponta em máquina virtual:** gerar o backup, restaurar num Windows limpo e conferir. É a prova que falta ao projeto.
4. **(Pendente)** Importar os HTML de `Favoritos` num Chrome e num Edge de verdade.
5. **(Pendente)** Baixar o `.exe` da release e testar numa máquina sem Python nem Node.
6. **(Pendente)** Criar a tag `v1.1.0`, depois do merge na `main`.

---

### Correções antes da v1.1.0 (branch `fix/bancos-e-disco-fisico`)
- **Selo no mesmo disco físico:** uma partição `E:` no mesmo disco do `C:` recebia "pronto para formatar". Agora o app compara o disco físico, não a letra.
- **Bancos de dados sem aviso:** `ProgramData` e `Program Files` eram pulados em silêncio. Agora MySQL, MariaDB, MongoDB, PostgreSQL, SQL Server e Docker aparecem com o passo a passo para exportar.

### Correções antes da v1.1.0 (direto na `main`)
- **Selo desatualizado:** marcar algo depois de verificar mantinha o "pronto para formatar". Agora o selo compara o que está marcado com o que entrou no pacote.
- **WSL sem aviso:** o Ubuntu aparecia só como programa que o winget reinstala, mas ele volta vazio. Agora aparece com o comando para exportar, e o guia offline ensina a importar.
- **Outras partições:** unidades no mesmo disco físico do Windows não apareciam em lugar nenhum.
- **FAT32:** o app avisa quando há arquivo de 4 GB ou mais e o destino não aceita.
- **Limpeza:** pastas vazias recentes em Temp eram apagadas, e o total de instaladores contava mais do que ia para a Lixeira.

---

## 5. Decisões para você
As três primeiras seguiram a recomendação. A D4 continua em aberto.

- **D1: pastas pessoais desconhecidas vêm marcadas?** Recomendo **sim**. Copiar algo a mais custa espaço; esquecer custa o dado.
- **D2: a pasta `.claude` vem marcada?** Recomendo **sim, com aviso**: ela pode conter credenciais de login, que iriam sem criptografia para o pen drive. A `.ssh`, que já é salva hoje, merece o mesmo aviso.
- **D3: bloquear o backup no disco do Windows?** Recomendo **não bloquear**, só negar o selo de pronto. Serve para quem vai copiar a pasta depois.
- **D4: licença do repositório?** Ele é público e não tem nenhuma. Recomendo **MIT**, se você quiser permitir que outros usem.

---

## 6. Fora da v1.1
- **v1.2:** backup executado dentro do app com progresso, verificação por amostragem, testes do frontend e aviso de repositórios Git com commits sem push.
- **v1.3:** backup incremental, perfis prontos (Dev, Gamer, Estudante) e histórico de limpeza.
- **v2.0:** redesign em etapas, com o estado real do PC na tela inicial.
