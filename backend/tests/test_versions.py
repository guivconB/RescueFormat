"""Versões anteriores, amostragem do conteúdo e exportação dos drivers."""
import json
import os
import stat
import threading
import time
from collections import namedtuple
from datetime import datetime, timedelta

import pytest

from test_backup_engine import _engine, _gem, _junction, _locked, _result, _write, hd  # noqa: F401 (hd é uma fixture)
from test_backup_job import _post, _start, _verify, _wait, drive, ready, slow, source  # noqa: F401

import backup_engine
import backup_job
import copier
import driver_export
import versions
from backup_engine import DiskFull
from versions import Versions

Usage = namedtuple("Usage", "total used free")


def _kept(root):
    """{caminho sem a data: conteúdo} das versões guardadas."""
    base = root / versions.FOLDER
    return {str(p.relative_to(base)).split(os.sep, 1)[1]: p.read_text(encoding="utf-8")
            for p in base.rglob("*") if p.is_file()}


def _touch_later(path, text, seconds=60):
    """Muda o arquivo e a data, para o teste não depender da velocidade do PC."""
    moment = path.stat().st_mtime + seconds
    _write(path, text)
    os.utime(path, (moment, moment))


def _old_run(root, days, size=10, name="a.txt"):
    folder = root / versions.FOLDER / (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d_%H-%M-%S")
    _write(folder / "projetos" / name, "x" * size)
    return folder


@pytest.fixture
def disk(monkeypatch):
    """Disco falso, com tamanho e espaço livre escolhidos pelo teste."""
    def set_usage(total=10**12, free=10**11):
        monkeypatch.setattr(versions.shutil, "disk_usage", lambda _: Usage(total, total - free, free))

    set_usage()
    return set_usage


# --- Versões --------------------------------------------------------------------------

def test_replaced_files_are_kept_outside_the_restored_folder(tmp_path, hd):  # noqa: F811
    folder = tmp_path / "origem"
    text = _write(folder / "sub" / "texto.txt", "primeira")
    _write(folder / "igual.txt", "não muda")
    locked = _write(folder / "somente leitura.txt", "v1")
    os.chmod(locked, stat.S_IREAD)
    _engine(hd, _gem(folder)).run()
    assert not (hd / versions.FOLDER).exists()

    os.chmod(locked, stat.S_IWRITE)
    _touch_later(text, "segunda")
    _touch_later(locked, "v2")
    result = _engine(hd, _gem(folder)).run()
    assert result["versions"] == 2
    assert _kept(hd) == {r"projetos\sub\texto.txt": "primeira", r"projetos\somente leitura.txt": "v1"}
    assert (hd / "Pastas" / "projetos" / "sub" / "texto.txt").read_text(encoding="utf-8") == "segunda"


def test_file_that_became_a_folder_and_back(tmp_path, hd):  # noqa: F811
    folder = tmp_path / "origem"
    _write(folder / "nota", "era arquivo")
    _engine(hd, _gem(folder)).run()
    (folder / "nota").unlink()
    inner = _write(folder / "nota" / "dentro.txt", "agora é pasta")
    assert _engine(hd, _gem(folder)).run()["items"][0]["status"] == "ok"
    inner.unlink()
    inner.parent.rmdir()
    _write(folder / "nota", "voltou a ser arquivo")
    assert _engine(hd, _gem(folder)).run()["items"][0]["status"] == "ok"
    assert (hd / "Pastas" / "projetos" / "nota").read_text(encoding="utf-8") == "voltou a ser arquivo"
    assert _kept(hd) == {r"projetos\nota": "era arquivo", r"projetos\nota\dentro.txt": "agora é pasta"}


def test_half_file_left_by_the_bat_is_not_a_version(tmp_path, hd):  # noqa: F811
    """O robocopy interrompido deixa o arquivo com o nome e o tamanho certos e o conteúdo errado."""
    folder = tmp_path / "origem"
    old = _write(folder / "antigo.txt", "copiado inteiro antes")
    os.utime(old, (10**9, 10**9))
    _write(folder / "metade.txt", "conteúdo certo")
    os.utime(folder / "metade.txt", (10**9, 10**9))
    copy = hd / "Pastas" / "projetos"
    _write(copy / "antigo.txt", "versão boa")
    os.utime(copy / "antigo.txt", (9 * 10**8, 9 * 10**8))
    (hd / "Resultado_Backup.json").write_text(json.dumps({"backup_id": "x", "finished": False, "items": []}))
    _write(copy / "metade.txt", "conteúdo er\0\0\0")

    # Mesmo se o app também for interrompido antes de chegar ao arquivo
    engine = _engine(hd, _gem(folder))
    engine.control.stop()
    with pytest.raises(backup_engine.Stopped):
        engine.run()
    _engine(hd, _gem(folder)).run()
    assert (copy / "metade.txt").read_text(encoding="utf-8") == "conteúdo certo"
    assert _kept(hd) == {r"projetos\antigo.txt": "versão boa"}
    assert "bat_interrupted" not in _result(hd)


def test_old_versions_expire(hd, disk):  # noqa: F811
    expired, recent = _old_run(hd, 91), _old_run(hd, 89)
    mine = _write(hd / versions.FOLDER / "minhas coisas" / "a.txt")
    Versions(str(hd)).prune()
    assert not expired.exists() and recent.exists() and mine.exists()


def test_limit_is_a_share_of_the_drive_and_drops_the_oldest(hd, disk):  # noqa: F811
    disk(total=1000)  # 10% = 100 bytes
    oldest, middle, newest = (_old_run(hd, days, size=40) for days in (30, 20, 10))
    kept = Versions(str(hd))
    kept.prune()
    assert not oldest.exists() and middle.exists() and newest.exists()

    path = _write(hd / "Pastas" / "projetos" / "novo.txt", "x" * 50)
    assert kept.keep(str(path), "projetos", "novo.txt", 50) is True
    assert not middle.exists() and newest.exists() and not path.exists()
    big = _write(hd / "Pastas" / "projetos" / "grande.txt", "x" * 101)
    assert kept.keep(str(big), "projetos", "grande.txt", 101) is False
    assert big.exists() and newest.exists()  # não apaga nada à toa
    disk(total=10**15)
    assert Versions(str(hd)).limit == versions.MAX_BYTES


def test_versions_give_way_to_the_backup(tmp_path, hd, disk, monkeypatch):  # noqa: F811
    folder = _write(tmp_path / "origem" / "a.txt", "x" * 100).parent
    old = _old_run(hd, 10, size=80)
    monkeypatch.setattr(versions.shutil, "disk_usage",
                        lambda _: Usage(10**6, 0, 50 if old.exists() else 130))
    assert _engine(hd, _gem(folder)).run()["finished"] is True
    assert not old.exists()

    monkeypatch.setattr(versions.shutil, "disk_usage", lambda _: Usage(10**6, 0, 50))
    _write(folder / "b.txt", "x" * 100)
    with pytest.raises(DiskFull):
        _engine(hd, _gem(folder)).run()


def test_drive_that_fills_up_during_the_copy_drops_versions(tmp_path, hd, monkeypatch):  # noqa: F811
    folder = _write(tmp_path / "origem" / "a.txt").parent
    old = _old_run(hd, 10)
    real = copier.copy_file

    def copy_file(origin, target, on_chunk=None):
        if old.exists():
            raise OSError(None, "Espaço insuficiente no disco.", origin, 112)
        real(origin, target, on_chunk)

    monkeypatch.setattr(copier, "copy_file", copy_file)
    assert _engine(hd, _gem(folder)).run()["items"] == [{"gem_id": "projetos", "status": "ok"}]


def test_deleting_versions_never_leaves_the_drive(tmp_path, hd, disk):  # noqa: F811
    outside = _write(tmp_path / "fora" / "importante.txt").parent
    expired = _old_run(hd, 100)
    _junction(expired / "projetos" / "atalho", outside)
    Versions(str(hd)).prune()
    assert not expired.exists() and (outside / "importante.txt").exists()

    (hd / versions.FOLDER).rmdir()
    target = tmp_path / "alheio"
    victim = _write(target / "2001-01-01_00-00-00" / "a.txt")
    _junction(hd / versions.FOLDER, target)
    Versions(str(hd)).prune()
    assert victim.exists() and Versions(str(hd)).limit == 0


# --- Amostragem -------------------------------------------------------------------------

def test_sample_finds_content_that_the_date_hides(ready, drive, monkeypatch):  # noqa: F811
    _start(ready)
    assert _wait(ready, "done")["sample"]["files"] == 8
    assert _verify(ready)["ready"] is True

    copies = drive.folder / "RescueFormat_Backup" / "Pastas" / "pasta_documents"
    st = (copies / "3.txt").stat()
    (copies / "3.txt").write_bytes(b"?" * st.st_size)
    os.utime(copies / "3.txt", ns=(st.st_atime_ns, st.st_mtime_ns))
    _start(ready)
    state = _wait(ready, "done")
    assert state["sample"]["different"] == 1 and state["items"][0]["status"] == "corrupted"
    assert "3.txt" in state["items"][0]["errors"][0]["path"]
    verdict = _verify(ready)
    assert verdict["ready"] is False and verdict["problems"] == [{"gem_id": "pasta_documents", "reason": "corrupted"}]
    assert next(c for c in verdict["checks"] if c["id"] == "sample")["ok"] is False

    _start(ready)  # a cópia ruim saiu do destino e é refeita
    state = _wait(ready, "done")
    assert state["copied_files"] == 1 and state["sample"]["different"] == 0
    assert _verify(ready)["ready"] is True


def test_backup_by_the_bat_keeps_the_seal_without_a_sample(ready, drive):  # noqa: F811
    _start(ready)
    _wait(ready, "done")
    path = drive.folder / "RescueFormat_Backup" / "Resultado_Backup.json"
    result = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({k: result[k] for k in ("backup_id", "finished", "items", "drivers")}), encoding="utf-8")
    verdict = _verify(ready)
    assert verdict["ready"] is True and next(c for c in verdict["checks"] if c["id"] == "sample")["ok"] is False


