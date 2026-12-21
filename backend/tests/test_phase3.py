"""Testes da Fase 3: programas (winget), destino, scripts de backup e restauração."""
import base64
import ctypes
import hashlib
import json
import os
import shutil
import subprocess

import pytest
from conftest import TOKEN, export_file
from cryptography.fernet import Fernet

import main
import scanner
import vault

# --- 3.1 Programas ------------------------------------------------------------

WINGET_LIST = (
    "   - \r   \\ \r"
    "Nome                       ID                              Versão     Disponível Origem\n"
    "----------------------------------------------------------------------------------------\n"
    "7-Zip 26.05 (x64)          7zip.7zip                       26.05                 winget\n"
    "Programa Ção               Vendor.Cao                      1.0        1.1        winget\n"
    "Loja                       XP9KN75RRB9NHS                  1.0                   msstore\n"
    "Jogo Antigo                ARP\\Machine\\X64\\Jogo            2.0\n"
    "MSIX do Windows            MSIX\\Microsoft.Algo_1.0_x64     1.0\n"
    "\n"
    "2 pacotes têm atualizações disponíveis.\n"
)


def test_parse_winget_list():
    rows = scanner.parse_winget_list(WINGET_LIST)
    by_id = {r["id"]: r for r in rows}
    assert by_id["7zip.7zip"] == {"name": "7-Zip 26.05 (x64)", "id": "7zip.7zip", "source": "winget"}
    assert by_id["Vendor.Cao"]["name"] == "Programa Ção" and by_id["Vendor.Cao"]["source"] == "winget"
    assert by_id["XP9KN75RRB9NHS"]["source"] == "msstore"
    assert by_id["ARP\\Machine\\X64\\Jogo"]["source"] == ""


def test_classify_apps():
    rows = scanner.parse_winget_list(WINGET_LIST)
    apps = scanner.classify_apps(["7-Zip 26.05 (x64)", "Jogo Antigo", "Programa Ção"], rows)
    assert [p["id"] for p in apps["auto"]] == ["7zip.7zip", "XP9KN75RRB9NHS", "Vendor.Cao"]
    assert apps["manual"] == ["Jogo Antigo"]


def test_update_names_are_filtered():
    assert scanner._UPDATE_NAME.search("Security Update for Windows (KB5001234)")
    assert scanner._UPDATE_NAME.search("Update for Microsoft Office")
    assert not scanner._UPDATE_NAME.search("Updater do Chrome")


def test_winget_list_real_machine():
    if not shutil.which("winget"):
        pytest.skip("winget não instalado")
    assert any(p["source"] == "winget" for p in scanner.get_winget_packages())


# --- 3.3 / 3.7 Gems com tamanho, tipo e opcionais -----------------------------

def test_find_gems_files_sizes_and_optional(tmp_path):
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "id_ed25519").write_bytes(b"x" * 100)
    (home / ".gitconfig").write_bytes(b"[user]\n")
    sdk = home / "AppData" / "Local" / "Android"
    (sdk / "node_modules").mkdir(parents=True)
    (sdk / "node_modules" / "grande.bin").write_bytes(b"x" * 5000)  # pulado no tamanho
    (sdk / "sdk.bin").write_bytes(b"x" * 300)

    gems = {g["gem_id"]: g for g in scanner.find_gems(str(home), known_folders={})}
    assert gems["ssh"]["size"] == 100 and gems["ssh"]["relative"] == ".ssh"
    assert gems["gitconfig"]["kind"] == "file" and gems["gitconfig"]["size"] == 7
    assert gems["android_sdk"]["optional"] is True and gems["android_sdk"]["size"] == 300


# --- 3.6 Licença ----------------------------------------------------------------

def test_windows_license_real_machine():
    key, info = scanner.get_windows_license()
    assert isinstance(key, str) and key
    assert set(info) == {"edition", "channel", "activated", "key_source"}


# --- Exportação: seleção, destino e espaço ---------------------------------------

