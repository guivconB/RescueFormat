"""Testes das novas features: Guia HTML offline, progresso em tempo real e verificador de backup."""
import json
import os
import time

import pytest
from conftest import FAKE_SCAN, TOKEN, export_file

import cleaner
import drives
import main
import offline_guide


def _wait_job(client, status_path, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = client.get(status_path, headers=TOKEN).json()
        if snap["status"] in ("done", "error"):
            return snap
        time.sleep(0.02)
    raise AssertionError(f"Job em {status_path} não terminou em {timeout}s")


# --- 4.1 Guia HTML offline ----------------------------------------------------

def test_offline_guide_never_leaks_secrets_and_escapes_xss():
    plan = {
        **FAKE_SCAN,
        "has_secrets": True,
        "created_at": "2026-12-18T12:00:00",
        "computer_name": "PC</script><script>alert(1)</script>",
        "apps": {"auto": [{"id": "Legit.App", "name": "100% Legit"}], "manual": ["App <img src=x onerror=alert(1)>"]},
    }
    html = offline_guide.render_guide(plan)
    assert "segredo123" not in html
    assert "AAAAA-BBBBB" not in html
    assert "PC</script>" not in html
    assert "\\u003c/script\\u003e" in html
    assert "Restaurar_Tudo.bat" in html
    assert "PBKDF2" in html and "AES-CBC" in html
    # Abre sem internet: nada externo é carregado (links clicáveis podem existir)
    for external in ("<link", "@import", "url(http", 'src="http', "fetch("):
        assert external not in html


def test_export_creates_offline_guide_without_secrets(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"password": "minha-senha-forte"}, headers=TOKEN)
    assert r.status_code == 200
    guide_path = export_file("Guia_de_Sobrevivencia.html")
    assert os.path.isfile(guide_path)
    content = open(guide_path, encoding="utf-8").read()
    assert "RescueFormat" in content
    assert "segredo123" not in content and "AAAAA-BBBBB" not in content


# --- 4.3 Progresso em tempo real ----------------------------------------------

def test_scan_async_progress_updates_last_scan(client, monkeypatch):
    assert client.post("/api/scan/start", json={}).status_code == 401
    assert client.get("/api/scan/status").status_code == 401

    def fake_scan_with_progress(path, depth, on_progress=None):
        if on_progress:
            on_progress(1, 7, "Passo 1")
            on_progress(7, 7, "Passo 7")
        return dict(FAKE_SCAN)

    monkeypatch.setattr(main, "fast_scan", fake_scan_with_progress)
    assert client.post("/api/scan/start", json={}, headers=TOKEN).status_code == 200
    snap = _wait_job(client, "/api/scan/status")
    assert snap["status"] == "done" and snap["pct"] == 100
    assert main._last_scan is not None


def test_cleanup_scan_async_progress_updates_last_cleanup(client, monkeypatch):
    assert client.post("/api/cleanup/scan/start", json={}).status_code == 401
    fake_cleanup = {"items": [], "totals": {"safe": 0, "review": 0, "move": 0, "admin": 0}, "system_health": {}}

    def fake_cleanup_with_progress(on_progress=None):
        if on_progress:
            on_progress(3, 15, "Etapa 3")
        return fake_cleanup

    monkeypatch.setattr(cleaner, "cleanup_scan", fake_cleanup_with_progress)
    assert client.post("/api/cleanup/scan/start", json={}, headers=TOKEN).status_code == 200
    snap = _wait_job(client, "/api/cleanup/scan/status")
    assert snap["status"] == "done" and snap["pct"] == 100
    assert main._last_cleanup is fake_cleanup


# --- Verificador de integridade do backup -------------------------------------

def test_verify_backup_rejects_unknown_destination(client):
    assert client.get("/api/backup/verify?destination=Z:\\", headers=TOKEN).status_code == 400


def _set_system_disk(monkeypatch, value):
    """Finge que a pasta do projeto está (ou não) no disco do Windows, seja qual for o PC do teste."""
    _set_location(monkeypatch, system_disk=value, windows_disk=value)


def _set_location(monkeypatch, **location):
    original = main._destinations
    monkeypatch.setattr(main, "_destinations", lambda: [{**d, **location} for d in original()])


def _verify(client):
    return client.get("/api/backup/verify?destination=project", headers=TOKEN).json()


