# Guia de Implementação: próximas versões do RescueFormat

Escrito em 22/12/2026, depois da publicação da v1.1.0. Substitui a seção 6 do `GUIA_V1.1.md`.

**Objetivo:** hoje o app salva arquivos e reinstala programas. O próximo passo é devolver o PC **pronto para trabalhar**: projetos sem trabalho perdido, programas configurados e agentes de IA lembrando do que já sabiam.

As medidas marcadas com 📏 vieram de um PC real de desenvolvedor, em 22/12/2026.

| Versão | Tema | Entrega principal |
|---|---|---|
| **v1.2** ✅ | Nada para trás | Verificação dos projetos Git e memória dos agentes de IA |
| **v1.3** ✅ | Backup dentro do app | Progresso, pausa, cópia só do que mudou |
| **v1.4** | Tudo no lugar | Catálogo de configurações por programa e contexto para o agente |
| **v1.5** | Ambiente de dev completo | Bancos, WSL e repositórios restaurados, e integração por MCP |
| **v2.0** | Formatação de ponta a ponta | Pen drive que instala e restaura, e tela inicial com o estado do PC |

A v1.2 vem primeiro porque é a de maior valor pelo tamanho: quase tudo nela é leitura, e não depende do backup dentro do app.

---

## 1. v1.2: nada para trás

> **Implementada em 23/12/2026**, com as decisões D1 a D4 como recomendadas. Diferenças em relação ao plano:
> - **SQLite:** o backup pede para fechar o Antigravity (como já faz com os navegadores), porque o `backup.ps1` roda sem Python.
> - **URL do remoto:** não entra no plano nem na tela, só o nome do remoto. Assim não há token para limpar.
> - **Servidores MCP:** a configuração inteira vai para o cofre, não só as chaves. Os do Antigravity voltam com o `Restaurar_Tudo.bat`; os do Claude Code a pessoa cola, porque o `.claude.json` tem dados da conta nova.
>
> **Falta testar:** abrir uma conversa antiga com `claude --resume` num Windows com outro nome de usuário. A regra do nome das pastas foi conferida com projetos reais, e a restauração com outro usuário passa no teste automático, mas o Claude Code em si não foi aberto depois da mudança.

### 1.1 Projetos Git com trabalho que não está no GitHub
**Problema:** quem tem muitos projetos não lembra em qual deles faltou commit ou push. 📏 De 23 repositórios, 5 tinham trabalho só no PC: 1 com commit sem push e 4 com arquivos alterados ou novos. Outros 5 tinham `.env`, que o Git ignora e que não volta com `git clone`.

O backup já copia a pasta inteira quando ela está marcada (menos `node_modules` e ambientes virtuais). O aviso serve para o que ficou fora da seleção e como segunda cópia.

**Backend (`backend/repos.py`):**
1. Procurar `.git` (pasta ou arquivo, por causa de worktrees) no perfil, nas pastas da raiz do disco e nas outras partições. Pular `AppData` e `node_modules`, e não entrar em junctions.
2. Para cada repositório, em paralelo e com tempo limite, só comandos de leitura:

   | O que descobrir | Comando |
   |---|---|
   | Alterados e novos | `git status --porcelain=v2 --branch` |
   | Commits sem push, em qualquer branch | `git rev-list --count HEAD --branches --not --remotes` |
   | Trabalho guardado | `git stash list` |
   | Sem cópia online | `git remote` vazio |
   | Ignorados que importam | `git ls-files -o -i --exclude-standard --directory`, filtrando `.env*`, `*.pem`, `*.key` e parecidos |

3. Usar sempre `--no-optional-locks`, `-c core.fsmonitor=false` e `GIT_TERMINAL_PROMPT=0`: a verificação não pode alterar o repositório, executar programas configurados nele nem pedir senha.
4. Não fazer `git fetch`. A tela diz que a comparação usa o último contato com o servidor.
5. Se o Git recusar o repositório por dono diferente, mostrar "não deu para verificar". Nunca mexer em `safe.directory`.

**Tela (`ReposPanel`):** os que têm pendência no topo, com contagem, **Abrir pasta**, **Copiar comandos** e **Conferir de novo** (sem refazer a varredura). O app **não faz commit nem push**: a mensagem e a hora são decisão da pessoa.

**Selo:** se um repositório com pendência **não está** no pacote, o selo não aparece, porque esse trabalho se perderia. Se está no pacote, vira só um lembrete.

