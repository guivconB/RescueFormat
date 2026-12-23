import functools
import json
import os
import shutil
import threading
import uuid
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

import agents
import backup_job
import bookmarks
import cleaner
import cleanup_actions
import offline_guide
import repos
import scanner
import vault
from drives import list_drives, max_file_size, on_windows_disk
from scanner import NO_WINDOWS_KEY, fast_scan, folder_size
from security import BUNDLE_ROOT, FROZEN, PROJECT_ROOT, LocalOnlyMiddleware, load_or_create_token, resolve_scan_path

DEFAULT_EXPORT_DIR = os.path.join(PROJECT_ROOT, "Arquivos_de_Backup_Gerados")
SCRIPTS_DIR = (
    os.path.join(BUNDLE_ROOT, "backend", "scripts")
    if FROZEN
    else os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")
)
FRONTEND_DIST = os.path.join(BUNDLE_ROOT, "frontend", "dist")
PLAN_NAME = backup_job.PLAN_NAME
SECRETS_NAME = "Segredos.enc"
PROGRAMS_NAME = "programas.json"
GUIDE_NAME = "Guia_de_Sobrevivencia.html"
RESULT_NAME = "Resultado_Backup.json"  # gravado pelo backup.ps1 e pelo backup_engine.py
# Espaço reservado para os drivers exportados pelo DISM
DRIVERS_RESERVE = 2 * 1024**3

_APP_TOKEN = load_or_create_token()
app = FastAPI(title="RescueFormat API", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(LocalOnlyMiddleware, token=_APP_TOKEN)

# Resultado da última varredura. A exportação usa SEMPRE estes dados, nunca
# dados enviados pelo navegador; o navegador só escolhe o que tirar da lista.
_last_scan: dict | None = None
# Pasta do último backup aberto no Modo Pós-Formatação
_loaded_dir: str | None = None
# Resultado da última varredura do Modo Limpeza. A limpeza (fase seguinte) vai usar os
# caminhos guardados aqui; o navegador só manda os IDs dos itens escolhidos.
_last_cleanup: dict | None = None


class _ScanJob:
    """Controla o estado e o progresso em tempo real de uma varredura em segundo plano."""

    def __init__(self):
        self._lock = threading.Lock()
        self._state = {"status": "idle", "done": 0, "total": 0, "pct": 0, "step": "", "data": None, "error": None}

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, total: int, initial_step: str, worker) -> bool:
        with self._lock:
            if self._state["status"] == "running":
                return False
            self._state = {"status": "running", "done": 0, "total": total, "pct": 0, "step": initial_step,
                           "data": None, "error": None}

        def progress(done: int, step_total: int, step: str) -> None:
            pct = round(100 * done / step_total) if step_total else 0
            with self._lock:
                self._state.update(done=done, total=step_total, pct=min(99, pct), step=step)

        def run() -> None:
            try:
                data = worker(progress)
            except Exception as e:
                with self._lock:
                    self._state.update(status="error", error=str(e), step="Erro na varredura.")
                return
            with self._lock:
                self._state.update(status="done", done=self._state["total"], pct=100, step="Concluído!", data=data)

        threading.Thread(target=run, daemon=True).start()
        return True


_scan_job = _ScanJob()
_cleanup_job = _ScanJob()
_backup_job = backup_job.BackupJob()
_offers = backup_job.AutoOffers()
_package_lock = threading.Lock()


def _one_at_a_time(route):
    """Gerar um pacote e começar uma cópia mexem no mesmo plano: um espera o outro terminar."""
    @functools.wraps(route)
    def run(*args, **kwargs):
        with _package_lock:
            return route(*args, **kwargs)
    return run


def _registry() -> backup_job.Registry:
    return backup_job.Registry(os.path.join(DEFAULT_EXPORT_DIR, backup_job.REGISTRY_NAME))


class ScanRequest(BaseModel):
    path: str | None = Field(None, max_length=1024)
    max_depth: int = Field(5, ge=1, le=10)


class ExportRequest(BaseModel):
    # Senha para criptografar as senhas de Wi-Fi e a chave do Windows.
    # Vazia/ausente = esses dados não são salvos.
    password: str | None = Field(None, max_length=256)
    # "project" (pasta do projeto) ou a raiz de uma unidade listada em /api/drives, ex.: "E:\\"
    destination: str = Field("project", max_length=16)
    excluded_gems: list[str] = Field(default_factory=list, max_length=500)
    # Itens de "O que ficou de fora" que o usuário quer levar. Só IDs: os caminhos vêm de _last_scan.
    included_extras: list[str] = Field(default_factory=list, max_length=500)
    excluded_packages: list[str] = Field(default_factory=list, max_length=5000)
    excluded_bookmarks: list[str] = Field(default_factory=list, max_length=500)


class CleanupPreviewRequest(BaseModel):
    item_ids: list[str] = Field(..., min_length=1, max_length=500)


