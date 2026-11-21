# RescueFormat 🛡️

RescueFormat mapeia e salva o seu PC antes de uma formatação e guia a restauração depois. Um motor de varredura em Python vasculha suas pastas (inclusive as ocultas), lê o Registro do Windows e mostra o que é lixo, o que vale guardar e quais programas você vai precisar reinstalar. Tudo roda localmente, numa interface web aberta só no seu computador.

> Funciona apenas no **Windows 10/11**.

### 🌟 Features Avançadas
- **Monitor de Saúde de Disco (S.M.A.R.T):** Avisa se o seu HD está morrendo fisicamente antes de você tentar formatar em vão.
- **Extrator de Wi-Fi:** Captura e revela todas as senhas de Wi-Fi que seu PC já conectou.
- **Auto-Backup de Drivers:** Exporta todos os drivers nativos da sua placa-mãe via DISM.
- **Backup e restauração em um clique:** Gera scripts que copiam as pastas escolhidas (robocopy), exportam drivers e, no PC formatado, devolvem tudo ao lugar e reinstalam os programas via `winget`.
- **Cofre criptografado:** Senhas de Wi-Fi e a chave do Windows ficam em `Segredos.enc`, protegidas por uma senha sua.

## 📋 Requisitos

- Windows 10 ou 11
- Python 3.10+ e Node.js 20.19+ (só no PC de origem; a restauração não precisa deles)

## 🚀 Como Iniciar o Projeto (Método Rápido)

Para não precisar abrir múltiplos terminais, o projeto conta com um script inicializador:
Basta dar **duplo-clique** no arquivo `Iniciar_RescueFormat.bat` localizado na raiz do projeto. Ele instala as dependências que faltarem, abre o Motor Python e a Interface React e abre o navegador.

*(Se preferir fazer manualmente, rode `python -m uvicorn main:app --host 127.0.0.1 --port 8000` na pasta `backend` (instale antes com `pip install -r requirements.txt`) e `npm run dev` na pasta `frontend`).*

---

## 🧠 Como o Ciclo de Vida Funciona (Pré e Pós Formatação)

### 1. Modo Pré-Formatação (O Mapeamento)
Ao abrir a interface no navegador (`http://localhost:5173`), clique em **"Mapear Meu Computador Agora"**. O painel exibirá:
- 🔴 **Lixo Recomendado:** Caches e arquivos temporários.
- 🟢 **Ouro Encontrado (Gems):** Pastas vitais de desenvolvimento (`.vscode`, `antigravity`, etc).
- 🔵 **Arquivos Pesados:** Tudo acima de 100MB no seu PC.
- 💻 **Programas Instalados:** Tudo o que consta no Registro do Windows.

Revise e **desmarque** o que não quiser levar (pastas grandes como o Android SDK já vêm desmarcadas). Os programas aparecem em duas listas: os que o winget reinstala sozinho e os que você precisa baixar à mão.

No final da página:
1. Escolha uma senha para proteger as senhas de Wi-Fi e a chave do Windows (opcional).
2. Escolha **onde gravar** o backup (pen drive, HD externo ou a pasta do projeto). O app confere se há espaço.
3. Clique em **"Gerar Scripts de Backup e Restauração"**.

A pasta escolhida (`RescueFormat_Backup` no pen drive, ou `Arquivos_de_Backup_Gerados` no projeto) recebe:
- `Format_Master_Plan.json` (a memória do sistema)
- `Segredos.enc` (senhas de Wi-Fi e chave do Windows, criptografadas)
- `programas.json` (lista do winget)
- `Realizar_Backup.bat` → copia as pastas marcadas para `Pastas\` e exporta os drivers (pede permissão de administrador)
- `Restaurar_Tudo.bat` → usado no PC formatado
- `Instalar_Tudo.bat` → só reinstala os programas

Depois de gerar, **dê duplo-clique em `Realizar_Backup.bat`** dentro dessa pasta.

⚠️ **Muito importante:** se gravou na pasta do projeto, copie-a para um HD Externo/Pen Drive antes de formatar!

### 2. Modo Pós-Formatação (A Restauração / Guia de Sobrevivência)
Você formatou o PC e ele está limpinho!
Abra a pasta do backup e dê **duplo-clique em `Restaurar_Tudo.bat`**. Não precisa de Python nem de Node. Ele:
1. Reinstala os drivers exportados (inclusive o de Wi-Fi);
2. Pede a senha do backup e reconecta suas redes Wi-Fi (e mostra a chave do Windows);
3. Devolve cada pasta para o lugar certo no Windows novo, mesmo que seu nome de usuário mude;
4. Reinstala os programas pelo winget.

Se quiser o guia visual, abra este projeto, inicie o `Iniciar_RescueFormat.bat` e clique em **"Carregar Plano Salvo (Pós-Formatação)"**. O app procura o backup na pasta do projeto e em todos os pen drives/HDs e mostra:
* A licença do Windows (e se ela se reativa sozinha) e a chave salva.
* Suas senhas antigas de Wi-Fi (após digitar a senha do backup).
* Onde cada pasta deve ir no Windows novo, com tutoriais.
* Os programas que precisam ser baixados à mão.

---

## 🔒 Segurança e privacidade

- A API só responde a `localhost`, à própria interface e a quem tiver o token de acesso gerado na primeira execução (`.rescueformat_token`).
- Nada do que é gerado (plano, scripts, cofre, cópias das pastas) entra no Git: tudo vai para `Arquivos_de_Backup_Gerados/` ou para o destino escolhido, e esses caminhos estão no `.gitignore`.

## 🧪 Testes

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```
