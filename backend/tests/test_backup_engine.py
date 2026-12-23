"""Motor do backup dentro do app. Só pastas temporárias: nada lê ou altera as pastas de quem roda."""
import ctypes
import json
import os
import stat
import subprocess
import sys
import textwrap
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

import backup_engine
import copier
import main
import scanner
from backup_engine import BackupEngine, Control, Disconnected, DiskFull, Stopped
from test_agents import SECRET, _gems, _leaks, _write, home  # noqa: F401 (home é uma fixture)
from test_phase3 import _prepare_backup_dir, _run_ps

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _gem(path, gem_id="projetos", **extra):
    kind = "file" if Path(path).is_file() else "dir"
    return {"gem_id": gem_id, "path": str(path), "kind": kind, "relative": Path(path).name, **extra}


def _engine(root, *gems, **options):
    return BackupEngine(list(gems), "abc123", str(root), **options)


def _result(root):
    return json.loads((root / "Resultado_Backup.json").read_text(encoding="utf-8"))


def _tree(folder):
    """{caminho: (conteúdo, data, atributos)} de tudo o que há na pasta."""
    found, base = {}, copier.long_path(str(folder))
    for path, folders, files in os.walk(base):
        for name in folders:
            full = os.path.join(path, name)
            found[os.path.relpath(full, base)] = ("pasta", None, _attributes(full))
        for name in files:
            full = os.path.join(path, name)
            with open(full, "rb") as f:
                found[os.path.relpath(full, base)] = (f.read(), os.stat(full).st_mtime_ns, _attributes(full))
    return found


def _attributes(path):
    shown = stat.FILE_ATTRIBUTE_READONLY | stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
    return os.lstat(path).st_file_attributes & shown


def _junction(link, target):
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if result.returncode != 0:
        pytest.skip("não foi possível criar junction")


