"""Testes da execução do Modo Limpeza: simulação, pastas permitidas, links e relatório."""
import json
import os
import subprocess
import time

import pytest

import cleanup_actions as actions
import main
import scanner

from conftest import TOKEN


def _write(path, size=10, age_days=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(path, (t, t))


def _junction(link, target):
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if result.returncode != 0:
        pytest.skip("não foi possível criar junction neste ambiente")


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """Perfil falso: as pastas permitidas ficam todas dentro de tmp_path."""
    home = tmp_path / "Users" / "teste"
    dirs = {"USERPROFILE": home, "LOCALAPPDATA": home / "AppData" / "Local",
            "APPDATA": home / "AppData" / "Roaming", "TEMP": home / "AppData" / "Local" / "Temp"}
    for name, path in dirs.items():
        path.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, str(path))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(actions, "_previews", {})
    monkeypatch.setattr(actions, "get_pagefile", lambda: [])
    return {k: str(v) for k, v in dirs.items()} | {"tmp": tmp_path}


def _item(item_id, paths, action="contents", risk="safe", size=100, **extra):
    return {"id": item_id, "group": "sistema", "risk": risk, "action": action, "paths": [str(p) for p in paths],
            "size": size, "files": 1, **extra}


# --- Pastas permitidas ----------------------------------------------------------

def test_check_path_rejects_outside_and_roots(profile):
    roots = actions.allowed_roots()
    outside = profile["tmp"] / "Outro"
    outside.mkdir()
    with pytest.raises(actions.CleanupError):
        actions.check_path(str(outside), roots)
    with pytest.raises(actions.CleanupError):
        actions.check_path(profile["LOCALAPPDATA"], roots)  # a própria pasta principal
    with pytest.raises(actions.CleanupError):
        actions.check_path(profile["USERPROFILE"] + r"\..\..\..", roots)  # sair com ..


def test_check_path_temp_root_only_for_contents(profile):
    roots = actions.allowed_roots()
    assert actions.check_path(profile["TEMP"], roots, allow_temp_root=True)
    with pytest.raises(actions.CleanupError):
        actions.check_path(profile["TEMP"], roots)


def test_check_path_rejects_junction(profile):
    target = profile["tmp"] / "Documentos"
    target.mkdir()
    link = os.path.join(profile["LOCALAPPDATA"], "cache_link")
    _junction(link, target)
    with pytest.raises(actions.CleanupError):
        actions.check_path(link, actions.allowed_roots())


# --- Apagar conteúdo ------------------------------------------------------------

def test_clean_contents_keeps_root_and_junction_target(profile):
    cache = os.path.join(profile["LOCALAPPDATA"], "Cache")
    _write(os.path.join(cache, "a.bin"), 300)
    _write(os.path.join(cache, "sub", "b.bin"), 200)
    precious = profile["tmp"] / "Documentos"
    _write(str(precious / "tcc.docx"), 999)
    _junction(os.path.join(cache, "atalho"), precious)

    result = actions.clean_contents(cache)
    assert result["freed"] == 500 and result["removed"] == 2
    assert os.path.isdir(cache)  # a pasta fica
    assert not os.path.exists(os.path.join(cache, "sub"))  # pasta vazia sai
    assert (precious / "tcc.docx").exists()  # o destino da junction fica intacto


def test_clean_contents_min_age_skips_recent(profile):
    temp = profile["TEMP"]
    later = time.time() + 3 * 86400  # o teste roda "daqui a três dias": não dá para criar arquivo no passado
    _write(os.path.join(temp, "velho.tmp"), 100)
    os.makedirs(os.path.join(temp, "pasta velha"))
    _write(os.path.join(temp, "novo.tmp"), 100)
    os.utime(os.path.join(temp, "novo.tmp"), (later, later))
    result = actions.clean_contents(temp, min_age=actions.TEMP_MIN_AGE, now=later)
    assert result == {"freed": 100, "removed": 1, "skipped": 1}
    assert os.listdir(temp) == ["novo.tmp"]


def test_clean_contents_min_age_protects_running_installer(profile):
    temp = profile["TEMP"]
    os.makedirs(os.path.join(temp, "instalador", "vazia por enquanto"))
    # Extraído agora, com a data que o arquivo tinha dentro do pacote
    _write(os.path.join(temp, "instalador", "setup.dll"), 100, age_days=400)
    result = actions.clean_contents(temp, min_age=actions.TEMP_MIN_AGE)
    assert result == {"freed": 0, "removed": 0, "skipped": 1}
    assert sorted(os.listdir(os.path.join(temp, "instalador"))) == ["setup.dll", "vazia por enquanto"]


def test_clean_contents_skips_locked_file(profile):
    cache = os.path.join(profile["LOCALAPPDATA"], "Cache")
    path = os.path.join(cache, "em_uso.bin")
    _write(path, 50)
    import msvcrt
    with open(path, "rb") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        handle = os.open(path, os.O_RDONLY)  # mantém aberto
        try:
            result = actions.clean_contents(cache)
        finally:
            os.close(handle)
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    assert result["removed"] + result["skipped"] == 1  # nunca quebra a limpeza


