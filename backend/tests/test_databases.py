"""Testes da detecção de bancos de dados e do WSL, que o backup não copia. Nunca lê os bancos reais do PC."""
import json
import os

import pytest

from conftest import FAKE_SCAN, TOKEN, export_file

import databases
import main
import offline_guide
import scanner


def _write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """ProgramData, Program Files e AppData falsos, sem nenhum serviço de banco nem WSL."""
    for var in ("ProgramData", "ProgramFiles", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path / var))
    monkeypatch.setenv("SystemDrive", os.path.splitdrive(str(tmp_path))[0])
    monkeypatch.setattr(databases, "_service_commands", lambda: [])
    monkeypatch.setattr(databases, "_wsl_distros", lambda: [])
    return tmp_path


def _services(monkeypatch, *commands):
    monkeypatch.setattr(databases, "_service_commands", lambda: list(commands))


# --- Linha de comando dos serviços --------------------------------------------

def test_mysql_service_reads_datadir_from_ini(pc):
    data = pc / "dados do mysql"
    ini = _write(pc / "MySQL Server 8.0" / "my.ini",
                 f"[mysqld]\n# datadir=C:/errado\ndatadir={data.as_posix()}/Data\nport=3306\n")
    command = f'"C:\\Program Files\\MySQL\\bin\\mysqld.exe" --defaults-file="{ini}" MySQL80'
    assert databases.service_data_dir(command) == ("mysql", str(data / "Data"))


def test_ini_with_legacy_encoding(pc):
    ini = pc / "my.ini"
    ini.write_bytes("[mysqld]\r\ndatadir=\"C:/Usuários/dados\"\r\n".encode("cp1252"))
    engine, path = databases.service_data_dir(f'"C:\\mysqld.exe" --defaults-file="{ini}"')
    assert engine == "mysql" and path.endswith("dados") and '"' not in path


def test_mariadb_is_told_apart_from_mysql(pc):
    ini = _write(pc / "my.ini", "[mysqld]\ndatadir=C:/Program Files/MariaDB 11.4/data\n")
    command = f'"C:\\Program Files\\MariaDB 11.4\\bin\\mysqld.exe" "--defaults-file={ini}" "MariaDB"'
    assert databases.service_data_dir(command) == ("mariadb", r"C:\Program Files\MariaDB 11.4\data")


@pytest.mark.parametrize("quote", ['"', ""])
def test_mongodb_service_reads_config(pc, quote):
    cfg = _write(pc / "mongod.cfg", "storage:\n  dbPath: C:\\dados\\mongo\n  journal:\n    enabled: true\n")
    exe = f"{quote}C:\\Program Files\\MongoDB\\Server\\8.0\\bin\\mongod.exe{quote}"
    assert databases.service_data_dir(f'{exe} --config "{cfg}" --service') == ("mongodb", r"C:\dados\mongo")
    assert databases.service_data_dir(f"{exe} --dbpath=C:\\outro") == ("mongodb", r"C:\outro")


def test_postgresql_service(pc):
    command = (r'"C:\Program Files\PostgreSQL\16\bin\pg_ctl.exe" runservice -N "postgresql-x64-16" '
               r'-D "C:\Program Files\PostgreSQL\16\data" -w')
    assert databases.service_data_dir(command) == ("postgresql", r"C:\Program Files\PostgreSQL\16\data")


@pytest.mark.parametrize("command", [
    "", r"C:\Windows\system32\svchost.exe -k netsvcs", r'"C:\bin\mongod.exe" --config "C:\nao\existe.cfg"',
    r'"C:\bin\mysqld.exe" MySQL', r'"C:\bin\mongod.exe" --dbpath relativo\data', r'"C:\bin\pg_ctl.exe" -D'])
def test_ignores_other_services_and_incomplete_commands(command):
    assert databases.service_data_dir(command) is None


# --- Pastas de dados ----------------------------------------------------------

def test_finds_active_and_leftover_versions(pc, monkeypatch):
    server = pc / "ProgramFiles" / "MongoDB" / "Server"
    for version in ("8.3", "9.0"):
        _write(server / version / "data" / "WiredTiger")
    _write(pc / "ProgramData" / "MySQL" / "MySQL Server 8.0" / "Data" / "ibdata1")
    _write(pc / "LOCALAPPDATA" / "Docker" / "wsl" / "disk" / "docker_data.vhdx")
    (pc / "ProgramFiles" / "PostgreSQL" / "16" / "data").mkdir(parents=True)  # vazia: nada a avisar
    _services(monkeypatch, f'"C:\\mongod.exe" --dbpath "{server / "9.0" / "data"}"')

    found = {d["name"]: d["in_use"] for d in databases.find_databases()}
    assert found == {"MongoDB 9.0": True, "MongoDB 8.3": False, "MySQL 8.0": False,
                     "Docker (contêineres e volumes)": None}


