"""Modo Limpeza: simulação e execução da limpeza escolhida pelo usuário.

Regras (não regredir):
- O navegador manda só IDs. Caminhos e ações vêm da última varredura (`cleaner.cleanup_scan`).
- Antes de mexer em qualquer coisa, o caminho real precisa estar dentro de uma pasta permitida
  (perfil, AppData, Temp ou Downloads) e não pode ser a própria pasta permitida.
- Nunca entrar em symlinks ou junctions: eles podem apontar para Documentos ou outro disco.
- Caches "safe" são apagados de vez (vão ser recriados). O resto vai para a Lixeira.
- Arquivo em uso é pulado e contado; a limpeza não para por causa dele.
- Itens "move" e "admin" nunca são executados aqui: o app só guia.
"""
import ctypes
import json
import os
import shutil
import subprocess
import time
import uuid
from ctypes import wintypes
from datetime import datetime

from cleaner import CATALOG, FILE_ATTRIBUTE_REPARSE_POINT, dir_size, get_pagefile, running_processes
from security import BUNDLE_ROOT, FROZEN

EXECUTABLE_ACTIONS = {"contents", "command", "trash", "empty_recycle_bin"}
PREVIEW_TTL = 15 * 60
TEMP_MIN_AGE = 24 * 3600  # no Temp, só arquivos com mais de 24 h (instaladores rodando agora usam o Temp)
COMMANDS = {e["id"]: e["command"] for e in CATALOG if e["action"] == "command"}

_previews: dict[str, dict] = {}


class CleanupError(Exception):
    pass


# --- Pastas permitidas ----------------------------------------------------------