**Cuidados:** a URL do remoto pode ter token embutido (`https://usuario:token@...`), então deve ser limpa antes de ir para o plano. O navegador manda só IDs, como no resto do app.

**Pronto quando:** testes com repositórios temporários cobrem cada linha da tabela, repositório sem commits, HEAD solto, Git não instalado e pasta recusada. O `.git` fica idêntico antes e depois da verificação.

### 1.2 Memória e conversas dos agentes de IA
**Vale recuperar?** Sim, mas memória e conversa são coisas diferentes:

| Nível | O que é | Tamanho 📏 | Tratamento |
|---|---|---|---|
| **Essencial** | Memória, instruções globais, skills, regras, configurações e servidores MCP | Memória do Claude: 33 KB. Configuração do Antigravity: 5,5 MB | Sempre marcado |
| **Histórico** | Conversas completas | Claude: 742 MB. Antigravity: 1,1 GB | Marcado, como hoje, mas em item separado para poder desmarcar |
| **Nunca** | Tokens de login, caches, logs e executáveis | | Fora do backup: basta entrar na conta de novo |

É o essencial que faz o agente continuar de onde parou. As conversas servem para consulta.

**O que está errado hoje:**
- `.claude` e `.gemini\antigravity` já entram no backup. Já `.gemini\config` (skills, regras e MCP do Antigravity) e `.claude.json` (servidores MCP pessoais do Claude) ficam de fora se a pessoa não marcar.
- `.claude\.credentials.json` vai **sem criptografia** para o pen drive. O app avisa, mas o certo é não copiar.
- O Claude Code guarda a memória em `projects\<caminho do projeto>`, com o caminho no nome da pasta. Se o nome de usuário mudar depois de formatar, a pasta antiga deixa de corresponder ao projeto e a memória parece ter sumido.
- As conversas do Antigravity são bancos SQLite. Copiá-las com ele aberto pode perder o final da conversa.

