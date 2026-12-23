"""Backup em segundo plano pela API: andamento, pausa, HD que some e volta, e o selo no fim."""
import json
import os
import threading
import time

import pytest

from conftest import FAKE_SCAN, TOKEN
from test_agents import SECRET, _write

import backup_job
import copier
import main

SERIAL = "1234ABCD"


class Drive:
    """HD externo falso: uma pasta que pode ser desconectada e voltar com outra letra."""

    def __init__(self, folder):
        self.folder, self.letter, self.volume, self.plugged = folder, "E", SERIAL, True

    def list(self):
        if not self.plugged:
            return []
        return [{"id": f"{self.letter}:\\", "volume": self.volume, "label": "HD", "removable": True,
                 "path": str(self.folder / "RescueFormat_Backup"), "free": 10**12, "used": 0, "max_file": None,
                 "windows_disk": False}]

    def unplug(self):
        self.plugged = False
        self.folder = self.folder.rename(self.folder.with_name("gaveta"))

    def plug(self, letter="E"):
        self.folder = self.folder.rename(self.folder.with_name(f"hd {letter}"))
        self.letter, self.plugged = letter, True


@pytest.fixture
def drive(tmp_path, monkeypatch):
    (tmp_path / "hd").mkdir()
    fake = Drive(tmp_path / "hd")
    monkeypatch.setattr(main, "list_drives", fake.list)
    monkeypatch.setattr(backup_job, "RECONNECT_SECONDS", .02)
    return fake


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "perfil" / "Documentos"
    for i in range(8):
        _write(folder / f"{i}.txt", f"conteúdo {i}")
    return folder


@pytest.fixture
def ready(client, drive, source, monkeypatch):
    """Varredura feita e pacote gerado no HD."""
    scan = {**FAKE_SCAN, "gems": [{"gem_id": "pasta_documents", "path": str(source), "kind": "dir",
                                   "relative": "Documentos", "optional": False, "size": 100}]}
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: json.loads(json.dumps(scan)))
    client.post("/api/scan", json={}, headers=TOKEN)
    _export(client)
    return client


def _export(client):
    response = client.post("/api/export", json={"destination": "E:\\"}, headers=TOKEN)
    assert response.status_code == 200, response.text


def _post(client, action, **body):
    return client.post(f"/api/backup/{action}", json=body, headers=TOKEN)


def _start(client, **body):
    return _post(client, "start", destination="E:\\", **body)