def test_export_applies_exclusions(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"excluded_gems": ["android_sdk"], "excluded_packages": ["Evil.App"]},
                    headers=TOKEN)
    assert r.status_code == 200 and r.json()["programs"] == 1
    plan = json.load(open(export_file("Format_Master_Plan.json"), encoding="utf-8"))
    assert [g["gem_id"] for g in plan["gems"]] == ["pasta_documents"]
    assert [p["id"] for p in plan["apps"]["auto"]] == ["Legit.App"]
    assert plan["apps"]["manual"] == ["Programa Manual"]
    programs = json.load(open(export_file("programas.json"), encoding="utf-8"))
    assert [p["PackageIdentifier"] for p in programs["Sources"][0]["Packages"]] == ["Legit.App"]


def test_export_rejects_unknown_destination(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    assert client.post("/api/export", json={"destination": "Z:\\"}, headers=TOKEN).status_code == 400


def test_export_blocks_when_space_is_short(client, monkeypatch):
    client.post("/api/scan", json={}, headers=TOKEN)
    monkeypatch.setattr(main, "DRIVERS_RESERVE", 10**18)
    r = client.post("/api/export", json={}, headers=TOKEN)
    assert r.status_code == 400 and "Espaço insuficiente" in r.json()["detail"]


def test_export_to_drive_and_load_finds_it(client, monkeypatch, tmp_path):
    pendrive = tmp_path / "E" / "RescueFormat_Backup"
    drive = {"id": "E:\\", "label": "PENDRIVE", "path": str(pendrive), "free": 10**12, "removable": True}
    monkeypatch.setattr(main, "list_drives", lambda: [drive])

    drives = client.get("/api/drives", headers=TOKEN).json()["drives"]
    assert [d["id"] for d in drives] == ["project", "E:\\"]

    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"destination": "E:\\", "password": "senha-forte-1"}, headers=TOKEN)
    assert r.status_code == 200 and r.json()["export_dir"] == str(pendrive)
    for name in ("Format_Master_Plan.json", "Segredos.enc", "programas.json", "backup.ps1", "Restaurar_Tudo.bat"):
        assert (pendrive / name).exists()

    loaded = client.get("/api/load", headers=TOKEN).json()["data"]
    assert loaded["backup_dir"] == str(pendrive) and loaded["has_secrets"] is True
    ok = client.post("/api/unlock", json={"password": "senha-forte-1"}, headers=TOKEN)
    assert ok.status_code == 200 and ok.json()["data"]["wifi_passwords"][0]["ssid"] == "CasaWifi"


# --- Cofre: versão 2 (PBKDF2) e compatibilidade com a versão 1 (scrypt) ----------

def test_vault_v2_uses_pbkdf2(tmp_path):
    path = tmp_path / "s.enc"
    vault.save(str(path), {"a": 1}, "senha-forte-1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 2 and payload["kdf"]["name"] == "pbkdf2-sha256"
    assert vault.load(str(path), "senha-forte-1") == {"a": 1}


def test_vault_v1_still_opens(tmp_path):
    salt = os.urandom(16)
    raw = hashlib.scrypt(b"senha-antiga", salt=salt, n=2**14, r=8, p=1, maxmem=2**26, dklen=32)
    token = Fernet(base64.urlsafe_b64encode(raw)).encrypt(json.dumps({"windows_key": "K"}).encode())
    path = tmp_path / "v1.enc"
    path.write_text(json.dumps({"version": 1, "kdf": {"name": "scrypt", "n": 2**14, "r": 8, "p": 1,
                                                      "salt": base64.b64encode(salt).decode()},
                                "data": token.decode()}), encoding="utf-8")
    assert vault.load(str(path), "senha-antiga") == {"windows_key": "K"}


# --- Scripts PowerShell rodando de verdade -------------------------------------

def _prepare_backup_dir(base, plan):
    backup = base / "Pen Drive com espaço" / "RescueFormat_Backup"
    backup.mkdir(parents=True)
    (backup / "Format_Master_Plan.json").write_text(json.dumps(plan), encoding="utf-8")
    main._copy_scripts(str(backup))
    return backup


def _run_ps(script, *args, env=None):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *args],
        capture_output=True, timeout=180, env=env,
    )
    return result.returncode, result.stdout.decode("utf-8", errors="replace") + result.stderr.decode("utf-8", errors="replace")


