# RescueFormat 🛡️

RescueFormat ajuda a cuidar do PC em três situações: **só limpar** (liberar espaço sem formatar), **preparar a formatação** (mapear e salvar tudo) e **restaurar** depois. Ele mapeia e salva o seu PC antes de uma formatação e guia a restauração depois. Um motor de varredura em Python vasculha suas pastas (inclusive as ocultas), lê o Registro do Windows e mostra o que é lixo, o que vale guardar e quais programas você vai precisar reinstalar. Tudo roda localmente, numa interface web aberta só no seu computador.

> Funciona apenas no **Windows 10/11**.

### 🌟 Features Avançadas
- **Saúde do disco:** Mostra se o Windows aponta problema físico em algum disco antes de você formatar em vão.
- **O que ficou de fora:** Lista pastas do seu perfil e da raiz do disco que o backup não levaria sozinho, para você decidir antes de perder algo.
- **Bancos de dados e WSL:** Encontra MySQL, MariaDB, MongoDB, PostgreSQL, SQL Server, Docker e as distribuições do WSL, que o backup não copia, e ensina a exportar cada um.
- **Projetos Git:** Mostra quais projetos têm alterações, commits sem push ou stash que só existem no seu PC, e entrega os comandos prontos para você enviar.
- **Memória dos agentes de IA:** Salva a memória, as skills e as conversas do Claude Code e do Antigravity, sem copiar o login, e devolve tudo mesmo que seu nome de usuário mude.
- **Outras partições:** Avisa quais unidades ficam no mesmo disco físico do Windows e se perdem se você apagar todas as partições na instalação.
- **Favoritos do Chrome e do Edge:** Salva os favoritos de todos os perfis em arquivos que qualquer navegador importa.
- **Extrator de Wi-Fi:** Captura e revela todas as senhas de Wi-Fi que seu PC já conectou.
- **Auto-Backup de Drivers:** Exporta os drivers instalados no Windows via DISM.
- **Backup dentro do app:** O botão **Fazer backup agora** copia as pastas escolhidas com progresso, velocidade, pausa e retomada. Se o HD desconectar, a cópia continua de onde parou quando ele voltar.
- **Só o que mudou, com versões anteriores:** Os próximos backups copiam apenas os arquivos novos ou alterados e guardam a versão antiga por até 90 dias.
- **Backup ao conectar o HD:** Opcional, por disco. Com o app aberto, ele avisa e espera 30 segundos antes de copiar.
- **Conferência do conteúdo:** Depois da cópia, o app compara o conteúdo de uma amostra dos arquivos com o original.
- **Perfis prontos:** Dev, Gamer e Estudante ajustam a seleção de uma vez, e dá para desfazer.
- **Restauração em um clique:** No PC formatado, um script devolve tudo ao lugar e reinstala os programas via `winget`.
- **Cofre criptografado:** Senhas de Wi-Fi, a chave do Windows e os servidores MCP dos agentes ficam em `Segredos.enc`, protegidas por uma senha sua.

## 📋 Requisitos

- Windows 10 ou 11
- Python 3.10+ e Node.js 20.19+ (só no PC de origem; a restauração não precisa deles)

## 🚀 Como Iniciar o Projeto

### Executável único (sem Python ou Node)
Você pode baixar `RescueFormat.exe` na aba **Releases** do GitHub ou gerar localmente com:

```powershell
powershell -ExecutionPolicy Bypass -File build_exe.ps1
```

O executável gerado em `dist\RescueFormat.exe` serve a interface compilada localmente em `127.0.0.1` e abre o navegador automaticamente.

### Método rápido (desenvolvimento)
Para não precisar abrir múltiplos terminais, o projeto conta com um script inicializador:
Basta dar **duplo-clique** no arquivo `Iniciar_RescueFormat.bat` localizado na raiz do projeto. Ele instala as dependências que faltarem, abre o Motor Python e a Interface React e abre o navegador.

*(Se preferir fazer manualmente, rode `python -m uvicorn main:app --host 127.0.0.1 --port 8000` na pasta `backend` (instale antes com `pip install -r requirements.txt`) e `npm run dev` na pasta `frontend`).*

---

## 🧹 Modo "Só limpar o PC" (sem formatar)

