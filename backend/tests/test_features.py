"""Testes das novas features: Guia HTML offline, progresso em tempo real e verificador de backup."""
import os
import time

from conftest import FAKE_SCAN, TOKEN, export_file

import cleaner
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


def test_verify_backup_lifecycle(client):
    # Antes de exportar
    empty = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert empty["exists"] is False and empty["ready"] is False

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

    done = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert done["ready"] is True and done["copied_gems"] == 2 and done["drivers_count"] == 1

    # Se Segredos.enc sumir, volta a ready=False
    os.remove(export_file("Segredos.enc"))
    broken = client.get("/api/backup/verify?destination=project", headers=TOKEN).json()
    assert broken["ready"] is False
