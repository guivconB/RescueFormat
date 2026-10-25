import json
import os

import main

from conftest import TOKEN, export_file


# --- 1.1 Acesso à API -------------------------------------------------------

def test_api_requires_token(client):
    assert client.get("/api/load").status_code == 401
    assert client.get("/api/load", headers={"X-RescueFormat-Token": "errado"}).status_code == 401
    assert client.get("/api/load", headers=TOKEN).status_code == 200


def test_foreign_origin_is_blocked(client):
    r = client.post("/api/scan", json={}, headers={**TOKEN, "Origin": "https://site-malicioso.com"})
    assert r.status_code == 403


def test_frontend_origin_is_allowed(client):
    r = client.post("/api/scan", json={}, headers={**TOKEN, "Origin": "http://localhost:5173"})
    assert r.status_code == 200


def test_cross_site_fetch_is_blocked(client):
    r = client.get("/api/load", headers={**TOKEN, "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_dns_rebinding_host_is_blocked(client):
    r = client.get("/api/load", headers={**TOKEN, "Host": "atacante.com:8000"})
    assert r.status_code == 400


def test_no_cors_headers(client):
    r = client.get("/", headers={"Origin": "http://localhost:5173"})
    assert "access-control-allow-origin" not in r.headers


def test_docs_disabled(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# --- 1.4 Caminho do scan ----------------------------------------------------

def test_scan_outside_home_is_rejected(client):
    r = client.post("/api/scan", json={"path": "C:\\Windows"}, headers=TOKEN)
    assert r.status_code == 400


def test_scan_depth_is_limited(client):
    r = client.post("/api/scan", json={"max_depth": 500}, headers=TOKEN)
    assert r.status_code == 422


# --- 1.2 Exportação e .bat ----------------------------------------------------

def test_export_requires_previous_scan(client):
    assert client.post("/api/export", json={}, headers=TOKEN).status_code == 409


def test_export_ignores_client_data(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    evil = {"password": None, "gems": [{"path": "x\" & calc & \"", "gem_id": "x"}],
            "apps": {"auto": [{"name": "x", "id": "Evil.Injected", "source": "winget"}]}}
    assert client.post("/api/export", json=evil, headers=TOKEN).status_code == 200
    with open(export_file("Format_Master_Plan.json"), encoding="utf-8") as f:
        plan = json.load(f)
    assert all("calc" not in g["path"] for g in plan["gems"])
    assert "Evil.Injected" not in json.dumps(plan)


def test_scripts_are_static_and_contain_no_scan_data(client):
    """Os scripts são sempre os mesmos arquivos; os dados ficam só no JSON."""
    client.post("/api/scan", json={}, headers=TOKEN)
    assert client.post("/api/export", json={}, headers=TOKEN).status_code == 200
    for name in ("Realizar_Backup.bat", "Restaurar_Tudo.bat", "Instalar_Tudo.bat", "backup.ps1", "restaurar.ps1"):
        content = open(export_file(name), encoding="utf-8-sig").read()
        original = open(os.path.join(main.SCRIPTS_DIR, name), encoding="utf-8").read()
        assert content == original  # modo texto já normaliza CRLF
        assert "Evil" not in content and "Projetos" not in content


# --- 1.3 Segredos criptografados -------------------------------------------

def test_export_without_password_does_not_save_secrets(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={}, headers=TOKEN)
    assert r.json()["secrets_saved"] is False
    raw = open(export_file("Format_Master_Plan.json"), encoding="utf-8").read()
    assert "segredo123" not in raw and "AAAAA-BBBBB" not in raw
    assert not os.path.exists(export_file("Segredos.enc"))


def test_short_password_is_rejected(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    assert client.post("/api/export", json={"password": "123"}, headers=TOKEN).status_code == 400


def test_secrets_roundtrip(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"password": "minha-senha-forte"}, headers=TOKEN)
    assert r.json()["secrets_saved"] is True

    for path in (export_file("Format_Master_Plan.json"), export_file("Segredos.enc")):
        raw = open(path, encoding="utf-8").read()
        assert "segredo123" not in raw and "AAAAA-BBBBB" not in raw

    loaded = client.get("/api/load", headers=TOKEN).json()["data"]
    assert loaded["has_secrets"] is True
    assert "wifi_passwords" not in loaded

    assert client.post("/api/unlock", json={"password": "errada!!"}, headers=TOKEN).status_code == 401
    ok = client.post("/api/unlock", json={"password": "minha-senha-forte"}, headers=TOKEN)
    assert ok.status_code == 200
    assert ok.json()["data"]["wifi_passwords"][0]["password"] == "segredo123"
    assert ok.json()["data"]["windows_key"] == "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"
