"""Gera o Guia_de_Sobrevivencia.html autossuficiente para o PC recém-formatado.

Funciona com duplo-clique em qualquer navegador (Edge/Chrome), sem Python, Node.js
ou conexão com a internet. Nunca grava senhas ou chave do Windows no HTML: se o
usuário quiser vê-las offline, seleciona o arquivo `Segredos.enc` e digita a senha
para descriptografar localmente no navegador usando Web Crypto API (Fernet v2).
"""
import json

FRIENDLY_NAMES = {
    "claude_code": "Claude Code: configurações e skills",
    "claude_memory": "Claude Code: memória dos projetos",
    "claude_history": "Claude Code: conversas",
    "antigravity_config": "Antigravity: skills, regras e projetos",
    "antigravity_rules": "Antigravity: regras globais (GEMINI.md)",
    "agents_rules": "Antigravity: regras globais (AGENTS.md)",
    "antigravity": "Antigravity: conversas",
    "antigravity_ide": "Antigravity IDE: conversas",
    "antigravity_cli": "Antigravity CLI: conversas",
    "agent_skills": "Skills compartilhadas entre agentes",
    "ssh": "Chaves SSH",
    "gitconfig": "Configuração do Git",
    "android_emulator": "Máquina Virtual Android",
    "android_sdk": "Bibliotecas Android SDK",
    "vscode": "Extensões VSCode",
    "vscode_roaming": "Preferências VSCode",
    "chrome_bookmarks": "Favoritos do Chrome",
    "chrome_sessions": "Sessão do Chrome (Abas)",
    "edge_bookmarks": "Favoritos do Edge",
    "edge_sessions": "Sessão do Edge (Abas)",
    "firefox_profiles": "Perfis do Firefox",
    "windows_terminal": "Config. do Windows Terminal",
    "obs_studio": "Cenas e Config. do OBS",
    "saved_games": "Jogos Salvos",
    "start_menu": "Atalhos do Menu Iniciar",
    "pasta_documents": "Sua Pasta de Documentos",
    "pasta_desktop": "Sua Área de Trabalho",
    "pasta_pictures": "Sua Pasta de Imagens",
    "pasta_videos": "Sua Pasta de Vídeos",
    "pasta_music": "Sua Pasta de Músicas",
    "pasta_downloads": "Downloads",
}

KNOWN_FOLDER_TARGETS = {
    "pasta_documents": "Documentos",
    "pasta_desktop": "Área de Trabalho",
    "pasta_pictures": "Imagens",
    "pasta_videos": "Vídeos",
    "pasta_music": "Músicas",
    "pasta_downloads": "Downloads",
}