def test_sample_covers_every_item_and_respects_the_limits(tmp_path, hd, monkeypatch):  # noqa: F811
    monkeypatch.setattr(backup_engine, "SAMPLE_FILES", 6)
    gems = []
    for name in ("muitos", "um", "outro"):
        for i in range(20 if name == "muitos" else 1):
            _write(tmp_path / name / f"{i}.txt", "x" * 10)
        gems.append(_gem(tmp_path / name, name))
    engine = _engine(hd, *gems)
    engine.run()
    assert engine.sample["files"] == engine.checked == engine.to_check == 6
    monkeypatch.setattr(backup_engine, "SAMPLE_BYTES", 5)  # nem o limite tira o primeiro de cada item
    engine = _engine(hd, *gems)
    engine.run()
    assert engine.sample["files"] == 3


def test_changed_or_busy_original_is_not_a_difference(tmp_path, hd):  # noqa: F811
    folder = tmp_path / "origem"
    changed, busy = _write(folder / "muda.txt", "antes"), _write(folder / "preso.txt")
    engine = _engine(hd, _gem(folder))
    choose = engine._choose_sample
    engine._choose_sample = lambda: (_touch_later(changed, "agora"), choose())[1]
    engine.run()
    assert engine.sample == {**engine.sample, "files": 1, "different": 0}

    again = _engine(hd, _gem(folder))
    choose_again = again._choose_sample
    holder = _locked(busy)
    again._choose_sample = lambda: (holder.__enter__(), choose_again())[1]
    try:
        again.run()
    finally:
        holder.__exit__(None, None, None)
    assert again.sample == {**again.sample, "files": 1, "different": 0}