@contextmanager
def _locked(path):
    """Abre o arquivo sem compartilhamento, como um programa em uso faria."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        yield
    finally:
        kernel32.CloseHandle(handle)


@pytest.fixture
def hd(tmp_path):
    root = tmp_path / "hd" / "RescueFormat_Backup"
    root.mkdir(parents=True)
    return root


# --- Mesmo resultado do backup.ps1 --------------------------------------------------

def test_same_result_as_the_bat(home, tmp_path):  # noqa: F811
    docs = home / "Documents"
    _write(docs / "relatório & 100% [final].txt", "ação")
    _write(docs / "vazio.txt", "")
    _write(docs / "node_modules" / "lixo.js")
    _write(docs / "app" / "Node_Modules" / "lixo.js")
    _write(docs / "app" / ".venv" / "lixo.py")
    _write(docs / "app" / "RescueFormat_Backup" / "antigo.txt")
    _write(docs / "desmarcada" / "segredo.txt")
    (docs / "pasta vazia" / "dentro").mkdir(parents=True)
    old = _write(docs / "antigo.txt", "de 2001")
    os.utime(old, (1_000_000_000, 1_000_000_000))
    os.chmod(_write(docs / "app" / "objeto.pack", "git"), stat.S_IREAD)
    hidden = _write(docs / "oculta" / "a.txt").parent
    subprocess.run(["attrib", "+h", str(hidden)], check=True)
    deep = copier.long_path(str(docs / "app" / ("n" * 120) / ("m" * 120)))
    os.makedirs(deep)
    with open(os.path.join(deep, "longo.txt"), "w") as f:
        f.write("longo")
    _write(tmp_path / "fora" / "alheio.txt")
    _junction(docs / "atalho", tmp_path / "fora")
    _write(home / ".gitconfig", "[user]\n")

    gems = [_gem(docs, "pasta_documents", exclude=[str(docs / "desmarcada")]), *_gems(home), {"gem_id": "sumiu", "path": str(home / "nao existe"), "kind": "dir", "relative": "x"}]
    by_bat = _prepare_backup_dir(tmp_path, {"backup_id": "abc123", "gems": gems})
    _write(by_bat / "Pastas" / "claude_code" / ".credentials.json", SECRET)  # sobra de versão antiga
    code, out = _run_ps(by_bat / "backup.ps1", "-NoElevate", "-Yes")
    assert code == 1, out  # o item que sumiu

    by_app = tmp_path / "app" / "RescueFormat_Backup"
    _write(by_app / "Pastas" / "claude_code" / ".credentials.json", SECRET)
    _engine(by_app, *gems).run()

    expected, copied = _tree(by_bat / "Pastas"), _tree(by_app / "Pastas")
    assert sorted(copied) == sorted(expected)
    assert copied == expected
    assert _leaks(by_app) == []
    assert "gitconfig\\.gitconfig" in copied  # item de um arquivo só
    assert any(name.endswith("longo.txt") for name in copied) and not any("atalho" in name for name in copied)
    bat, app = _result(by_bat), _result(by_app)
    # Os drivers ficam fora da comparação: o .bat só exporta como administrador (é assim no CI), e no app
    # quem exporta é o DriverExport, não o motor
    assert (bat.pop("drivers"), app["drivers"]) in [("ok", "skipped"), ("skipped", "skipped")]
    assert {k: app[k] for k in bat} == bat
    assert sorted(p.name for p in by_app.iterdir()) == ["Pastas", "Resultado_Backup.json"]


def test_backup_by_the_button_is_restored_by_the_script(tmp_path):
    source = _write(tmp_path / "perfil antigo" / "Projetos & 100%" / "sub" / "arquivo.txt", "conteúdo").parent.parent
    gems = [_gem(source)]
    backup = _prepare_backup_dir(tmp_path, {"backup_id": "abc123", "gems": gems})
    _engine(backup, *gems).run()
    changed = _write(source / "sub" / "arquivo.txt", "conteúdo novo")
    os.utime(changed, (changed.stat().st_mtime + 60,) * 2)
    _engine(backup, *gems).run()
    assert any((backup / "Versoes_Anteriores").rglob("arquivo.txt"))  # a versão antiga não volta na restauração

    new_profile = tmp_path / "perfil novo"
    new_profile.mkdir()
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes",
                        env={**os.environ, "USERPROFILE": str(new_profile)})
    assert code == 0, out
    assert (new_profile / "Projetos & 100%" / "sub" / "arquivo.txt").read_text(encoding="utf-8") == "conteúdo novo"
    assert [p.name for p in new_profile.rglob("*") if p.is_file()] == ["arquivo.txt"]


# --- Só o que mudou -----------------------------------------------------------------

def test_copies_only_what_changed(tmp_path, hd):
    source = tmp_path / "origem"
    for i in range(5):
        _write(source / f"{i}.txt", f"v1 {i}")
    assert _engine(hd, _gem(source)).run()["finished"] is True

    again = _engine(hd, _gem(source))
    again.run()
    assert again.copied_files == 0 and again.items[0].files == 5

    _write(source / "2.txt", "versão nova")
    os.chmod(_write(source / "3.txt", "somente leitura"), stat.S_IREAD)
    (source / "4.txt").unlink()
    changed = _engine(hd, _gem(source))
    changed.run()
    copy = hd / "Pastas" / "projetos"
    assert changed.copied_files == 2
    assert (copy / "2.txt").read_text(encoding="utf-8") == "versão nova"
    assert (copy / "4.txt").exists()  # apagado do PC: continua no backup, como no .bat

    # Um arquivo somente leitura também precisa poder ser trocado
    os.chmod(source / "3.txt", stat.S_IWRITE)
    _write(source / "3.txt", "mudou de novo")
    _engine(hd, _gem(source)).run()
    assert (copy / "3.txt").read_text(encoding="utf-8") == "mudou de novo"


@pytest.mark.parametrize("step", [2 * 10**9, 10**7], ids=["FAT32", "exFAT"])
def test_rounded_dates_are_not_a_change(tmp_path, hd, step):
    source = tmp_path / "origem"
    moment = 1_700_000_001_123_456_700
    os.utime(_write(source / "a.txt", "igual"), ns=(moment, moment))
    _engine(hd, _gem(source)).run()
    rounded = -(-moment // step) * step
    os.utime(hd / "Pastas" / "projetos" / "a.txt", ns=(rounded, rounded))

    engine = _engine(hd, _gem(source))
    engine.run()
    assert engine.copied_files == 0
    # O .bat usa a mesma tolerância
    script = Path(main.SCRIPTS_DIR, "backup.ps1").read_text(encoding="utf-8")
    assert "'/FFT'" in script


def test_same_exclusions_as_the_scan():
    script = Path(main.SCRIPTS_DIR, "backup.ps1").read_text(encoding="utf-8")
    assert all(f"'{name}'" in script for name in scanner.COPY_EXCLUDE_DIRS)


def test_cloud_folders_are_copied_and_links_are_not(tmp_path, hd, monkeypatch):
    """As pastas do OneDrive são reparse points com dados de verdade, ao contrário das junctions."""
    source = tmp_path / "origem"
    _write(source / "OneDrive" / "nota.txt")
    _write(source / "link" / "alheio.txt")
    monkeypatch.setattr(scanner, "is_reparse_dir", lambda entry: entry.name in ("OneDrive", "link"))
    monkeypatch.setattr(scanner, "_has_cloud_tag", lambda entry: entry.name == "OneDrive")
    _engine(hd, _gem(source)).run()
    copy = hd / "Pastas" / "projetos"
    assert (copy / "OneDrive" / "nota.txt").exists() and not (copy / "link").exists()


# --- Interrupções -------------------------------------------------------------------

def _no_half_files(source, copy):
    """Todo arquivo do destino é idêntico ao da origem. Devolve quantos já foram copiados."""
    copied = [p for p in copy.rglob("*") if p.is_file()]
    for path in copied:
        assert path.read_bytes() == (source / path.relative_to(copy)).read_bytes(), path
    return len(copied)


@pytest.fixture
def unplug(monkeypatch, hd):
    """Tira o HD no meio da cópia do enésimo arquivo, com o provisório pela metade no destino."""
    away = hd.parent.with_name("hd na gaveta")
    real = copier.copy_file
    state = {"calls": 0, "at": None}

    def copy_file(source, target, on_chunk=None):
        state["calls"] += 1
        if state["calls"] != state["at"]:
            return real(source, target, on_chunk)
        with open(source, "rb") as f, open(target, "wb") as half:
            half.write(f.read()[:10])
        hd.parent.rename(away)
        raise OSError(None, "O dispositivo não está conectado.", source, 1167)

    monkeypatch.setattr(copier, "copy_file", copy_file)
    state["plug"] = lambda to=None: away.rename(to or hd.parent)
    return state


def test_unplugged_drive_continues_where_it_stopped(tmp_path, hd, unplug):
    source = tmp_path / "origem"
    for i in range(10):
        _write(source / f"pasta {i % 3}" / f"{i}.txt", f"conteúdo do arquivo {i}")
    unplug["at"] = 6
    engine = _engine(hd, _gem(source))
    with pytest.raises(Disconnected):
        engine.run()
    assert not hd.exists() and len(engine.recent()) == 5

    # Volta com outra letra de unidade
    other = tmp_path / "outra letra"
    unplug["plug"](other)
    root = other / hd.name
    assert _no_half_files(source, root / "Pastas" / "projetos") == 5
    assert _result(root)["finished"] is False and _result(root)["items"] == []

    again = _engine(root, _gem(source), suspects=engine.recent())
    assert again.run()["finished"] is True
    assert again.copied_files == 5  # só o que faltava
    assert _no_half_files(source, root / "Pastas" / "projetos") == 10
    assert not (root / backup_engine.WORK_FOLDER).exists()


def test_content_lost_in_the_unplug_is_copied_again(tmp_path, hd, unplug):
    """O HD guardou nome, tamanho e data, mas o conteúdo ainda estava no cache."""
    source = tmp_path / "origem"
    for i in range(4):
        _write(source / f"{i}.txt", f"conteúdo {i}")
    unplug["at"] = 4
    engine = _engine(hd, _gem(source))
    with pytest.raises(Disconnected):
        engine.run()
    unplug["plug"]()
    copy = next((hd / "Pastas" / "projetos").iterdir())
    st = copy.stat()
    copy.write_bytes(b"\0" * st.st_size)
    os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns))

    _engine(hd, _gem(source), suspects=engine.recent()).run()
    assert _no_half_files(source, hd / "Pastas" / "projetos") == 4


def test_unplugged_while_comparing_is_not_an_empty_drive(tmp_path, hd):
    source = _write(tmp_path / "origem" / "a.txt").parent
    alive = iter([True, False])
    engine = _engine(hd, _gem(source), alive=lambda: next(alive))
    with pytest.raises(Disconnected):
        engine.run()
    assert engine.copied_files == 0


def test_killed_process_never_leaves_a_half_file(tmp_path, hd):
    """O teste mais próximo da vida real: o processo morre no meio, sem chance de limpar nada."""
    source = tmp_path / "origem"
    source.mkdir()
    block = os.urandom(1024 * 1024)
    for i in range(6):
        (source / f"{i}.bin").write_bytes(block * 12)
    gem = _gem(source)
    script = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {BACKEND!r})
        import copier
        from backup_engine import BackupEngine
        real = copier.copy_file
        # Freia a cópia para o processo morrer no meio de um arquivo
        copier.copy_file = lambda a, b, on_chunk: real(a, b, lambda done: (on_chunk(done), time.sleep(.02)))
        BackupEngine([{gem!r}], "abc123", {str(hd)!r}).run()
    """)
    copy = hd / "Pastas" / "projetos"
    process = subprocess.Popen([sys.executable, "-c", script])
    try:
        deadline = time.monotonic() + 30
        while not (copy / "1.bin").exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(.01)
        time.sleep(.1)
    finally:
        process.kill()
        process.wait()

    done = _no_half_files(source, copy)
    assert 1 < done < 6 and _result(hd)["finished"] is False
    assert list((hd / backup_engine.WORK_FOLDER).iterdir())  # a sobra fica fora de "Pastas"

    engine = _engine(hd, gem)
    assert engine.run()["finished"] is True
    assert engine.copied_files == 6 - done and _no_half_files(source, copy) == 6
    assert not (hd / backup_engine.WORK_FOLDER).exists()


