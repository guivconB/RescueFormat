"""Projetos Git: o que só existe neste PC, sem alterar o repositório."""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from conftest import FAKE_SCAN, TOKEN, export_file

import main
import repos
import scanner

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="Git não instalado")


@pytest.fixture(autouse=True)
def clean_git(tmp_path, monkeypatch):
    """Sem a configuração de quem roda o teste (assinatura de commits, hooks globais...)."""
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n name = Teste\n email = teste@example.com\n[init]\n defaultBranch = main\n"
                      "[commit]\n gpgsign = false\n[core]\n autocrlf = false\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def _repo(path, remote=None):
    path.mkdir(parents=True)
    _git(path, "init")
    (path / "a.txt").write_text("a", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "um")
    if remote is not None:
        subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
        _git(path, "remote", "add", "origin", str(remote))
        _git(path, "push", "-u", "origin", "main")
    return path


def _snapshot(folder):
    return {os.path.relpath(os.path.join(r, f), folder): hashlib.sha256(open(os.path.join(r, f), "rb").read()).hexdigest()
            for r, _, files in os.walk(folder) for f in files}


def test_everything_pushed_is_not_pending(tmp_path):
    repo = repos.inspect(str(_repo(tmp_path / "projeto", tmp_path / "servidor")))
    assert repo["pending"] is False and repo["error"] is None
    assert repo["remote"] == "origin" and repo["branch"] == "main"


def test_counts_each_kind_of_pending_work(tmp_path):
    path = _repo(tmp_path / "ação & cia", tmp_path / "servidor")
    _git(path, "checkout", "-b", "outra")
    (path / "b.txt").write_text("b", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "só aqui")
    _git(path, "checkout", "main")
    (path / "a.txt").write_text("guardado", encoding="utf-8")
    _git(path, "stash")
    (path / "a.txt").write_text("mudou", encoding="utf-8")
    (path / "novo ação.txt").write_text("n", encoding="utf-8")

    before = _snapshot(path / ".git")
    repo = repos.inspect(str(path))
    assert _snapshot(path / ".git") == before  # só leitura, nem o índice é regravado
    assert (repo["changed"], repo["untracked"], repo["unpushed"], repo["stashes"]) == (1, 1, 1, 1)
    assert repo["branches"] == ["outra"] and repo["pending"] is True


def test_repository_without_server_or_commits(tmp_path):
    repo = repos.inspect(str(_repo(tmp_path / "local")))
    assert repo["remote"] is None and repo["unpushed"] == 1 and repo["pending"] is True

    empty = tmp_path / "vazio"
    empty.mkdir()
    _git(empty, "init")
    repo = repos.inspect(str(empty))
    assert repo["error"] is None and repo["pending"] is False


def test_detached_head_commit_is_found(tmp_path):
    path = _repo(tmp_path / "projeto", tmp_path / "servidor")
    _git(path, "checkout", "--detach")
    (path / "a.txt").write_text("solto", encoding="utf-8")
    _git(path, "commit", "-am", "solto")
    repo = repos.inspect(str(path))
    assert repo["branch"] is None and repo["unpushed"] == 1


def test_worktree_does_not_repeat_the_main_repository(tmp_path):
    path = _repo(tmp_path / "projeto", tmp_path / "servidor")
    (path / "a.txt").write_text("x", encoding="utf-8")
    _git(path, "stash")
    _git(path, "worktree", "add", str(tmp_path / "copia"), "-b", "tarefa", "origin/main")
    assert repos.inspect(str(path))["stashes"] == 1
    assert repos.inspect(str(tmp_path / "copia"))["pending"] is False


def test_ignored_files_that_a_clone_does_not_bring_back(tmp_path):
    path = _repo(tmp_path / "projeto")
    (path / ".gitignore").write_text(".env*\nnode_modules/\n*.log\n", encoding="utf-8")
    (path / "api").mkdir()
    (path / "node_modules").mkdir()
    for name in (".env", "api/.env.local", "saida.log", "node_modules/chave.pem"):
        (path / name).write_text("x", encoding="utf-8")
    assert sorted(repos.inspect(str(path))["ignored"]) == [".env", "api/.env.local"]


def test_never_runs_programs_configured_by_the_repository(tmp_path):
    path = _repo(tmp_path / "projeto")
    marker = tmp_path / "executou"
    _git(path, "config", "core.fsmonitor", f"echo x > '{marker.as_posix()}'")
    repos.inspect(str(path))
    assert not marker.exists()


def test_errors_are_reported(tmp_path, monkeypatch):
    broken = tmp_path / "quebrado"
    (broken / ".git").mkdir(parents=True)
    assert repos.inspect(str(broken))["error"] == "failed"
    assert repos.inspect(str(tmp_path / "sumiu"))["error"] == "missing"

    class Result:
        returncode, stdout, stderr = 128, b"", b"fatal: detected dubious ownership in repository at 'C:/x'"
    monkeypatch.setattr(repos.subprocess, "run", lambda *a, **k: Result)
    assert repos.inspect(str(broken))["error"] == "owner"
    monkeypatch.setattr(repos.shutil, "which", lambda name: None)
    assert repos.inspect(str(broken))["error"] == "no_git"


