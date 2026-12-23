"""Motor do backup dentro do app.

Segue as mesmas regras do backup.ps1, que continua existindo para quem usa o .bat sem Python: o que
muda numa ponta tem que mudar na outra (test_backup_engine.py compara os dois). As diferenças são
do motor: copia só o que mudou, guarda a versão anterior do que troca, confere uma amostra do conteúdo
e grava cada arquivo com um nome provisório, fora de `Pastas`, que só vira o definitivo quando está
completo. Uma interrupção nunca deixa um arquivo pela metade.

Recebe os itens do servidor e nunca lê caminhos do destino.
"""
import json
import os
import random
import re
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

import copier
from copier import long_path
from scanner import COPY_EXCLUDE_DIRS, _is_link_dir
from versions import Versions, tree_size

RESULT_NAME = "Resultado_Backup.json"
WORK_FOLDER = ".em_andamento"  # arquivos provisórios, no mesmo volume e fora de "Pastas"
ENGINE = "app"
# FAT32 guarda a data com precisão de 2 s e exFAT, de 10 ms (o mesmo que o /FFT do robocopy)
TIME_TOLERANCE_NS = 2 * 10**9
# Se o HD sumir, o que foi gravado por último pode não ter saído do cache: confere ao reconectar
RECENT_SECONDS = 60
RECENT_MAX = 5000
MAX_ERRORS = 30
# Amostragem: pelo menos um arquivo por item, até estes limites
SAMPLE_FILES = 300
SAMPLE_BYTES = 2 * 1024**3
# Arquivo que só está na nuvem: ler o conteúdo baixaria tudo de novo
_CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # OFFLINE, RECALL_ON_OPEN e RECALL_ON_DATA_ACCESS

_EXCLUDED = {name.lower() for name in COPY_EXCLUDE_DIRS}
_GEM_ID = re.compile(r"[A-Za-z0-9_]{1,64}")


class Stopped(Exception):
    """A pessoa parou o backup."""


class Disconnected(Exception):
    """O destino sumiu no meio do backup."""


class DiskFull(Exception):
    """Não cabe mais nada no destino."""


class Control:
    """Pausa e parada, consultadas entre os arquivos e durante a cópia de cada um."""

    def __init__(self):
        self._go = threading.Event()
        self._go.set()
        self._stop = threading.Event()

    @property
    def paused(self) -> bool:
        return not self._go.is_set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def pause(self) -> None:
        if not self.stopped:
            self._go.clear()

    def resume(self) -> None:
        self._go.set()

    def stop(self) -> None:
        self._stop.set()
        self._go.set()

    def check(self) -> None:
        self._go.wait()
        if self._stop.is_set():
            raise Stopped()

    def wait(self, seconds: float) -> None:
        """Espera sem prender a parada."""
        if self._stop.wait(seconds):
            raise Stopped()


@dataclass
class _Folder:
    """Uma pasta com algo a fazer: criar no destino e/ou copiar arquivos."""
    source: str
    relative: str
    create: bool
    files: list[tuple[str, int]]  # (nome, tamanho)


class _Draw:
    """Sorteio de alguns arquivos entre muitos, sem guardar a lista inteira."""

    def __init__(self, size: int):
        self._size, self._seen, self.picked = size, 0, []

    def add(self, entry) -> None:
        self._seen += 1
        if len(self.picked) < self._size:
            self.picked.append(entry)
        elif (slot := random.randrange(self._seen)) < self._size:
            self.picked[slot] = entry


@dataclass
class Item:
    gem: dict
    status: str = "pending"  # pending | copying | ok | failed | corrupted | source_missing
    files: int = 0           # tudo o que o item tem
    bytes: int = 0
    to_copy: int = 0         # o que mudou desde a última cópia
    copy_bytes: int = 0
    new_bytes: int = 0       # quanto o destino vai crescer
    done_files: int = 0
    done_bytes: int = 0
    error_count: int = 0
    errors: list[dict] = field(default_factory=list)
    work: list[_Folder] = field(default_factory=list)
    # (origem, caminho relativo, tamanho, data) para a amostragem
    fresh: _Draw = field(default_factory=lambda: _Draw(SAMPLE_FILES))
    unchanged: _Draw = field(default_factory=lambda: _Draw(SAMPLE_FILES))

    @property
    def gem_id(self) -> str:
        return self.gem["gem_id"]