RESTORE_TUTORIALS = {
    "claude_code": "Instale o Claude Code e cole a pasta .claude em %USERPROFILE%. O login não é copiado: entre na sua conta de novo.",
    "claude_memory": "Cole as pastas em %USERPROFILE%\\.claude\\projects. Se o seu nome de usuário mudou, use o Restaurar_Tudo.bat: ele ajusta o nome das pastas. O mesmo conteúdo está em Memoria_dos_Agentes, em texto simples.",
    "claude_history": "Cole as pastas em %USERPROFILE%\\.claude\\projects. Antes de abrir o Claude Code, aumente cleanupPeriodDays no settings.json: por padrão, ele apaga conversas com mais de 30 dias.",
    "antigravity_config": "Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\config. Os servidores MCP estão no cofre de senhas.",
    "antigravity_rules": "Cole o arquivo GEMINI.md em %USERPROFILE%\\.gemini.",
    "agents_rules": "Cole o arquivo AGENTS.md em %USERPROFILE%\\.gemini.",
    "antigravity": "Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\antigravity. Depois, entre na sua conta de novo.",
    "antigravity_ide": "Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\antigravity-ide.",
    "antigravity_cli": "Cole a pasta em %USERPROFILE%\\.gemini\\antigravity-cli. Depois, entre na sua conta de novo.",
    "agent_skills": "Cole a pasta .agents em %USERPROFILE%.",
    "android_emulator": "Copie a pasta do Pen Drive e cole exatamente no mesmo caminho indicado abaixo. O Android Studio reconhecerá automaticamente.",
    "android_sdk": r"Instale o Android Studio e cole o conteúdo em %LOCALAPPDATA%\Android (ou baixe os pacotes de novo pelo SDK Manager).",
    "start_menu": r"Cole os atalhos em %APPDATA%\Microsoft\Windows\Start Menu se quiser recuperar a organização antiga do Menu Iniciar.",
    "vscode_roaming": 'Aperte as teclas [Win + R], digite "%appdata%" e dê Enter. Ache a pasta "Code" e substitua pelo seu backup.',
    "vscode": 'Aperte as teclas [Win + R], digite "%userprofile%" e dê Enter. Entre na pasta ".vscode" e cole o backup lá.',
    "chrome_sessions": r'Aperte as teclas [Win + R], digite "%localappdata%" e navegue até Google\Chrome\User Data\Default. Cole a pasta Sessions.',
    "edge_sessions": r'Aperte as teclas [Win + R], digite "%localappdata%" e navegue até Microsoft\Edge\User Data\Default. Cole a pasta Sessions.',
    "pasta_documents": "Simplesmente abra sua nova pasta Documentos do Windows e cole tudo.",
    "pasta_desktop": "Simplesmente abra sua nova Área de Trabalho e cole os arquivos.",
    "pasta_pictures": "Abra a pasta Imagens do Windows novo e cole o conteúdo do backup.",
    "pasta_videos": "Abra a pasta Vídeos do Windows novo e cole o conteúdo do backup.",
    "pasta_music": "Abra a pasta Músicas do Windows novo e cole o conteúdo do backup.",
    "pasta_downloads": "Abra a pasta Downloads do Windows novo e cole o conteúdo do backup.",
    "ssh": r"Cole a pasta .ssh em %USERPROFILE%. Suas chaves voltam a funcionar no Git e em servidores.",
    "gitconfig": r"Cole o arquivo .gitconfig em %USERPROFILE% (nome, e-mail e preferências do Git).",
    "chrome_bookmarks": r"Com o Chrome fechado, cole o arquivo Bookmarks em %LOCALAPPDATA%\Google\Chrome\User Data\Default.",
    "edge_bookmarks": r"Com o Edge fechado, cole o arquivo Bookmarks em %LOCALAPPDATA%\Microsoft\Edge\User Data\Default.",
    "firefox_profiles": r"Instale o Firefox, abra e feche uma vez, e cole as pastas em %APPDATA%\Mozilla\Firefox\Profiles.",
    "windows_terminal": "Instale o Windows Terminal e cole o conteúdo na pasta LocalState indicada abaixo.",
    "obs_studio": r"Instale o OBS e, antes de abrir, cole a pasta obs-studio em %APPDATA%.",
    "saved_games": r"Cole o conteúdo em %USERPROFILE%\Saved Games antes de abrir os jogos.",
}

# Mesmos textos de frontend/src/components/BeforeFormatChecklist.jsx
BEFORE_FORMAT_CHECKLIST = [
    {"title": "Senhas do navegador",
     "text": "Não entram no backup, porque são criptografadas para este Windows. Confirme que a sincronização da conta está ligada ou guarde as senhas em um gerenciador."},
    {"title": "Autenticador em duas etapas",
     "text": "Garanta acesso aos códigos por outro aparelho ou tenha os códigos de recuperação à mão."},
    {"title": "Conta Microsoft e BitLocker",
     "text": "Tenha a senha da conta e a chave de recuperação do BitLocker anotadas fora deste PC."},
]

DEFAULT_TUTORIAL = "Copie a pasta do seu backup e cole no caminho exato indicado abaixo no novo computador."

FILE_TUTORIAL = "Copie o arquivo que está na pasta do backup indicada acima e cole no caminho abaixo."
# Itens de "O que ficou de fora" que o usuário escolheu levar
GROUP_TUTORIALS = {
    "cloud": "Entre primeiro na conta do serviço de nuvem e espere sincronizar. Depois copie do backup só o que faltar, "
             "para não trocar arquivos novos por versões antigas.",
    "system_root": "Esta pasta ficava na raiz do disco e não volta sozinha. Copie à mão para o caminho abaixo. "
                   "Se for um programa ou jogo, talvez seja preciso instalar de novo.",
}

# Grupos de `not_included`, com o motivo mostrado no guia
NOT_INCLUDED_REASONS = {
    "unselected": "Desmarcado na lista de pastas",
    "personal": "Pasta ou arquivo do seu perfil",
    "config": "Configuração de programa",
    "partial": "Salvo em parte: só o que o app reconhece foi para o backup",
    "cloud": "Nuvem ou celular vinculado: confira se os arquivos estão lá",
    "system_root": "Ficava na raiz do disco do Windows",
    "rebuildable": "Cache que os programas recriam sozinhos",
    "database": "Banco de dados: o app não copia",
    "partition": "Outra partição do disco do Windows: só se perde se todas as partições foram apagadas na instalação",
}