def test_search_finds_nested_projects_and_skips_the_rest(tmp_path, monkeypatch):
    home = tmp_path / "Users" / "teste"
    for rel in ("Documents/a", "Documents/grupo/b", ".dotfiles", ".claude/plugins/c", "AppData/Local/d",
                "Documents/a/node_modules/e", "Documents/venv/f"):
        (home / rel / ".git").mkdir(parents=True)
    (tmp_path / "Projetos" / "g" / ".git").mkdir(parents=True)
    (tmp_path / "Windows" / "h" / ".git").mkdir(parents=True)
    (tmp_path / "outra_particao" / "i" / ".git").mkdir(parents=True)
    monkeypatch.setattr(scanner, "list_drives", lambda: [
        {"id": str(tmp_path / "outra_particao"), "windows_disk": True}, {"id": str(tmp_path / "x"), "windows_disk": False}])
    monkeypatch.setattr(repos, "inspect_all", lambda paths: [{"path": p} for p in paths])
    found = {os.path.basename(r["path"]): r["partition"] for r in scanner.list_repos(str(home), str(tmp_path))}
    assert found == {"a": False, "b": False, ".dotfiles": False, "g": False, "i": True}


def test_is_covered():
    docs = {"gem_id": "pasta_documents", "path": r"C:\U\t\Documents", "kind": "dir"}
    extra = {"gem_id": "extra_1", "path": r"C:\U\t\Codigos", "kind": "dir", "exclude": [r"C:\U\t\Codigos\fora"]}
    gems = [docs, extra]
    assert scanner.is_covered(r"C:\U\t\documents\app", gems) and scanner.is_covered(r"C:\U\t\Codigos", gems)
    for path in (r"C:\U\t\Outra\app", r"C:\U\t\Codigos\fora\app", r"C:\U\t\Documents\venv\app", r"C:\U\t\Documents2\app"):
        assert not scanner.is_covered(path, gems)


# --- API ----------------------------------------------------------------------------

@pytest.fixture
def scanned(client, tmp_path, monkeypatch):
    """Um projeto pendente dentro de uma pasta que vai para o backup e outro fora dela."""
    inside, outside = _repo(tmp_path / "Documentos" / "dentro"), _repo(tmp_path / "Codigos" / "fora", tmp_path / "servidor")
    (outside / "a.txt").write_text("mudou", encoding="utf-8")
    scan = json.loads(json.dumps(FAKE_SCAN))
    scan["gems"][0]["path"] = str(tmp_path / "Documentos")
    scan["repos"] = [{**r, "partition": False} for r in repos.inspect_all([str(inside), str(outside)])]
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: scan)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.outside = outside
    return client


def _risk(client):
    r = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()["repos_at_risk"]
    return [(i["name"], i["unverified"]) for i in r]


def test_verify_lists_only_projects_outside_the_package(scanned):
    scanned.post("/api/export", json={}, headers=TOKEN)
    assert _risk(scanned) == [("fora", False)]
    # O push resolve sem refazer a varredura nem o pacote
    _git(scanned.outside, "commit", "-am", "pronto")
    _git(scanned.outside, "push")
    assert _risk(scanned) == []


def test_unselecting_the_folder_puts_the_project_at_risk(scanned):
    scanned.post("/api/export", json={"excluded_gems": ["pasta_documents"]}, headers=TOKEN)
    assert sorted(_risk(scanned)) == [("dentro", False), ("fora", False)]


def test_partition_project_never_blocks(scanned):
    for repo in main._last_scan["repos"]:
        repo["partition"] = True
    scanned.post("/api/export", json={}, headers=TOKEN)
    assert _risk(scanned) == []


def test_git_never_runs_on_paths_read_from_the_plan(scanned, monkeypatch):
    scanned.post("/api/export", json={}, headers=TOKEN)
    monkeypatch.setattr(main, "_last_scan", None)  # o app foi aberto de novo
    monkeypatch.setattr(repos, "inspect_all", lambda paths: pytest.fail("não deveria rodar o Git"))
    assert _risk(scanned) == [("fora", False)]


def test_check_again_and_open_only_known_projects(scanned, monkeypatch):
    _git(scanned.outside, "commit", "-am", "pronto")
    found = scanned.post("/api/repos/check", json={}, headers=TOKEN).json()["repos"]
    fora = next(r for r in found if r["name"] == "fora")
    assert fora["changed"] == 0 and fora["unpushed"] == 1 and fora["partition"] is False

    opened = []
    monkeypatch.setattr(main.cleanup_actions, "open_in_explorer", opened.append)
    assert scanned.post("/api/repos/open", json={"repo_id": fora["id"]}, headers=TOKEN).status_code == 200
    assert scanned.post("/api/repos/open", json={"repo_id": r"C:\Windows"}, headers=TOKEN).status_code == 400
    assert opened == [str(scanned.outside)]


def test_plan_and_guide_mention_pending_projects(scanned):
    scanned.post("/api/export", json={}, headers=TOKEN)
    with open(export_file(main.PLAN_NAME), encoding="utf-8") as f:
        plan = json.load(f)
    item = main.offline_guide._sanitize_plan(plan)["checklist"][0]
    assert item["title"] == "Projetos com trabalho só neste PC" and "fora" in item["text"]


def test_check_repos_needs_a_scan(client):
    assert client.post("/api/repos/check", json={}, headers=TOKEN).status_code == 409