def test_stop_in_the_middle_of_a_file(tmp_path, hd):
    source = tmp_path / "origem"
    source.mkdir()
    (source / "grande.bin").write_bytes(os.urandom(8 * 1024 * 1024))
    control = Control()
    engine = _engine(hd, _gem(source), control=control)
    real_check = control.check
    control.check = lambda: (control.stop() if engine.items[0].done_bytes > 2**21 else None, real_check())
    with pytest.raises(Stopped):
        engine.run()
    assert not (hd / "Pastas" / "projetos" / "grande.bin").exists()
    assert _result(hd)["finished"] is False and not (hd / backup_engine.WORK_FOLDER).exists()


# --- Falhas -------------------------------------------------------------------------

def test_file_in_use_fails_only_its_item(tmp_path, hd):
    busy = _write(tmp_path / "ocupada" / "preso.txt")
    free = _write(tmp_path / "ocupada" / "livre.txt")
    other = _write(tmp_path / "outra" / "a.txt")
    engine = _engine(hd, _gem(busy.parent, "ocupada"), _gem(other.parent, "outra"))
    with _locked(busy):
        result = engine.run()
    assert result["items"] == [{"gem_id": "ocupada", "status": "failed"}, {"gem_id": "outra", "status": "ok"}]
    assert (hd / "Pastas" / "ocupada" / free.name).exists()
    [error] = engine.items[0].errors
    assert error["path"] == str(busy) and error["reason"]

    assert _engine(hd, _gem(busy.parent, "ocupada")).run()["items"] == [{"gem_id": "ocupada", "status": "ok"}]