**Como implementar (`backend/agents.py`):**
1. Um catálogo por agente com os três níveis. Começar por Claude Code e Antigravity. Codex, Cursor e Gemini CLI entram depois pelo mesmo formato.
2. Excluir credenciais e tokens da cópia. Chaves dentro de configurações de MCP vão para o cofre `Segredos.enc`, e o arquivo copiado fica sem elas.
3. Copiar os `.db` pela API de backup do SQLite, ou pedir para fechar o Antigravity antes.
4. Na restauração, se a pasta do usuário mudou, renomear as pastas de `projects\` para o caminho novo, sem sobrescrever o que já existir. A documentação oficial não descreve essa mudança, então precisa de teste real com `claude --resume`.
5. Dica na tela: **usar o mesmo nome de usuário no Windows novo** evita esse problema em quase todos os programas.
6. Avisar que o Claude Code, por padrão, apaga conversas com mais de 30 dias (`cleanupPeriodDays`). Quem quer manter o histórico precisa aumentar o valor antes de abrir o programa no PC novo.

**Memória legível (`Memoria_dos_Agentes\`):** além da cópia, gerar uma pasta em Markdown com um arquivo por projeto (memória e instruções) e um índice. Qualquer agente lê, mesmo que a pessoa troque de ferramenta.

**Obsidian e RAG:**
- **Obsidian:** é um editor para uma pasta de arquivos `.md`. A `Memoria_dos_Agentes\` abre nele direto, sem integração. O app também deve reconhecer os cofres do Obsidian e conferir se estão no backup.
- **RAG:** não vale a pena aqui. Ele serve para buscar em muito texto, e a memória cabe inteira na leitura inicial do agente. Para achar algo nas conversas, uma busca por texto resolve.

**Resumo das conversas:** o app não resume, porque não usa IA. Ele oferece um pedido pronto para copiar, e a própria pessoa pede ao agente para registrar na memória o que vale guardar antes de formatar.

**Pronto quando:** o pacote não contém nenhum token (teste automático), e memória, skills e MCP funcionam num Windows com outro nome de usuário.

---

## 2. v1.3: backup dentro do app

> **Implementada em 23/12/2026.** Decisões tomadas:
> - **Motor:** o botão usa um motor em Python, e o `Realizar_Backup.bat` continua com o robocopy. Um teste automático exige o mesmo resultado dos dois.
> - **Versões anteriores:** em `Versoes_Anteriores\<data>`, no próprio destino, por 90 dias e até 10% do disco (máximo de 50 GB). O `.bat` não guarda versões.
> - **Arquivo apagado do PC:** continua no backup e volta na restauração.
> - **Automático:** só com o app aberto, com aviso de 30 s, "Começar" e "Agora não".
> - **Drivers:** o app abre o `Dism.exe` do Windows como administrador. Se a pessoa recusar, o backup segue sem eles.
> - **Amostragem:** até 300 arquivos ou 2 GB, com pelo menos 1 por item. Diferença derruba o selo.
> - **Retomada:** o arquivo que estava no meio recomeça do zero. O resto não é copiado de novo.
>
> **Ficou para a v1.3.1:** backup automático com o app em segundo plano. O app não deve mudar a inicialização do Windows: ele ensina a criar o atalho.
>
> **Falta testar:**
> - puxar um HD de verdade no meio da cópia (os testes simulam a perda do disco e o encerramento do processo);
> - o pedido de administrador e a exportação real dos drivers;
> - pastas do OneDrive com arquivos que estão só na nuvem;
> - pen drives em FAT32 e exFAT (os testes simulam a data arredondada);
> - o executável único gerado com esta versão.

**Problema:** a pessoa sai do app, roda um `.bat` e volta para verificar. É a parte mais frágil do uso atual.

1. Botão **Fazer backup agora**, com progresso por item, velocidade, pausa e retomada. O `Realizar_Backup.bat` continua existindo como alternativa.
2. Cópia só do que mudou, com versões anteriores dos arquivos alterados.
3. Backup automático ao conectar o HD externo escolhido, sempre com aviso. É o que transforma o app em algo de uso semanal.
4. Verificação por amostragem: comparar o conteúdo de parte dos arquivos copiados, e não só o registro da cópia.
5. Perfis prontos (Dev, Gamer, Estudante) e histórico de limpeza.

**Cuidados:** as regras do selo não mudam. Escrita só no destino escolhido, com os caminhos vindos do servidor. Uma cópia interrompida nunca conta como completa.

**Pronto quando:** desconectar o HD no meio e reconectar continua de onde parou, sem arquivo pela metade.

---

## 3. v1.4: tudo no lugar

### 3.1 Catálogo de configurações por programa
**Problema:** o `winget` reinstala o programa, mas ele volta zerado. O app só conhece a configuração de poucos (VS Code, OBS, Terminal, navegadores). Os outros exigem que a pessoa lembre o que fazer.

**Como implementar:**
1. Catálogo em arquivos de dados (`backend/catalogo/*.json`), não em código, com: ID do `winget`, pastas de configuração (por variáveis de ambiente), caches a pular, processo a fechar, arquivos com credenciais e passos manuais.
2. Cruzar o catálogo com os programas detectados e dar a cada um uma situação clara:

   | Situação | O que a pessoa vê |
   |---|---|
   | **Volta pronto** | Instalação e configuração restauradas pelo app |
   | **Só entrar na conta** | A configuração fica na nuvem do programa |
   | **Passos manuais** | Roteiro curto, na ordem certa |
   | **Não conhecido** | Possível pasta em `AppData`, sugerida pelo nome e desmarcada |

3. Restaurar na ordem certa: instalar, restaurar a configuração e só depois abrir o programa pela primeira vez.
4. Tela **Reconfigurar**, no modo Restaurar: lista por programa com o que falta, que a pessoa vai concluindo. O progresso fica salvo.
5. Saves de jogos: avaliar o catálogo aberto do projeto Ludusavi, conferindo a licença antes de incluir.

**Cuidados:** só importar chaves do Registro listadas no catálogo, sempre em `HKCU`. Configuração de programa pode guardar senha, e nesse caso vai para o cofre ou fica de fora.

### 3.2 Contexto para o agente de IA
**O app sozinho consegue?** O que é conhecido, sim: tudo o que está no catálogo. O agente ajuda no que o catálogo não cobre, como um programa raro, um erro de instalação ou a escolha entre duas configurações.

**Primeira etapa, sem integração:** o app gera `Contexto_para_o_agente.md` no backup, com programas, situação de cada um, repositórios a clonar e passos pendentes, mais um pedido pronto. A pessoa abre o Claude Code, o Antigravity ou outro agente naquela pasta e pede para continuar. Funciona com qualquer agente, sem chave de API.

**Cuidados:**
- O arquivo nunca contém senhas, chaves, tokens nem conteúdo de `.env`.
- Ele lista programas e pastas, e o agente envia o que lê para a empresa que o fornece. Por isso é opcional, vem desligado, e a tela mostra o conteúdo antes de gerar.

**Pronto quando:** um agente que nunca viu o PC consegue dizer o que falta configurar lendo só esse arquivo.

---

## 4. v1.5: ambiente de dev completo

### 4.1 Bancos, WSL e repositórios
1. **Bancos e WSL:** o app passa a executar a exportação que hoje só ensina (`mysqldump`, `mongodump`, volumes do Docker, `wsl --export`) e a importação depois. A senha do banco é pedida na hora e nunca é gravada.
2. **Repositórios:** modo opcional que economiza espaço. O que está todo no servidor volta por `git clone`. O que só existe no PC é salvo assim:
   - commits: `git bundle create <arquivo> --all`;
   - alterações, arquivos novos, stash e `.env`: cópia separada, porque o bundle **não** inclui nada disso.
3. **Ferramentas:** versões de Node, Python e Java, pacotes globais, extensões do editor e variáveis de ambiente do usuário.

**Cuidados:** nunca pular a cópia de um repositório só porque ele tem remoto. O modo econômico vale apenas para repositório sem nenhuma pendência, conferido na hora.

### 4.2 Integração com o agente por MCP
MCP é o padrão que o Claude Code e o Antigravity usam para conversar com programas locais. Com ele, o agente consulta o RescueFormat em vez de só ler um arquivo.

1. Servidor local por `stdio` (`RescueFormat.exe --mcp`), sem abrir porta na rede.
2. Ferramentas de leitura: `listar_pendencias`, `passos_do_programa`, `situacao_dos_repositorios`. A única que grava é `marcar_como_feito`.
3. O app mostra o que copiar, e a pessoa registra: `claude mcp add` no Claude Code e `~/.gemini/config/mcp_config.json` no Antigravity.

**Cuidados:**
- Nenhuma ferramenta apaga, limpa, formata, move arquivos ou abre o cofre.
- Nomes de arquivos e programas são dados, e podem conter texto feito para enganar o agente. As ferramentas aceitam só IDs da última varredura.
- O que o agente fizer fora do RescueFormat, como instalar ou editar arquivos, segue as permissões do próprio agente.

---

## 5. v2.0: formatação de ponta a ponta
1. **Pen drive que formata e restaura:** a pessoa cria o pen drive com a ferramenta oficial da Microsoft, e o app adiciona o arquivo de respostas (`autounattend.xml`), os drivers e o plano. A restauração abre no primeiro login.
   - A **escolha da partição continua manual**: automatizá-la pode apagar o disco errado.
   - Nenhuma senha no arquivo de respostas, que é texto puro.
2. **Redesign em etapas**, com o estado real do PC na tela inicial.

**Depende de:** teste completo num Windows limpo (item 3 da Fase D do `GUIA_V1.1.md`).

## 6. Mais adiante
- **Backup dividido entre destinos**, com compactação, detecção de duplicados e nuvem criptografada. 📏 A seleção tinha 102 GB, e o único disco interno fora do disco do Windows tinha 24 GB livres.
- **Migração para um PC novo pela rede local.** Hoje a API só aceita `localhost`, então exige pareamento e criptografia próprios.
- **O app chamar o agente sozinho** (`claude -p`, `agy -p`). Só depois de o MCP provar que é útil, e com aprovação de cada ação.

---

## 7. Decisões para você
**Aprovadas em 23/12/2026, como recomendadas.**

- **D1: a interface pode falar de IA?** O `AGENTS.md` diz que não, porque o projeto não usa inteligência artificial. Recomendo **mudar a regra**: o app continua sem IA própria, mas pode citar os agentes que a pessoa já usa. Vale a partir da v1.2.
- **D2: as conversas continuam marcadas por padrão?** Recomendo **sim**, em item separado. Desmarcar sem avisar faria alguém perder o que hoje é salvo.
- **D3: os `.env` vão para onde?** Hoje são copiados sem criptografia junto com a pasta do projeto. Recomendo **avisar na v1.2** e oferecer o cofre na v1.5.
- **D4: projeto com pendência derruba o selo?** Recomendo **só quando ele está fora do pacote**.