class CleanupRunRequest(BaseModel):
    preview_id: str = Field(..., min_length=1, max_length=64)


class CleanupAdminRequest(BaseModel):
    tasks: list[str] = Field(..., min_length=1, max_length=10)


class CleanupOpenRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=128)


class UnlockRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


class RepoOpenRequest(BaseModel):
    repo_id: str = Field(..., min_length=1, max_length=64)


class BackupAutoRequest(BaseModel):
    destination: str = Field(..., max_length=16)
    enabled: bool


class BackupDestinationRequest(BaseModel):
    destination: str = Field(..., max_length=16)


class BackupStartRequest(BaseModel):
    destination: str = Field(..., max_length=16)
    # A pessoa viu a lista de programas abertos e quis continuar assim mesmo
    ignore_open_apps: bool = False
    # Exporta também os drivers: o Windows pede permissão de administrador só para isso
    drivers: bool = False


class BackupOpenRequest(BaseModel):
    destination: str | None = Field(None, max_length=16)


@app.post("/api/scan")
def scan_directory(req: ScanRequest):
    """Rota para iniciar a varredura do disco."""
    global _last_scan
    try:
        path = resolve_scan_path(req.path)
    except ValueError as e:
        raise HTTPException(400, str(e))
    data = fast_scan(path, req.max_depth)
    data["bookmarks"] = bookmarks.discover()
    _last_scan = data
    return {"status": "success", "data": data}


@app.post("/api/scan/start")
def start_scan_directory(req: ScanRequest):
    """Inicia a varredura de pré-formatação em segundo plano com progresso."""
    global _last_scan
    try:
        path = resolve_scan_path(req.path)
    except ValueError as e:
        raise HTTPException(400, str(e))

    def worker(on_progress):
        global _last_scan
        data = fast_scan(path, req.max_depth, on_progress=on_progress)
        data["bookmarks"] = bookmarks.discover()
        _last_scan = data
        return data

    started = _scan_job.start(scanner.SCAN_STEPS, "Iniciando varredura do sistema...", worker)
    return {"status": "started" if started else "running"}


@app.get("/api/scan/status")
def get_scan_status():
    """Devolve o progresso atual da varredura de pré-formatação."""
    return _scan_job.snapshot()


def _destination(destination_id: str) -> dict:
    found = next((d for d in _destinations() if d["id"] == destination_id), None)
    if found is None:
        raise HTTPException(400, "Destino inválido. Atualize a lista de unidades e escolha de novo.")
    return found


def _destinations() -> list[dict]:
    try:
        project_free = shutil.disk_usage(PROJECT_ROOT).free
    except OSError:
        project_free = 0
    project_drive = os.path.splitdrive(PROJECT_ROOT)[0]
    # system_disk: a unidade do Windows, que a formatação apaga sempre.
    # windows_disk: o disco físico do Windows, com todas as partições dele (None = não deu para saber).
    project = {
        "id": "project",
        "label": "Pasta do projeto",
        "path": DEFAULT_EXPORT_DIR,
        "free": project_free,
        "removable": False,
        "system_disk": project_drive.upper() == os.environ.get("SystemDrive", "C:").upper(),
        "windows_disk": on_windows_disk(project_drive),
        "max_file": max_file_size(project_drive + "\\"),
    }
    return [project] + [{**d, "system_disk": False} for d in list_drives()]


def _has_content(folder: str) -> bool:
    try:
        with os.scandir(folder) as entries:
            return any(entries)
    except OSError:
        return False


@app.get("/api/drives")
def get_drives():
    """Onde o backup pode ser gravado, com o espaço livre de cada lugar."""
    drives = [{**d, "has_vault": os.path.isfile(os.path.join(d["path"], SECRETS_NAME)),
               "has_drivers": _has_content(os.path.join(d["path"], "Drivers")),
               "has_backup": _has_content(os.path.join(d["path"], "Pastas"))} for d in _destinations()]
    return {"status": "success", "drives": drives, "drivers_reserve": DRIVERS_RESERVE}


def _scanned_repos() -> list[dict]:
    if _last_scan is None:
        raise HTTPException(409, "Nenhuma varredura nesta sessão. Clique em 'Mapear Sistema Agora' e tente de novo.")
    return _last_scan.get("repos") or []


@app.post("/api/repos/check")
def check_repos():
    """Confere de novo os projetos Git já encontrados, sem refazer a varredura."""
    partitions = {r["id"]: r.get("partition", False) for r in _scanned_repos()}
    found = [{**r, "partition": partitions[r["id"]]}
             for r in repos.inspect_all([r["path"] for r in _scanned_repos()]) if r["error"] != "missing"]
    _last_scan["repos"] = found
    return {"status": "success", "repos": found}


