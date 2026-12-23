"""Agentes de IA instalados (Claude Code e Antigravity): memória, conversas e o que nunca se copia.

O app não usa inteligência artificial. Aqui ele só separa os arquivos dos agentes em três níveis:
essencial (memória, instruções, skills, configuração), histórico (conversas) e login, que não vai
para o backup: basta entrar na conta de novo.
"""
import json
import os
import re

from winutil import is_reparse_dir

MEMORY_FOLDER = "Memoria_dos_Agentes"
_MARKER = "<!-- Gerado pelo RescueFormat -->"
_MAX_TEXT = 1024 * 1024

# Pastas do Claude Code que têm lugar próprio na lista (projects) ou que ele recria.
# `backups` guarda cópias do .claude.json, com dados da conta.
_CLAUDE_SKIP = ("projects", "backups", "cache", "sessions", "shell-snapshots", "telemetry")

# gem_id, caminho relativo ao perfil, tipo e o que fica de fora.
# `projects`: a pasta tem uma subpasta por projeto do Claude Code, com a memória em `memory` e as
# conversas no resto. "memory" copia só a memória; "history", só o resto.
AGENT_GEMS = (
    ("claude_code", ".claude", "dir", {"skip": _CLAUDE_SKIP}),
    ("claude_memory", r".claude\projects", "dir", {"projects": "memory"}),
    ("claude_history", r".claude\projects", "dir", {"projects": "history"}),
    ("antigravity_config", r".gemini\config", "dir", {}),
    ("antigravity_rules", r".gemini\GEMINI.md", "file", {}),
    ("agents_rules", r".gemini\AGENTS.md", "file", {}),
    ("antigravity", r".gemini\antigravity", "dir", {}),
    ("antigravity_ide", r".gemini\antigravity-ide", "dir", {}),
    ("antigravity_cli", r".gemini\antigravity-cli", "dir", {}),
    ("agent_skills", ".agents", "dir", {}),
)

_ANTIGRAVITY_MCP = r".gemini\config\mcp_config.json"

# Logins e chaves: nunca vão para o backup, nem quando a pessoa marca a pasta inteira.
# A configuração de MCP pode ter chaves, então só vai dentro do cofre.
CREDENTIAL_FILES = (
    r".claude\.credentials.json",
    r".gemini\oauth_creds.json",
    r".gemini\antigravity\mcp_oauth_tokens.json",
    r".gemini\antigravity-ide\mcp_oauth_tokens.json",
    r".gemini\antigravity-cli\mcp_oauth_tokens.json",
    r".codex\auth.json",
    _ANTIGRAVITY_MCP,
)


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def credentials_in(folder: str, home: str) -> list[str]:
    """Arquivos de login que ficam dentro da pasta. Existir ou não hoje não importa: a pessoa pode
    entrar na conta entre a varredura e o backup."""
    prefix = _key(folder).rstrip("\\") + "\\"
    paths = (os.path.join(home, rel) for rel in CREDENTIAL_FILES)
    return [p for p in paths if _key(p).startswith(prefix)]


# --- Pastas do Claude Code por projeto ----------------------------------------------

def _project_dirs(projects: str) -> list[str]:
    try:
        with os.scandir(projects) as it:
            return sorted(e.path for e in it if e.is_dir(follow_symlinks=False) and not is_reparse_dir(e))
    except OSError:
        return []


def memory_dirs(projects: str) -> list[str]:
    return [m for d in _project_dirs(projects) if os.path.isdir(m := os.path.join(d, "memory"))]


def find_gems(home: str) -> list[dict]:
    """Itens dos agentes que existem neste perfil, no mesmo formato das outras gems."""
    gems = []
    for gem_id, relative, kind, options in AGENT_GEMS:
        path = os.path.join(home, relative)
        if not (os.path.isfile(path) if kind == "file" else os.path.isdir(path)):
            continue
        mode = options.get("projects")
        if mode == "memory" and not memory_dirs(path):
            continue
        if mode == "history" and not _project_dirs(path):
            continue
        gem = {"gem_id": gem_id, "path": path, "kind": kind, "relative": relative, "optional": False}
        if mode:
            gem["projects"] = mode
        if options.get("skip"):
            gem["exclude"] = [os.path.join(path, name) for name in options["skip"]]
        gems.append(gem)
    return gems


# --- Servidores MCP -----------------------------------------------------------------

def _read_json(path: str) -> dict:
    try:
        if os.path.getsize(path) > 16 * _MAX_TEXT:
            return {}
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _servers(data) -> dict:
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    return servers if isinstance(servers, dict) else {}


def _gem_path(gems: list[dict], gem_id: str) -> str | None:
    return next((g["path"] for g in gems if g["gem_id"] == gem_id), None)


def read_mcp(gems: list[dict]) -> dict:
    """Servidores MCP dos agentes entre as gems recebidas, com as chaves. Só para o cofre: nunca
    vai para o plano nem para o navegador antes de desbloquear."""
    found = {"mcp_files": [], "mcp_servers": []}
    config = _gem_path(gems, "antigravity_config")
    if config:
        data = _read_json(os.path.join(config, "mcp_config.json"))
        if _servers(data):
            found["mcp_files"].append({"relative": _ANTIGRAVITY_MCP, "servers": sorted(_servers(data)),
                                       "content": json.dumps(data, ensure_ascii=False, indent=2)})
    claude = _gem_path(gems, "claude_code")
    if claude:
        data = _read_json(claude + ".json")  # %USERPROFILE%\.claude.json, ao lado da pasta
        projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
        for project, content in [(None, data), *projects.items()]:
            found["mcp_servers"] += [{"name": name, "project": project, "config": config}
                                     for name, config in _servers(content).items()]
    return found