# --- Drivers ------------------------------------------------------------------------------

@pytest.fixture
def dism(monkeypatch):
    """Nunca chama o DISM nem o aviso do Windows de verdade."""
    calls = {"code": 0, "command": None}

    def run(program, parameters, on_accepted):
        calls["command"] = (program, parameters)
        if calls["code"] is not None:
            on_accepted()
        return calls["code"]

    monkeypatch.setattr(driver_export, "_run_elevated", run)
    return calls


def test_exit_code_comes_from_windows():
    """A chamada real ao Windows, com um programa inofensivo e sem pedir administrador."""
    accepted = []
    cmd = os.path.join(os.path.dirname(driver_export._dism_path()), "cmd.exe")
    assert driver_export._run_elevated(cmd, "/c exit 7", lambda: accepted.append(True), verb="open") == 7
    assert accepted == [True]


@pytest.mark.parametrize("code, status, saved", [
    (0, "ok", "ok"), (None, "refused", "skipped"), (5, "failed", "failed")])
def test_drivers_never_block_the_backup(ready, drive, dism, code, status, saved):  # noqa: F811
    dism["code"] = code
    _start(ready, drivers=True)
    state = _wait(ready, "done")
    root = drive.folder / "RescueFormat_Backup"
    assert state["drivers"] == status and _result(root)["drivers"] == saved
    assert _verify(ready)["ready"] is True
    program, parameters = dism["command"]
    assert program.lower().endswith(r"\system32\dism.exe")
    assert parameters == f'/online /export-driver "/destination:{root}\\Drivers"'