def _norm(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def allowed_roots(downloads: str | None = None) -> list[str]:
    roots = [os.path.expanduser("~"), os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"),
             os.environ.get("TEMP"), downloads]
    return [_norm(r) for r in roots if r and os.path.isdir(r)]


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # unidades diferentes
        return False


def check_path(path: str, roots: list[str], allow_temp_root: bool = False) -> str:
    """Devolve o caminho real, ou levanta CleanupError se ele estiver fora das pastas permitidas."""
    real = _norm(path)
    temp = _norm(os.environ.get("TEMP", "")) if os.environ.get("TEMP") else None
    if allow_temp_root and temp and real == temp:
        return real
    if real in roots:
        raise CleanupError(f"Recusado: {path} é uma pasta principal, não um item.")
    if not any(_inside(real, r) for r in roots):
        raise CleanupError(f"Recusado: {path} fica fora das pastas permitidas.")
    if os.path.lexists(path) and _is_reparse(path):
        raise CleanupError(f"Recusado: {path} é um atalho de pasta (link ou junction).")
    return real


def _is_reparse(path: str) -> bool:
    try:
        return bool(os.lstat(path).st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


# --- Ações ----------------------------------------------------------------------

def _is_recent(st: os.stat_result, now: float, min_age: float) -> bool:
    """Mexido ou criado há menos de min_age. A criação também conta: um arquivo que um instalador
    acabou de extrair pode trazer a data de modificação antiga de dentro do pacote."""
    created = getattr(st, "st_birthtime", st.st_ctime)  # antes do Python 3.12, st_ctime é a criação no Windows
    return now - max(st.st_mtime, created) < min_age


def clean_contents(root: str, min_age: float = 0, now: float | None = None) -> dict:
    """Apaga os arquivos dentro de root (root fica), sem entrar em links, e depois as pastas vazias.
    Com min_age, arquivos e pastas recentes ficam."""
    now = now or time.time()
    freed = removed = skipped = 0
    dirs, stack = [], [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
                if st.st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT:
                    skipped += 1  # link/junction: não entra nem apaga
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                    if not (min_age and _is_recent(st, now, min_age)):
                        dirs.append(entry.path)
                    continue
                if min_age and _is_recent(st, now, min_age):
                    skipped += 1
                    continue
                if st.st_file_attributes & 1:  # somente leitura
                    os.chmod(entry.path, 0o666)
                os.remove(entry.path)
                freed += st.st_size
                removed += 1
            except OSError:
                skipped += 1  # em uso ou sem permissão
    for d in sorted(dirs, key=len, reverse=True):
        try:
            os.rmdir(d)  # só sai se estiver vazia
        except OSError:
            pass
    return {"freed": freed, "removed": removed, "skipped": skipped}


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


FO_DELETE = 3
# Silencioso, sem confirmação, COM Lixeira (ALLOWUNDO) e avisando se algo não couber na
# Lixeira e fosse ser apagado de vez (WANTNUKEWARNING): nesse caso o Windows pergunta.
TRASH_FLAGS = 0x0004 | 0x0010 | 0x0040 | 0x0400 | 0x4000


def send_to_trash(path: str) -> None:
    op = _SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=os.path.abspath(path) + "\0", fFlags=TRASH_FLAGS)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if result != 0 or op.fAnyOperationsAborted:
        raise OSError(f"Não foi possível mandar para a Lixeira (código {result}).")


def empty_recycle_bin() -> None:
    # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND (a confirmação já foi feita na interface)
    result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)
    if result not in (0, -2147418113):  # E_UNEXPECTED = Lixeira já vazia
        raise OSError(f"Não foi possível esvaziar a Lixeira (código {result}).")


def run_command(item_id: str, timeout: int = 600) -> None:
    command = COMMANDS[item_id]
    exe = shutil.which(command[0])
    if not exe:
        raise OSError(f"{command[0]} não está instalado.")
    result = subprocess.run([exe, *command[1:]], capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise OSError(((result.stderr or result.stdout) or "falhou").strip()[-300:])


# --- Simulação e execução -------------------------------------------------------

def _blocked_reason(item: dict, processes: set[str]) -> str | None:
    if item["action"] not in EXECUTABLE_ACTIONS:
        return "Este item só tem passo a passo: o app não executa." if item["risk"] == "move" \
            else "Precisa de administrador: use a limpeza de administrador."
    if item.get("close_first") and item["close_first"].lower() in processes:
        return f"Feche o {item['close_first'].removesuffix('.exe')} antes de limpar."
    if item["action"] == "command" and not shutil.which(COMMANDS[item["id"]][0]):
        return f"{COMMANDS[item['id']][0]} não está instalado."
    return None


def make_preview(scan: dict, item_ids: list[str], processes: set[str] | None = None) -> dict:
    """O que seria feito com os itens escolhidos. Não apaga nada."""
    by_id = {i["id"]: i for i in scan["items"]}
    unknown = [i for i in item_ids if i not in by_id]
    if unknown:
        raise CleanupError("Itens desconhecidos. Faça a análise de novo.")
    processes = running_processes() if processes is None else processes
    ready, blocked = [], []
    for item_id in dict.fromkeys(item_ids):  # sem repetidos, na ordem
        item = by_id[item_id]
        reason = _blocked_reason(item, processes)
        entry = {"id": item_id, "risk": item["risk"], "action": item["action"], "size": item["size"],
                 "files": item.get("files"), "paths": item["paths"], "details": _title_details(item)}
        if reason:
            blocked.append({**entry, "reason": reason})
        else:
            ready.append(entry)
    _expire_previews()
    preview_id = uuid.uuid4().hex
    _previews[preview_id] = {"created": time.time(), "items": ready, "downloads": scan.get("downloads_dir")}
    return {"preview_id": preview_id, "items": ready, "blocked": blocked,
            "total": sum(i["size"] for i in ready),
            "permanent": sum(i["size"] for i in ready if i["action"] in ("contents", "command", "empty_recycle_bin")),
            "to_trash": sum(i["size"] for i in ready if i["action"] == "trash")}


def _expire_previews() -> None:
    now = time.time()
    for key in [k for k, v in _previews.items() if now - v["created"] > PREVIEW_TTL]:
        del _previews[key]


def _free_space(paths: list[str]) -> dict:
    drives = {os.path.splitdrive(os.path.abspath(p))[0].upper() for p in paths}
    drives.add(os.environ.get("SystemDrive", "C:").upper())
    result = {}
    for drive in sorted(drives):
        try:
            result[drive] = shutil.disk_usage(drive + "\\").free
        except OSError:
            pass
    return result


def _execute(item: dict, roots: list[str]) -> dict:
    action = item["action"]
    if action == "contents":
        totals = {"freed": 0, "removed": 0, "skipped": 0}
        for path in item["paths"]:
            real = check_path(path, roots, allow_temp_root=True)
            result = clean_contents(real, min_age=TEMP_MIN_AGE if item["id"] == "user_temp" else 0)
            totals = {k: totals[k] + result[k] for k in totals}
        return totals
    if action == "command":
        before = sum(dir_size(p)[0] for p in item["paths"])
        run_command(item["id"])
        after = sum(dir_size(p)[0] for p in item["paths"])
        return {"freed": max(0, before - after), "removed": None, "skipped": 0}
    if action == "trash":
        freed = removed = skipped = 0
        for path in item["paths"]:
            try:
                real = check_path(path, roots)
                if not os.path.lexists(real):
                    continue
                size = dir_size(real)[0] if os.path.isdir(real) else os.path.getsize(real)
                send_to_trash(real)
                freed += size
                removed += 1
            except (OSError, CleanupError):
                skipped += 1
        return {"freed": freed, "removed": removed, "skipped": skipped}
    if action == "empty_recycle_bin":
        empty_recycle_bin()
        return {"freed": item["size"], "removed": item.get("files"), "skipped": 0}
    raise CleanupError("Ação não permitida.")


REPORT_PREFIX = "Relatorio_Limpeza_"
# O que a tela usa para dar nome ao item no histórico; caminhos não entram
_TITLE_DETAILS = ("api", "tag", "project", "name")


def _title_details(item: dict) -> dict:
    details = item.get("details") or {}
    return {k: details[k] for k in _TITLE_DETAILS if k in details}


def _read_report(path: str) -> dict | None:
    """Resumo de um relatório, ou None se o arquivo não for um relatório legível."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            report = json.load(f)
        return {
            "started_at": datetime.fromisoformat(report["started_at"]).isoformat(timespec="seconds"),
            "freed": int(report["freed"]),
            "items": [{"id": str(i["id"]), "status": str(i["status"]), "freed": int(i["freed"]),
                       "details": _title_details(i)} for i in report["items"]],
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def history(report_dir: str, limit: int = 50) -> dict:
    """Limpezas já feitas, da mais nova para a mais antiga. `runs` traz só as últimas; a soma conta todas."""
    try:
        names = [n for n in os.listdir(report_dir) if n.startswith(REPORT_PREFIX) and n.endswith(".json")]
    except OSError:
        names = []
    runs = [r for n in names if (r := _read_report(os.path.join(report_dir, n)))]
    runs.sort(key=lambda r: r["started_at"], reverse=True)
    return {"count": len(runs), "freed": sum(r["freed"] for r in runs), "runs": runs[:limit]}


def run_preview(preview_id: str, report_dir: str | None = None) -> dict:
    """Executa exatamente o que a simulação aprovada listou, uma única vez."""
    _expire_previews()
    preview = _previews.pop(preview_id, None)
    if preview is None:
        raise CleanupError("A simulação expirou ou já foi usada. Simule de novo.")
    roots = allowed_roots(preview.get("downloads"))
    paths = [p for i in preview["items"] for p in i["paths"]]
    free_before = _free_space(paths)
    pagefile_before = get_pagefile()
    started = datetime.now()

    results = []
    for item in preview["items"]:
        try:
            outcome = _execute(item, roots)
            status = "ok" if not outcome["skipped"] else "partial"
            results.append({"id": item["id"], "status": status, "details": item["details"], **outcome})
        except (OSError, CleanupError, subprocess.SubprocessError) as e:
            results.append({"id": item["id"], "status": "error", "details": item["details"],
                            "freed": 0, "removed": 0, "skipped": 0, "error": str(e)})

    report = {
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "items": results,
        "freed": sum(r["freed"] for r in results),
        "free_before": free_before,
        "free_after": _free_space(paths),
        "pagefile_before": pagefile_before,
        "pagefile_after": get_pagefile(),
    }
    if report_dir:
        try:
            os.makedirs(report_dir, exist_ok=True)
            name = f"{REPORT_PREFIX}{started.strftime('%Y-%m-%d_%H-%M-%S')}.json"
            path = os.path.join(report_dir, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
            report["report_file"] = path
        except OSError:
            report["report_file"] = None
    return report


# --- Limpeza de administrador ---------------------------------------------------

ADMIN_TASKS = ["restore_point", "windows_temp", "update_download", "component_cleanup", "system_check"]
ADMIN_SCRIPT_DIR = (
    os.path.join(BUNDLE_ROOT, "backend", "cleanup_scripts")
    if FROZEN
    else os.path.join(os.path.dirname(os.path.abspath(__file__)), "cleanup_scripts")
)
ADMIN_SCRIPT = "limpeza_admin.ps1"


def prepare_admin(tasks: list[str], out_dir: str) -> str:
    """Grava a lista de tarefas e o script fixo (o script lê o JSON; nada do usuário vai dentro dele)."""
    unknown = [t for t in tasks if t not in ADMIN_TASKS]
    if unknown or not tasks:
        raise CleanupError("Tarefas de administrador inválidas.")
    os.makedirs(out_dir, exist_ok=True)
    ordered = [t for t in ADMIN_TASKS if t in tasks]  # ponto de restauração sempre primeiro
    with open(os.path.join(out_dir, "tarefas.json"), "w", encoding="utf-8") as f:
        json.dump({"tasks": ordered}, f)
    with open(os.path.join(ADMIN_SCRIPT_DIR, ADMIN_SCRIPT), "r", encoding="utf-8") as f:
        text = f.read()
    script = os.path.join(out_dir, ADMIN_SCRIPT)
    # BOM para o PowerShell 5 ler os acentos, quebras de linha do Windows
    with open(script, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(text.replace("\r\n", "\n"))
    return script


def launch_elevated(script: str) -> None:
    """Abre o PowerShell como administrador (o Windows mostra o aviso do UAC)."""
    params = f'-NoProfile -ExecutionPolicy Bypass -File "{script}"'
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", params, None, 1)
    if result <= 32:
        raise CleanupError("O Windows não abriu o PowerShell como administrador (pedido recusado?).")


def open_in_explorer(path: str) -> None:
    if os.path.isfile(path):
        subprocess.Popen(["explorer", "/select,", path])
    elif os.path.isdir(path):
        subprocess.Popen(["explorer", path])
    else:
        raise CleanupError("A pasta não existe mais.")