def test_backup_and_restore_scripts(tmp_path):
    src = tmp_path / "perfil antigo" / "Projetos & 100%"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "arquivo.txt").write_text("conteúdo", encoding="utf-8")
    (src / "node_modules").mkdir()
    (src / "node_modules" / "lixo.js").write_text("x", encoding="utf-8")
    gitconfig = tmp_path / "perfil antigo" / ".gitconfig"
    gitconfig.write_text("[user]\n", encoding="utf-8")

    plan = {"backup_id": "abc123", "gems": [
        {"gem_id": "projetos", "path": str(src), "kind": "dir", "relative": "Projetos & 100%"},
        {"gem_id": "gitconfig", "path": str(gitconfig), "kind": "file", "relative": ".gitconfig"},
    ]}
    backup = _prepare_backup_dir(tmp_path, plan)

    code, out = _run_ps(backup / "backup.ps1", "-NoElevate", "-Yes")
    assert code == 0, out
    assert (backup / "Pastas" / "projetos" / "sub" / "arquivo.txt").read_text(encoding="utf-8") == "conteúdo"
    assert not (backup / "Pastas" / "projetos" / "node_modules").exists()
    assert (backup / "Pastas" / "gitconfig" / ".gitconfig").exists()

    result = json.loads((backup / "Resultado_Backup.json").read_text(encoding="utf-8"))
    assert result["backup_id"] == "abc123" and result["finished"] is True
    assert result["items"] == [{"gem_id": "projetos", "status": "ok"}, {"gem_id": "gitconfig", "status": "ok"}]

    # Restauração num "perfil novo" (USERPROFILE trocado só para este processo)
    new_profile = tmp_path / "perfil novo"
    new_profile.mkdir()
    env = {**os.environ, "USERPROFILE": str(new_profile)}
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes", env=env)
    assert code == 0, out
    assert (new_profile / "Projetos & 100%" / "sub" / "arquivo.txt").read_text(encoding="utf-8") == "conteúdo"
    assert (new_profile / ".gitconfig").read_text(encoding="utf-8") == "[user]\n"


def test_backup_script_records_failures(tmp_path):
    src = tmp_path / "origem"
    src.mkdir()
    (src / "livre.txt").write_text("a", encoding="utf-8")
    locked = src / "preso.txt"
    locked.write_text("b", encoding="utf-8")
    backup = _prepare_backup_dir(tmp_path, {"backup_id": "abc123", "gems": [
        {"gem_id": "presa", "path": str(src), "kind": "dir", "relative": "origem"},
        {"gem_id": "sumiu", "path": str(tmp_path / "nao existe"), "kind": "dir", "relative": "nao existe"},
    ]})

    # Abre o arquivo sem compartilhamento, como um programa em uso faria
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(str(locked), 0x80000000, 0, None, 3, 0, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        code, out = _run_ps(backup / "backup.ps1", "-NoElevate", "-Yes")
    finally:
        kernel32.CloseHandle(handle)

    assert code == 1, out
    assert (backup / "Pastas" / "presa" / "livre.txt").exists()  # cópia parcial: a pasta existe
    result = json.loads((backup / "Resultado_Backup.json").read_text(encoding="utf-8"))
    assert result["finished"] is True
    assert result["items"] == [{"gem_id": "presa", "status": "failed"}, {"gem_id": "sumiu", "status": "source_missing"}]


def test_restore_script_opens_python_vault(tmp_path):
    backup = _prepare_backup_dir(tmp_path, {"gems": []})
    vault.save(str(backup / "Segredos.enc"),
               {"windows_key": "CHAVE-TESTE", "wifi_passwords": [{"ssid": "Rede", "profile_xml": "<x/>"}]},
               "senha-ção-123")
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes", "-DryRun", "-Password", "senha-ção-123")
    assert code == 0, out
    assert "CHAVE-TESTE" in out and "1 rede(s) Wi-Fi seriam restaurada(s)" in out

    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes", "-DryRun", "-Password", "errada-123")
    assert "CHAVE-TESTE" not in out and "Senha incorreta" in out