def _wait(client, *statuses, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get("/api/backup/status", headers=TOKEN).json()
        if state["status"] in statuses:
            return state
        time.sleep(.01)
    raise AssertionError(f"esperava {statuses}, ficou em {state['status']}: {state['error']}")


def _verify(client, destination="E:\\"):
    return client.get("/api/backup/verify", params={"destination": destination}, headers=TOKEN).json()


@pytest.fixture
def slow(monkeypatch):
    """Freia a cópia: cada arquivo só passa quando o teste deixa."""
    real, state = copier.copy_file, {"allowed": 0, "done": 0, "before": lambda: None}

    def copy_file(source, target, on_chunk=None):
        while state["done"] >= state["allowed"]:
            on_chunk(0)  # é aqui que a pausa e a parada valem
            time.sleep(.005)
        state["before"]()
        real(source, target, on_chunk)
        state["done"] += 1

    monkeypatch.setattr(copier, "copy_file", copy_file)
    return state


def _unplug_after(state, drive, copied):
    """Tira o HD uma vez, no meio da cópia do arquivo seguinte aos `copied` primeiros."""
    def before():
        if state["done"] == copied:
            state["before"] = lambda: None
            drive.unplug()

    state.update(allowed=100, before=before)


def _reach(state, copied):
    deadline = time.monotonic() + 10
    while state["done"] < copied:
        assert time.monotonic() < deadline
        time.sleep(.005)


# --- Caminho normal -----------------------------------------------------------------

def test_button_copies_and_the_seal_appears(ready, drive):
    before = _verify(ready)
    assert before["ready"] is False and before["can_copy"] is True
    assert _start(ready).json() == {"status": "started"}
    state = _wait(ready, "done", "error")
    assert state["status"] == "done" and state["copied_files"] == 8
    assert state["done_bytes"] == state["total_bytes"] > 0
    assert state["items"][0]["status"] == "ok" and state["items"][0]["errors"] == []
    after = _verify(ready)
    assert after["ready"] is True and after["copied_gems"] == after["expected_gems"] == 1

    # De novo: nada mudou, nada é copiado
    _start(ready)
    assert _wait(ready, "done")["copied_files"] == 0


def test_open_programs_are_listed_before_starting(ready, monkeypatch):
    monkeypatch.setattr(backup_job, "running_processes", lambda: {"msedge.exe", "explorer.exe"})
    assert _start(ready).json() == {"status": "apps_open", "apps": ["Microsoft Edge"]}
    assert ready.get("/api/backup/status", headers=TOKEN).json()["status"] == "idle"
    assert _start(ready, ignore_open_apps=True).json() == {"status": "started"}
    _wait(ready, "done")


# --- Pausa, parada e desconexão -------------------------------------------------------

def test_pause_and_resume(ready, slow):
    slow["allowed"] = 3
    _start(ready)
    _reach(slow, 3)
    assert _post(ready, "pause").json()["status"] == "paused"
    slow["allowed"] = 8
    time.sleep(.1)
    assert slow["done"] == 3
    paused = _verify(ready)
    assert paused["ready"] is False and paused["copy_complete"] is False
    _post(ready, "resume")
    assert _wait(ready, "done")["copied_files"] == 8 and _verify(ready)["ready"] is True


def test_stopped_backup_never_counts_as_complete(ready, slow):
    slow["allowed"] = 3
    _start(ready)
    _reach(slow, 3)
    _post(ready, "stop")
    _wait(ready, "stopped")
    assert _verify(ready)["ready"] is False

    slow["allowed"] = 100
    _start(ready)
    assert _wait(ready, "done")["copied_files"] == 5  # os 3 primeiros já estavam lá
    assert _verify(ready)["ready"] is True


def test_rerun_drops_the_seal_until_it_finishes(ready, slow, source):
    slow["allowed"] = 100
    _start(ready)
    _wait(ready, "done")
    _write(source / "novo.txt", "chegou depois")
    slow["allowed"] = slow["done"]
    _start(ready)
    time.sleep(.1)
    assert _verify(ready)["ready"] is False
    slow["allowed"] = 100
    _wait(ready, "done")
    assert _verify(ready)["ready"] is True


def test_drive_unplugged_and_plugged_with_another_letter(ready, drive, slow, source):
    _unplug_after(slow, drive, 4)
    _start(ready)
    state = _wait(ready, "disconnected")
    assert state["copied_files"] == 4

    # Outro HD com a mesma letra não serve
    impostor = drive.folder.with_name("outro hd") / "RescueFormat_Backup"
    impostor.mkdir(parents=True)
    drive.plugged, drive.volume, folder, drive.folder = True, "FFFF0000", drive.folder, impostor.parent
    time.sleep(.1)
    assert _wait(ready, "disconnected") and drive.list()[0]["volume"] == "FFFF0000"
    assert list(impostor.iterdir()) == []

    drive.volume, drive.folder = SERIAL, folder
    drive.plug("F")
    state = _wait(ready, "done", "error")
    assert state["status"] == "done" and state["destination"] == "F:\\" and state["copied_files"] == 8
    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    assert {p.name: p.read_text(encoding="utf-8") for p in copies.iterdir()} \
        == {p.name: p.read_text(encoding="utf-8") for p in source.iterdir()}
    assert _verify(ready, "F:\\")["ready"] is True


def test_continues_after_closing_the_app(ready, drive, slow, monkeypatch):
    _unplug_after(slow, drive, 4)
    _start(ready)
    _wait(ready, "disconnected")
    _post(ready, "stop")
    _wait(ready, "stopped")

    # O HD perdeu o conteúdo de um arquivo que ainda estava no cache. Quem lembra dele é o registro no PC
    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    lost = next(copies.iterdir())
    st = lost.stat()
    lost.write_bytes(b"\0" * st.st_size)
    os.utime(lost, ns=(st.st_atime_ns, st.st_mtime_ns))

    monkeypatch.setattr(main, "_backup_job", backup_job.BackupJob())
    monkeypatch.setattr(main, "_last_scan", None)
    drive.plug()
    assert _start(ready).json() == {"status": "started"}
    assert _wait(ready, "done")["copied_files"] == 5  # os 4 que faltavam e o que se perdeu
    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    assert "conteúdo" in (copies / lost.name).read_text(encoding="utf-8")


# --- Segurança ------------------------------------------------------------------------

def test_paths_never_come_from_the_drive(ready, drive, tmp_path):
    """Trocar os caminhos no plano do HD não muda o que é copiado."""
    secret = _write(tmp_path / "alheio" / "segredo.txt", "não pode sair daqui").parent
    plan_path = drive.folder / "RescueFormat_Backup" / main.PLAN_NAME
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["gems"][0]["path"] = str(secret)
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    _start(ready)
    _wait(ready, "done")
    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    assert not (copies / "segredo.txt").exists() and (copies / "0.txt").exists()


def test_package_from_another_pc_is_refused(ready, drive):
    plan_path = drive.folder / "RescueFormat_Backup" / main.PLAN_NAME
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan_path.write_text(json.dumps({**plan, "backup_id": "f" * 32}), encoding="utf-8")
    response = _start(ready)
    assert response.status_code == 409 and "Gere o pacote de novo" in response.json()["detail"]
    assert _verify(ready)["can_copy"] is False


def test_login_unknown_to_an_old_package_is_not_copied(ready, monkeypatch, tmp_path, drive, source):
    """Pacote gerado antes de o app conhecer o login de um agente."""
    monkeypatch.setenv("USERPROFILE", str(source))
    _write(source / ".codex" / "auth.json", SECRET)
    _start(ready)
    _wait(ready, "done")
    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    assert (copies / ".codex").is_dir() and not (copies / ".codex" / "auth.json").exists()


def test_export_is_blocked_during_the_copy(ready, slow):
    _start(ready)
    assert _start(ready).json() == {"status": "running"}
    response = ready.post("/api/export", json={"destination": "E:\\"}, headers=TOKEN)
    assert response.status_code == 409
    slow["allowed"] = 100
    _wait(ready, "done")
    _export(ready)


def test_error_is_shown_and_the_result_stays_incomplete(ready, monkeypatch):
    def full(source, target, on_chunk=None):
        raise OSError(None, "Espaço insuficiente no disco.", source, 112)

    monkeypatch.setattr(copier, "copy_file", full)
    _start(ready)
    state = _wait(ready, "error")
    assert "Não cabe no destino" in state["error"] and _verify(ready)["ready"] is False


@pytest.mark.parametrize("action", ["start", "pause", "resume", "stop"])
def test_routes_require_token(client, action):
    assert client.post(f"/api/backup/{action}", json={}).status_code == 401


def test_start_rejects_unknown_destination(client, drive):
    assert _post(client, "start", destination="C:\\").status_code == 400


def test_known_backups_continue_without_scanning(ready, drive, monkeypatch):
    def known():
        return ready.get("/api/backup/known", headers=TOKEN).json()["backups"]

    assert [(b["destination"], b["finished"], b["last_finished"]) for b in known()] == [("E:\\", False, None)]
    assert "gems" not in known()[0]  # a tela não precisa dos caminhos
    _start(ready)
    _wait(ready, "done")
    assert known()[0]["finished"] is True

    monkeypatch.setattr(main, "_last_scan", None)  # o app foi aberto de novo
    _start(ready)
    _wait(ready, "done")
    drive.unplug()
    assert known() == []
    drive.plug("F")
    assert known()[0]["destination"] == "F:\\"
    # Um pacote gerado por outro PC no mesmo HD não aparece
    (drive.folder / "RescueFormat_Backup" / backup_job.PLAN_NAME).write_text('{"backup_id": "outro"}')
    assert known() == []


# --- Backup automático ----------------------------------------------------------------

def _known(client):
    return client.get("/api/backup/known", headers=TOKEN).json()["backups"]


def _offered(client):
    return [b["destination"] for b in _known(client) if b["offer"]]


def test_auto_backup_only_offers_when_the_drive_is_connected(ready, drive, monkeypatch):
    monkeypatch.setattr(backup_job, "running_processes", lambda: {"chrome.exe"})
    assert _offered(ready) == [] and _known(ready)[0]["auto"] is False
    assert _post(ready, "auto", destination="E:\\", enabled=True).status_code == 200
    assert _known(ready)[0]["auto"] is True and _offered(ready) == []  # já estava conectado

    drive.unplug()
    assert _known(ready) == []
    drive.plug("F")
    assert _offered(ready) == ["F:\\"] and _known(ready)[0]["apps"] == ["Google Chrome"]
    assert ready.get("/api/backup/status", headers=TOKEN).json()["status"] == "idle"  # oferecer não copia nada

    assert _post(ready, "auto/dismiss", destination="F:\\").status_code == 200
    assert _offered(ready) == []  # "Agora não" vale até reconectar
    drive.unplug()
    _known(ready)
    drive.plug()
    assert _offered(ready) == ["E:\\"]

    _export(ready)  # um pacote novo mantém a escolha
    assert _known(ready)[0]["auto"] is True
    _post(ready, "auto", destination="E:\\", enabled=False)
    drive.unplug()
    _known(ready)
    drive.plug()
    assert _offered(ready) == []


def test_auto_backup_does_not_repeat_after_the_copy(ready, drive, slow):
    _post(ready, "auto", destination="E:\\", enabled=True)
    drive.unplug()
    _known(ready)
    drive.plug()
    assert _offered(ready) == ["E:\\"]
    _unplug_after(slow, drive, copied=3)
    _start(ready)
    _wait(ready, "disconnected")
    assert _known(ready) == []
    drive.plug()  # voltar no meio da cópia não é uma conexão nova
    _wait(ready, "done")
    assert _offered(ready) == []


def test_auto_backup_needs_a_drive_with_a_package(ready, drive, client):
    assert _post(ready, "auto", destination="project", enabled=True).status_code == 400
    drive.volume = "OUTRO"  # outro HD com a mesma letra
    assert _post(ready, "auto", destination="E:\\", enabled=True).status_code == 409
    assert client.post("/api/backup/auto", json={"destination": "E:\\", "enabled": True}).status_code == 401


def test_copy_waits_for_the_package_being_written(ready, drive, monkeypatch):
    """A contagem do automático pode acabar enquanto a pessoa gera outro pacote."""
    writing, release = threading.Event(), threading.Event()

    def slow_scripts(folder, real=main._copy_scripts):
        writing.set()
        release.wait(10)
        real(folder)

    monkeypatch.setattr(main, "_copy_scripts", slow_scripts)
    export = threading.Thread(target=_export, args=(ready,))
    export.start()
    assert writing.wait(10)
    start = threading.Thread(target=_start, args=(ready,))
    start.start()
    time.sleep(.1)
    assert not main._backup_job.active
    release.set()
    export.join(10)
    start.join(10)
    _wait(ready, "done")
    plan = json.loads((drive.folder / "RescueFormat_Backup" / backup_job.PLAN_NAME).read_text(encoding="utf-8"))
    result = json.loads((drive.folder / "RescueFormat_Backup" / "Resultado_Backup.json").read_text(encoding="utf-8"))
    assert result["backup_id"] == plan["backup_id"] and _verify(ready)["ready"] is True