@app.post("/api/repos/open")
def open_repo(req: RepoOpenRequest):
    """Abre no Explorador a pasta de um projeto Git da última varredura."""
    repo = next((r for r in _scanned_repos() if r["id"] == req.repo_id), None)
    if repo is None:
        raise HTTPException(400, "Projeto desconhecido. Refaça a varredura.")
    try:
        cleanup_actions.open_in_explorer(repo["path"])
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    return {"status": "success"}


def _repos_at_risk(plan: dict) -> tuple[list[dict], list[dict] | None]:
    """Projetos com trabalho que só existe neste PC e que não estão no pacote. Confere na hora, porque
    a pessoa pode ter feito o push depois da varredura. Sem varredura nesta sessão, vale o que o
    plano registrou: os caminhos de um plano lido do disco não são usados para rodar o Git.
    Devolve os projetos em risco e a lista da varredura atualizada (None sem varredura)."""
    def risky(repo: dict) -> bool:
        return bool(repo.get("pending") or repo.get("error")) and repo.get("error") != "missing"

    live = _last_scan is not None and "repos" in _last_scan
    known = _last_scan["repos"] if live else plan.get("repos") or []
    outside = [r for r in known if risky(r) and not r.get("partition")
               and not scanner.is_covered(r["path"], plan.get("gems") or [])]
    if live and outside:
        fresh = {r["id"]: {**r, "partition": False} for r in repos.inspect_all([r["path"] for r in outside])}
        _last_scan["repos"] = known = [fresh.get(r["id"], r) for r in known]
        outside = [r for r in fresh.values() if risky(r)]
    at_risk = [{"id": r["id"], "name": r["name"], "unverified": bool(r.get("error"))} for r in outside]
    return at_risk, known if live else None


def _extract_secrets(scan: dict, gems: list[dict]) -> dict:
    """O que vai para o cofre. `gems` são as marcadas: sem a pasta do agente, o MCP dele não vai."""
    key = scan.get("windows_key")
    return {
        "windows_key": key if key and key != NO_WINDOWS_KEY else None,
        "wifi_passwords": scan.get("wifi_passwords") or [],
        **agents.read_mcp(gems),
    }


def _copy_scripts(export_dir: str) -> None:
    """Copia os scripts fixos. Os .ps1 vão com BOM (o PowerShell 5 do Windows
    precisa dele para ler acentos) e os .bat com quebra de linha do Windows."""
    for name in os.listdir(SCRIPTS_DIR):
        with open(os.path.join(SCRIPTS_DIR, name), "r", encoding="utf-8") as f:
            text = f.read()
        encoding = "utf-8-sig" if name.endswith(".ps1") else "utf-8"
        with open(os.path.join(export_dir, name), "w", encoding=encoding, newline="\r\n") as f:
            f.write(text.replace("\r\n", "\n"))


def _select_extras(scan: dict, ids: list[str]) -> list[dict]:
    """Troca os IDs enviados pelo navegador pelos itens achados na última varredura."""
    available = {e["gem_id"]: e for e in scan.get("uncovered") or [] if e["group"] in scanner.SELECTABLE_GROUPS}
    wanted = list(dict.fromkeys(ids))  # sem repetidos, na mesma ordem
    if any(i not in available for i in wanted):
        raise HTTPException(400, "Item extra desconhecido. Refaça a varredura e escolha de novo.")
    return [available[i] for i in wanted]


def _not_included(scan: dict, excluded_gems: set, extras: list[dict]) -> list[dict]:
    """O que não vai para o backup: gems desmarcadas e itens fora da lista que não foram escolhidos."""
    chosen = {e["gem_id"] for e in extras}
    items = []
    for gem in scan.get("gems", []):
        if gem["gem_id"] not in excluded_gems:
            continue
        item = {"name": offline_guide.gem_name(gem), "path": gem["path"], "size": gem.get("size", 0),
                "group": "unselected"}
        parent = next((e for e in extras if gem["path"] in e.get("exclude", ())), None)
        if parent:  # a pasta de fora vai para o backup, mas sem esta parte
            item["inside"] = parent["name"]
        items.append(item)
    items += [{k: e[k] for k in ("name", "path", "size", "group", "engine") if k in e}
              for e in scan.get("uncovered") or [] if e["gem_id"] not in chosen]
    return sorted(items, key=lambda i: i["size"], reverse=True)


def _selection(scan: dict, req: ExportRequest) -> dict:
    """IDs do que estava marcado na tela. A verificação devolve esta lista, e a tela compara com o
    que está marcado agora: o selo só vale se tudo o que está marcado entrou no pacote."""
    def kept(items, key, excluded):
        return [i[key] for i in items if i[key] not in set(excluded)]

    return {
        "gems": kept(scan.get("gems") or [], "gem_id", req.excluded_gems),
        "extras": list(dict.fromkeys(req.included_extras)),
        "packages": kept((scan.get("apps") or {}).get("auto") or [], "id", req.excluded_packages),
        "bookmarks": kept(scan.get("bookmarks") or [], "id", req.excluded_bookmarks),
    }