def _plain(path: str) -> str:
    """O caminho como a pessoa conhece, sem o prefixo de caminho longo."""
    return path.removeprefix("\\\\?\\")


def _reason(error: Exception) -> str:
    return (getattr(error, "strerror", None) or str(error)).strip().rstrip(".")


def _same(size: int, mtime_ns: int, old_size: int, old_mtime_ns: int) -> bool:
    return size == old_size and abs(mtime_ns - old_mtime_ns) <= TIME_TOLERANCE_NS


def _skip_map(paths) -> dict[str, set[str]]:
    """{pasta: nomes que não entram}, para consultar uma vez por pasta e não uma por arquivo."""
    skip: dict[str, set[str]] = {}
    for path in paths:
        parent, name = os.path.split(long_path(path.rstrip("\\")))
        skip.setdefault(os.path.normcase(parent).rstrip("\\"), set()).add(os.path.normcase(name))
    return skip


def _project_roots(source: str, mode: str) -> list[tuple[str, str]]:
    """Pasta `projects` do Claude Code, como Copy-ClaudeProjects no backup.ps1: (origem, caminho relativo)."""
    roots = []
    with os.scandir(source) as entries:
        for entry in entries:
            if not entry.is_dir(follow_symlinks=False) or _is_link_dir(entry):
                continue
            memory = os.path.join(entry.path, "memory")
            if mode == "history":
                roots.append((entry.path, entry.name))
            elif os.path.isdir(memory) and not copier.is_link(memory):
                roots.append((memory, os.path.join(entry.name, "memory")))
    return roots


