import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Antes de importar o app: token fixo e arquivo de token fora do projeto.
os.environ["RESCUEFORMAT_TOKEN"] = "test-token"
import security  # noqa: E402

security.TOKEN_FILE = os.path.join(tempfile.mkdtemp(), "token")

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

TOKEN = {"X-RescueFormat-Token": "test-token"}

FAKE_SCAN = {
    "junk": [],
    "gems": [
        {"path": r"C:\Users\teste\Projetos & Cia\100% pronto", "gem_id": "pasta_documents"},
        {"path": 'C:\\Users\\teste\\aspas"maliciosas', "gem_id": "vscode"},
    ],
    "large_files": [],
    "installed_apps": ["Evil App & calc.exe", "100% Legit", "Tool | del C:\\*", 'Aspas" & calc'],
    "windows_key": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
    "wifi_passwords": [{"ssid": "CasaWifi", "password": "segredo123"}],
    "disk_health": {"status": "ok", "message": ""},
    "files_by_category": {},
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "EXPORT_DIR", str(tmp_path))
    monkeypatch.setattr(main, "PLAN_FILE", str(tmp_path / "Format_Master_Plan.json"))
    monkeypatch.setattr(main, "SECRETS_FILE", str(tmp_path / "Segredos.enc"))
    monkeypatch.setattr(main, "fast_scan", lambda path, depth: dict(FAKE_SCAN))
    monkeypatch.setattr(main, "_last_scan", None)
    return TestClient(main.app, base_url="http://127.0.0.1")