def _write_result(finished=True, drivers="ok", backup_id=None, **statuses):
    """Grava o Resultado_Backup.json como o backup.ps1 faria."""
    if backup_id is None:
        with open(export_file(main.PLAN_NAME), encoding="utf-8") as f:
            backup_id = json.load(f)["backup_id"]
    with open(export_file(main.RESULT_NAME), "w", encoding="utf-8") as f:
        json.dump({"backup_id": backup_id, "finished": finished, "drivers": drivers,
                   "items": [{"gem_id": k, "status": v} for k, v in statuses.items()]}, f)


def test_verify_backup_needs_successful_copy(client, monkeypatch):
    _set_system_disk(monkeypatch, False)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    for gid in ("pasta_documents", "android_sdk"):
        os.makedirs(export_file(os.path.join("Pastas", gid)))

    # As pastas existem, mas nenhuma cópia foi registrada
    assert _verify(client)["ready"] is False

    # Uma cópia falhou
    _write_result(pasta_documents="failed", android_sdk="ok")
    r = _verify(client)
    assert r["ready"] is False and r["copied_gems"] == 1
    assert r["problems"] == [{"gem_id": "pasta_documents", "reason": "failed"}]

    # Interrompido: no meio da lista e no fim (durante os drivers)
    _write_result(finished=False, pasta_documents="ok")
    r = _verify(client)
    assert r["ready"] is False and r["problems"] == [{"gem_id": "android_sdk", "reason": "not_run"}]
    _write_result(finished=False, pasta_documents="ok", android_sdk="ok")
    assert _verify(client)["ready"] is False

    # Arquivo de resultado cortado no meio da gravação
    with open(export_file(main.RESULT_NAME), "w", encoding="utf-8") as f:
        f.write('{"backup_id": ')
    assert _verify(client)["ready"] is False

    # Tudo certo; drivers são opcionais, mas a falha aparece
    _write_result(drivers="failed", pasta_documents="ok", android_sdk="ok")
    r = _verify(client)
    assert r["ready"] is True and r["problems"] == []
    assert "falhou" in next(c for c in r["checks"] if c["id"] == "drivers")["detail"]

    # Pasta copiada que sumiu do destino
    os.rmdir(export_file(os.path.join("Pastas", "android_sdk")))
    assert _verify(client)["problems"] == [{"gem_id": "android_sdk", "reason": "not_found"}]
    os.makedirs(export_file(os.path.join("Pastas", "android_sdk")))
    assert _verify(client)["ready"] is True

    # Nova exportação: o resultado anterior deixa de valer
    client.post("/api/export", json={}, headers=TOKEN)
    assert _verify(client)["ready"] is False


def test_verify_backup_lifecycle(client, monkeypatch):
    _set_system_disk(monkeypatch, False)
    # Antes de exportar
    empty = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert empty["exists"] is False and empty["ready"] is False and empty["copy_complete"] is False

    # Logo após exportar (Realizar_Backup.bat ainda não rodou)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={"password": "minha-senha-forte"}, headers=TOKEN)
    pending = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert pending["exists"] is True and pending["ready"] is False
    assert pending["copied_gems"] == 0 and pending["expected_gems"] == 2

    # Simula execução de Realizar_Backup.bat copiando pastas e 1 driver
    os.makedirs(export_file(os.path.join("Pastas", "pasta_documents")), exist_ok=True)
    os.makedirs(export_file(os.path.join("Pastas", "android_sdk")), exist_ok=True)
    os.makedirs(export_file(os.path.join("Drivers", "net")), exist_ok=True)
    with open(export_file(os.path.join("Drivers", "net", "driver.inf")), "w", encoding="utf-8") as f:
        f.write("[Version]\n")
    _write_result(pasta_documents="ok", android_sdk="ok")

    done = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert done["ready"] is True and done["copied_gems"] == 2 and done["drivers_count"] == 1

    # Se Segredos.enc sumir, volta a ready=False
    os.remove(export_file("Segredos.enc"))
    broken = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert broken["ready"] is False


def test_verify_returns_what_was_selected(client, monkeypatch):
    _set_system_disk(monkeypatch, False)
    client.post("/api/scan", json={}, headers=TOKEN)
    exported = client.post("/api/export", headers=TOKEN, json={
        "excluded_gems": ["android_sdk"], "excluded_packages": ["Evil.App"]}).json()
    expected = {"gems": ["pasta_documents"], "extras": [], "packages": ["Legit.App"], "bookmarks": []}
    assert exported["selection"] == expected and _verify(client)["selection"] == expected


