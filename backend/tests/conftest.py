import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Antes de importar o app: token fixo e arquivo de token fora do projeto.
os.environ["RESCUEFORMAT_TOKEN"] = "test-token"
import security  # noqa: E402

security.TOKEN_FILE = os.path.join(tempfile.mkdtemp(), "token")

import backup_job  # noqa: E402
import main  # noqa: E402
import scanner  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

TOKEN = {"X-RescueFormat-Token": "test-token"}

FAKE_SCAN = {
    "junk": [],
    "gems": [
        {"path": r"C:\Users\teste\Projetos & Cia\100% pronto", "gem_id": "pasta_documents", "kind": "dir",
         "relative": r"Projetos & Cia\100% pronto", "optional": False, "size": 1000},
        {"path": r"C:\Users\teste\AppData\Local\Android", "gem_id": "android_sdk", "kind": "dir",
         "relative": r"AppData\Local\Android", "optional": True, "size": 5000},
    ],
    "large_files": [],
    "installed_apps": ["Evil App & calc.exe", "100% Legit", "Programa Manual"],
    "apps": {
        "auto": [{"name": "Evil App & calc.exe", "id": "Evil.App", "source": "winget"},
                 {"name": "100% Legit", "id": "Legit.App", "source": "winget"}],
        "manual": ["Programa Manual"],
    },
    "windows_key": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
    "windows_license": {"edition": "Windows", "channel": "OEM:DM", "activated": True, "key_source": "firmware"},
    "wifi_passwords": [{"ssid": "CasaWifi", "password": "segredo123", "profile_xml": "<x/>"}],
    "disk_health": {"status": "ok", "message": ""},
    "files_by_category": {},
}


def fake_winget_export(path, excluded_ids=()):
    packages = [{"PackageIdentifier": i} for i in ("Evil.App", "Legit.App") if i not in set(excluded_ids)]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"Sources": [{"Packages": packages}]}, f)
    return len(packages)


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Nenhum teste lê os favoritos reais de quem está rodando
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setattr(main, "DEFAULT_EXPORT_DIR", str(tmp_path / "export"))
    monkeypatch.setattr(main, "DRIVERS_RESERVE", 0)
    monkeypatch.setattr(main, "list_drives", lambda: [])
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: json.loads(json.dumps(FAKE_SCAN)))
    monkeypatch.setattr(scanner, "winget_export", fake_winget_export)
    monkeypatch.setattr(main, "_last_scan", None)
    monkeypatch.setattr(main, "_last_cleanup", None)
    monkeypatch.setattr(main, "_loaded_dir", None)
    monkeypatch.setattr(main, "_scan_job", main._ScanJob())
    monkeypatch.setattr(main, "_cleanup_job", main._ScanJob())
    monkeypatch.setattr(main, "_backup_job", backup_job.BackupJob())
    monkeypatch.setattr(main, "_offers", backup_job.AutoOffers())
    monkeypatch.setattr(backup_job, "running_processes", set)
    return TestClient(main.app, base_url="http://127.0.0.1")


def export_file(name):
    return os.path.join(main.DEFAULT_EXPORT_DIR, name)