class BackupEngine:
    """Uma passada do backup. Para continuar depois de uma interrupção, cria-se outra: o que já foi
    copiado é reconhecido pelo tamanho e pela data, e não é copiado de novo."""

    def __init__(self, gems: list[dict], backup_id: str, root: str, *, control: Control | None = None,
                 alive=None, max_file: int | None = None, suspects=(), drivers=None):
        for gem in gems:
            if not _GEM_ID.fullmatch(gem["gem_id"]):  # vira nome de pasta no destino
                raise ValueError(f"Item inválido: {gem['gem_id']}")
        self.items = [Item(gem) for gem in gems]
        self.root = long_path(root)
        self.control = control or Control()
        self.phase = "starting"  # starting | comparing | copying | checking | drivers | finished
        self.current = ""        # arquivo sendo copiado agora
        self.copied_files = 0
        self.copied_bytes = 0
        self.suspects = list(suspects)
        self.checked = self.to_check = 0  # arquivos da amostragem
        self.versions: Versions | None = None
        self._alive = alive or (lambda: os.path.isdir(self.root))
        self._max_file = max_file
        self._drivers = drivers  # espera a exportação dos drivers e devolve o resultado
        # Quando o .bat foi interrompido, se foi: o robocopy deixa um arquivo pela metade
        self._bat_interrupted: float | None = None
        self._recent: deque[tuple[float, str, str]] = deque(maxlen=RECENT_MAX)
        self._temp = os.path.join(self.root, WORK_FOLDER, "copia.tmp")
        self.sample: dict | None = None
        self._result = {"backup_id": backup_id, "finished": False, "engine": ENGINE, "items": [],
                        "drivers": "skipped"}

    # --- Passada completa ---------------------------------------------------------

    def run(self) -> dict:
        try:
            self._prepare()
            self.phase = "comparing"
            self._recheck_suspects()
            for item in self.items:
                self._compare(item)
            self._check_space()
            self.phase = "copying"
            for item in self.items:
                self._copy(item)
                self._result["items"].append({"gem_id": item.gem_id, "status": item.status})
                self._save_result()
            self.versions.prune()
            self._result["versions"] = self.versions.kept
            self.phase = "checking"
            self._check_sample()
            if self._drivers:
                self.phase = "drivers"
                self._result["drivers"] = self._drivers()
            self._result.pop("bat_interrupted", None)
            self._result["finished"] = True
            self._save_result()
            self.phase = "finished"
            return self._result
        except OSError as e:
            # Fora da cópia de um arquivo, só o destino pode falhar (gravar o resultado, limpar a sobra)
            self._require_alive()
            if e.winerror in copier.ERROR_NOT_ENOUGH_SPACE:
                raise DiskFull(_reason(e)) from e
            raise
        finally:
            self.current = ""
            try:
                copier.remove(self._temp)
                os.rmdir(os.path.dirname(self._temp))
            except OSError:
                pass  # o HD sumiu: a próxima passada limpa

    def recent(self) -> list[tuple[str, str]]:
        """(gem_id, caminho relativo) do que foi gravado logo antes de o destino sumir."""
        since = time.monotonic() - RECENT_SECONDS
        return [(gem_id, relative) for when, gem_id, relative in self._recent if when >= since]

    def _prepare(self) -> None:
        self._require_alive()
        for folder in (self.root, os.path.join(self.root, "Pastas"), os.path.dirname(self._temp)):
            self._require_real_folder(folder)
        os.makedirs(os.path.dirname(self._temp), exist_ok=True)
        copier.remove(self._temp)
        self._read_previous_result()
        self._save_result()  # invalida o resultado de uma execução anterior
        self.versions = Versions(self.root)
        self.versions.prune()

    def _read_previous_result(self) -> None:
        path = os.path.join(self.root, RESULT_NAME)
        try:
            with open(path, "r", encoding="utf-8") as f:
                previous = json.load(f)
            written = os.path.getmtime(path)
        except (OSError, ValueError):
            return
        if not isinstance(previous, dict):
            return
        if previous.get("finished") is not True:
            moment = previous.get("bat_interrupted") if previous.get("engine") == ENGINE else written
            if isinstance(moment, (int, float)):
                # Vale até o fim: esta passada também pode ser interrompida antes de chegar ao arquivo
                self._bat_interrupted = self._result["bat_interrupted"] = moment
        if previous.get("drivers") == "failed":  # uma exportação incompleta não vira boa por não ser refeita
            self._result["drivers"] = "failed"

    def _save_result(self) -> None:
        """Troca o resultado de uma vez: ler durante a gravação nunca vê um JSON pela metade."""
        temp = os.path.join(os.path.dirname(self._temp), "resultado.tmp")
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(self._result, f, ensure_ascii=False, indent=2)
        copier.replace(temp, os.path.join(self.root, RESULT_NAME))

    def _require_alive(self) -> None:
        if not self._alive():
            raise Disconnected()

    @staticmethod
    def _require_real_folder(path: str) -> None:
        """Uma junction no destino levaria a escrita para fora dele."""
        if copier.is_link(path):
            raise OSError(None, f"{_plain(path)} é um link para outra pasta")

    # --- Comparação ---------------------------------------------------------------

    def _target(self, item: Item, relative: str = "") -> str:
        path = os.path.join(self.root, "Pastas", item.gem_id)
        return os.path.join(path, relative) if relative else path

    def _fail(self, item: Item, path: str, error: Exception) -> None:
        item.error_count += 1
        if len(item.errors) < MAX_ERRORS:
            item.errors.append({"path": _plain(path), "reason": _reason(error)})

    def _compare(self, item: Item) -> None:
        self.control.check()
        gem = item.gem
        source = long_path(gem["path"])
        if not os.path.lexists(source):
            item.status = "source_missing"
            return
        if gem["kind"] == "file":
            folder, name = os.path.split(source)
            files = []
            try:
                existing = self._list_target(item, "")
                self._sort_file(item, source, name, os.stat(source), existing, files)
            except OSError as e:
                self._fail(item, source, e)
            if files:
                item.work.append(_Folder(folder, "", existing is None, files))
        else:
            try:
                self._drop_old_credentials(item, source)
                roots = _project_roots(source, gem["projects"]) if gem.get("projects") else [(source, "")]
            except OSError as e:
                self._require_alive()
                self._fail(item, source, e)
                roots = []
            skip = [*gem.get("exclude", ()), *gem.get("credentials", ())]
            if gem.get("projects") == "history":
                skip += [os.path.join(path, "memory") for path, _ in roots]
            skip = _skip_map([*skip, self.root])
            for path, relative in roots:
                self._compare_tree(item, path, relative, skip)
        # Sem o destino, tudo parece novo: não dá para confiar no que foi comparado
        self._require_alive()

    def _compare_tree(self, item: Item, source: str, relative: str, skip: dict) -> None:
        stack = [(source, relative, True)]
        while stack:
            source, relative, may_exist = stack.pop()
            self.control.check()
            try:
                with os.scandir(source) as entries:
                    entries = list(entries)
                existing = self._list_target(item, relative) if may_exist else None
            except OSError as e:
                self._require_alive()
                self._fail(item, source, e)
                continue
            skipped = skip.get(os.path.normcase(source).rstrip("\\"), ())
            files = []
            for entry in entries:
                if entry.is_symlink() or (skipped and os.path.normcase(entry.name) in skipped):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() in _EXCLUDED or _is_link_dir(entry):
                            continue
                        old = existing.get(entry.name.lower()) if existing else None
                        stack.append((entry.path, os.path.join(relative, entry.name), bool(old and old[2])))
                    elif entry.is_file(follow_symlinks=False):
                        self._sort_file(item, entry.path, os.path.join(relative, entry.name),
                                        entry.stat(follow_symlinks=False), existing, files)
                except OSError as e:
                    self._fail(item, entry.path, e)
            if files or existing is None:
                item.work.append(_Folder(source, relative, existing is None, files))

    @staticmethod
    def _sort_file(item: Item, source: str, relative: str, st: os.stat_result, existing: dict | None,
                   files: list) -> None:
        """Conta o arquivo e, se ele for novo ou tiver mudado, põe na lista do que copiar."""
        name = os.path.basename(relative)
        item.files += 1
        item.bytes += st.st_size
        old = existing.get(name.lower()) if existing else None
        if old and not old[2] and _same(st.st_size, st.st_mtime_ns, old[0], old[1]):
            if not st.st_file_attributes & _CLOUD_ONLY:
                item.unchanged.add((source, relative, st.st_size, st.st_mtime_ns))
            return
        files.append((name, st.st_size))
        item.to_copy += 1
        item.copy_bytes += st.st_size
        item.new_bytes += max(0, st.st_size - (old[0] if old else 0))

    def _list_target(self, item: Item, relative: str) -> dict[str, tuple[int, int, bool]] | None:
        """{nome: (tamanho, data, é pasta)} do que já está no destino, ou None se a pasta não existe."""
        path = self._target(item, relative)
        self._require_real_folder(path)
        found = {}
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    st = entry.stat(follow_symlinks=False)
                    found[entry.name.lower()] = (st.st_size, st.st_mtime_ns, entry.is_dir(follow_symlinks=False))
        except (FileNotFoundError, NotADirectoryError):
            return None
        return found

    def _drop_old_credentials(self, item: Item, source: str) -> None:
        """Logins nunca são copiados. Um backup de versão antiga pode ter levado: apaga a cópia."""
        for path in item.gem.get("credentials", ()):
            relative = os.path.relpath(long_path(path), source)
            old = self._target(item, relative)
            if relative.startswith("..") or not os.path.isfile(old):
                continue
            self._require_real_folder(os.path.dirname(old))
            copier.remove(old)

    def _recheck_suspects(self) -> None:
        """Apaga as cópias recentes que não bateram com a origem depois de uma desconexão, para que a
        comparação as copie de novo. Tamanho e data não bastam: podem ter sido gravados antes do conteúdo."""
        by_id = {item.gem_id: item for item in self.items}
        for gem_id, relative in self.suspects:
            item = by_id.get(gem_id)
            if item is None:
                continue
            self.control.check()
            source = long_path(item.gem["path"])
            if item.gem["kind"] != "file":
                source = os.path.join(source, relative)
            if not os.path.isfile(source):
                continue  # apagado do PC: a cópia que existe é a única
            target = self._target(item, relative)
            try:
                same = copier.same_content(source, target)
            except OSError:
                self._require_alive()
                same = False
            if not same:
                self._require_real_folder(os.path.dirname(target))
                copier.remove(target)
        self.suspects = []

    def _check_space(self) -> None:
        needed = sum(item.new_bytes for item in self.items)
        free = shutil.disk_usage(self.root).free
        while needed > free and self.versions.drop_oldest():
            free = shutil.disk_usage(self.root).free
        if needed > free:
            raise DiskFull(f"faltam {(needed - free) / 1024**3:.1f} GB")
        # As versões antigas só usam o que sobra depois da cópia e do maior arquivo provisório
        largest = max((size for item in self.items for folder in item.work for _, size in folder.files), default=0)
        spare = max(0, free - needed - largest)
        self.versions.limit = min(self.versions.limit, self.versions.used + spare)

    # --- Cópia --------------------------------------------------------------------

    def _copy(self, item: Item) -> None:
        if item.status == "source_missing":
            return
        item.status = "copying"
        again = []
        for folder in item.work:
            if folder.create:
                try:
                    self._make_folder(item, folder)
                except OSError as e:
                    self._on_target_error(e)
                    self._fail(item, self._target(item, folder.relative), e)
                    continue
            for name, size in folder.files:
                source, relative = os.path.join(folder.source, name), os.path.join(folder.relative, name)
                if not self._try_copy(item, source, relative, size, last=False):
                    again.append((source, relative, size))
        if again:  # em uso ou mudando: mais uma chance, depois do resto
            self.control.wait(1)
            for source, relative, size in again:
                self._try_copy(item, source, relative, size, last=True)
        item.work = []
        item.status = "failed" if item.error_count else "ok"

    def _make_folder(self, item: Item, folder: _Folder) -> None:
        target = self._target(item, folder.relative)
        if os.path.lexists(target) and not os.path.isdir(target):
            if not self._keep_version(item, folder.relative):  # antes era um arquivo com este nome
                copier.remove(target)
        os.makedirs(target, exist_ok=True)
        copier.copy_attributes(folder.source, target)

    def _on_target_error(self, error: OSError) -> None:
        """Separa "este arquivo falhou" de "o destino sumiu" e "o destino encheu"."""
        self._require_alive()
        if error.winerror in copier.ERROR_NOT_ENOUGH_SPACE:
            raise DiskFull(_reason(error)) from error

    def _try_copy(self, item: Item, source: str, relative: str, size: int, last: bool) -> bool:
        """Copia um arquivo. Devolve False se vale tentar de novo no fim do item."""
        self.control.check()
        before = item.done_bytes
        try:
            settled = self._copy_file(item, source, relative, size, last)
        except OSError as e:
            item.done_bytes = before
            copier.remove(self._temp)
            if e.winerror in copier.ERROR_NOT_ENOUGH_SPACE and self.versions.drop_oldest():
                return self._try_copy(item, source, relative, size, last)
            self._on_target_error(e)
            if not os.path.lexists(source) and os.path.isdir(os.path.dirname(source)):
                pass  # apagado do PC depois da comparação (arquivo temporário): não há o que copiar
            elif not last:
                return False
            else:
                self._fail(item, source, e)
        else:
            if not settled:
                item.done_bytes = before
                return False
        item.done_files += 1
        item.done_bytes = before + size
        return True

    def _copy_file(self, item: Item, source: str, relative: str, size: int, last: bool) -> bool:
        self.current = _plain(source)
        before = os.stat(source)
        if self._max_file and before.st_size > self._max_file:
            raise OSError(None, "Arquivo de 4 GB ou mais: o destino em FAT32 não aceita")
        base = item.done_bytes

        def on_chunk(done: int) -> None:
            item.done_bytes = base + min(done, size)
            self.control.check()

        copier.copy_file(source, self._temp, on_chunk)
        after = os.stat(source)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            if not last:  # mudou durante a cópia
                copier.remove(self._temp)
                return False
            # Fica com a data de antes: a próxima passada vê a diferença e copia de novo
            os.utime(self._temp, ns=(before.st_atime_ns, before.st_mtime_ns))
        elif os.path.getsize(self._temp) != before.st_size:
            raise OSError(None, "A cópia ficou com tamanho diferente do original")
        target = self._target(item, relative)
        kept = os.path.lexists(target) and self._keep_version(item, relative)
        if not kept and os.path.isdir(target):
            raise OSError(None, "Há uma pasta no destino com o nome deste arquivo")
        copier.replace(self._temp, target)
        if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            item.fresh.add((source, relative, before.st_size, before.st_mtime_ns))
        self._recent.append((time.monotonic(), item.gem_id, relative))
        self.copied_files += 1
        self.copied_bytes += before.st_size
        return True

    def _keep_version(self, item: Item, relative: str) -> bool:
        """Guarda o que está no lugar do arquivo novo. Devolve False se não guardou."""
        target = self._target(item, relative)
        if copier.is_link(target):
            return False
        st = os.lstat(target)
        if os.path.isdir(target):
            return self.versions.keep(target, item.gem_id, relative, tree_size(target))
        half = self._bat_interrupted and st.st_mtime >= self._bat_interrupted - TIME_TOLERANCE_NS / 10**9
        if half:  # pode ser o arquivo que o robocopy deixou pela metade
            return False
        return self.versions.keep(target, item.gem_id, relative, st.st_size)

    # --- Amostragem do conteúdo -----------------------------------------------------

    def _choose_sample(self) -> list[tuple[Item, tuple]]:
        """Um arquivo de cada item por vez, os copiados agora primeiro, até os limites."""
        queues = []
        for item in self.items:
            fresh, unchanged = item.fresh.picked, item.unchanged.picked
            random.shuffle(fresh)
            random.shuffle(unchanged)
            queues.append((item, deque([*fresh, *unchanged])))
        sample, total, first_round = [], 0, True
        while any(queue for _, queue in queues):
            for item, queue in queues:
                if not queue:
                    continue
                entry = queue.popleft()
                size = copier.compared_size(entry[2])
                if not first_round and (len(sample) >= SAMPLE_FILES or total + size > SAMPLE_BYTES):
                    continue
                sample.append((item, entry))
                total += size
            if len(sample) >= SAMPLE_FILES:
                break
            first_round = False
        return sample

    def _check_sample(self) -> None:
        """Compara o conteúdo de parte dos arquivos com o original, lendo direto do disco de destino."""
        sample = self._choose_sample()
        self.to_check = len(sample)
        checked = compared = different = 0
        for item, (source, relative, size, mtime_ns) in sample:
            self.current = _plain(source)
            verdict = self._check_one(item, source, relative, size, mtime_ns)
            self.checked += 1
            if verdict is None:
                continue
            checked += 1
            compared += copier.compared_size(size)
            if not verdict:
                different += 1
                item.status = "corrupted"
                self._fail(item, source, OSError(None, "O conteúdo gravado no destino é diferente do original"))
                copier.remove(self._target(item, relative))  # sem isto, a próxima passada não copiaria de novo
        statuses = {item.gem_id: item.status for item in self.items}
        self._result["items"] = [{"gem_id": i["gem_id"], "status": statuses[i["gem_id"]]} for i in self._result["items"]]
        self._result["sample"] = self.sample = {"files": checked, "bytes": compared, "different": different,
                                                "at": datetime.now().isoformat(timespec="seconds")}

    def _check_one(self, item: Item, source: str, relative: str, size: int, mtime_ns: int) -> bool | None:
        """O conteúdo bate? None se não dá para comparar, porque o original mudou ou está em uso."""
        self.control.check()
        try:
            with open(source, "rb"):
                st = os.stat(source)
        except OSError:
            return None
        if (st.st_size, st.st_mtime_ns) != (size, mtime_ns):
            return None
        try:
            same = copier.same_content(source, self._target(item, relative), self.control.check)
        except OSError:
            self._require_alive()
            same = False
        # Se mudou durante a comparação, a diferença não diz nada
        after = os.stat(source) if os.path.isfile(source) else None
        if not same and (after is None or (after.st_size, after.st_mtime_ns) != (size, mtime_ns)):
            return None
        return same
