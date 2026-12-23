"""Versões anteriores: o que já estava no backup e foi trocado por um arquivo mais novo.

Ficam no próprio destino, em `Versoes_Anteriores\\<data>\\<gem_id>\\...`, fora de `Pastas`. O arquivo
antigo só muda de pasta dentro do mesmo disco, sem nova cópia, e o restaurar.ps1 nunca mexe nelas.
"""
import os
import re
import shutil
from datetime import datetime, timedelta

import copier

FOLDER = "Versoes_Anteriores"
MAX_AGE = timedelta(days=90)
MAX_BYTES = 50 * 1024**3
MAX_SHARE = 0.10  # do tamanho do disco
_FORMAT = "%Y-%m-%d_%H-%M-%S"
_NAME = re.compile(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d")  # só pastas criadas aqui são apagadas


def _delete_tree(path: str) -> None:
    """Apaga a pasta sem entrar em links: um HD mexido por outra pessoa pode ter algum."""
    if not copier.is_link(path):
        with os.scandir(path) as entries:
            entries = list(entries)
        for entry in entries:
            if entry.is_dir(follow_symlinks=False) or copier.is_link(entry.path):
                _delete_tree(entry.path)
            else:
                copier.remove(entry.path)
    try:
        os.rmdir(path)
    except PermissionError:  # pasta somente leitura
        copier.make_writable(path)
        os.rmdir(path)


def tree_size(path: str) -> int:
    total = 0
    for folder, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
    return total


class Versions:
    def __init__(self, root: str, now: datetime | None = None):
        self._base = os.path.join(root, FOLDER)
        self._now = now or datetime.now()
        self.kept = 0
        self.limit = min(MAX_BYTES, int(shutil.disk_usage(root).total * MAX_SHARE))
        if copier.is_link(self._base):  # levaria a escrita para fora do destino
            self.limit = 0
        self._sizes = {name: tree_size(os.path.join(self._base, name)) for name in self._old_runs()}
        moment = self._now
        while moment.strftime(_FORMAT) in self._sizes:
            moment += timedelta(seconds=1)
        self._run = moment.strftime(_FORMAT)

    def _old_runs(self) -> list[str]:
        if copier.is_link(self._base):
            return []
        try:
            with os.scandir(self._base) as entries:
                return sorted(e.name for e in entries if e.is_dir(follow_symlinks=False) and _NAME.fullmatch(e.name))
        except OSError:
            return []

    @property
    def used(self) -> int:
        return sum(self._sizes.values())

    def drop_oldest(self) -> bool:
        """Apaga o conjunto mais antigo, nunca o desta passada. Devolve False se não havia nenhum."""
        name = min((n for n in self._sizes if n != self._run), default=None)
        if name is None:
            return False
        del self._sizes[name]
        try:
            _delete_tree(os.path.join(self._base, name))
        except OSError:
            pass  # em uso: sai da conta e fica para a próxima
        return True

    def prune(self) -> None:
        """Aplica o prazo e o limite de espaço, começando pelas mais antigas."""
        oldest = (self._now - MAX_AGE).strftime(_FORMAT)
        while any(n < oldest for n in self._sizes if n != self._run) and self.drop_oldest():
            pass
        while self.used > self.limit and self.drop_oldest():
            pass

    def keep(self, path: str, gem_id: str, relative: str, size: int) -> bool:
        """Guarda o que está em `path`. Devolve False se não couber: aí a cópia nova só o substitui."""
        if size > self.limit:
            return False
        while self.used + size > self.limit:
            if not self.drop_oldest():
                return False
        target = os.path.join(self._base, self._run, gem_id, relative)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(path, target)
        except OSError:
            return False
        self._sizes[self._run] = self._sizes.get(self._run, 0) + size
        self.kept += 1
        return True