# --- Simulação ------------------------------------------------------------------

def test_preview_rejects_unknown_ids(profile):
    with pytest.raises(actions.CleanupError):
        actions.make_preview({"items": []}, ["nao_existe"], processes=set())


def test_preview_blocks_move_admin_and_open_browser(profile):
    cache = os.path.join(profile["LOCALAPPDATA"], "Cache")
    os.makedirs(cache)
    scan = {"items": [
        _item("amd_shaders", [cache], size=300),
        _item("edge_cache", [cache], close_first="msedge.exe"),
        _item("move_folder:pasta_videos", [cache], action="guide", risk="move"),
        _item("windows_temp", [cache], action="guide", risk="admin"),
        _item("android_image:x", [cache], action="trash", risk="review", size=50),
    ]}
    preview = actions.make_preview(scan, [i["id"] for i in scan["items"]], processes={"msedge.exe"})
    assert [i["id"] for i in preview["items"]] == ["amd_shaders", "android_image:x"]
    assert {b["id"] for b in preview["blocked"]} == {"edge_cache", "move_folder:pasta_videos", "windows_temp"}
    assert preview["total"] == 350 and preview["permanent"] == 300 and preview["to_trash"] == 50


# --- Execução -------------------------------------------------------------------

def test_run_executes_once_and_writes_report(profile, monkeypatch):
    cache = os.path.join(profile["LOCALAPPDATA"], "AMD", "DxcCache")
    _write(os.path.join(cache, "s.parc"), 400)
    old_image = os.path.join(profile["LOCALAPPDATA"], "Android", "Sdk", "system-images", "android-30")
    _write(os.path.join(old_image, "system.img"), 700)
    trashed = []
    monkeypatch.setattr(actions, "send_to_trash", lambda p: trashed.append(p))
    scan = {"items": [_item("amd_shaders", [cache], size=400),
                      _item("android_image:x", [old_image], action="trash", risk="review", size=700)]}
    preview = actions.make_preview(scan, ["amd_shaders", "android_image:x"], processes=set())

    report_dir = str(profile["tmp"] / "saida")
    report = actions.run_preview(preview["preview_id"], report_dir=report_dir)
    assert report["freed"] == 1100
    assert [r["status"] for r in report["items"]] == ["ok", "ok"]
    assert not os.listdir(cache) and os.path.isdir(cache)
    assert [os.path.normcase(p) for p in trashed] == [os.path.normcase(os.path.realpath(old_image))]
    with open(report["report_file"], encoding="utf-8") as f:
        assert json.load(f)["freed"] == 1100

    with pytest.raises(actions.CleanupError):  # a mesma simulação não roda duas vezes
        actions.run_preview(preview["preview_id"])


def test_run_refuses_path_outside_allowed_roots(profile):
    outside = profile["tmp"] / "D" / "Fotos"
    _write(str(outside / "familia.jpg"), 100)
    scan = {"items": [_item("amd_shaders", [outside])]}  # caminho adulterado na varredura
    preview = actions.make_preview(scan, ["amd_shaders"], processes=set())
    report = actions.run_preview(preview["preview_id"])
    assert report["items"][0]["status"] == "error" and report["freed"] == 0
    assert (outside / "familia.jpg").exists()


def test_preview_expires(profile, monkeypatch):
    scan = {"items": []}
    preview = actions.make_preview(scan, [], processes=set())
    actions._previews[preview["preview_id"]]["created"] -= actions.PREVIEW_TTL + 1
    with pytest.raises(actions.CleanupError):
        actions.run_preview(preview["preview_id"])


# --- Administrador ---------------------------------------------------------------

def test_prepare_admin_validates_and_orders(tmp_path):
    with pytest.raises(actions.CleanupError):
        actions.prepare_admin(["format_c"], str(tmp_path))
    with pytest.raises(actions.CleanupError):
        actions.prepare_admin([], str(tmp_path))
    script = actions.prepare_admin(["system_check", "restore_point"], str(tmp_path))
    with open(tmp_path / "tarefas.json", encoding="utf-8") as f:
        assert json.load(f)["tasks"] == ["restore_point", "system_check"]
    with open(script, "rb") as f:
        assert f.read(3) == b"\xef\xbb\xbf"  # BOM para o PowerShell 5


def test_admin_script_never_uses_recursive_remove():
    with open(os.path.join(actions.ADMIN_SCRIPT_DIR, actions.ADMIN_SCRIPT), encoding="utf-8") as f:
        code = "\n".join(line for line in f if not line.lstrip().startswith("#"))
    assert "-Recurse" not in code


def test_admin_scripts_are_not_copied_into_backups():
    assert not os.path.exists(os.path.join(main.SCRIPTS_DIR, actions.ADMIN_SCRIPT))


# --- API ------------------------------------------------------------------------

def test_cleanup_routes_require_scan(client, monkeypatch):
    monkeypatch.setattr(main, "_last_cleanup", None)
    assert client.post("/api/cleanup/preview", json={"item_ids": ["x"]}, headers=TOKEN).status_code == 409
    assert client.post("/api/cleanup/open", json={"item_id": "x"}, headers=TOKEN).status_code == 409


