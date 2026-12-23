"""Backup em segundo plano: iniciar, pausar, continuar e parar, inclusive depois de o HD sumir.

O que copiar vem do registro guardado neste PC na hora da exportação, e nunca do plano que está no
destino: um HD externo pode ter sido mexido em outro lugar.
"""
import ctypes
import json
import os
import threading
import time
from collections import deque
from datetime import datetime

import agents
from backup_engine import BackupEngine, Control, Disconnected, DiskFull, Stopped
from cleaner import running_processes
from driver_export import DriverExport

PLAN_NAME = "Format_Master_Plan.json"
REGISTRY_NAME = "Registro_de_Backup.json"
RECONNECT_SECONDS = 2
SPEED_WINDOW = 8  # segundos usados na conta da velocidade

# Os mesmos do Wait-AppsClosed no backup.ps1
_APPS = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "firefox.exe": "Firefox",
         "code.exe": "VS Code", "antigravity.exe": "Antigravity", "agy.exe": "Antigravity (terminal)"}

_ES_CONTINUOUS, _ES_SYSTEM_REQUIRED = 0x80000000, 0x1


def open_apps() -> list[str]:
    """Programas abertos que mudam ou prendem arquivos do backup."""
    running = running_processes()
    return [label for process, label in _APPS.items() if process in running]


def package_id(folder: str) -> str | None:
    """`backup_id` do pacote que está na pasta, ou None se ela não estiver acessível."""
    try:
        with open(os.path.join(folder, PLAN_NAME), "r", encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError):
        return None
    return plan.get("backup_id") if isinstance(plan, dict) else None


class Registry:
    """Pacotes gerados neste PC, um por destino. A unidade é reconhecida pelo número de série, porque
    a letra pode mudar a cada conexão."""

    _lock = threading.Lock()

    def __init__(self, path: str):
        self._path = path

    @staticmethod
    def _key(destination: dict) -> str:
        return destination.get("volume") or destination["id"]

    def _read(self) -> dict:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                packages = json.load(f)["packages"]
        except (OSError, ValueError, KeyError, TypeError):
            return {}
        return packages if isinstance(packages, dict) else {}

    def _write(self, packages: dict) -> None:
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        temp = self._path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump({"packages": packages}, f, ensure_ascii=False, indent=2)
        os.replace(temp, self._path)

    @property
    def empty(self) -> bool:
        with self._lock:
            return not self._read()

    def remember(self, destination: dict, plan: dict) -> None:
        """Guarda o pacote recém-exportado, mantendo o que já se sabia do destino."""
        with self._lock:
            packages = self._read()
            key = self._key(destination)
            packages[key] = {**packages.get(key, {}), "volume": destination.get("volume"),
                             "label": destination["label"], "backup_id": plan["backup_id"],
                             "created_at": plan["created_at"], "gems": plan["gems"]}
            self._write(packages)

    def find(self, destination: dict) -> dict | None:
        """O pacote gerado para este destino, se for mesmo o que está gravado nele."""
        with self._lock:
            package = self._read().get(self._key(destination))
        if not package or package.get("backup_id") != package_id(destination["path"]):
            return None
        return package

    def update(self, destination: dict, **changes) -> None:
        with self._lock:
            packages = self._read()
            package = packages.get(self._key(destination))
            if package:
                package.update(changes)
                self._write(packages)


class AutoOffers:
    """Backup automático: qual disco acabou de ser conectado e ainda não teve resposta.

    Só oferece. Quem começa é a tela, depois do aviso; com o app fechado, nada acontece.
    """

    def __init__(self):
        self._answered: set[str] = set()

    def answer(self, destination: dict) -> None:
        """A pessoa começou, recusou ou acabou de configurar: não perguntar até reconectar."""
        if destination.get("volume"):
            self._answered.add(destination["volume"])

    def pending(self, connected: list[dict], packages: dict[str, dict]) -> set[str]:
        """IDs dos destinos a oferecer. `packages` traz o pacote de cada destino pelo ID."""
        self._answered &= {d["volume"] for d in connected if d.get("volume")}
        return {d["id"] for d in connected if d["id"] in packages and packages[d["id"]].get("auto")
                and d.get("volume") and d["volume"] not in self._answered}


