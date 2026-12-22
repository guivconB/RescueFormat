"""Testes do Modo Limpeza (fase somente leitura)."""
import os
import subprocess
import time

import pytest

import cleaner
import main

from conftest import TOKEN


def _write(path, size):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)


def _junction(link, target):
    """Junction não precisa de administrador (symlink precisa)."""
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if result.returncode != 0:
        pytest.skip("não foi possível criar junction neste ambiente")


# --- Catálogo -------------------------------------------------------------------

def test_catalog_uses_only_environment_variables():
    for entry in cleaner.CATALOG:
        for path in entry["paths"]:
            assert path.startswith("%"), f"{entry['id']} usa caminho fixo: {path}"
            assert "Users\\" not in path


def test_catalog_ids_are_unique():
    ids = [e["id"] for e in cleaner.CATALOG]
    assert len(ids) == len(set(ids))


def test_expand_paths_resolves_browser_profiles(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    base = tmp_path / "Microsoft" / "Edge" / "User Data"
    (base / "Default" / "Cache").mkdir(parents=True)
    (base / "Profile 1" / "Cache").mkdir(parents=True)
    (base / "Profile [2]" / "Code Cache").mkdir(parents=True)  # colchete no nome não vira curinga
    found = cleaner.expand_paths([r"%LOCALAPPDATA%\Microsoft\Edge\User Data\*\Cache",
                                  r"%LOCALAPPDATA%\Microsoft\Edge\User Data\*\Code Cache"])
    assert sorted(os.path.relpath(p, base) for p in found) == sorted(
        [r"Default\Cache", r"Profile 1\Cache", r"Profile [2]\Code Cache"])


def test_expand_paths_skips_missing_variable_and_folder(tmp_path):
    assert cleaner.expand_paths([r"%VARIAVEL_QUE_NAO_EXISTE%\x", str(tmp_path / "nao-existe")]) == []


def test_measure_catalog_sizes_and_skips_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    _write(str(tmp_path / "AMD" / "DxcCache" / "a.bin"), 3000)
    _write(str(tmp_path / "AMD" / "DxCache" / "sub" / "b.bin"), 1000)
    (tmp_path / "CrashDumps").mkdir()  # pasta vazia não aparece
    catalog = [e for e in cleaner.CATALOG if e["id"] in ("amd_shaders", "crash_dumps")]
    items = cleaner.measure_catalog(catalog)
    assert [i["id"] for i in items] == ["amd_shaders"]
    assert items[0]["size"] == 4000 and items[0]["files"] == 2 and items[0]["risk"] == "safe"


def test_measure_catalog_flags_browser_open(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    _write(str(tmp_path / "Microsoft" / "Edge" / "User Data" / "Default" / "Cache" / "f"), 10)
    catalog = [e for e in cleaner.CATALOG if e["id"] == "edge_cache"]
    item = cleaner.measure_catalog(catalog, processes={"msedge.exe"})[0]
    assert item["close_first"] == "msedge.exe" and item["running"] is True


# --- Tamanho sem seguir links ---------------------------------------------------

def test_dir_size_does_not_follow_junctions(tmp_path):
    outside = tmp_path / "Documentos"
    _write(str(outside / "importante.docx"), 5000)
    cache = tmp_path / "cache"
    _write(str(cache / "lixo.tmp"), 100)
    _junction(cache / "atalho", outside)
    assert cleaner.dir_size(str(cache)) == (100, 1)


# --- Descobertas ----------------------------------------------------------------

def test_android_images_one_item_per_image(tmp_path):
    _write(str(tmp_path / "system-images" / "android-34" / "google_apis" / "x86_64" / "system.img"), 700)
    _write(str(tmp_path / "system-images" / "android-37.0" / "google_apis_playstore" / "x86_64" / "system.img"), 900)
    items = cleaner.find_android_images(str(tmp_path))
    assert {i["details"]["api"] for i in items} == {"android-34", "android-37.0"}
    assert all(i["risk"] == "review" and i["action"] == "trash" for i in items)
    assert all(str(tmp_path) not in i["id"] for i in items)  # o ID não expõe o caminho


def test_downloads_installers_only_top_level_and_case_insensitive(tmp_path):
    _write(str(tmp_path / "Setup.EXE"), 300)
    _write(str(tmp_path / "jogo.zip"), 200)
    _write(str(tmp_path / "foto.jpg"), 999)
    _write(str(tmp_path / "Pasta" / "outro.msi"), 50)
    item = cleaner.find_downloads_installers(str(tmp_path))
    assert item["size"] == 500 and item["files"] == 2
    assert [f["name"] for f in item["details"]["files"]] == ["Setup.EXE", "jogo.zip"]


def test_downloads_installers_counts_only_what_will_be_removed(tmp_path):
    for i in range(5):
        _write(str(tmp_path / f"{i}.exe"), 100 + i)
    item = cleaner.find_downloads_installers(str(tmp_path), limit=3)
    assert len(item["paths"]) == item["files"] == 3
    assert item["size"] == 104 + 103 + 102 and item["details"]["more"] == 2


def test_downloads_without_installers_returns_none(tmp_path):
    _write(str(tmp_path / "foto.jpg"), 10)
    assert cleaner.find_downloads_installers(str(tmp_path)) is None


def test_stale_node_modules_only_old_projects(tmp_path):
    now = time.time()
    old_age = now - 200 * 86400
    for name, age in (("antigo", old_age), ("atual", now - 5 * 86400)):
        project = tmp_path / "Documents" / name
        _write(str(project / "node_modules" / "lib" / "index.js"), 400)
        _write(str(project / "package.json"), 10)
        os.utime(project / "package.json", (age, age))
        os.utime(project / "node_modules", (age, age))
    _write(str(tmp_path / "AppData" / "x" / "node_modules" / "a.js"), 400)  # AppData fica de fora
    items = cleaner.find_stale_node_modules(str(tmp_path), now=now)
    assert [i["details"]["project"] for i in items] == ["antigo"]
    assert items[0]["details"]["age_days"] >= 199 and items[0]["size"] == 400


# --- Steam ----------------------------------------------------------------------

LIBRARYFOLDERS = r'''
"libraryfolders"
{
    "0"
    {
        "path"      "C:\\Program Files (x86)\\Steam"
        "apps" { "1422450" "39000000000" }
    }
    "1"
    {
        "path"      "D:\\SteamLibrary"
    }
}
'''

MANIFEST = '''
"AppState"
{
    "appid"     "1422450"
    "name"      "Deadlock"
    "installdir"    "Deadlock"
    "SizeOnDisk"    "38990000000"
}
'''


def test_parse_vdf_libraryfolders():
    data = cleaner.parse_vdf(LIBRARYFOLDERS)["libraryfolders"]
    assert data["0"]["path"] == r"C:\Program Files (x86)\Steam"
    assert data["1"]["path"] == r"D:\SteamLibrary"
    assert data["0"]["apps"]["1422450"] == "39000000000"


def test_parse_vdf_appmanifest():
    state = cleaner.parse_vdf(MANIFEST)["AppState"]
    assert state["name"] == "Deadlock" and int(state["SizeOnDisk"]) == 38990000000


def test_steam_move_items_only_when_other_library_exists():
    game = {"appid": "1", "name": "Jogo", "size": 40 * cleaner.GB, "library": r"C:\Steam", "drive": "C:",
            "system_drive": True}
    small = {**game, "appid": "2", "size": 100}
    only_c = {"libraries": [{"path": r"C:\Steam", "system_drive": True}], "games": [game]}
    assert cleaner.steam_move_items(only_c) == []
    with_d = {"libraries": [{"path": r"C:\Steam", "system_drive": True},
                            {"path": r"D:\SteamLibrary", "system_drive": False}], "games": [game, small]}
    items = cleaner.steam_move_items(with_d)
    assert [i["id"] for i in items] == ["steam_game:1"]
    assert items[0]["risk"] == "move" and items[0]["details"]["targets"] == [r"D:\SteamLibrary"]


# --- Saúde do sistema -----------------------------------------------------------

def test_summarize_volumes_thresholds(monkeypatch):
    monkeypatch.setenv("SystemDrive", "C:")
    volumes = cleaner.summarize_volumes([
        {"DriveLetter": "C", "Size": 1000, "SizeRemaining": 80},
        {"DriveLetter": "D", "Size": 1000, "SizeRemaining": 120},
        {"DriveLetter": "E", "Size": 1000, "SizeRemaining": 500},
        {"DriveLetter": "", "Size": 100, "SizeRemaining": 1},  # partição sem letra fica de fora
    ])
    assert [(v["drive"], v["status"]) for v in volumes] == [("C:", "critical"), ("D:", "warning"), ("E:", "ok")]
    assert volumes[0]["system"] is True


@pytest.mark.parametrize("command,expected", [
    (r'"C:\Program Files\App\app.exe" --background', r"C:\Program Files\App\app.exe"),
    (r"C:\Riot Games\Riot Client\RiotClientServices.exe --launch-background-mode",
     r"C:\Riot Games\Riot Client\RiotClientServices.exe"),
    ("", None),
    ("161924ea-b2be-4984-adb9-9463804a1c34", "161924ea-b2be-4984-adb9-9463804a1c34"),
])
def test_startup_executable(command, expected):
    assert cleaner.startup_executable(command) == expected


def test_startup_command_status(tmp_path):
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"")
    assert cleaner.startup_command_status(f'"{exe}" --hidden') == "ok"
    assert cleaner.startup_command_status(f'"{tmp_path}\\sumiu.exe" --hidden') == "missing"
    assert cleaner.startup_command_status("") == "empty"
    assert cleaner.startup_command_status("161924ea-b2be-4984-adb9-9463804a1c34") == "missing"
    assert cleaner.startup_command_status("cmd /c echo oi") == "ok"  # programa do PATH


@pytest.mark.parametrize("raw,enabled", [(None, True), (b"\x02" + b"\0" * 11, True), (b"\x06" + b"\0" * 11, True),
                                         (b"\x03" + b"\0" * 11, False), (b"\x07" + b"\0" * 11, False)])
def test_startup_enabled(raw, enabled):
    assert cleaner.startup_enabled(raw) is enabled


def test_summarize_services_filters_windows_and_suggests_manual():
    services = cleaner.summarize_services([
        {"Name": "MySQL80", "DisplayName": "MySQL80", "PathName": r'"C:\Program Files\MySQL\bin\mysqld.exe"'},
        {"Name": "Spooler", "DisplayName": "Spooler", "PathName": r"C:\Windows\System32\spoolsv.exe"},
        {"Name": "WinDefend", "DisplayName": "Defender", "PathName": r'"C:\ProgramData\Microsoft\Defender\x.exe"'},
        {"Name": "SteamClient", "DisplayName": "Steam", "PathName": r'"C:\Program Files\Steam\steam.exe"'},
    ])
    assert [(s["name"], s["suggest_manual"]) for s in services] == [("MySQL80", True), ("SteamClient", False)]


def test_summarize_events_marks_known_and_sorts():
    events = cleaner.summarize_events([
        {"provider": "BTHUSB", "id": 5, "Count": 252, "message": "O driver\nBluetooth"},
        {"provider": "Microsoft-Windows-Kernel-Power", "id": 41, "Count": 2, "message": "Reiniciado"},
        {"provider": "Outro", "id": 1, "Count": 9, "message": "x" * 500},
    ])
    assert [e["count"] for e in events] == [252, 9, 2]
    assert events[0]["known"] == "bluetooth_driver" and events[0]["message"] == "O driver Bluetooth"
    assert events[2]["known"] == "unexpected_shutdown"
    assert events[1]["known"] is None and len(events[1]["message"]) == 240


# --- API ------------------------------------------------------------------------

FAKE_CLEANUP = {"items": [{"id": "user_temp", "risk": "safe", "size": 10}], "totals": {"safe": 10},
                "system_health": {}}


def test_cleanup_scan_requires_token(client):
    assert client.post("/api/cleanup/scan").status_code == 401


def test_cleanup_scan_stores_result(client, monkeypatch):
    monkeypatch.setattr(main, "_last_cleanup", None)
    monkeypatch.setattr(cleaner, "cleanup_scan", lambda: FAKE_CLEANUP)
    r = client.post("/api/cleanup/scan", headers=TOKEN)
    assert r.status_code == 200 and r.json()["data"]["totals"]["safe"] == 10
    assert main._last_cleanup is FAKE_CLEANUP