def summary(gems: list[dict]) -> dict:
    """O que a tela mostra: nomes, sem nenhuma configuração."""
    mcp = read_mcp(gems)
    return {
        "mcp": [{"agent": "Antigravity", "gem_id": "antigravity_config", "names": f["servers"]} for f in mcp["mcp_files"]]
        + ([{"agent": "Claude Code", "gem_id": "claude_code", "names": sorted({s["name"] for s in mcp["mcp_servers"]})}]
           if mcp["mcp_servers"] else []),
        "obsidian": obsidian_vaults(),
    }


def obsidian_vaults() -> list[dict]:
    """Cofres (pastas de anotações) que o Obsidian conhece neste perfil."""
    vaults = _read_json(os.path.join(os.environ.get("APPDATA", ""), "obsidian", "obsidian.json")).get("vaults")
    paths = [v.get("path") for v in vaults.values() if isinstance(v, dict)] if isinstance(vaults, dict) else []
    return [{"name": os.path.basename(p.rstrip("\\/")) or p, "path": p}
            for p in paths if isinstance(p, str) and os.path.isdir(p)]


# --- Memória legível ----------------------------------------------------------------

def encode_project(path: str) -> str:
    """Como o Claude Code transforma o caminho do projeto em nome de pasta."""
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


def _read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(_MAX_TEXT).strip() or None
    except OSError:
        return None


def _markdown_files(folder: str) -> list[str]:
    try:
        with os.scandir(folder) as it:
            return sorted(e.path for e in it if e.is_file(follow_symlinks=False) and e.name.lower().endswith(".md"))
    except OSError:
        return []


def _section(title: str, path: str) -> str:
    text = _read_text(path)
    return f"\n## {title}\n\n{text}\n" if text else ""


def _global_instructions(gems: list[dict]) -> str:
    text = ""
    claude = _gem_path(gems, "claude_code")
    if claude:
        for path in [os.path.join(claude, "CLAUDE.md"), *_markdown_files(os.path.join(claude, "rules"))]:
            text += _section(f"Claude Code: {os.path.basename(path)}", path)
    for gem_id in ("antigravity_rules", "agents_rules"):
        path = _gem_path(gems, gem_id)
        if path:
            text += _section(f"Antigravity: {os.path.basename(path)}", path)
    config = _gem_path(gems, "antigravity_config")
    if config:
        rules = [os.path.join(config, n) for n in ("GEMINI.md", "AGENTS.md")] + _markdown_files(os.path.join(config, "rules"))
        for path in rules:
            text += _section(f"Antigravity: {os.path.basename(path)}", path)
    return text


def _remove_old(folder: str) -> None:
    """Só os arquivos que o próprio app gerou, reconhecidos pela primeira linha."""
    for path in _markdown_files(folder):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                ours = f.readline().strip() == _MARKER
            if ours:
                os.remove(path)
        except OSError:
            continue


def export_memory(export_dir: str, gems: list[dict]) -> list[str]:
    """Grava a memória dos agentes em Markdown, um arquivo por projeto, para qualquer agente ou
    editor ler. Devolve os nomes gravados. `gems` são só as que a pessoa marcou."""
    folder = os.path.join(export_dir, MEMORY_FOLDER)
    _remove_old(folder)
    pages = {}
    instructions = _global_instructions(gems)
    if instructions:
        pages["Instrucoes_globais.md"] = ("Instruções globais", instructions)
    projects = _gem_path(gems, "claude_memory")
    if projects:
        home = encode_project(os.path.dirname(os.path.dirname(projects)))
        for memory in memory_dirs(projects):
            encoded = os.path.basename(os.path.dirname(memory))
            text = "".join(_section(os.path.basename(p), p) for p in _markdown_files(memory))
            if text:
                label = encoded.removeprefix(home).strip("-") or "Pasta do usuário"
                name = f"{label[-150:].strip('-')}.md"
                if name in pages:  # projetos diferentes nunca dividem o mesmo arquivo
                    name = f"{encoded[-150:].strip('-')}.md"
                pages[name] = (label, text)
    if not pages:
        return []

    os.makedirs(folder, exist_ok=True)
    index = "\n".join(f"- [{title}](<{name}>)" for name, (title, _) in sorted(pages.items()))
    pages["LEIA-ME.md"] = ("Memória dos agentes de IA", (
        "\nO que os agentes de IA deste PC registraram sobre você e seus projetos, em texto simples. "
        "Qualquer agente consegue ler, e a pasta também abre no Obsidian.\n\n"
        f"Os arquivos originais voltam sozinhos com o `Restaurar_Tudo.bat`.\n\n{index}\n"))
    written = []
    for name, (title, text) in pages.items():
        target = os.path.join(folder, name)
        if os.path.exists(target):  # não é nosso: _remove_old já tirou os gerados
            continue
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"{_MARKER}\n# {title}\n{text}")
        written.append(name)
    return written