def test_drivers_are_only_exported_when_asked(ready, dism):  # noqa: F811
    _start(ready)
    assert _wait(ready, "done")["drivers"] is None and dism["command"] is None


def test_failed_driver_export_is_not_forgotten(ready, drive, dism):  # noqa: F811
    dism["code"] = 5
    _start(ready, drivers=True)
    _wait(ready, "done")
    _start(ready)
    _wait(ready, "done")
    assert _result(drive.folder / "RescueFormat_Backup")["drivers"] == "failed"


def test_stop_does_not_wait_for_the_drivers(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driver_export, "_run_elevated", lambda *_: time.sleep(1.5) or 0)
    _start(ready, drivers=True)
    deadline = time.monotonic() + 10
    while ready.get("/api/backup/status", headers={"X-RescueFormat-Token": "test-token"}).json()["phase"] != "drivers":
        assert time.monotonic() < deadline
    _post(ready, "stop")
    _wait(ready, "stopped", timeout=1)
    assert _verify(ready)["ready"] is False


def test_continuing_waits_for_the_same_driver_export(ready, drive, monkeypatch):  # noqa: F811
    """Parar a cópia não fecha o DISM: abrir outro ao mesmo tempo estragaria a pasta."""
    release, calls = threading.Event(), []

    def run(program, parameters, on_accepted):
        calls.append(parameters)
        on_accepted()
        release.wait(10)
        return 5

    monkeypatch.setattr(driver_export, "_run_elevated", run)
    _start(ready, drivers=True)
    _post(ready, "stop")
    _wait(ready, "stopped")
    _start(ready, drivers=True)
    release.set()
    assert _wait(ready, "done")["drivers"] == "failed" and len(calls) == 1
    assert _result(drive.folder / "RescueFormat_Backup")["drivers"] == "failed"
    _start(ready)  # acabou o backup: uma cópia nova não herda os drivers da anterior
    assert _wait(ready, "done")["drivers"] is None


def test_drives_tell_what_the_destination_already_has(ready, drive):  # noqa: F811
    def current():
        found = ready.get("/api/drives", headers={"X-RescueFormat-Token": "test-token"}).json()["drives"]
        return next(d for d in found if d["id"] == "E:\\")

    assert current()["has_vault"] is False and current()["has_drivers"] is False
    _write(drive.folder / "RescueFormat_Backup" / "Segredos.enc")
    folder = drive.folder / "RescueFormat_Backup" / "Drivers"
    folder.mkdir()
    assert current()["has_vault"] is True and current()["has_drivers"] is False  # vazia: a permissão foi recusada
    _write(folder / "rede.inf")
    assert current()["has_drivers"] is True and current()["has_backup"] is False
    _start(ready)
    _wait(ready, "done")
    assert current()["has_backup"] is True


def test_every_app_the_bat_waits_for_is_known():
    script = open(os.path.join(backup_job.os.path.dirname(backup_job.__file__), "scripts", "backup.ps1"),
                  encoding="utf-8").read()
    names = next(line for line in script.splitlines() if "$names = " in line).split("=")[1]
    listed = {n.strip().strip("'").lower() + ".exe" for n in names.split(",")}
    assert listed == set(backup_job._APPS)