def _already_copied(export_dir: str, gems: list[dict]) -> int:
    """Quanto desta seleção já está no destino. Cópias antigas de itens que saíram da
    lista continuam ocupando espaço, então não entram na conta."""
    return sum(min(g.get("size", 0), folder_size(os.path.join(export_dir, "Pastas", g["gem_id"]))) for g in gems)


@app.post("/api/export")
@_one_at_a_time
def export_plan(req: ExportRequest):
    """Grava o plano, o cofre de senhas, a lista do winget e os scripts de backup e restauração."""
    if _last_scan is None:
        raise HTTPException(409, "Nenhuma varredura nesta sessão. Clique em 'Mapear Sistema Agora' e tente de novo.")

    password = req.password or ""
    if password and len(password) < vault.MIN_PASSWORD_LENGTH:
        raise HTTPException(400, f"A senha precisa ter pelo menos {vault.MIN_PASSWORD_LENGTH} caracteres.")

    if _backup_job.active:  # trocaria o plano no meio da cópia
        raise HTTPException(409, "Há um backup em andamento. Espere terminar ou pare antes de gerar outro pacote.")
    destination = _destination(req.destination)
    export_dir = destination["path"]

    excluded_gems = set(req.excluded_gems)
    gems = scanner.merge_extras(_last_scan.get("gems", []), excluded_gems,
                                _select_extras(_last_scan, req.included_extras))
    needed = sum(g.get("size", 0) for g in gems) + DRIVERS_RESERVE - _already_copied(export_dir, gems)
    if needed > destination["free"]:
        raise HTTPException(400, f"Espaço insuficiente em {destination['label']}: precisa de "
                                 f"{needed / 1024**3:.1f} GB e há {destination['free'] / 1024**3:.1f} GB livres. "
                                 "Desmarque pastas ou escolha outro destino.")

    excluded_packages = set(req.excluded_packages)
    apps = _last_scan.get("apps", {"auto": [], "manual": []})
    chosen_gems = [g for g in _last_scan.get("gems", []) if g["gem_id"] not in excluded_gems]
    secrets_data = _extract_secrets(_last_scan, chosen_gems)
    has_mcp = bool(secrets_data["mcp_files"] or secrets_data["mcp_servers"])
    has_secret_content = bool(secrets_data["windows_key"] or secrets_data["wifi_passwords"] or has_mcp)
    save_secrets = bool(password) and has_secret_content

    plan = {k: v for k, v in _last_scan.items() if k not in ("windows_key", "wifi_passwords", "uncovered")}
    plan.update({
        "gems": gems,
        "not_included": _not_included(_last_scan, excluded_gems, gems),
        "apps": {"auto": [p for p in apps["auto"] if p["id"] not in excluded_packages], "manual": apps["manual"]},
        "has_secrets": save_secrets,
        "selection": _selection(_last_scan, req),
        # Liga o resultado do backup.ps1 a esta exportação: um resultado antigo não vale.
        "backup_id": uuid.uuid4().hex,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "computer_name": os.environ.get("COMPUTERNAME"),
    })

    try:
        os.makedirs(export_dir, exist_ok=True)
        secrets_path = os.path.join(export_dir, SECRETS_NAME)
        if save_secrets:
            vault.save(secrets_path, secrets_data, password)
        elif os.path.exists(secrets_path):
            os.remove(secrets_path)  # remove cofre de uma exportação anterior

        programs = scanner.winget_export(os.path.join(export_dir, PROGRAMS_NAME), excluded_packages)
        plan["winget_exported"] = programs is not None
        plan["bookmarks"], bookmark_notes = bookmarks.export(
            export_dir, _last_scan.get("bookmarks") or [], req.excluded_bookmarks)
        agents.export_memory(export_dir, chosen_gems)
        with open(os.path.join(export_dir, PLAN_NAME), "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=4, ensure_ascii=False)
        offline_guide.write_guide(os.path.join(export_dir, GUIDE_NAME), plan)
        _copy_scripts(export_dir)
        _registry().remember(destination, plan)
    except OSError as e:
        raise HTTPException(500, f"Não foi possível gravar em {export_dir}: {e}")

    notes = []
    kinds = "senhas de Wi-Fi, chave do Windows e servidores MCP" if has_mcp else "senhas de Wi-Fi e chave do Windows"
    if save_secrets:
        notes.append(f"{kinds} no cofre criptografado")
    elif has_secret_content:
        notes.append(f"{kinds} NÃO salvos (sem senha)")
    if programs is None:
        notes.append("lista do winget não gerada (winget indisponível)")
    notes += bookmark_notes
    message = f"Plano exportado em {export_dir}. Agora falta copiar os arquivos"
    if notes:
        message += " (" + "; ".join(notes) + ")"
    return {
        "status": "success",
        "message": message + ".",
        "export_dir": export_dir,
        "secrets_saved": save_secrets,
        "programs": programs,
        "selection": plan["selection"],
    }


def _find_backups() -> list[str]:
    """Pastas de backup existentes: a do projeto e a de cada unidade."""
    candidates = [DEFAULT_EXPORT_DIR] + [d["path"] for d in list_drives()]
    return [c for c in candidates if os.path.isfile(os.path.join(c, PLAN_NAME))]


@app.get("/api/load")
def load_plan():
    """
    Chamado no 'Modo Pós-Formatação'. Procura o backup mais recente (na pasta do
    projeto ou em qualquer pen drive/HD) e devolve o Guia de Sobrevivência.
    """
    global _loaded_dir
    found = _find_backups()
    if not found:
        return {"status": "not_found", "mode": "scanner", "message": "Nenhum plano encontrado. Você está no Modo Pré-Formatação."}
    backup_dir = max(found, key=lambda d: os.path.getmtime(os.path.join(d, PLAN_NAME)))
    try:
        with open(os.path.join(backup_dir, PLAN_NAME), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"Erro ao ler plano: {e}")
    _loaded_dir = backup_dir
    data["has_secrets"] = bool(data.get("has_secrets")) and os.path.exists(os.path.join(backup_dir, SECRETS_NAME))
    data["backup_dir"] = backup_dir
    return {"status": "success", "mode": "recovery", "data": data}


@app.post("/api/unlock")
def unlock_secrets(req: UnlockRequest):
    """Descriptografa as senhas de Wi-Fi e a chave do Windows salvas no export."""
    secrets_path = os.path.join(_loaded_dir or DEFAULT_EXPORT_DIR, SECRETS_NAME)
    if not os.path.exists(secrets_path):
        raise HTTPException(404, "Nenhum arquivo de senhas encontrado.")
    try:
        data = vault.load(secrets_path, req.password)
    except vault.WrongPassword:
        raise HTTPException(401, "Senha incorreta.")
    except (OSError, ValueError, KeyError) as e:
        raise HTTPException(500, f"Arquivo de senhas corrompido: {e}")
    return {"status": "success", "data": data}


@app.post("/api/cleanup/scan")
def scan_cleanup():
    """Modo Limpeza: mostra o que pode ser limpo ou movido. Só leitura, não apaga nada."""
    global _last_cleanup
    data = cleaner.cleanup_scan()
    _last_cleanup = data
    return {"status": "success", "data": data}


@app.post("/api/cleanup/scan/start")
def start_scan_cleanup():
    """Inicia a análise do Modo Limpeza em segundo plano com progresso."""
    def worker(on_progress):
        global _last_cleanup
        data = cleaner.cleanup_scan(on_progress=on_progress)
        _last_cleanup = data
        return data

    started = _cleanup_job.start(15, "Iniciando análise do PC...", worker)
    return {"status": "started" if started else "running"}


@app.get("/api/cleanup/scan/status")
def get_cleanup_scan_status():
    """Devolve o progresso atual da análise do Modo Limpeza."""
    return _cleanup_job.snapshot()


def _read_backup_result(export_dir: str, plan: dict) -> dict | None:
    """Resultado gravado pela cópia, ou None se não há um válido para este plano."""
    try:
        with open(os.path.join(export_dir, RESULT_NAME), "r", encoding="utf-8") as f:
            result = json.load(f)
    except (OSError, ValueError):  # ainda não rodou, ou foi interrompido no meio da gravação
        return None
    if not isinstance(result, dict) or not plan.get("backup_id") or result.get("backup_id") != plan["backup_id"]:
        return None
    return result


_LOCATION_DETAILS = {
    "outside": "OK",
    "system": "Está no disco que será formatado",
    "same_disk": "É outra partição do disco físico do Windows",
    "unknown": "O Windows não informou em que disco físico a unidade fica",
}


@app.post("/api/backup/start")
@_one_at_a_time
def start_backup(req: BackupStartRequest):
    """Copia para o destino o último pacote gerado para ele. Continua de onde parou, se for o caso."""
    if _backup_job.active:
        return {"status": "running"}
    destination = _destination(req.destination)
    package = _registry().find(destination)
    if package is None:
        raise HTTPException(409, "O pacote deste destino não foi gerado neste PC por esta versão. Gere o pacote de novo.")
    if not req.ignore_open_apps:
        apps = backup_job.open_apps()
        if apps:
            return {"status": "apps_open", "apps": apps}
    started = _backup_job.start(destination, package, _registry(), _destinations, req.drivers)
    _offers.answer(destination)
    return {"status": "started" if started else "running"}


@app.get("/api/backup/known")
def get_known_backups():
    """Destinos conectados com um pacote gerado neste PC: dá para atualizar a cópia sem mapear de novo."""
    registry = _registry()
    if registry.empty:
        return {"status": "success", "backups": []}
    destinations = _destinations()
    found = [(d, package) for d in destinations if (package := registry.find(d))]
    # Durante uma cópia o HD pode sair e voltar: isso não conta como uma conexão nova
    offers = set() if _backup_job.active else _offers.pending(destinations, {d["id"]: p for d, p in found})
    apps = backup_job.open_apps() if offers else []
    return {"status": "success", "backups": [{
        "destination": d["id"],
        "label": d["label"],
        "created_at": package["created_at"],
        "last_finished": package.get("last_finished"),
        # Terminado antes de o pacote atual ser gerado não vale: a seleção pode ter mudado
        "finished": (package.get("last_finished") or "") >= package["created_at"],
        "items": len(package["gems"]),
        # Sem número de série não dá para reconhecer o disco quando ele voltar
        "can_auto": bool(d.get("volume")),
        "auto": bool(package.get("auto")),
        "offer": d["id"] in offers,
        "apps": apps if d["id"] in offers else [],
    } for d, package in found]}


@app.post("/api/backup/auto")
def set_auto_backup(req: BackupAutoRequest):
    """Liga ou desliga o backup automático deste disco."""
    destination = _destination(req.destination)
    if not destination.get("volume"):
        raise HTTPException(400, "O backup automático só funciona em um pen drive ou HD.")
    if _registry().find(destination) is None:
        raise HTTPException(409, "Faça o primeiro backup neste disco antes de ligar o automático.")
    _registry().update(destination, auto=req.enabled)
    _offers.answer(destination)  # acabou de escolher: a primeira oferta fica para a próxima conexão
    return {"status": "success"}


@app.post("/api/backup/auto/dismiss")
def dismiss_auto_backup(req: BackupDestinationRequest):
    """'Agora não': só volta a perguntar quando o disco for conectado de novo."""
    _offers.answer(_destination(req.destination))
    return {"status": "success"}


@app.get("/api/backup/status")
def get_backup_status():
    """Andamento do backup, item por item."""
    return _backup_job.snapshot()


@app.post("/api/backup/pause")
def pause_backup():
    _backup_job.pause()
    return _backup_job.snapshot()


@app.post("/api/backup/resume")
def resume_backup():
    _backup_job.resume()
    return _backup_job.snapshot()


@app.post("/api/backup/stop")
def stop_backup():
    _backup_job.stop()
    return _backup_job.snapshot()


@app.get("/api/backup/verify")
def verify_backup(destination: str = Query("project", max_length=16)):
    """Confere se o pacote gerado e a cópia, feita pelo app ou pelo Realizar_Backup.bat, estão completos."""
    dest = _destination(destination)
    export_dir = dest["path"]
    plan_path = os.path.join(export_dir, PLAN_NAME)
    if not os.path.isfile(plan_path):
        return {"status": "success", "exists": False, "ready": False, "copy_complete": False,
                "export_dir": export_dir,
                "copied_gems": 0, "expected_gems": 0, "drivers_count": 0, "has_log": False,
                "missing_gems": [], "problems": [], "checks": []}
    try:
        with open(plan_path, "r", encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"Erro ao ler o plano no destino: {e}")

    # Sem a seleção gravada não dá para saber se o pacote tem tudo o que está marcado na tela
    outdated_package = not plan.get("backup_id") or not isinstance(plan.get("selection"), dict)
    # A pasta existir não prova nada: a cópia pode ter parado no meio. Só vale o que
    # a cópia registrou como feito sem erro nesta exportação.
    gems = plan.get("gems") or []
    result = _read_backup_result(export_dir, plan)
    finished = bool(result and result.get("finished") is True)
    statuses = {i.get("gem_id"): i.get("status") for i in (result or {}).get("items") or []}
    problems = []
    for g in gems:
        gid = g.get("gem_id") or ""
        status = statuses.get(gid, "not_run")
        if status == "ok" and not os.path.isdir(os.path.join(export_dir, "Pastas", gid)):
            status = "not_found"
        if status == "failed" and dest.get("max_file") and g.get("largest", 0) > dest["max_file"]:
            status = "too_big"  # rodar de novo não resolve: o formato do disco não aceita o arquivo
        if status != "ok":
            problem = {"gem_id": gid, "reason": status}
            if g.get("name"):  # item extra: o ID não diz nada ao usuário
                problem["name"] = g["name"]
            problems.append(problem)
    missing_gems = [p["gem_id"] for p in problems]
    copied_gems = len(gems) - len(problems)

    drivers_dir = os.path.join(export_dir, "Drivers")
    drivers_count = 0
    if os.path.isdir(drivers_dir):
        for _, _, files in os.walk(drivers_dir):
            drivers_count += sum(1 for name in files if name.lower().endswith(".inf"))

    has_guide = os.path.isfile(os.path.join(export_dir, GUIDE_NAME))
    has_scripts = all(os.path.isfile(os.path.join(export_dir, s)) for s in ("Realizar_Backup.bat", "Restaurar_Tudo.bat"))
    has_secrets_ok = (not plan.get("has_secrets")) or os.path.isfile(os.path.join(export_dir, SECRETS_NAME))
    has_log = os.path.isfile(os.path.join(export_dir, "backup.log"))
    saved_bookmarks = plan.get("bookmarks") or []
    missing_bookmarks = [b for b in saved_bookmarks if not os.path.isfile(
        os.path.join(export_dir, bookmarks.FOLDER_NAME, os.path.basename(b.get("file") or "")))]
    gems_ok = finished and not problems and not outdated_package
    if outdated_package:
        gems_detail = "Pacote de uma versão antiga; gere de novo e faça o backup"
    elif result is None:
        gems_detail = "Ainda não copiadas nesta exportação"
    elif not finished:
        gems_detail = f"{copied_gems} de {len(gems)} copiadas; o backup ainda está rodando ou foi interrompido"
    else:
        gems_detail = f"{copied_gems} de {len(gems)} copiadas sem erro"
    drivers_failed = bool(result) and result.get("drivers") == "failed"
    # Um backup feito pelo .bat não tem amostragem: isso não derruba o selo. Já uma diferença marca o item como
    # "corrupted" no resultado, e ele deixa de contar como copiado.
    sample = (result or {}).get("sample") if finished else None
    sample = sample if isinstance(sample, dict) else {}
    sample_ok = bool(sample.get("files")) and not sample.get("different")
    sample_detail = (f"{sample['different']} arquivo(s) diferente(s) do original; faça o backup de novo"
                     if sample.get("different") else
                     f"{sample['files']} arquivo(s) iguais ao original" if sample_ok else
                     "Não conferido (opcional; o botão Fazer backup agora confere)")
    copy_complete = gems_ok and has_scripts and has_guide and has_secrets_ok and not missing_bookmarks
    # Cópia completa no disco do Windows não protege nada: a formatação apagaria o backup. Outra
    # partição do mesmo disco físico também não serve, porque a instalação pode apagar todas.
    location = ("system" if dest["system_disk"] else "outside" if dest["windows_disk"] is False
                else "same_disk" if dest["windows_disk"] else "unknown")
    ready = copy_complete and location == "outside"

    checks = [
        {"id": "plan", "label": "Plano e scripts de restauração", "ok": has_scripts,
         "detail": "OK" if has_scripts else "Arquivos .bat ausentes"},
        {"id": "guide", "label": "Guia HTML offline (Guia_de_Sobrevivencia.html)", "ok": has_guide,
         "detail": "OK" if has_guide else "Ausente"},
        {"id": "secrets", "label": "Cofre criptografado (Segredos.enc)", "ok": has_secrets_ok,
         "detail": "Protegido com senha" if (plan.get("has_secrets") and has_secrets_ok)
         else ("Não incluído (opcional)" if not plan.get("has_secrets") else "Ausente!")},
        {"id": "bookmarks", "label": "Favoritos do navegador", "ok": not missing_bookmarks,
         "detail": f"{len(missing_bookmarks)} arquivo(s) ausente(s); gere o pacote de novo" if missing_bookmarks
         else f"{len(saved_bookmarks)} perfil(is) salvo(s)" if saved_bookmarks
         else "Nenhum incluído"},
        {"id": "gems", "label": "Pastas copiadas", "ok": gems_ok,
         "detail": gems_detail},
        {"id": "drivers", "label": "Drivers exportados (DISM)", "ok": drivers_count > 0 and not drivers_failed,
         "optional": True,
         "detail": "A exportação falhou; faça o backup de novo com os drivers" if drivers_failed
         else f"{drivers_count} driver(s) (.inf)" if drivers_count > 0
         else "Não exportados (precisa da permissão de administrador)"},
        {"id": "sample", "label": "Conteúdo conferido por amostragem", "ok": sample_ok, "detail": sample_detail,
         "optional": not sample.get("different")},
        {"id": "location", "label": "Backup fora do disco do Windows", "ok": location == "outside",
         "detail": _LOCATION_DETAILS[location]},
    ]
    not_included = plan.get("not_included") or []
    repos_at_risk, scanned_repos = _repos_at_risk(plan)
    return {
        "status": "success",
        "exists": True,
        # O botão do app só copia pacotes gerados neste PC
        "can_copy": not outdated_package and _registry().find(dest) is not None,
        "ready": ready,
        "selection": None if outdated_package else plan["selection"],
        "copy_complete": copy_complete,
        "location": location,
        "export_dir": export_dir,
        "copied_gems": copied_gems,
        "expected_gems": len(gems),
        "drivers_count": drivers_count,
        "has_log": has_log,
        "missing_gems": missing_gems,
        "problems": problems,
        # Não travam o selo, porque o app não sabe se o usuário já exportou: a tela só lembra.
        "databases": [i.get("name") or "" for i in not_included if i.get("group") == "database"],
        "partitions": [i.get("name") or "" for i in not_included if i.get("group") == "partition"],
        # Também derruba o selo na tela: esse trabalho se perderia na formatação
        "repos_at_risk": repos_at_risk,
        "repos": scanned_repos,
        "copy_started": result is not None,
        "checks": checks,
    }


def _require_cleanup_scan() -> dict:
    if _last_cleanup is None:
        raise HTTPException(409, "Nenhuma análise nesta sessão. Clique em 'Analisar o PC' e tente de novo.")
    return _last_cleanup


@app.post("/api/cleanup/preview")
def preview_cleanup(req: CleanupPreviewRequest):
    """Simulação: o que vai ser apagado e quanto libera. Não apaga nada."""
    scan = _require_cleanup_scan()
    try:
        preview = cleanup_actions.make_preview(scan, req.item_ids)
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    return {"status": "success", "data": preview}


@app.post("/api/cleanup/run")
def run_cleanup(req: CleanupRunRequest):
    """Executa a simulação aprovada (uma vez só) e grava o relatório na pasta de saída."""
    global _last_cleanup
    _require_cleanup_scan()
    try:
        report = cleanup_actions.run_preview(req.preview_id, report_dir=DEFAULT_EXPORT_DIR)
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    _last_cleanup = None  # os tamanhos mudaram: a próxima limpeza exige nova análise
    return {"status": "success", "data": report}


@app.get("/api/cleanup/history")
def get_cleanup_history():
    """Limpezas já feitas, da mais nova para a mais antiga."""
    return {"status": "success", **cleanup_actions.history(DEFAULT_EXPORT_DIR)}


@app.post("/api/cleanup/admin")
def admin_cleanup(req: CleanupAdminRequest):
    """Grava as tarefas e abre o script fixo como administrador (o Windows pede confirmação)."""
    try:
        script = cleanup_actions.prepare_admin(req.tasks, os.path.join(DEFAULT_EXPORT_DIR, "Limpeza_Admin"))
        cleanup_actions.launch_elevated(script)
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        raise HTTPException(500, f"Não foi possível preparar o script: {e}")
    return {"status": "success", "message": "Confirme no aviso do Windows para começar a limpeza de administrador."}


@app.post("/api/cleanup/open")
def open_cleanup_item(req: CleanupOpenRequest):
    """Abre no Explorador a pasta de um item da análise (para mover ou conferir à mão)."""
    scan = _require_cleanup_scan()
    item = next((i for i in scan["items"] if i["id"] == req.item_id), None)
    if item is None or not item["paths"]:
        raise HTTPException(400, "Item desconhecido. Faça a análise de novo.")
    try:
        cleanup_actions.open_in_explorer(item["paths"][0])
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    return {"status": "success"}


@app.post("/api/backup/open")
def open_backup_folder(req: BackupOpenRequest):
    """Abre no Explorador a pasta de backup (destino selecionado ou backup carregado)."""
    if req.destination is not None:
        target_dir = _destination(req.destination)["path"]
    else:
        target_dir = _loaded_dir or DEFAULT_EXPORT_DIR
    if not os.path.isdir(target_dir):
        raise HTTPException(404, "A pasta de backup ainda não foi criada.")
    try:
        cleanup_actions.open_in_explorer(target_dir)
    except cleanup_actions.CleanupError as e:
        raise HTTPException(400, str(e))
    return {"status": "success", "path": target_dir}


def _render_frontend_index() -> HTMLResponse | None:
    """Serve o index.html compilado injetando o token local (sem expor em cache nem via CORS)."""
    index_path = os.path.join(FRONTEND_DIST, "index.html")
    if not os.path.isfile(index_path):
        return None
    with open(index_path, "r", encoding="utf-8") as f:
        html = f.read()
    meta = f'<meta name="rf-token" content="{_APP_TOKEN}" />'
    if "</head>" in html:
        html = html.replace("</head>", f"  {meta}\n  </head>", 1)
    else:
        html = meta + html
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _safe_dist_file(rel_path: str) -> str | None:
    if not rel_path or rel_path.startswith("api/") or rel_path in ("docs", "redoc", "openapi.json"):
        return None
    if not os.path.isdir(FRONTEND_DIST):
        return None
    root = os.path.realpath(FRONTEND_DIST)
    candidate = os.path.realpath(os.path.join(root, rel_path))
    try:
        inside = os.path.commonpath([os.path.normcase(root), os.path.normcase(candidate)]) == os.path.normcase(root)
    except ValueError:
        return None
    if not inside or not os.path.isfile(candidate):
        return None
    return candidate


@app.get("/health")
def health_check():
    return {"status": "online", "app": "RescueFormat Motor Backend"}


@app.get("/")
def root():
    page = _render_frontend_index()
    if page is not None:
        return page
    return {"status": "online", "app": "RescueFormat Motor Backend"}


@app.get("/{asset_path:path}")
def serve_frontend_asset(asset_path: str):
    file_path = _safe_dist_file(asset_path)
    if file_path is None:
        raise HTTPException(404, "Arquivo não encontrado.")
    return FileResponse(file_path)