def _with_credentials(gem: dict) -> dict:
    """Um pacote gerado por uma versão antiga pode não conhecer o login de um agente mais novo."""
    if gem["kind"] != "dir":
        return gem
    known = gem.get("credentials", [])
    found = agents.credentials_in(gem["path"], os.path.expanduser("~"))
    return {**gem, "credentials": list(dict.fromkeys([*known, *found]))}


class _Speed:
    """Velocidade média dos últimos segundos, calculada a cada consulta da tela."""

    def __init__(self):
        self._samples: deque[tuple[float, int]] = deque()

    def reset(self) -> None:
        self._samples.clear()

    def measure(self, done: int) -> float | None:
        now = time.monotonic()
        self._samples.append((now, done))
        while now - self._samples[0][0] > SPEED_WINDOW:
            self._samples.popleft()
        elapsed = now - self._samples[0][0]
        return (done - self._samples[0][1]) / elapsed if elapsed >= 1 else None


class BackupJob:
    """Um backup por vez. `destinations` devolve as unidades conectadas agora."""

    def __init__(self):
        self._lock = threading.Lock()
        self._reset()

    def _reset(self) -> None:
        self._status = "idle"  # idle | running | disconnected | done | stopped | error
        self._engine: BackupEngine | None = None
        self._control = Control()
        self._speed = _Speed()
        self._destination: dict = {}
        self._names: dict[str, str | None] = {}
        self._error: str | None = None
        self._drivers: DriverExport | None = None
        self._started_at: str | None = None
        # O que as passadas anteriores copiaram, antes de o HD sumir
        self._carried_bytes = self._carried_files = self._carried_versions = 0

    @property
    def active(self) -> bool:
        return self._status in ("running", "disconnected")

    def start(self, destination: dict, package: dict, registry: Registry, destinations,
              with_drivers: bool = False) -> bool:
        with self._lock:
            if self.active:
                return False
            drivers = self._unfinished_drivers(destination, with_drivers)
            self._reset()
            self._status = "running"
            self._destination = destination
            self._names = {g["gem_id"]: g.get("name") for g in package["gems"]}
            self._started_at = datetime.now().isoformat(timespec="seconds")
            if with_drivers and not drivers:  # o Windows pede a permissão agora, com a pessoa na frente do PC
                drivers = DriverExport(self._drivers_folder(destination))
            self._drivers = drivers
        threading.Thread(target=self._run, args=(package, registry, destinations), daemon=True).start()
        return True

    @staticmethod
    def _drivers_folder(destination: dict) -> str:
        return os.path.join(destination["path"], "Drivers")

    def _unfinished_drivers(self, destination: dict, again: bool) -> DriverExport | None:
        """Parar a cópia não fecha o DISM: ao continuar, espera a mesma exportação em vez de abrir outra."""
        drivers = self._drivers
        if self._status not in ("stopped", "error") or not drivers \
                or drivers.folder != self._drivers_folder(destination):
            return None
        return drivers if not again or not drivers.finished else None

    def pause(self) -> None:
        self._control.pause()

    def resume(self) -> None:
        self._speed.reset()
        self._control.resume()

    def stop(self) -> None:
        self._control.stop()

    # --- Execução -----------------------------------------------------------------

    def _run(self, package: dict, registry: Registry, destinations) -> None:
        # Pede ao Windows para não suspender o PC enquanto esta thread copia; vale só enquanto ela existir
        ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
        try:
            self._copy(package, registry, destinations)
        except Stopped:
            self._status = "stopped"
        except DiskFull as e:
            self._fail(f"Não cabe no destino ({e}). Libere espaço ou desmarque pastas e tente de novo.")
        except Exception as e:  # sem isto, a tela ficaria "copiando" para sempre
            self._fail(f"O backup parou por um erro: {e}")

    def _fail(self, message: str) -> None:
        self._error = message
        self._status = "error"

    def _wait_drivers(self) -> str:
        """Como o backup.ps1 registra: ok, failed ou skipped (sem permissão)."""
        while not self._drivers.finished:
            self._control.wait(.3)
        return {"ok": "ok", "refused": "skipped"}.get(self._drivers.status, "failed")

    def _copy(self, package: dict, registry: Registry, destinations) -> None:
        gems = [_with_credentials(gem) for gem in package["gems"]]
        suspects = [tuple(s) for s in package.get("suspects") or []]
        while True:
            root = self._destination["path"]
            engine = BackupEngine(gems, package["backup_id"], root, control=self._control, suspects=suspects,
                                  max_file=self._destination.get("max_file"),
                                  drivers=self._wait_drivers if self._drivers else None,
                                  alive=lambda: package_id(root) == package["backup_id"])
            with self._lock:  # a tela nunca soma a mesma passada duas vezes
                if self._engine:
                    self._carried_bytes += self._engine.copied_bytes
                    self._carried_files += self._engine.copied_files
                    self._carried_versions += self._engine.versions.kept if self._engine.versions else 0
                self._engine = engine
            try:
                engine.run()
            except Disconnected:
                suspects = [*engine.suspects, *engine.recent()]
                # No disco do PC: a pessoa pode fechar o app e reconectar o HD amanhã
                registry.update(self._destination, suspects=suspects)
                self._status = "disconnected"
                self._destination = self._wait_for_drive(package, destinations)
                self._speed.reset()
                self._status = "running"
            except (Stopped, DiskFull):
                registry.update(self._destination, suspects=engine.suspects)
                raise
            else:
                break
        registry.update(self._destination, suspects=[],
                        last_finished=datetime.now().isoformat(timespec="seconds"))
        self._status = "done"

    def _wait_for_drive(self, package: dict, destinations) -> dict:
        """Espera a mesma unidade voltar, com qualquer letra. Outro HD com a mesma letra não serve."""
        while True:
            self._control.wait(RECONNECT_SECONDS)
            for drive in destinations():
                if (drive["id"] == self._destination["id"] or drive.get("volume")) \
                        and drive.get("volume") == self._destination.get("volume") \
                        and package_id(drive["path"]) == package["backup_id"]:
                    return drive

    # --- Estado para a tela -------------------------------------------------------

    def snapshot(self) -> dict:
        with self._lock:
            engine, status = self._engine, self._status
            if status == "running" and self._control.paused:
                status = "paused"
            items = engine.items if engine else []
            total = self._carried_bytes + sum(i.copy_bytes for i in items)
            done = self._carried_bytes + sum(i.done_bytes for i in items)
            copying = status == "running" and engine is not None and engine.phase == "copying"
            versions = engine.versions if engine else None
            speed = self._speed.measure(done) if copying else None
            return {
                "status": status,
                "phase": engine.phase if engine else "starting",
                "destination": self._destination.get("id"),
                "label": self._destination.get("label"),
                "started_at": self._started_at,
                "error": self._error,
                "current": engine.current if engine else "",
                "total_bytes": total,
                "done_bytes": done,
                "copied_files": self._carried_files + (engine.copied_files if engine else 0),
                "versions": self._carried_versions + (versions.kept if versions else 0),
                "checked": engine.checked if engine else 0,
                "to_check": engine.to_check if engine else 0,
                "sample": engine.sample if engine else None,
                "drivers": self._drivers.status if self._drivers else None,
                "speed": speed,
                "seconds_left": round((total - done) / speed) if speed else None,
                "items": [{
                    "gem_id": i.gem_id, "name": self._names.get(i.gem_id), "status": i.status,
                    "files": i.files, "bytes": i.bytes, "to_copy": i.to_copy, "copy_bytes": i.copy_bytes,
                    "done_bytes": i.done_bytes, "done_files": i.done_files,
                    "error_count": i.error_count, "errors": i.errors,
                } for i in items],
            }