# Como importar no Windows novo o que foi exportado antes de formatar
DATABASE_IMPORT = {
    "mysql": "Instale o MySQL e importe o arquivo .sql em Server > Data Import, no MySQL Workbench.",
    "mariadb": r"Instale o MariaDB, abra o Prompt de Comando na pasta bin e rode: mariadb -u root -p < PASTA\mariadb.sql",
    "mongodb": r"Instale o MongoDB e importe pelo Compass (Add Data), ou rode: mongorestore PASTA\mongodb",
    "postgresql": r"Instale o PostgreSQL. Um backup do pgAdmin volta em Restore; o do pg_dumpall, com: "
                  r"psql -U postgres -f PASTA\postgres.sql",
    "sqlserver": "Instale o SQL Server e, no Management Studio, use Restore Database com o arquivo .bak.",
    "docker": "Instale o Docker, crie os volumes com os mesmos nomes e extraia neles os arquivos .tar.gz exportados.",
    "wsl": r"Instale o WSL com: wsl --install --no-distribution. Depois rode, trocando NOME e PASTA: "
           r"wsl --import NOME C:\WSL\NOME PASTA\NOME.tar. Para entrar com o seu usuário do Linux, e não como root: "
           r"wsl --manage NOME --set-default-user USUARIO",
}


def gem_name(gem: dict) -> str:
    """Nome para mostrar ao usuário: o do próprio item (extras) ou o nome amigável do ID."""
    gid = gem.get("gem_id") or ""
    return gem.get("name") or FRIENDLY_NAMES.get(gid, gid.upper())


def _tutorial(gem: dict) -> str:
    gid = gem.get("gem_id") or ""
    if gid in RESTORE_TUTORIALS:
        return RESTORE_TUTORIALS[gid]
    return GROUP_TUTORIALS.get(gem.get("group")) or (
        FILE_TUTORIAL if gem.get("kind") == "file" else DEFAULT_TUTORIAL)


def _not_included(plan: dict) -> list[dict]:
    items = []
    for item in plan.get("not_included") or []:
        reason = NOT_INCLUDED_REASONS.get(item.get("group"), "")
        if item.get("group") == "database":
            if item.get("engine") == "wsl":
                reason = "Linux do WSL: o app não copia, e o winget reinstala vazio"
            reason = f'{reason}. {DATABASE_IMPORT.get(item.get("engine"), "Importe o arquivo que você exportou.")}'
        if item.get("inside"):
            reason = f'{reason}. Ficou de fora mesmo com "{item["inside"]}" no backup'
        items.append({"name": item.get("name") or "", "path": item.get("path") or "",
                      "size": item.get("size") or 0, "reason": reason})
    return items


def _checklist(plan: dict) -> list[dict]:
    """A lista "Antes de formatar, confira", com os bancos, o WSL e as outras partições deste PC quando
    houver. Mesmos textos de BeforeFormatChecklist.jsx e de exportTitle em format.js."""
    skipped = plan.get("not_included") or []
    exports = [i for i in skipped if i.get("group") == "database"]
    partitions = [i.get("name") or "" for i in skipped if i.get("group") == "partition"]
    pending = [r.get("name") or "" for r in plan.get("repos") or [] if r.get("pending")]
    found = []
    if pending:
        found.append({"title": "Projetos com trabalho só neste PC",
                      "text": f"Havia alterações, commits ou stash fora do servidor em: {', '.join(pending)}. "
                              "Faça commit e push antes de formatar."})
    if exports:
        kinds = [("Bancos de dados", any(i.get("engine") != "wsl" for i in exports)),
                 ("Linux (WSL)", any(i.get("engine") == "wsl" for i in exports))]
        found.append({"title": " e ".join(title for title, present in kinds if present),
                      "text": f"O backup não copia: {', '.join(i.get('name') or '' for i in exports)}. "
                              "Exporte os que você usa e guarde os arquivos no backup."})
    if partitions:
        found.append({"title": "Outras partições do mesmo disco",
                      "text": f"No mesmo disco físico do Windows: {', '.join(partitions)}. Na instalação, não apague essas "
                              "partições, ou copie os arquivos delas para outro disco antes."})
    return found + BEFORE_FORMAT_CHECKLIST


