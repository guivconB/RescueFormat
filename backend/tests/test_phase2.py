"""Testes dos bugs corrigidos na Fase 2 do guia."""
import os

from conftest import TOKEN

import main
import scanner

PROFILE = """<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
  <name>{name}</name>
  <SSIDConfig><SSID><name>{name}</name></SSID></SSIDConfig>
  <MSM><security>
    <authEncryption><authentication>{auth}</authentication><encryption>AES</encryption></authEncryption>
    {shared}
  </security></MSM>
</WLANProfile>"""


def _profile(name, auth="WPA2PSK", key=None, protected="false"):
    shared = (f"<sharedKey><keyType>passPhrase</keyType><protected>{protected}</protected>"
              f"<keyMaterial>{key}</keyMaterial></sharedKey>") if key else ""
    return PROFILE.format(name=name, auth=auth, shared=shared).encode("utf-8")


# --- 2.1 Wi-Fi ----------------------------------------------------------------

def test_wifi_profile_with_password():
    p = scanner.parse_wifi_profile(_profile("Casa: 5G Ção", key="minha senha:123"))
    assert p["ssid"] == "Casa: 5G Ção"  # SSID com ":" e acento
    assert p["password"] == "minha senha:123"
    assert "<WLANProfile" in p["profile_xml"]


def test_wifi_open_network():
    assert scanner.parse_wifi_profile(_profile("Aeroporto", auth="open"))["password"] == "Sem senha (rede aberta)"


def test_wifi_protected_key_is_not_shown():
    p = scanner.parse_wifi_profile(_profile("Empresa", key="01000000D08C9DDF", protected="true"))
    assert p["password"] == "Não disponível"


def test_wifi_invalid_xml_is_ignored():
    assert scanner.parse_wifi_profile(b"isso nao e xml") is None


# --- 2.2 Saúde do disco -------------------------------------------------------

def test_disk_health_ok():
    r = scanner.summarize_disk_health([{"FriendlyName": "SSD", "MediaType": "SSD", "HealthStatus": "Healthy"}])
    assert r["status"] == "ok"


def test_disk_health_warning_names_the_disk():
    r = scanner.summarize_disk_health([
        {"FriendlyName": "SSD", "HealthStatus": "Healthy"},
        {"FriendlyName": "HD Velho", "HealthStatus": 1},  # código numérico = Warning
    ])
    assert r["status"] == "warning" and "HD Velho" in r["message"]


def test_disk_health_unknown_is_not_an_alert():
    assert scanner.summarize_disk_health([])["status"] == "unknown"
    assert scanner.summarize_disk_health([{"FriendlyName": "X", "HealthStatus": "Unknown"}])["status"] == "unknown"


def test_disk_health_real_machine():
    assert scanner.check_disk_health()["status"] in ("ok", "warning", "unknown")


# --- 2.4 / 2.5 Gems -----------------------------------------------------------

def test_find_gems_uses_exact_paths(tmp_path):
    home = tmp_path / "home"
    (home / ".vscode").mkdir(parents=True)
    (home / "Documents" / "projeto" / ".vscode").mkdir(parents=True)  # não pode virar gem
    onedrive_docs = home / "OneDrive" / "Documentos"
    onedrive_docs.mkdir(parents=True)

    gems = scanner.find_gems(str(home), known_folders={"pasta_documents": str(onedrive_docs)})
    by_id = {g["gem_id"]: g["path"] for g in gems}

    assert by_id == {"pasta_documents": str(onedrive_docs), "vscode": str(home / ".vscode")}


def test_find_gems_drops_nested_folders(tmp_path):
    home = tmp_path / "home"
    (home / ".gemini" / "antigravity").mkdir(parents=True)
    gems = scanner.find_gems(str(home), known_folders={"pasta_documents": str(home)})
    # .gemini\antigravity está dentro da pasta "Documentos" (aqui, a própria home)
    assert [g["gem_id"] for g in gems] == ["pasta_documents"]


def test_known_folders_have_all_ids():
    folders = scanner.get_known_folders(os.path.expanduser("~"))
    assert set(folders) == set(scanner.KNOWN_FOLDERS)


# --- 2.3 / 2.7 Scripts ----------------------------------------------------------

def test_chrome_and_edge_sessions_do_not_collide(client, monkeypatch):
    scan = {
        "junk": [], "large_files": [], "installed_apps": ["App"], "windows_key": "", "wifi_passwords": [],
        "disk_health": {}, "files_by_category": {},
        "gems": [
            {"path": r"C:\Users\João\AppData\Local\Google\Chrome\User Data\Default\Sessions", "gem_id": "chrome_sessions"},
            {"path": r"C:\Users\João\AppData\Local\Microsoft\Edge\User Data\Default\Sessions", "gem_id": "edge_sessions"},
        ],
    }
    monkeypatch.setattr(main, "fast_scan", lambda path, depth: scan)
    client.post("/api/scan", json={}, headers=TOKEN)
    assert client.post("/api/export", json={}, headers=TOKEN).status_code == 200

    backup = open(os.path.join(main.EXPORT_DIR, "Realizar_Backup.bat"), encoding="utf-8").read()
    assert r'"BKP_RESCUEFORMAT\chrome_sessions"' in backup
    assert r'"BKP_RESCUEFORMAT\edge_sessions"' in backup
    assert "João" in backup


def test_bat_files_switch_to_utf8(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    client.post("/api/export", json={}, headers=TOKEN)
    for name in ("Instalar_Tudo.bat", "Realizar_Backup.bat"):
        raw = open(os.path.join(main.EXPORT_DIR, name), "rb").read()
        # sem BOM (quebraria o @echo off); CRLF é o padrão do .bat no Windows
        assert raw.replace(b"\r\n", b"\n").startswith(b"@echo off\nchcp 65001 >nul\n")