def test_package_without_selection_is_never_ready(client, monkeypatch):
    # Gerado por uma versão anterior: não dá para saber se tem tudo o que está marcado na tela
    _set_system_disk(monkeypatch, False)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    for gid in ("pasta_documents", "android_sdk"):
        os.makedirs(export_file(os.path.join("Pastas", gid)))
    _write_result(pasta_documents="ok", android_sdk="ok")
    assert _verify(client)["ready"] is True

    with open(export_file(main.PLAN_NAME), encoding="utf-8") as f:
        plan = json.load(f)
    del plan["selection"]
    with open(export_file(main.PLAN_NAME), "w", encoding="utf-8") as f:
        json.dump(plan, f)
    r = _verify(client)
    assert r["ready"] is False and r["selection"] is None
    assert "versão antiga" in next(c for c in r["checks"] if c["id"] == "gems")["detail"]


def test_verify_explains_file_too_big_for_fat32(client, monkeypatch):
    _set_location(monkeypatch, system_disk=False, windows_disk=False, max_file=drives.FAT_MAX_FILE)
    scan = json.loads(json.dumps(FAKE_SCAN))
    scan["gems"][0]["largest"] = drives.FAT_MAX_FILE + 1
    scan["gems"][1]["largest"] = drives.FAT_MAX_FILE
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: scan)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    _write_result(pasta_documents="failed", android_sdk="failed")
    assert _verify(client)["problems"] == [{"gem_id": "pasta_documents", "reason": "too_big"},
                                           {"gem_id": "android_sdk", "reason": "failed"}]


@pytest.mark.parametrize("filesystem, limit", [
    ("FAT32", drives.FAT_MAX_FILE), ("exFAT", None), ("NTFS", None), ("", None)])
def test_max_file_size(monkeypatch, filesystem, limit):
    monkeypatch.setattr(drives, "_volume_info", lambda root: ("Pen", filesystem))
    assert drives.max_file_size("E:\\") == limit


@pytest.mark.parametrize("system_disk, windows_disk, location", [
    (True, True, "system"),
    (False, True, "same_disk"),  # outra partição: a instalação do Windows pode apagar todas
    (False, None, "unknown"),
    (False, False, "outside"),
])
def test_verify_backup_on_windows_disk_is_never_ready(client, monkeypatch, system_disk, windows_disk, location):
    _set_location(monkeypatch, system_disk=system_disk, windows_disk=windows_disk)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)

    # Cópia pendente: nenhum dos dois casos está pronto
    r = _verify(client)
    assert r["copy_complete"] is False and r["ready"] is False

    for gid in ("pasta_documents", "android_sdk"):
        os.makedirs(export_file(os.path.join("Pastas", gid)))
    _write_result(pasta_documents="ok", android_sdk="ok")

    # Cópia completa: só fica pronto se o backup sobreviver à formatação
    r = _verify(client)
    assert r["copy_complete"] is True
    assert r["location"] == location
    assert r["ready"] is (location == "outside")
    assert next(c for c in r["checks"] if c["id"] == "location")["ok"] is (location == "outside")


def test_verify_backup_needs_bookmark_files(client, monkeypatch):
    _set_system_disk(monkeypatch, False)
    profile = os.path.join(os.environ["LOCALAPPDATA"], "Google", "Chrome", "User Data", "Default")
    os.makedirs(profile)
    link = {"type": "url", "name": "A", "url": "https://a.test/"}
    with open(os.path.join(profile, "AccountBookmarks"), "w", encoding="utf-8") as f:
        json.dump({"roots": {"bookmark_bar": {"type": "folder", "name": "Barra", "children": [link]}}}, f)
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    for gid in ("pasta_documents", "android_sdk"):
        os.makedirs(export_file(os.path.join("Pastas", gid)))
    _write_result(pasta_documents="ok", android_sdk="ok")
    assert _verify(client)["ready"] is True

    os.remove(export_file(os.path.join("Favoritos", "Chrome - Default.html")))
    r = _verify(client)
    assert r["ready"] is False and r["copy_complete"] is False
    assert next(c for c in r["checks"] if c["id"] == "bookmarks")["ok"] is False


def test_project_destination_detects_system_disk(monkeypatch):
    monkeypatch.setattr(main, "list_drives", lambda: [])
    monkeypatch.setattr(main, "PROJECT_ROOT", r"C:\RescueFormat")
    monkeypatch.setenv("SystemDrive", "c:")
    assert main._destinations()[0]["system_disk"] is True
    monkeypatch.setenv("SystemDrive", "D:")
    assert main._destinations()[0]["system_disk"] is False


# --- Disco físico de cada unidade ---------------------------------------------