def _safe_json(data: dict) -> str:
    """Serializa JSON escapando caracteres que poderiam fechar a tag <script>."""
    return (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _restore_target(gem: dict) -> str:
    gid = gem.get("gem_id") or ""
    if gid in KNOWN_FOLDER_TARGETS:
        return f'Pasta "{KNOWN_FOLDER_TARGETS[gid]}" do Windows novo'
    if gem.get("relative"):
        return f"%USERPROFILE%\\{gem['relative']}"
    return gem.get("path") or ""


def _license_text(lic: dict | None) -> str | None:
    if not lic or not lic.get("edition"):
        return None
    activated = "ativado" if lic.get("activated") else "não ativado"
    if lic.get("key_source") == "firmware":
        return f"{lic['edition']}: {activated}. A chave está gravada na placa-mãe (OEM): o Windows reinstalado se ativa sozinho neste mesmo PC."
    if lic.get("activated"):
        return f"{lic['edition']}: ativado. Se for licença digital (ligada à sua conta Microsoft ou a este hardware), a ativação volta sozinha após formatar."
    return f"{lic['edition']}: {activated}. Guarde a chave no cofre, se houver."


def _sanitize_plan(plan: dict) -> dict:
    """Extrai apenas os dados públicos do plano (nunca inclui senhas nem chave)."""
    apps = plan.get("apps") or {}
    gems = []
    for g in plan.get("gems") or []:
        gid = g.get("gem_id") or ""
        gems.append({
            "gem_id": gid,
            "name": gem_name(g),
            "size": g.get("size") or 0,
            "tutorial": _tutorial(g),
            "target": _restore_target(g),
        })
    return {
        "created_at": plan.get("created_at") or "",
        "computer_name": plan.get("computer_name") or "",
        "has_secrets": bool(plan.get("has_secrets")),
        "license_text": _license_text(plan.get("windows_license")),
        "gems": gems,
        "bookmarks": [{"browser": str(b.get("browser") or ""), "profile": str(b.get("profile") or ""),
                       "count": b.get("count") or 0, "file": b["file"]}
                      for b in plan.get("bookmarks") or [] if b.get("file")],
        "checklist": _checklist(plan),
        "not_included": _not_included(plan),
        "apps": {
            "auto": [{"id": p.get("id", ""), "name": p.get("name", "")} for p in apps.get("auto") or []],
            "manual": [str(name) for name in apps.get("manual") or []],
        },
    }


_TEMPLATE = r"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>RescueFormat — Guia de Sobrevivência Offline</title>
  <style>
    :root {
      --bg: #020617;
      --surface: #0f172a;
      --card: rgba(30, 41, 59, 0.65);
      --inset: rgba(2, 6, 23, 0.6);
      --border: rgba(255, 255, 255, 0.1);
      --text: #f8fafc;
      --muted: #94a3b8;
      --secondary: #cbd5e1;
      --emerald: #34d399;
      --emerald-bg: rgba(52, 211, 153, 0.14);
      --blue: #60a5fa;
      --blue-bg: rgba(96, 165, 250, 0.14);
      --amber: #fbbf24;
      --amber-bg: rgba(251, 191, 36, 0.14);
      --red: #f87171;
      --font: 'Segoe UI Variable Text', 'Segoe UI', system-ui, -apple-system, sans-serif;
      --mono: 'Cascadia Code', ui-monospace, Consolas, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: var(--font); background: var(--bg); color: var(--text);
      line-height: 1.6; padding: 32px 20px 64px;
      background-image: radial-gradient(circle at 15% 15%, rgba(52,211,153,.12), transparent 35%),
                        radial-gradient(circle at 85% 20%, rgba(96,165,250,.12), transparent 35%);
    }
    .wrap { max-width: 1120px; margin: 0 auto; display: flex; flex-direction: column; gap: 24px; }
    header { text-align: center; }
    .pill {
      display: inline-block; padding: 4px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
      letter-spacing: .05em; text-transform: uppercase; background: var(--emerald-bg); color: var(--emerald);
      border: 1px solid rgba(52,211,153,.35); margin-bottom: 12px;
    }
    h1 { margin: 0 0 8px; font-size: clamp(1.9rem, 4vw, 2.8rem); letter-spacing: -.02em; }
    .sub { margin: 0 auto; max-width: 680px; color: var(--secondary); }
    .meta { margin-top: 8px; font-size: 0.88rem; color: var(--muted); }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 16px;
      padding: 24px; display: flex; flex-direction: column; gap: 14px;
    }
    .card.highlight { border-color: rgba(52,211,153,.4); }
    .card.vault { border-color: rgba(251,191,36,.35); }
    h2 { margin: 0; font-size: 1.3rem; display: flex; justify-content: space-between; align-items: center; gap: 12px; }
    h3 { margin: 0; font-size: 1.08rem; color: var(--emerald); }
    code {
      font-family: var(--mono); font-size: .88rem; background: var(--inset);
      padding: 2px 6px; border-radius: 6px; word-break: break-all;
    }
    .code-block { display: block; padding: 10px 12px; margin-top: 6px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 16px; }
    .item {
      background: var(--inset); border: 1px solid rgba(255,255,255,.06); border-radius: 12px;
      padding: 16px; display: flex; flex-direction: column; gap: 10px;
    }
    .item.done { opacity: .55; }
    .row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
    label.check { display: flex; align-items: center; gap: 10px; cursor: pointer; font-weight: 700; flex: 1; }
    input[type="checkbox"] { width: 18px; height: 18px; accent-color: var(--emerald); cursor: pointer; }
    input[type="text"], input[type="search"], input[type="password"], input[type="file"] {
      background: var(--inset); border: 1px solid var(--border); border-radius: 10px;
      color: var(--text); padding: 10px 12px; font: inherit; min-height: 42px;
    }
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      padding: 8px 14px; border-radius: 999px; border: 1px solid var(--border);
      background: rgba(255,255,255,.06); color: var(--text); text-decoration: none;
      font-weight: 600; font-size: .86rem; cursor: pointer;
    }
    .btn:hover { background: rgba(255,255,255,.12); }
    .btn.primary { background: var(--emerald); color: #022c22; border-color: transparent; }
    .btn.yt { color: var(--red); border-color: rgba(248,113,113,.3); }
    .badge {
      padding: 3px 10px; border-radius: 999px; font-size: .78rem; font-weight: 700;
      font-variant-numeric: tabular-nums; background: rgba(255,255,255,.08); color: var(--secondary);
    }
    .list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 8px; max-height: 420px; overflow-y: auto; }
    .list li {
      background: var(--inset); border: 1px solid rgba(255,255,255,.05); border-radius: 10px;
      padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px;
    }
    .err { color: var(--red); font-weight: 600; margin: 0; }
    .ok { color: var(--emerald); font-weight: 600; margin: 0; }
    .progress-bar { height: 8px; background: rgba(255,255,255,.08); border-radius: 999px; overflow: hidden; }
    .progress-bar > span { display: block; height: 100%; background: var(--emerald); transition: width .2s; }
    .hidden { display: none !important; }
    .vault-form { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    .vault-form input[type="password"] { flex: 1 1 200px; }
    .steps { margin: 0; padding-left: 22px; color: var(--secondary); font-size: .92rem; }
    #before-format-list li { display: block; }
    p.desc { margin: 0; color: var(--secondary); font-size: .92rem; }
    p.small { margin: 0; color: var(--muted); font-size: .82rem; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="pill">Guia Offline · Sem Python ou Node</div>
      <h1>RescueFormat — Guia de Sobrevivência</h1>
      <p class="sub">Abra este arquivo a qualquer momento no PC recém-formatado para acompanhar a restauração passo a passo.</p>
      <p class="meta" id="meta"></p>
    </header>

    <section class="card highlight">
      <h2>Restauração automática em um clique</h2>
      <p class="desc">
        Na mesma pasta deste arquivo, dê duplo-clique em <code>Restaurar_Tudo.bat</code>.
        Ele reinstala os drivers exportados, pede a senha do cofre para reconectar o Wi-Fi, devolve as pastas ao lugar certo e reinstala os programas pelo <code>winget</code>.
      </p>
      <p class="desc hidden" id="license-line"></p>
    </section>

    <section class="card vault hidden" id="vault-section">
      <h2>Cofre de senhas (Segredos.enc)</h2>
      <p class="desc">Por segurança, suas senhas não ficam gravadas neste HTML. Para vê-las offline, selecione o arquivo <code>Segredos.enc</code> da pasta do backup e digite sua senha:</p>
      <form class="vault-form" id="vault-form">
        <input type="file" id="vault-file" accept=".enc,.json" aria-label="Arquivo Segredos.enc" />
        <input type="password" id="vault-pass" placeholder="Senha do backup" aria-label="Senha do backup" />
        <button type="submit" class="btn primary">Desbloquear offline</button>
      </form>
      <p class="err hidden" id="vault-err" role="alert"></p>
      <div class="grid hidden" id="vault-out"></div>
    </section>

    <section class="card">
      <h2>
        <span>Pastas salvas (checklist)</span>
        <span class="badge" id="gems-progress"></span>
      </h2>
      <div class="progress-bar"><span id="gems-bar" style="width:0%"></span></div>
      <div class="grid" id="gems-grid"></div>
    </section>

    <section class="card hidden" id="missing-section">
      <h2>
        <span>Não foi salvo neste backup</span>
        <span class="badge" id="missing-count"></span>
      </h2>
      <p class="desc">Estes itens existiam no PC e ficaram de fora. Da pasta <code>AppData</code>, só os programas reconhecidos foram salvos. Em <code>ProgramData</code> e <code>Program Files</code>, o app só procurou bancos de dados conhecidos. Outras contas do Windows e a pasta <code>Windows.old</code> não foram verificadas.</p>
      <ul class="list" id="missing-list"></ul>
    </section>

    <section class="card hidden" id="bookmarks-section">
      <h2>
        <span>Favoritos do navegador</span>
        <span class="badge" id="bookmarks-count"></span>
      </h2>
      <p class="desc">
        Se você entrar na conta do navegador e os favoritos voltarem sozinhos, não precisa importar: eles ficariam repetidos.
        Senão, faça assim:
      </p>
      <ol class="desc steps">
        <li>No Chrome ou no Edge, aperte <code>Ctrl + Shift + O</code> para abrir o gerenciador de favoritos.</li>
        <li>No menu de três pontos dessa página, escolha <strong>Importar favoritos</strong>. No Edge, se ele perguntar a origem, escolha arquivo HTML de favoritos.</li>
        <li>Selecione o arquivo do seu perfil, que está na pasta <code>Favoritos</code> deste backup.</li>
      </ol>
      <ul class="list" id="bookmarks-list"></ul>
    </section>

    <section class="card hidden" id="manual-section">
      <h2>
        <span>Programas para baixar manualmente</span>
        <span class="badge" id="manual-count"></span>
      </h2>
      <input type="search" id="manual-search" placeholder="Filtrar programas..." aria-label="Filtrar programas manuais" />
      <ul class="list" id="manual-list"></ul>
    </section>

    <section class="card hidden" id="auto-section">
      <h2>
        <span>Programas reinstalados pelo winget</span>
        <span class="badge" id="auto-count"></span>
      </h2>
      <p class="desc">Estes itens estão no arquivo <code>programas.json</code> e são instalados por <code>Restaurar_Tudo.bat</code> ou <code>Instalar_Tudo.bat</code>.</p>
      <ul class="list" id="auto-list"></ul>
    </section>

    <section class="card">
      <h2>Antes de formatar, confira</h2>
      <p class="desc">O backup não cobre estes itens. Confira enquanto o Windows antigo ainda abre.</p>
      <ul class="list" id="before-format-list"></ul>
    </section>
  </div>

  <script id="plan-data" type="application/json">__PLAN_JSON__</script>
  <script>
  (function () {
    const plan = JSON.parse(document.getElementById('plan-data').textContent);
    const storeKey = 'rescueformat_guide_' + (plan.created_at || 'default');
    let checked = {};
    try { checked = JSON.parse(localStorage.getItem(storeKey) || '{}'); } catch { checked = {}; }
    const saveChecked = () => { try { localStorage.setItem(storeKey, JSON.stringify(checked)); } catch {} };

    const fmtSize = (b) => {
      if (!b) return '0 KB';
      if (b >= 1024 ** 3) return (b / 1024 ** 3).toFixed(1) + ' GB';
      if (b >= 1024 ** 2) return (b / 1024 ** 2).toFixed(0) + ' MB';
      return Math.max(1, Math.round(b / 1024)) + ' KB';
    };

    const el = (tag, cls, text) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      if (text !== undefined) n.textContent = text;
      return n;
    };

    const copyText = (text, btn) => {
      navigator.clipboard?.writeText(text).then(() => {
        const prev = btn.textContent;
        btn.textContent = 'Copiado!';
        setTimeout(() => { btn.textContent = prev; }, 1500);
      }).catch(() => {});
    };

    const parts = [];
    if (plan.computer_name) parts.push('PC: ' + plan.computer_name);
    if (plan.created_at) parts.push('Gerado em: ' + plan.created_at.replace('T', ' '));
    document.getElementById('meta').textContent = parts.join(' · ');

    if (plan.license_text) {
      const lic = document.getElementById('license-line');
      lic.textContent = 'Licença: ' + plan.license_text;
      lic.classList.remove('hidden');
    }

    // Pastas (gems)
    const gemsGrid = document.getElementById('gems-grid');
    const updateProgress = () => {
      const total = plan.gems.length;
      const done = plan.gems.filter((g) => checked['gem:' + g.gem_id]).length;
      document.getElementById('gems-progress').textContent = done + ' / ' + total + ' restauradas';
      document.getElementById('gems-bar').style.width = (total ? Math.round((done / total) * 100) : 0) + '%';
    };

    plan.gems.forEach((g) => {
      const key = 'gem:' + g.gem_id;
      const box = el('div', 'item' + (checked[key] ? ' done' : ''));
      const top = el('div', 'row');
      const lbl = el('label', 'check');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = Boolean(checked[key]);
      cb.addEventListener('change', () => {
        checked[key] = cb.checked;
        box.classList.toggle('done', cb.checked);
        saveChecked();
        updateProgress();
      });
      lbl.append(cb, el('span', '', g.name));
      top.append(lbl, el('span', 'badge', fmtSize(g.size)));

      const src = el('p', 'small');
      src.append('Origem no backup: ', el('code', '', 'Pastas\\' + g.gem_id));

      const tut = el('p', 'desc', g.tutorial);

      const dstWrap = el('div');
      dstWrap.append(el('p', 'small', 'Destino no Windows novo:'));
      dstWrap.append(el('code', 'code-block', g.target));

      const actions = el('div', 'row');
      const cp = el('button', 'btn', 'Copiar destino');
      cp.type = 'button';
      cp.addEventListener('click', () => copyText(g.target, cp));
      const q = encodeURIComponent('como restaurar ' + g.name + ' no Windows');
      const gg = el('a', 'btn', 'Google');
      gg.href = 'https://www.google.com/search?q=' + q; gg.target = '_blank'; gg.rel = 'noreferrer';
      const yt = el('a', 'btn yt', 'YouTube');
      yt.href = 'https://www.youtube.com/results?search_query=' + q; yt.target = '_blank'; yt.rel = 'noreferrer';
      actions.append(cp, gg, yt);

      box.append(top, src, tut, dstWrap, actions);
      gemsGrid.append(box);
    });
    updateProgress();

    // Favoritos: só nome de arquivo e contagem, nunca os links salvos
    if (plan.bookmarks.length > 0) {
      const total = plan.bookmarks.reduce((sum, b) => sum + b.count, 0);
      document.getElementById('bookmarks-section').classList.remove('hidden');
      document.getElementById('bookmarks-count').textContent = total + (total === 1 ? ' favorito' : ' favoritos');
      plan.bookmarks.forEach((b) => {
        const li = el('li');
        const info = el('div');
        info.append(el('strong', '', b.browser + ' - ' + b.profile), el('br'), el('code', '', 'Favoritos\\' + b.file));
        li.append(info, el('span', 'badge', b.count + (b.count === 1 ? ' favorito' : ' favoritos')));
        document.getElementById('bookmarks-list').append(li);
      });
    }

    // O que o backup não cobre
    plan.checklist.forEach((c) => {
      const li = el('li');
      li.append(el('strong', '', c.title), el('p', 'desc', c.text));
      document.getElementById('before-format-list').append(li);
    });

    // O que ficou de fora
    const missing = plan.not_included || [];
    if (missing.length > 0) {
      document.getElementById('missing-section').classList.remove('hidden');
      document.getElementById('missing-count').textContent = missing.length + (missing.length === 1 ? ' item' : ' itens');
      const missList = document.getElementById('missing-list');
      missing.forEach((m) => {
        const li = el('li');
        const info = el('div');
        info.append(el('strong', '', m.name), el('p', 'small', m.reason), el('code', '', m.path));
        li.append(info, el('span', 'badge', m.size ? fmtSize(m.size) : 'tamanho não lido'));
        missList.append(li);
      });
    }

    // Programas manuais
    const manual = plan.apps.manual || [];
    if (manual.length > 0) {
      document.getElementById('manual-section').classList.remove('hidden');
      document.getElementById('manual-count').textContent = manual.length + ' programas';
      const mList = document.getElementById('manual-list');
      const renderManual = (filter) => {
        mList.textContent = '';
        const q = (filter || '').trim().toLowerCase();
        manual.filter((n) => !q || n.toLowerCase().includes(q)).forEach((name) => {
          const key = 'app:' + name;
          const li = el('li');
          const lbl = el('label', 'check');
          const cb = document.createElement('input');
          cb.type = 'checkbox'; cb.checked = Boolean(checked[key]);
          cb.addEventListener('change', () => { checked[key] = cb.checked; saveChecked(); });
          lbl.append(cb, el('span', '', name));
          const a = el('a', 'btn', 'Buscar download');
          a.href = 'https://www.google.com/search?q=' + encodeURIComponent(name + ' download oficial');
          a.target = '_blank'; a.rel = 'noreferrer';
          li.append(lbl, a);
          mList.append(li);
        });
      };
      renderManual('');
      document.getElementById('manual-search').addEventListener('input', (e) => renderManual(e.target.value));
    }

    // Programas winget
    const auto = plan.apps.auto || [];
    if (auto.length > 0) {
      document.getElementById('auto-section').classList.remove('hidden');
      document.getElementById('auto-count').textContent = auto.length + ' programas';
      const aList = document.getElementById('auto-list');
      auto.forEach((p) => {
        const li = el('li');
        li.append(el('span', '', p.name), el('code', '', p.id));
        aList.append(li);
      });
    }

    // Descriptografia offline do Segredos.enc (Fernet v2: PBKDF2-HMAC-SHA256 + AES-128-CBC + HMAC-SHA256)
    if (plan.has_secrets) {
      const sec = document.getElementById('vault-section');
      sec.classList.remove('hidden');
      const form = document.getElementById('vault-form');
      const err = document.getElementById('vault-err');
      const out = document.getElementById('vault-out');
      const b64ToBytes = (s, url) => {
        let norm = url ? s.replace(/-/g, '+').replace(/_/g, '/') : s;
        while (norm.length % 4) norm += '=';
        const bin = atob(norm);
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        return arr;
      };
      const showErr = (msg) => { err.textContent = msg; err.classList.remove('hidden'); };

      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        err.classList.add('hidden');
        if (!window.crypto || !window.crypto.subtle) {
          showErr('Este navegador bloqueou a descriptografia em arquivo local. Use Restaurar_Tudo.bat para abrir o cofre.');
          return;
        }
        const file = document.getElementById('vault-file').files[0];
        const pass = document.getElementById('vault-pass').value;
        if (!file || !pass) { showErr('Selecione o arquivo Segredos.enc e digite a senha.'); return; }
        try {
          const payload = JSON.parse(await file.text());
          if (!payload.kdf || payload.kdf.name !== 'pbkdf2-sha256') {
            showErr('Formato de cofre antigo (v1/scrypt). Use o RescueFormat ou Restaurar_Tudo.bat.');
            return;
          }
          const salt = b64ToBytes(payload.kdf.salt, false);
          const baseKey = await crypto.subtle.importKey('raw', new TextEncoder().encode(pass), 'PBKDF2', false, ['deriveBits']);
          const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: payload.kdf.iterations }, baseKey, 256);
          const rawKey = new Uint8Array(bits);
          const signKey = await crypto.subtle.importKey('raw', rawKey.subarray(0, 16), { name: 'HMAC', hash: 'SHA-256' }, false, ['verify']);
          const encKey = await crypto.subtle.importKey('raw', rawKey.subarray(16, 32), { name: 'AES-CBC' }, false, ['decrypt']);
          const token = b64ToBytes(payload.data, true);
          if (token.length < 57 || token[0] !== 0x80) throw new Error('Token inválido');
          const valid = await crypto.subtle.verify('HMAC', signKey, token.subarray(token.length - 32), token.subarray(0, token.length - 32));
          if (!valid) { showErr('Senha incorreta.'); return; }
          const iv = token.subarray(9, 25);
          const plain = await crypto.subtle.decrypt({ name: 'AES-CBC', iv }, encKey, token.subarray(25, token.length - 32));
          const secrets = JSON.parse(new TextDecoder().decode(plain));

          out.textContent = '';
          if (secrets.windows_key) {
            const kBox = el('div', 'item');
            kBox.append(el('h3', '', 'Chave do Windows'), el('code', 'code-block', secrets.windows_key));
            const cp = el('button', 'btn', 'Copiar chave'); cp.type = 'button';
            cp.addEventListener('click', () => copyText(secrets.windows_key, cp));
            kBox.append(cp);
            out.append(kBox);
          }
          if (secrets.wifi_passwords && secrets.wifi_passwords.length) {
            const wBox = el('div', 'item');
            wBox.append(el('h3', '', 'Senhas de Wi-Fi'));
            const ul = el('ul', 'list');
            secrets.wifi_passwords.forEach((w) => {
              const li = el('li');
              li.append(el('strong', '', w.ssid), el('code', '', w.password));
              ul.append(li);
            });
            wBox.append(ul);
            out.append(wBox);
          }
          const mcp = [
            ...(secrets.mcp_files || []).map((f) => ['Servidores MCP do Antigravity', '%USERPROFILE%\\' + f.relative, f.content]),
            ...(secrets.mcp_servers || []).map((s) => ['Servidor MCP do Claude Code: ' + s.name,
              '"mcpServers"' + (s.project ? ' do projeto ' + s.project : '') + ', no arquivo %USERPROFILE%\\.claude.json',
              JSON.stringify(s.name) + ': ' + JSON.stringify(s.config, null, 2)]),
          ];
          mcp.forEach(([title, where, text]) => {
            const box = el('div', 'item');
            const cp = el('button', 'btn', 'Copiar configuração'); cp.type = 'button';
            cp.addEventListener('click', () => copyText(text, cp));
            box.append(el('h3', '', title), el('p', 'desc', 'Com o agente fechado, cole em ' + where + '.'), cp);
            out.append(box);
          });
          out.classList.remove('hidden');
        } catch {
          showErr('Não foi possível abrir o cofre. Confira o arquivo e a senha.');
        }
      });
    }
  })();
  </script>
</body>
</html>
"""


def render_guide(plan: dict) -> str:
    """Retorna o HTML completo do Guia de Sobrevivência para um plano."""
    return _TEMPLATE.replace("__PLAN_JSON__", _safe_json(_sanitize_plan(plan)))


def write_guide(path: str, plan: dict) -> None:
    """Grava o Guia_de_Sobrevivencia.html em UTF-8."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_guide(plan))