Na tela inicial, escolha **Só limpar o PC** e clique em **Analisar o PC**. A análise só lê o disco (leva cerca de um minuto) e mostra:
- **Espaço de cada disco**, com alerta abaixo de 15% e crítico abaixo de 10% livre.
- **Seguro (recriado sozinho):** Temp, caches de navegador, shaders da placa de vídeo, npm/Yarn/pip, Gradle. Vêm marcados.
- **Revise antes:** imagens de emulador Android, `node_modules` de projetos parados há mais de 90 dias, instaladores em Downloads, Lixeira. Vêm desmarcados e vão para a Lixeira.
- **Mover para outro disco:** pastas pessoais grandes e jogos do Steam no disco do Windows, com o passo a passo (o app não move nada sozinho).
- **Limpeza de administrador:** ponto de restauração, Temp do Windows, Windows Update, DISM e verificação de arquivos do sistema, num script que pede confirmação do Windows.
- **O que deixa o PC lento:** memória e arquivo de paginação, programas que iniciam com o Windows (inclusive entradas quebradas), serviços sempre ligados, Inicialização Rápida e os erros mais frequentes do log, cada um com explicação e tutorial.

Marque o que quiser, clique em **Simular limpeza**, confira a lista e confirme. No final aparece quanto foi liberado em cada disco, e um relatório fica salvo em `Arquivos_de_Backup_Gerados/`. A lista **Limpezas anteriores** mostra o que cada uma liberou. Arquivos em uso são pulados, e o navegador precisa estar fechado para limpar o cache dele.

---

## 🧠 Como o Ciclo de Vida Funciona (Pré e Pós Formatação)

### 1. Modo Pré-Formatação (O Mapeamento)
Ao abrir a interface no navegador (`http://localhost:5173`, ou a próxima porta livre se ela estiver ocupada), escolha **Preparar formatação** e clique em **"Mapear Sistema Agora"**. O painel exibirá:
- 🔴 **Lixo Recomendado:** Caches e arquivos temporários (o botão **Limpar antes do backup** abre o modo de limpeza).
- 🟢 **Ouro Encontrado (Gems):** Pastas vitais de desenvolvimento (`.vscode`, `antigravity`, etc).
- 🔵 **Arquivos Pesados:** Tudo acima de 100MB no seu PC.
- 💻 **Programas Instalados:** Tudo o que consta no Registro do Windows.
- 📂 **O que ficou de fora:** Pastas que o app não reconhece. As suas pastas pessoais já vêm marcadas; configurações, nuvem e itens da raiz do disco vêm desmarcados. Bancos de dados, o Linux do WSL e outras partições do mesmo disco aparecem no topo, com o que fazer em cada caso: o app **não** os copia.
- 🔀 **Projetos Git:** O que ainda não foi enviado ao servidor. A comparação usa o último contato de cada projeto com ele, e o app não faz commit nem push.
- 🤖 **Agentes de IA:** O que será salvo de cada um, com um pedido pronto para o agente passar a memória a limpo antes de você formatar.

Se quiser um ponto de partida, escolha um **perfil pronto** (Dev, Gamer ou Estudante). Ele mostra o que mudou na seleção e pode ser desfeito.

Revise e **desmarque** o que não quiser levar (pastas grandes como o Android SDK já vêm desmarcadas). Os programas aparecem em duas listas: os que o winget reinstala sozinho e os que você precisa baixar à mão.

No final da página:
1. Escolha uma senha para proteger as senhas de Wi-Fi, a chave do Windows e os servidores MCP (opcional, mas sem ela esses dados não são salvos).
2. Escolha **onde gravar** o backup (pen drive, HD externo ou a pasta do projeto). O app confere se há espaço.
3. Confira os perfis de **favoritos** e a lista **"Antes de formatar, confira"** (senhas do navegador **não** entram no backup).
4. Clique em **Fazer backup agora**. Se você deixou os drivers marcados, o Windows pede permissão de administrador só para exportá-los.

Dá para pausar, parar e continuar depois. Se o HD desconectar, conecte-o de novo e a cópia segue sozinha, mesmo que a letra da unidade mude. Só o arquivo que estava no meio recomeça do zero. Mantenha a janela do app aberta: fechar a página do navegador não interrompe a cópia, mas fechar o app sim.

