import json
import os

from conftest import TOKEN

import batscript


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
    evil = {"password": None, "gems": [{"path": "x\" & calc & \"", "gem_id": "x"}]}
    assert client.post("/api/export", json=evil, headers=TOKEN).status_code == 200
    import main
    with open(main.PLAN_FILE, encoding="utf-8") as f:
        plan = json.load(f)
    assert all("calc" not in g["path"] for g in plan["gems"])


def test_bat_scripts_are_escaped(client):
    import main
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={}, headers=TOKEN)
    assert r.status_code == 200
    assert r.json()["skipped_paths"] == ['C:\\Users\\teste\\aspas"maliciosas']

    install = open(os.path.join(main.EXPORT_DIR, "Instalar_Tudo.bat"), encoding="utf-8").read()
    assert "echo Instalando: Evil App ^& calc.exe" in install
    assert 'winget install --name "Evil App & calc.exe"' in install
    assert "echo Instalando: 100%% Legit" in install
    assert "echo Instalando: Tool ^| del C:\\*" in install
    assert 'winget install --name "Aspas & calc"' in install  # aspas removidas

    backup = open(os.path.join(main.EXPORT_DIR, "Realizar_Backup.bat"), encoding="utf-8").read()
    assert r'xcopy "C:\Users\teste\Projetos & Cia\100%% pronto" "BKP_RESCUEFORMAT\pasta_documents"' in backup
    assert "maliciosas" not in backup


def test_escape_helpers():
    assert batscript.echo_text("a^b&c|d<e>f(g)h%i\"j\nk") == "a^^b^&c^|d^<e^>f^(g^)h%%ijk"
    assert batscript.quoted("50% & mais") == "50%% & mais"


# --- 1.3 Segredos criptografados -------------------------------------------

def test_export_without_password_does_not_save_secrets(client):
    import main
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={}, headers=TOKEN)
    assert r.json()["secrets_saved"] is False
    raw = open(main.PLAN_FILE, encoding="utf-8").read()
    assert "segredo123" not in raw and "AAAAA-BBBBB" not in raw
    assert not os.path.exists(main.SECRETS_FILE)


def test_short_password_is_rejected(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    assert client.post("/api/export", json={"password": "123"}, headers=TOKEN).status_code == 400


def test_secrets_roundtrip(client):
    import main
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"password": "minha-senha-forte"}, headers=TOKEN)
    assert r.json()["secrets_saved"] is True

    for path in (main.PLAN_FILE, main.SECRETS_FILE):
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