def test_file_too_big_for_fat32(tmp_path, hd):
    source = _write(tmp_path / "origem" / "grande.bin", "x" * 100).parent
    engine = _engine(hd, _gem(source), max_file=50)
    assert engine.run()["items"][0]["status"] == "failed"
    assert "FAT32" in engine.items[0].errors[0]["reason"]


def test_full_drive_stops_before_and_during_the_copy(tmp_path, hd, monkeypatch):
    source = _write(tmp_path / "origem" / "a.txt", "x" * 100).parent
    usage = backup_engine.shutil.disk_usage(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(backup_engine.shutil, "disk_usage", lambda _: usage._replace(free=50))
        with pytest.raises(DiskFull):
            _engine(hd, _gem(source)).run()

    def full(source, target, on_chunk=None):
        raise OSError(None, "Espaço insuficiente no disco.", source, 112)

    monkeypatch.setattr(copier, "copy_file", full)
    with pytest.raises(DiskFull):
        _engine(hd, _gem(source)).run()
    assert _result(hd)["finished"] is False


def test_never_writes_through_a_junction_in_the_destination(tmp_path, hd):
    """Um HD mexido por outra pessoa não pode levar a escrita para fora dele."""
    source = _write(tmp_path / "origem" / "sub" / "a.txt").parent.parent
    outside = tmp_path / "fora"
    outside.mkdir()
    (hd / "Pastas" / "projetos").mkdir(parents=True)
    _junction(hd / "Pastas" / "projetos" / "sub", outside)
    assert _engine(hd, _gem(source)).run()["items"][0]["status"] == "failed"
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("gem_id", ["..", r"..\fora", "a/b", ""])
def test_item_id_never_becomes_another_folder(tmp_path, hd, gem_id):
    with pytest.raises(ValueError):
        _engine(hd, {**_gem(tmp_path), "gem_id": gem_id})


# --- Conteúdo -----------------------------------------------------------------------

def test_same_content_reads_blocks_of_big_files(tmp_path):
    size = copier.BLOCK * (copier.MAX_BLOCKS + 4) + 123
    original, copy = tmp_path / "a.bin", tmp_path / "b.bin"
    original.write_bytes(os.urandom(size))
    copy.write_bytes(original.read_bytes())
    assert copier.same_content(str(original), str(copy))
    with open(copy, "r+b") as f:
        f.seek(size - 5)
        f.write(b"trocado"[:5])
    assert not copier.same_content(str(original), str(copy))  # o fim sempre entra
    for path in (original, copy):
        path.write_bytes(b"")
    assert copier.same_content(str(original), str(copy))