A pasta escolhida (`RescueFormat_Backup` no pen drive, ou `Arquivos_de_Backup_Gerados` no projeto) recebe:
- `Format_Master_Plan.json` (a memória do sistema)
- `Segredos.enc` (senhas de Wi-Fi, chave do Windows e servidores MCP, criptografados)
- `programas.json` (lista do winget)
- `Favoritos\` (um arquivo HTML por perfil do Chrome e do Edge)
- `Memoria_dos_Agentes\` (a memória dos agentes de IA em texto simples, um arquivo por projeto; também abre no Obsidian)
- `Guia_de_Sobrevivencia.html` → guia visual offline (abre com duplo-clique no navegador, sem Python nem Node, com checklist e abertura local do cofre `Segredos.enc`)
- `Pastas\` (a cópia das suas pastas) e `Drivers\`
- `Versoes_Anteriores\` (os arquivos que foram trocados por uma versão mais nova, separados por data; ficam até 90 dias e até 10% do disco, com máximo de 50 GB)
- `Realizar_Backup.bat` → alternativa ao botão: copia as pastas marcadas para `Pastas\` e exporta os drivers (pede permissão de administrador)
- `Restaurar_Tudo.bat` → usado no PC formatado
- `Instalar_Tudo.bat` → só reinstala os programas

Quando a cópia termina, o app verifica o backup sozinho. Ele só diz que está pronto para formatar se tudo foi copiado sem erro, se a amostra conferida é igual ao original e se o backup está em outro disco físico. Outra partição do mesmo disco (um `E:` ao lado do `C:`, por exemplo) não basta, porque a instalação do Windows pode apagar todas. Se você marcar mais alguma coisa depois, o selo cai até fazer o backup de novo.

**Prefere copiar sem o app?** Clique em **Só gerar o pacote**, dê duplo-clique em `Realizar_Backup.bat` na pasta de destino e, no fim, clique em **Verificar o backup**. Esse caminho não guarda versões anteriores nem confere o conteúdo por amostragem.

**Nos próximos backups**, a tela **Preparar formatação** mostra os discos que já têm um backup deste PC. **Atualizar backup** copia só o que mudou, sem mapear de novo. Marque **Fazer backup ao conectar este disco** para o app avisar e começar sozinho. Antes de formatar de verdade, mapeie de novo: é assim que pastas e programas novos entram no backup. Um arquivo que você apagou do PC continua no backup e volta na restauração.

O selo também não aparece enquanto houver um projeto Git com trabalho pendente **fora** do backup. Faça o push ou inclua a pasta, e verifique outra vez.

Pen drive em FAT32 não aceita arquivos de 4 GB ou mais. O app avisa quando algum item marcado tem um arquivo assim: use uma unidade em exFAT ou NTFS.

⚠️ **Muito importante:** se gravou na pasta do projeto, copie-a para um HD Externo/Pen Drive antes de formatar!

### 2. Modo Pós-Formatação (A Restauração / Guia de Sobrevivência)
Você formatou o PC e ele está limpinho!
Abra a pasta do backup e dê **duplo-clique em `Restaurar_Tudo.bat`**. Não precisa de Python nem de Node. Ele:
1. Reinstala os drivers exportados (inclusive o de Wi-Fi);
2. Pede a senha do backup e reconecta suas redes Wi-Fi (e mostra a chave do Windows);
3. Devolve cada pasta para o lugar certo no Windows novo, mesmo que seu nome de usuário mude, e os servidores MCP do Antigravity (os do Claude Code você copia pelo guia);
4. Reinstala os programas pelo winget.

Pastas da raiz do disco (ex.: `C:\MeuPrograma`) e de serviços de nuvem não voltam sozinhas: o script mostra de onde copiar. Os favoritos são importados pelo próprio navegador.

Se quiser o guia visual, abra este projeto, inicie o `Iniciar_RescueFormat.bat` e escolha **"Restaurar após formatar"**. O app procura o backup na pasta do projeto e em todos os pen drives/HDs e mostra:
* A licença do Windows (e se ela se reativa sozinha) e a chave salva.
* Suas senhas antigas de Wi-Fi (após digitar a senha do backup).
* Onde cada pasta deve ir no Windows novo, com tutoriais.
* Os programas que precisam ser baixados à mão.

---

## 🔒 Segurança e privacidade

- A API só responde a `localhost`, à própria interface e a quem tiver o token de acesso gerado na primeira execução (`.rescueformat_token`).
- As senhas do navegador nunca são lidas. O login dos agentes de IA também não é copiado. As chaves da pasta `.ssh`, os arquivos `.env` dos projetos e as conversas dos agentes vão **sem criptografia**: guarde o backup em local seguro.
- Nada do que é gerado (plano, scripts, cofre, cópias das pastas) entra no Git: tudo vai para `Arquivos_de_Backup_Gerados/` ou para o destino escolhido, e esses caminhos estão no `.gitignore`.

## 🧪 Testes

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

```bash
cd frontend
npm run lint
npm test
```
