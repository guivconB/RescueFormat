"""Agentes de IA: o que vai para o backup, o que vai para o cofre e o que nunca é copiado."""
import json
import os
from pathlib import Path

import pytest

from conftest import FAKE_SCAN, TOKEN, export_file
from test_phase3 import _prepare_backup_dir, _run_ps

import agents
import main
import scanner
import vault

SECRET = "token-que-nao-pode-vazar"
PASSWORD = "senha-ção-123"
MCP = {"mcpServers": {"banco": {"command": "npx", "args": ["-y", "banco"], "env": {"API_KEY": SECRET}}}}


def _write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Perfil falso com os dois agentes. O nome tem acento e espaço, como em um PC de verdade."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    home = tmp_path / "Usuários" / "João Antigo"
    code = agents.encode_project(str(home / "Documents" / "app"))
    _write(home / ".claude" / "CLAUDE.md", "Responda em português.")
    _write(home / ".claude" / "skills" / "revisar" / "SKILL.md", "passo a passo")
    _write(home / ".claude" / ".credentials.json", SECRET)
    _write(home / ".claude" / "backups" / ".claude.json.backup.1", SECRET)
    _write(home / ".claude" / "projects" / code / "memory" / "MEMORY.md", "O app usa SQLite.")
    _write(home / ".claude" / "projects" / code / "sessao.jsonl", "conversa")
    _write(home / ".claude" / "projects" / code / "sessao" / "saida.txt", "resultado")
    _write(home / ".claude" / "projects" / "D--Outro" / "memory" / "nota.md", "outra unidade")
    _write(home / ".claude.json", json.dumps({
        "oauthAccount": {"accessToken": SECRET}, **MCP,
        "projects": {"C:/app": {"mcpServers": {"local": {"command": "node"}}}, "C:/vazio": {}}}))
    _write(home / ".gemini" / "config" / "skills" / "ui" / "SKILL.md", "interface")
    _write(home / ".gemini" / "config" / "mcp_config.json", json.dumps(MCP))
    _write(home / ".gemini" / "GEMINI.md", "Regras globais")
    _write(home / ".gemini" / "antigravity" / "conversations" / "1.db", "conversa")
    _write(home / ".gemini" / "antigravity" / "mcp_oauth_tokens.json", SECRET)
    return home


def _gems(home, *only):
    gems = scanner.find_gems(str(home), known_folders={})
    return [g for g in gems if not only or g["gem_id"] in only]


def _leaks(folder):
    """Arquivos legíveis do pacote com o segredo. Procura no conteúdo, e não só pelo nome."""
    return [os.path.join(r, f) for r, _, files in os.walk(folder) for f in files
            if SECRET.encode() in open(os.path.join(r, f), "rb").read()]


# --- Separação ----------------------------------------------------------------------

def test_memory_and_conversations_are_separate_items(home):
    gems = {g["gem_id"]: g for g in _gems(home)}
    assert set(gems) == {"claude_code", "claude_memory", "claude_history", "antigravity_config", "antigravity_rules",
                         "antigravity"}
    assert gems["claude_memory"]["size"] == len("O app usa SQLite.") + len("outra unidade")
    assert gems["claude_history"]["size"] == len("conversa") + len("resultado")
    assert gems["claude_code"]["size"] == len("Responda em português.".encode()) + len("passo a passo")
    assert gems["antigravity_config"]["size"] == len("interface")  # sem o mcp_config.json
    assert not any(g["optional"] for g in gems.values())


def test_no_agents_no_items(tmp_path):
    assert agents.find_gems(str(tmp_path)) == []
    (tmp_path / ".claude" / "projects").mkdir(parents=True)
    assert [g["gem_id"] for g in agents.find_gems(str(tmp_path))] == ["claude_code"]


def test_credentials_are_marked_in_any_selected_folder(home):
    _write(home / ".codex" / "auth.json", SECRET)
    gems = _gems(home)
    items = {i["name"]: i for i in scanner.find_uncovered(str(home), gems, str(home.parent.parent))}
    assert items[".codex"]["credentials"] == [str(home / ".codex" / "auth.json")]
    # A pasta .gemini inteira absorve os itens do Antigravity, mas continua sem os logins
    merged = scanner.merge_extras(gems, set(), [items[".gemini"]])
    gemini = next(g for g in merged if g["path"] == str(home / ".gemini"))
    assert str(home / ".gemini" / "antigravity" / "mcp_oauth_tokens.json") in gemini["credentials"]
    assert str(home / ".gemini" / "config" / "mcp_config.json") in gemini["credentials"]
    assert "antigravity_config" not in {g["gem_id"] for g in merged}


def test_summary_has_names_only(home):
    summary = agents.summary(_gems(home))
    assert {m["agent"]: m["names"] for m in summary["mcp"]} == {"Antigravity": ["banco"], "Claude Code": ["banco", "local"]}
    assert SECRET not in json.dumps(summary) and summary["obsidian"] == []


def test_broken_config_files_are_ignored(home):
    for content in ("{", "[]", '{"mcpServers": []}', '{"mcpServers": null, "projects": 3}'):
        _write(home / ".claude.json", content)
        _write(home / ".gemini" / "config" / "mcp_config.json", content)
        assert agents.read_mcp(_gems(home)) == {"mcp_files": [], "mcp_servers": []}


def test_obsidian_vaults(home, tmp_path):
    notes = tmp_path / "Notas"
    notes.mkdir()
    _write(tmp_path / "appdata" / "obsidian" / "obsidian.json",
           json.dumps({"vaults": {"a": {"path": str(notes)}, "b": {"path": str(tmp_path / "sumiu")}, "c": 1}}))
    assert agents.obsidian_vaults() == [{"name": "Notas", "path": str(notes)}]