def test_cleanup_routes_require_token(client):
    assert client.post("/api/cleanup/run", json={"preview_id": "x"}).status_code == 401
    assert client.post("/api/cleanup/admin", json={"tasks": ["restore_point"]}).status_code == 401


def test_cleanup_api_flow(client, profile, monkeypatch, tmp_path):
    cache = os.path.join(profile["LOCALAPPDATA"], "D3DSCache")
    _write(os.path.join(cache, "x.bin"), 250)
    monkeypatch.setattr(main, "_last_cleanup", {"items": [_item("directx_shaders", [cache], size=250)]})
    monkeypatch.setattr(actions, "running_processes", lambda: set())

    r = client.post("/api/cleanup/preview", json={"item_ids": ["directx_shaders"]}, headers=TOKEN)
    assert r.status_code == 200
    preview_id = r.json()["data"]["preview_id"]
    r = client.post("/api/cleanup/run", json={"preview_id": preview_id}, headers=TOKEN)
    assert r.status_code == 200 and r.json()["data"]["freed"] == 250
    assert main._last_cleanup is None  # exige nova análise
    assert os.path.exists(r.json()["data"]["report_file"])  # relatório na pasta de saída (do teste)
    assert r.json()["data"]["report_file"].startswith(main.DEFAULT_EXPORT_DIR)


def test_cleanup_admin_route(client, monkeypatch):
    launched = []
    monkeypatch.setattr(actions, "launch_elevated", lambda script: launched.append(script))
    assert client.post("/api/cleanup/admin", json={"tasks": ["rm_rf"]}, headers=TOKEN).status_code == 400
    r = client.post("/api/cleanup/admin", json={"tasks": ["windows_temp"]}, headers=TOKEN)
    assert r.status_code == 200 and launched and launched[0].startswith(main.DEFAULT_EXPORT_DIR)


def test_cleanup_open_uses_server_path(client, monkeypatch):
    opened = []
    monkeypatch.setattr(actions, "open_in_explorer", lambda path: opened.append(path))
    monkeypatch.setattr(main, "_last_cleanup", {"items": [_item("move_folder:pasta_videos", [r"C:\Videos"])]})
    assert client.post("/api/cleanup/open", json={"item_id": "nao_existe"}, headers=TOKEN).status_code == 400
    assert client.post("/api/cleanup/open", json={"item_id": "move_folder:pasta_videos"}, headers=TOKEN).status_code == 200
    assert opened == [r"C:\Videos"]


# --- 4.4: instaladores só na pasta Downloads de verdade ---------------------------

def test_walk_files_installers_only_in_real_downloads(tmp_path):
    _write(str(tmp_path / "Downloads" / "setup.exe"), 10)
    _write(str(tmp_path / "Projetos" / "Downloads-antigos" / "app.exe"), 10)
    _write(str(tmp_path / "Projetos" / "release" / "meu.msi"), 10)
    junk = scanner.walk_files(str(tmp_path), 5, downloads_dir=str(tmp_path / "Downloads"))["junk"]
    assert [os.path.basename(j["path"]) for j in junk] == ["setup.exe"]
    junk = scanner.walk_files(str(tmp_path), 5)["junk"]  # sem a pasta real: compara o nome, sem diferenciar maiúsculas
    assert [os.path.basename(j["path"]) for j in junk] == ["setup.exe"]


def test_history_sums_every_cleanup_and_ignores_broken_files(tmp_path, client):
    folder = tmp_path / "export"
    assert client.get("/api/cleanup/history", headers=TOKEN).json() == {
        "status": "success", "count": 0, "freed": 0, "runs": []}

    def report(day, freed, **item):
        items = [{"id": "node_modules:1", "status": "ok", "freed": freed, "removed": 1, **item}]
        _write_json(folder / f"Relatorio_Limpeza_2026-01-{day:02}_10-00-00.json",
                    {"started_at": f"2026-01-{day:02}T10:00:00", "freed": freed, "items": items, "free_before": {}})

    report(1, 100)  # relatório antigo, sem os nomes
    report(3, 300, details={"project": "exemplo", "path": r"C:\Users\alguem\exemplo"})
    report(2, 200)
    (folder / "Relatorio_Limpeza_quebrado.json").write_text("{", encoding="utf-8")
    _write_json(folder / "Relatorio_Limpeza_estranho.json", {"started_at": "ontem", "freed": 1, "items": []})
    _write_json(folder / "Relatorio_Limpeza_lista.json", [])
    found = client.get("/api/cleanup/history", headers=TOKEN).json()
    assert found["count"] == 3 and found["freed"] == 600
    assert [r["freed"] for r in found["runs"]] == [300, 200, 100]
    assert found["runs"][0]["items"][0]["details"] == {"project": "exemplo"}  # caminhos não vão para a tela
    assert found["runs"][2]["items"][0]["details"] == {}
    short = actions.history(str(folder), limit=1)
    assert short["count"] == 3 and short["freed"] == 600 and len(short["runs"]) == 1


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