def _fake_disks(monkeypatch, disks, drive_type=drives.DRIVE_FIXED):
    monkeypatch.setenv("SystemDrive", "C:")
    monkeypatch.setattr(drives, "physical_disks", lambda d: frozenset(disks.get(d[0].upper(), ())))
    monkeypatch.setattr(drives.ctypes.windll.kernel32, "GetDriveTypeW", lambda root: drive_type)


def test_other_partition_of_windows_disk_is_detected(monkeypatch):
    _fake_disks(monkeypatch, {"C": [0], "D": [1], "E": [0], "F": [0, 2]})
    assert drives.on_windows_disk("c:\\") is True
    assert drives.on_windows_disk("D:\\") is False
    assert drives.on_windows_disk("E:\\") is True
    assert drives.on_windows_disk("F:\\") is True  # volume estendido por dois discos


@pytest.mark.parametrize("drive_type, expected", [
    (drives.DRIVE_FIXED, None), (drives.DRIVE_REMOVABLE, False), (drives.DRIVE_REMOTE, False)])
def test_unknown_physical_disk(monkeypatch, drive_type, expected):
    _fake_disks(monkeypatch, {"C": [0]}, drive_type)
    assert drives.on_windows_disk("X:\\") is expected


def test_physical_disks_reads_the_real_system_drive():
    system = os.environ["SystemDrive"]
    assert drives.physical_disks(system) and drives.physical_disks(system + "\\") == drives.physical_disks(system)
    assert drives.physical_disks(r"\\servidor\pasta") == frozenset()
    assert all(isinstance(d["windows_disk"], bool) or d["windows_disk"] is None for d in drives.list_drives())
    assert drives._volume_info(system + "\\")[1]  # o Windows informa o sistema de arquivos


# --- Abertura da pasta de backup, Firefox cache e modo executável -------------

def test_firefox_cache_in_cleanup_catalog():
    entry = next((e for e in cleaner.CATALOG if e["id"] == "firefox_cache"), None)
    assert entry is not None
    assert entry["risk"] == "safe"
    assert entry["group"] == "navegador"
    assert entry["close_first"] == "firefox.exe"
    assert any("%LOCALAPPDATA%" in p for p in entry["paths"])


def test_open_backup_folder_security_and_behavior(client, monkeypatch):
    opened = []
    monkeypatch.setattr(main.cleanup_actions, "open_in_explorer", lambda p: opened.append(p))

    assert client.post("/api/backup/open", json={"destination": "project"}).status_code == 401
    assert client.post("/api/backup/open", json={"destination": "Z:\\"}, headers=TOKEN).status_code == 400
    assert client.post("/api/backup/open", json={"destination": "project"}, headers=TOKEN).status_code == 404

    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    r = client.post("/api/backup/open", json={"destination": "project"}, headers=TOKEN)
    assert r.status_code == 200
    assert opened == [main.DEFAULT_EXPORT_DIR]

    # Sem destination explícito usa o último backup carregado (/api/load)
    client.get("/api/load", headers=TOKEN)
    r2 = client.post("/api/backup/open", json={}, headers=TOKEN)
    assert r2.status_code == 200
    assert opened[-1] == main.DEFAULT_EXPORT_DIR


def test_fastapi_serves_compiled_frontend_with_token_meta(client, tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><head><title>RF</title></head><body>ok</body></html>", encoding="utf-8")
    (assets / "app.js").write_text("console.log('ok');", encoding="utf-8")
    secret_outside = tmp_path / "fora.txt"
    secret_outside.write_text("segredo", encoding="utf-8")

    monkeypatch.setattr(main, "FRONTEND_DIST", str(dist))

    home = client.get("/")
    assert home.status_code == 200
    assert '<meta name="rf-token" content="test-token" />' in home.text
    assert home.headers.get("cache-control") == "no-store"

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200 and "console.log('ok')" in asset.text

    # Path traversal e rotas de docs continuam bloqueados
    assert client.get("/../fora.txt").status_code == 404
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    # /health sempre responde JSON (usado pelo launcher.py)
    assert client.get("/health").json()["status"] == "online"

    # Mesma origem em porta dinâmica (modo executável) é aceita; origem externa continua bloqueada
    ok_dyn = client.get("/api/load", headers={**TOKEN, "Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"})
    assert ok_dyn.status_code == 200
    bad = client.get("/api/load", headers={**TOKEN, "Host": "127.0.0.1:8765", "Origin": "https://evil.example"})
    assert bad.status_code == 403