def test_ignores_data_on_another_drive(pc, monkeypatch):
    data = _write(pc / "mongo" / "WiredTiger").parent
    _services(monkeypatch, f'"C:\\mongod.exe" --dbpath "{data}"')
    assert len(databases.find_databases()) == 1
    assert databases.find_databases("Q:") == []  # a formatação do disco do Windows não apaga


def test_protected_folder_is_still_listed(pc, monkeypatch):
    data = _write(pc / "ProgramData" / "MySQL" / "MySQL Server 8.0" / "Data" / "ibdata1").parent
    real = os.scandir

    def denied(path="."):
        if os.path.normcase(str(path)) == os.path.normcase(str(data)):
            raise PermissionError(5, "Acesso negado")
        return real(path)

    monkeypatch.setattr(os, "scandir", denied)
    items = scanner.database_items([])
    assert [(i["name"], i["size"]) for i in items] == [("MySQL 8.0", 0)]


def test_items_skip_what_is_already_listed(pc, monkeypatch):
    data = _write(pc / "xampp" / "mysql" / "data" / "ibdata1").parent
    _services(monkeypatch, f'"C:\\mysqld.exe" --datadir="{data}"')
    item = scanner.database_items([])[0]
    assert item["group"] == "database" and item["engine"] == "mysql" and item["in_use"] is True
    assert item["relative"] is None and item["size"] == 1
    assert scanner.database_items([{"path": str(pc / "xampp")}]) == []


# --- WSL ----------------------------------------------------------------------

def test_wsl_distros_are_listed_except_docker(pc, monkeypatch):
    ubuntu = _write(pc / "LOCALAPPDATA" / "Packages" / "Ubuntu" / "LocalState" / "ext4.vhdx").parent
    docker = _write(pc / "LOCALAPPDATA" / "Docker" / "wsl" / "main" / "ext4.vhdx").parent
    monkeypatch.setattr(databases, "_wsl_distros", lambda: [
        ("Ubuntu", "\\\\?\\" + str(ubuntu)), ("docker-desktop", str(docker)),
        ("Removida", str(pc / "não existe")), ("Outro disco", r"Q:\wsl")])
    item, = scanner.database_items([])
    assert item["name"] == "Ubuntu (WSL)" and item["distro"] == "Ubuntu" and item["engine"] == "wsl"
    assert item["path"] == str(ubuntu) and item["size"] == 1 and item["group"] == "database"


# --- Exportação, verificação e guia -------------------------------------------

DATABASE = {"gem_id": "extra_db", "name": "MySQL 8.0", "path": r"C:\ProgramData\MySQL\MySQL Server 8.0\Data",
            "kind": "dir", "relative": None, "size": 0, "group": "database", "engine": "mysql", "in_use": True}


@pytest.fixture
def scanned(client, monkeypatch):
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: json.loads(
        json.dumps({**FAKE_SCAN, "uncovered": [DATABASE]})))
    client.post("/api/scan", json={}, headers=TOKEN)
    return client


def test_database_cannot_be_copied(scanned):
    r = scanned.post("/api/export", json={"included_extras": ["extra_db"]}, headers=TOKEN)
    assert r.status_code == 400


def test_database_reaches_plan_verification_and_guide(scanned):
    assert scanned.post("/api/export", json={}, headers=TOKEN).status_code == 200
    with open(export_file(main.PLAN_NAME), encoding="utf-8") as f:
        plan = json.load(f)
    assert plan["not_included"] == [{"name": "MySQL 8.0", "path": DATABASE["path"], "size": 0,
                                     "group": "database", "engine": "mysql"}]
    assert scanned.get("/api/backup/verify?destination=project", headers=TOKEN).json()["databases"] == ["MySQL 8.0"]

    guide = offline_guide._sanitize_plan(plan)
    assert "Data Import" in guide["not_included"][0]["reason"]
    assert guide["checklist"][0]["title"] == "Bancos de dados" and "MySQL 8.0" in guide["checklist"][0]["text"]


@pytest.mark.parametrize("engines, title", [
    (["mysql"], "Bancos de dados"), (["wsl"], "Linux (WSL)"), (["wsl", "mysql"], "Bancos de dados e Linux (WSL)")])
def test_checklist_title_follows_what_was_found(engines, title):
    plan = {"not_included": [{"name": e, "group": "database", "engine": e} for e in engines]}
    guide = offline_guide._sanitize_plan(plan)
    assert guide["checklist"][0]["title"] == title
    if "wsl" in engines:
        assert "wsl --import NOME" in guide["not_included"][0]["reason"]


def test_checklist_without_databases_is_unchanged():
    assert offline_guide._sanitize_plan(FAKE_SCAN)["checklist"] == offline_guide.BEFORE_FORMAT_CHECKLIST


def test_every_engine_has_name_and_import_steps():
    engines = {engine for engine, _, _ in databases.DEFAULT_LOCATIONS} | set(databases._SERVICE_ENGINES.values())
    engines.add("wsl")
    assert engines == set(databases.ENGINE_NAMES) == set(offline_guide.DATABASE_IMPORT)