# --- Exportação ---------------------------------------------------------------------

@pytest.fixture
def scanned(client, home, monkeypatch):
    scan = {**json.loads(json.dumps(FAKE_SCAN)), "windows_key": None, "wifi_passwords": [], "gems": _gems(home)}
    scan["agents"] = agents.summary(scan["gems"])
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: scan)
    client.post("/api/scan", json={}, headers=TOKEN)
    return client


def test_mcp_goes_only_to_the_vault(scanned):
    response = scanned.post("/api/export", json={"password": PASSWORD}, headers=TOKEN)
    assert "servidores MCP" in response.json()["message"]
    assert _leaks(main.DEFAULT_EXPORT_DIR) == []
    secrets = vault.load(export_file("Segredos.enc"), PASSWORD)
    assert json.loads(secrets["mcp_files"][0]["content"]) == MCP
    assert [(s["name"], s["project"]) for s in secrets["mcp_servers"]] == [("banco", None), ("local", "C:/app")]


def test_without_password_the_export_says_mcp_was_not_saved(scanned):
    message = scanned.post("/api/export", json={}, headers=TOKEN).json()["message"]
    assert "servidores MCP NÃO salvos" in message
    assert _leaks(main.DEFAULT_EXPORT_DIR) == []


def test_unselected_agent_leaves_nothing_behind(scanned):
    folder = export_file(agents.MEMORY_FOLDER)
    scanned.post("/api/export", json={"password": PASSWORD}, headers=TOKEN)
    names = os.listdir(folder)
    assert "LEIA-ME.md" in names and "Instrucoes_globais.md" in names and len(names) == 4
    _write(Path(folder) / "minha nota.md", "não apagar")

    excluded = ["claude_memory", "claude_code", "antigravity_config", "antigravity_rules"]
    scanned.post("/api/export", json={"password": PASSWORD, "excluded_gems": excluded}, headers=TOKEN)
    assert os.listdir(folder) == ["minha nota.md"]  # só o que o app não gerou


def test_memory_pages_are_readable(scanned):
    scanned.post("/api/export", json={}, headers=TOKEN)
    folder = export_file(agents.MEMORY_FOLDER)
    index = open(os.path.join(folder, "LEIA-ME.md"), encoding="utf-8").read()
    pages = {n: open(os.path.join(folder, n), encoding="utf-8").read() for n in os.listdir(folder)}
    assert "O app usa SQLite." in pages["Documents-app.md"] and "outra unidade" in pages["D--Outro.md"]
    assert "[Documents-app]" in index and all(f"(<{n}>)" in index for n in pages if n != "LEIA-ME.md")
    assert "Responda em português." in pages["Instrucoes_globais.md"] and "Regras globais" in pages["Instrucoes_globais.md"]


# --- Ciclo completo com os scripts --------------------------------------------------

def test_backup_and_restore_under_another_username(home, tmp_path):
    plan = {"backup_id": "x", "gems": _gems(home)}
    backup = _prepare_backup_dir(tmp_path, plan)
    vault.save(str(backup / "Segredos.enc"), {"wifi_passwords": [], **agents.read_mcp(plan["gems"])}, PASSWORD)
    # Sobra de um backup de versão antiga, que copiava o login
    old_login = _write(backup / "Pastas" / "claude_code" / ".credentials.json", SECRET)

    code, out = _run_ps(backup / "backup.ps1", "-NoElevate", "-Yes")
    assert code == 0, out
    assert not old_login.exists() and _leaks(backup) == []
    pastas = backup / "Pastas"
    assert not list((pastas / "claude_memory").rglob("*.jsonl")) and not (pastas / "claude_code" / "projects").exists()
    assert not list((pastas / "claude_history").rglob("MEMORY.md")) and list((pastas / "claude_history").rglob("saida.txt"))

    new_home = tmp_path / "Usuários" / "maria"
    project = new_home / ".claude" / "projects" / agents.encode_project(str(new_home / "Documents" / "app"))
    newer = _write(project / "sessao.jsonl", "conversa mais nova")
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes", "-Password", PASSWORD,
                        env={**os.environ, "USERPROFILE": str(new_home)})
    assert code == 0, out
    # A pasta do projeto acompanha o novo nome de usuário, e o que já existia não é trocado
    assert (project / "memory" / "MEMORY.md").read_text(encoding="utf-8") == "O app usa SQLite."
    assert (project / "sessao" / "saida.txt").exists() and newer.read_text(encoding="utf-8") == "conversa mais nova"
    assert sorted(p.name for p in project.parent.iterdir()) == sorted([project.name, "D--Outro"])
    assert (new_home / ".claude" / "skills" / "revisar" / "SKILL.md").exists()
    assert (new_home / ".gemini" / "config" / "skills" / "ui" / "SKILL.md").exists()
    assert json.loads((new_home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8")) == MCP
    assert not (new_home / ".claude" / ".credentials.json").exists() and not (new_home / ".claude.json").exists()
    assert "2 servidor(es) MCP do Claude Code" in out


def test_restore_keeps_an_existing_mcp_config(home, tmp_path):
    plan = {"backup_id": "x", "gems": _gems(home, "antigravity_config")}
    backup = _prepare_backup_dir(tmp_path, plan)
    vault.save(str(backup / "Segredos.enc"), {"wifi_passwords": [], **agents.read_mcp(plan["gems"])}, PASSWORD)
    new_home = tmp_path / "novo"
    current = _write(new_home / ".gemini" / "config" / "mcp_config.json", "{}")
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes", "-Password", PASSWORD,
                        env={**os.environ, "USERPROFILE": str(new_home)})
    assert code == 0, out
    assert current.read_text(encoding="utf-8") == "{}"
