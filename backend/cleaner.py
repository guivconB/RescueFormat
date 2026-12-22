"""Modo Limpeza: encontra o que pode ser limpo ou movido para liberar espaço sem formatar.

Este módulo só LÊ o disco e o sistema: nada aqui apaga, move ou altera arquivos ou
configurações. Os caminhos vêm de um catálogo fixo montado com variáveis de ambiente
(nunca caminho fixo de usuário). A execução da limpeza (fase seguinte) vai receber do
navegador só os IDs dos itens e usar os caminhos guardados aqui no servidor.
"""
import csv
import ctypes
import glob
import hashlib
import io
import os
import re
import shutil
import subprocess
import threading
import time
import winreg
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from drives import list_drives
from scanner import check_disk_health, get_known_folders
from winutil import (
    FILE_ATTRIBUTE_REPARSE_POINT,
    is_reparse_dir as _is_reparse_dir,
    powershell_json as _powershell_json,
    run_cmd as _run,
)

GB = 1024**3

# --- Catálogo -----------------------------------------------------------------
# risk:   "safe"   = recriado sozinho pelo programa (pode apagar sem medo)
#         "review" = o usuário decide (vem desmarcado)
#         "move"   = não apagar: mover para outro disco (o app só guia)
#         "admin"  = precisa de administrador (o app só guia)
# action: "contents" = apagar o conteúdo da pasta (a pasta fica)
#         "command"  = comando da própria ferramenta (npm, yarn, pip)
#         "trash"    = mandar para a Lixeira
#         "guide"    = só passo a passo
# close_first: processo que precisa estar fechado antes de limpar.

_BROWSERS = {
    "edge_cache": (r"%LOCALAPPDATA%\Microsoft\Edge\User Data", "msedge.exe"),
    "chrome_cache": (r"%LOCALAPPDATA%\Google\Chrome\User Data", "chrome.exe"),
    "brave_cache": (r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data", "brave.exe"),
}

CATALOG = [
    {"id": "user_temp", "group": "sistema", "risk": "safe", "action": "contents", "paths": [r"%TEMP%"]},
    {"id": "crash_dumps", "group": "sistema", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\CrashDumps"]},
    {"id": "error_reports", "group": "sistema", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\Microsoft\Windows\WER"]},
    {"id": "amd_shaders", "group": "gpu", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\AMD\DxcCache", r"%LOCALAPPDATA%\AMD\DxCache", r"%LOCALAPPDATA%\AMD\OglCache",
               r"%LOCALAPPDATA%\AMD\VkCache"]},
    {"id": "nvidia_shaders", "group": "gpu", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\NVIDIA\DXCache", r"%LOCALAPPDATA%\NVIDIA\GLCache"]},
    {"id": "directx_shaders", "group": "gpu", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\D3DSCache"]},
    *[{"id": bid, "group": "navegador", "risk": "safe", "action": "contents", "close_first": exe,
       "paths": [rf"{base}\*\Cache", rf"{base}\*\Code Cache", rf"{base}\*\GPUCache"]}
      for bid, (base, exe) in _BROWSERS.items()],
    {"id": "firefox_cache", "group": "navegador", "risk": "safe", "action": "contents",
     "close_first": "firefox.exe", "paths": [r"%LOCALAPPDATA%\Mozilla\Firefox\Profiles\*\cache2"]},
    {"id": "npm_cache", "group": "dev", "risk": "safe", "action": "command",
     "command": ["npm", "cache", "clean", "--force"], "paths": [r"%LOCALAPPDATA%\npm-cache"]},
    {"id": "yarn_cache", "group": "dev", "risk": "safe", "action": "command",
     "command": ["yarn", "cache", "clean"], "paths": [r"%LOCALAPPDATA%\Yarn\Cache"]},
    {"id": "pip_cache", "group": "dev", "risk": "safe", "action": "command",
     "command": ["python", "-m", "pip", "cache", "purge"], "paths": [r"%LOCALAPPDATA%\pip\cache"]},
    {"id": "gradle_caches", "group": "dev", "risk": "safe", "action": "contents",
     "paths": [r"%USERPROFILE%\.gradle\caches"]},
    {"id": "android_downloads", "group": "dev", "risk": "safe", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\Android\Sdk\.downloadIntermediates", r"%LOCALAPPDATA%\Android\Sdk\.temp"]},
    {"id": "arduino_staging", "group": "dev", "risk": "review", "action": "contents",
     "paths": [r"%LOCALAPPDATA%\Arduino15\staging"]},
    {"id": "windows_temp", "group": "sistema", "risk": "admin", "action": "guide", "paths": [r"%SystemRoot%\Temp"]},
    {"id": "windows_update", "group": "sistema", "risk": "admin", "action": "guide",
     "paths": [r"%SystemRoot%\SoftwareDistribution\Download"]},
]

INSTALLER_EXTENSIONS = {".exe", ".msi", ".msix", ".iso", ".zip", ".rar", ".7z"}
NODE_MODULES_MIN_AGE_DAYS = 90
LARGE_FOLDER_MIN = 5 * GB
STEAM_GAME_MIN = 1 * GB


# --- Utilidades de disco --------------------------------------------------------

def expand_paths(templates: list[str]) -> list[str]:
    """Expande as variáveis de ambiente e os curingas e devolve só as pastas que existem."""
    found, seen = [], set()
    for template in templates:
        expanded = os.path.expandvars(template)
        if "%" in expanded:  # variável que não existe neste PC
            continue
        candidates = glob.glob(glob.escape(expanded).replace("[*]", "*")) if "*" in expanded else [expanded]
        for path in candidates:
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen and os.path.isdir(path):
                seen.add(key)
                found.append(path)
    return found


def dir_size(path: str) -> tuple[int, int]:
    """(bytes, arquivos) de uma pasta, sem seguir symlinks nem junctions."""
    total = files = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if not _is_reparse_dir(entry):
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            files += 1
                    except OSError:
                        pass
        except OSError:
            pass
    return total, files


def _item_id(prefix: str, path: str) -> str:
    """ID estável e sem dados pessoais para itens descobertos (o caminho fica no servidor)."""
    return f"{prefix}:{hashlib.sha1(os.path.normcase(path).encode('utf-8')).hexdigest()[:12]}"


def running_processes() -> set[str]:
    try:
        _, out = _run(["tasklist", "/FO", "CSV", "/NH"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {row[0].lower() for row in csv.reader(io.StringIO(out)) if row}


# --- Catálogo fixo --------------------------------------------------------------

def measure_catalog(catalog=CATALOG, processes: set[str] | None = None) -> list[dict]:
    """Mede cada item do catálogo que existe neste PC."""
    processes = processes or set()
    entries = [(entry, expand_paths(entry["paths"])) for entry in catalog]
    entries = [(entry, paths) for entry, paths in entries if paths]
    all_paths = [p for _, paths in entries for p in paths]
    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = dict(zip(all_paths, pool.map(dir_size, all_paths)))

    items = []
    for entry, paths in entries:
        size = sum(sizes[p][0] for p in paths)
        files = sum(sizes[p][1] for p in paths)
        if size == 0 and files == 0:
            continue
        item = {
            "id": entry["id"],
            "group": entry["group"],
            "risk": entry["risk"],
            "action": entry["action"],
            "paths": paths,
            "size": size,
            "files": files,
        }
        if entry.get("close_first"):
            item["close_first"] = entry["close_first"]
            item["running"] = entry["close_first"].lower() in processes
        if entry["action"] == "command":
            item["available"] = shutil.which(entry["command"][0]) is not None
        if entry["risk"] == "admin":
            item["partial"] = True  # sem administrador parte da pasta não pode ser lida
        items.append(item)
    return items


def recycle_bin_size() -> dict | None:
    """Tamanho da Lixeira de todos os discos (SHQueryRecycleBinW). Esvaziar é permanente."""
    class _Info(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]

    info = _Info()
    info.cbSize = ctypes.sizeof(_Info)
    try:
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
            return None
    except (AttributeError, OSError):
        return None
    if info.i64NumItems <= 0:
        return None
    return {"id": "recycle_bin", "group": "sistema", "risk": "review", "action": "empty_recycle_bin",
            "paths": [], "size": info.i64Size, "files": info.i64NumItems}


# --- Descobertas ----------------------------------------------------------------

def android_sdk_root() -> str | None:
    for candidate in (os.environ.get("ANDROID_SDK_ROOT"), os.environ.get("ANDROID_HOME"),
                      os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk")):
        if candidate and "%" not in candidate and os.path.isdir(candidate):
            return candidate
    return None


def find_android_images(sdk_root: str | None) -> list[dict]:
    """Uma linha por imagem de emulador (system-images\\<api>\\<tipo>\\<abi>)."""
    if not sdk_root:
        return []
    base = os.path.join(sdk_root, "system-images")
    items = []
    for path in sorted(glob.glob(os.path.join(glob.escape(base), "*", "*", "*"))):
        if not os.path.isdir(path):
            continue
        api, tag, abi = os.path.relpath(path, base).split(os.sep)
        size, files = dir_size(path)
        items.append({"id": _item_id("android_image", path), "group": "dev", "risk": "review", "action": "trash",
                      "paths": [path], "size": size, "files": files,
                      "details": {"api": api, "tag": tag, "abi": abi}})
    return items


def find_downloads_installers(downloads: str | None, limit: int = 100) -> dict | None:
    """Instaladores e compactados soltos na pasta Downloads (só o primeiro nível)."""
    if not downloads or not os.path.isdir(downloads):
        return None
    files = []
    try:
        with os.scandir(downloads) as it:
            for entry in it:
                try:
                    if entry.is_file(follow_symlinks=False) and \
                            os.path.splitext(entry.name)[1].lower() in INSTALLER_EXTENSIONS:
                        st = entry.stat(follow_symlinks=False)
                        files.append({"path": entry.path, "name": entry.name, "size": st.st_size,
                                      "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
                except OSError:
                    pass
    except OSError:
        return None
    if not files:
        return None
    files.sort(key=lambda f: f["size"], reverse=True)
    # Tamanho e quantidade só do que vai mesmo para a Lixeira; `more` diz quantos ficaram para depois
    listed = files[:limit]
    return {"id": "downloads_installers", "group": "pessoal", "risk": "review", "action": "trash",
            "paths": [f["path"] for f in listed], "size": sum(f["size"] for f in listed),
            "files": len(listed), "details": {"files": listed, "more": len(files) - len(listed)}}


_NODE_SKIP = {"AppData", "node_modules", "$RECYCLE.BIN", "System Volume Information", "Arquivos_de_Backup_Gerados",
              "RescueFormat_Backup"}


def _project_last_change(project: str) -> float:
    """Última modificação do projeto, olhando só o primeiro nível (fora o node_modules)."""
    latest = 0.0
    try:
        with os.scandir(project) as it:
            for entry in it:
                if entry.name != "node_modules":
                    try:
                        latest = max(latest, entry.stat(follow_symlinks=False).st_mtime)
                    except OSError:
                        pass
    except OSError:
        pass
    return latest


def find_stale_node_modules(home: str, max_depth: int = 6, min_age_days: int = NODE_MODULES_MIN_AGE_DAYS,
                            now: float | None = None) -> list[dict]:
    """`node_modules` de projetos parados há muito tempo (`npm install` traz de volta).
    Projetos mexidos recentemente ficam de fora: apagar ali atrapalha quem está trabalhando."""
    now = now or time.time()
    found = []
    stack = [(home, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if not entry.is_dir(follow_symlinks=False) or _is_reparse_dir(entry):
                            continue
                    except OSError:
                        continue
                    if entry.name == "node_modules":
                        found.append(entry.path)
                    elif depth < max_depth and entry.name not in _NODE_SKIP and not entry.name.startswith("."):
                        stack.append((entry.path, depth + 1))
        except OSError:
            continue

    items = []
    for path in found:
        project = os.path.dirname(path)
        last = _project_last_change(project)
        age_days = int((now - last) / 86400) if last else None
        if age_days is None or age_days < min_age_days:
            continue
        items.append({"path": path, "project": project, "age_days": age_days})
    with ThreadPoolExecutor(max_workers=8) as pool:
        for item, (size, files) in zip(items, pool.map(lambda i: dir_size(i["path"]), items)):
            item.update(size=size, files=files)
    return [{"id": _item_id("node_modules", i["path"]), "group": "dev", "risk": "review", "action": "trash",
             "paths": [i["path"]], "size": i["size"], "files": i["files"],
             "details": {"project": os.path.basename(i["project"]), "age_days": i["age_days"]}}
            for i in items if i["size"] > 0]


# --- Steam ----------------------------------------------------------------------

_VDF_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text: str) -> dict:
    """Lê o formato KeyValues do Steam (libraryfolders.vdf, appmanifest_*.acf)."""
    root: dict = {}
    stack = [root]
    key = None
    for match in _VDF_TOKEN.finditer(text):
        value, brace = match.group(1), match.group(2)
        if brace == "{":
            child: dict = {}
            stack[-1][key if key is not None else ""] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = value.replace("\\\\", "\\")
        else:
            stack[-1][key] = value.replace("\\\\", "\\")
            key = None
    return root


def steam_root() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path = winreg.QueryValueEx(key, "SteamPath")[0]
    except OSError:
        return None
    path = os.path.normpath(path)
    return path if os.path.isdir(path) else None


def steam_libraries(root: str | None) -> dict:
    """Bibliotecas do Steam e os jogos de cada uma, com o tamanho informado pelo próprio Steam."""
    if not root:
        return {"libraries": [], "games": []}
    system_drive = os.environ.get("SystemDrive", "C:").upper()
    paths = [root]
    try:
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            folders = parse_vdf(f.read()).get("libraryfolders", {})
        paths += [v["path"] for v in folders.values() if isinstance(v, dict) and v.get("path")]
    except OSError:
        pass

    libraries, games, seen = [], [], set()
    for lib in paths:
        lib = os.path.normpath(lib)
        key = os.path.normcase(lib)
        steamapps = os.path.join(lib, "steamapps")
        if key in seen or not os.path.isdir(steamapps):
            continue
        seen.add(key)
        drive = os.path.splitdrive(lib)[0].upper()
        try:
            free = shutil.disk_usage(lib).free
        except OSError:
            free = 0
        libraries.append({"path": lib, "drive": drive, "free": free, "system_drive": drive == system_drive})
        for manifest in glob.glob(os.path.join(glob.escape(steamapps), "appmanifest_*.acf")):
            try:
                with open(manifest, encoding="utf-8", errors="replace") as f:
                    state = parse_vdf(f.read()).get("AppState", {})
                size = int(state.get("SizeOnDisk") or 0)
            except (OSError, ValueError):
                continue
            games.append({"appid": state.get("appid"), "name": state.get("name") or state.get("installdir"),
                          "size": size, "library": lib, "drive": drive, "system_drive": drive == system_drive})
    games.sort(key=lambda g: g["size"], reverse=True)
    return {"libraries": libraries, "games": games}


def steam_move_items(steam: dict, min_size: int = STEAM_GAME_MIN) -> list[dict]:
    """Jogos grandes no disco do Windows quando há biblioteca em outro disco."""
    others = [lib for lib in steam["libraries"] if not lib["system_drive"]]
    if not others:
        return []
    return [{"id": f"steam_game:{g['appid']}", "group": "jogos", "risk": "move", "action": "guide",
             "paths": [g["library"]], "size": g["size"], "files": None,
             "details": {"name": g["name"], "targets": [lib["path"] for lib in others]}}
            for g in steam["games"] if g["system_drive"] and g["size"] >= min_size]


# --- Pastas grandes que podem mudar de disco -------------------------------------

MOVABLE_FOLDERS = ["pasta_documents", "pasta_videos", "pasta_downloads", "pasta_pictures", "pasta_desktop"]


def large_folder_items(home: str, known_folders: dict | None = None, min_size: int = LARGE_FOLDER_MIN) -> list[dict]:
    """Pastas pessoais grandes no disco do Windows (o app só ensina a mudar de lugar)."""
    known_folders = known_folders if known_folders is not None else get_known_folders(home)
    system_drive = os.environ.get("SystemDrive", "C:").upper()
    candidates = [(fid, known_folders.get(fid)) for fid in MOVABLE_FOLDERS]
    candidates.append(("pasta_crossdevice", os.path.join(home, "CrossDevice")))  # arquivos do celular (Vincular ao Celular)
    candidates = [(fid, p) for fid, p in candidates
                  if p and os.path.isdir(p) and os.path.splitdrive(p)[0].upper() == system_drive]
    with ThreadPoolExecutor(max_workers=6) as pool:
        sizes = list(pool.map(lambda c: dir_size(c[1]), candidates))
    return [{"id": f"move_folder:{fid}", "group": "pessoal", "risk": "move", "action": "guide",
             "paths": [path], "size": size, "files": files}
            for (fid, path), (size, files) in zip(candidates, sizes) if size >= min_size]


# --- Saúde do sistema -----------------------------------------------------------

def summarize_volumes(raw: list[dict]) -> list[dict]:
    """Espaço livre de cada unidade: crítico abaixo de 10%, alerta abaixo de 15%."""
    system_drive = os.environ.get("SystemDrive", "C:").upper().rstrip(":")
    volumes = []
    for v in raw:
        letter = str(v.get("DriveLetter") or "").strip().upper()
        size = int(v.get("Size") or 0)
        free = int(v.get("SizeRemaining") or 0)
        if not letter or size <= 0:
            continue
        pct = round(100 * free / size, 1)
        status = "critical" if pct < 10 else "warning" if pct < 15 else "ok"
        volumes.append({"drive": f"{letter}:", "label": v.get("FileSystemLabel") or "", "size": size, "free": free,
                        "free_pct": pct, "status": status, "system": letter == system_drive})
    return sorted(volumes, key=lambda v: v["drive"])


def get_volumes() -> list[dict]:
    try:
        data = _powershell_json(
            "Get-Volume | Where-Object DriveLetter | Select-Object @{n='DriveLetter';e={[string]$_.DriveLetter}},"
            "FileSystemLabel,Size,SizeRemaining | ConvertTo-Json -Compress")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return summarize_volumes([data] if isinstance(data, dict) else data)


def get_memory() -> dict | None:
    """RAM e memória comprometida (RAM + arquivo de paginação) via GlobalMemoryStatusEx."""
    class _Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    status = _Status()
    status.dwLength = ctypes.sizeof(_Status)
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
    except (AttributeError, OSError):
        return None
    return {"total": status.ullTotalPhys, "available": status.ullAvailPhys, "load_pct": status.dwMemoryLoad,
            "commit_limit": status.ullTotalPageFile,
            "commit_used": status.ullTotalPageFile - status.ullAvailPageFile}


_STARTUP_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_KEYS = [
    ("HKCU", winreg.HKEY_CURRENT_USER, _RUN, "Run"),
    ("HKLM", winreg.HKEY_LOCAL_MACHINE, _RUN, "Run"),
    ("HKLM32", winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32"),
]


def startup_executable(command: str | None) -> str | None:
    """O programa de uma linha de comando do Run: "C:\\x\\a.exe" --arg ou C:\\x\\a.exe /arg."""
    cmd = os.path.expandvars((command or "").strip())
    if not cmd:
        return None
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return (cmd[1:end] if end > 0 else cmd[1:]).strip() or None
    match = re.search(r"\.(exe|bat|cmd|com)\b", cmd, re.IGNORECASE)
    return cmd[:match.end()] if match else cmd.split(" ")[0]


def startup_command_status(command: str | None) -> str:
    """"ok", "empty" (valor vazio) ou "missing" (o programa não existe mais)."""
    exe = startup_executable(command)
    if not exe:
        return "empty"
    if os.path.isabs(exe):
        return "ok" if os.path.exists(exe) else "missing"
    return "ok" if shutil.which(exe) else "missing"


def startup_enabled(approved: bytes | None) -> bool:
    """StartupApproved: primeiro byte par (02, 06) = habilitado; ímpar (03, 07) = desabilitado
    pelo Gerenciador de Tarefas. Sem valor = habilitado."""
    return not approved or approved[0] % 2 == 0


def _read_values(hkey, path) -> dict:
    values = {}
    try:
        with winreg.OpenKey(hkey, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                values[name] = value
    except OSError:
        pass
    return values


def get_startup_entries() -> list[dict]:
    entries = []
    for scope, hkey, path, approved_name in RUN_KEYS:
        approved = _read_values(hkey, rf"{_STARTUP_APPROVED}\{approved_name}")
        for name, command in _read_values(hkey, path).items():
            command = command if isinstance(command, str) else ""
            raw = approved.get(name)
            entries.append({"name": name, "scope": scope, "command": command,
                            "enabled": startup_enabled(raw if isinstance(raw, bytes) else None),
                            "status": startup_command_status(command)})

    for scope, hkey, folder in (("HKCU", winreg.HKEY_CURRENT_USER,
                                 r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"),
                                ("HKLM", winreg.HKEY_LOCAL_MACHINE,
                                 r"%ProgramData%\Microsoft\Windows\Start Menu\Programs\StartUp")):
        folder = os.path.expandvars(folder)
        approved = _read_values(hkey, rf"{_STARTUP_APPROVED}\StartupFolder")
        try:
            names = [n for n in os.listdir(folder) if n.lower() != "desktop.ini"]
        except OSError:
            names = []
        for name in names:
            raw = approved.get(name)
            entries.append({"name": os.path.splitext(name)[0], "scope": f"{scope}-pasta",
                            "command": os.path.join(folder, name),
                            "enabled": startup_enabled(raw if isinstance(raw, bytes) else None), "status": "ok"})
    return sorted(entries, key=lambda e: (not e["enabled"], e["name"].lower()))


# Serviços que nunca sugerimos desligar (proteção do Windows)
PROTECTED_SERVICES = {"windefend", "mdcoresvc", "sense", "wscsvc", "securityhealthservice", "wdnissvc"}
# Serviços de desenvolvimento ou acesso remoto que não precisam ligar com o Windows
SUGGEST_MANUAL = re.compile(r"^(mysql|mongodb|postgresql|mssql|sqlagent|mariadb|redis|rabbitmq|elasticsearch|"
                            r"chromoting|teamviewer|anydesk|com\.docker)", re.IGNORECASE)


def summarize_services(raw: list[dict]) -> list[dict]:
    """Serviços de terceiros em execução automática (fora da pasta do Windows)."""
    services = []
    for s in raw:
        name = s.get("Name") or ""
        path = (s.get("PathName") or "").lower()
        if not name or name.lower() in PROTECTED_SERVICES or "\\windows\\" in path:
            continue
        services.append({"name": name, "display_name": s.get("DisplayName") or name,
                         "suggest_manual": bool(SUGGEST_MANUAL.match(name))})
    return sorted(services, key=lambda s: (not s["suggest_manual"], s["display_name"].lower()))


def get_services() -> list[dict]:
    try:
        data = _powershell_json(
            "Get-CimInstance Win32_Service -Filter \"StartMode='Auto' AND State='Running'\" | "
            "Select-Object Name,DisplayName,PathName | ConvertTo-Json -Compress")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return summarize_services([data] if isinstance(data, dict) else data)


# (fonte, ID) -> chave da explicação no frontend (lib/cleanup.js)
KNOWN_EVENTS = {
    ("Microsoft-Windows-Kernel-Power", 41): "unexpected_shutdown",
    ("EventLog", 6008): "unexpected_shutdown",
    ("BTHUSB", 5): "bluetooth_driver",
    ("Microsoft-Windows-BitLocker-Driver", 24641): "bitlocker_fast_startup",
    ("Microsoft-Windows-Kernel-Boot", 29): "fast_startup_failed",
    ("Volsnap", 25): "restore_points_lost",
    ("Volsnap", 35): "restore_points_lost",
    ("Schannel", 36882): "untrusted_certificate",
    ("Microsoft-Windows-DistributedCOM", 10010): "dcom_timeout",
    ("Microsoft-Windows-WindowsUpdateClient", 20): "update_failed",
    ("Service Control Manager", 7031): "service_crashed",
    ("Service Control Manager", 7034): "service_crashed",
}


def summarize_events(raw: list[dict], limit: int = 15) -> list[dict]:
    events = []
    for e in raw:
        provider, event_id = e.get("provider") or "", int(e.get("id") or 0)
        message = " ".join(str(e.get("message") or "").split())
        events.append({"provider": provider, "id": event_id, "count": int(e.get("Count") or e.get("count") or 0),
                       "last": e.get("last"), "message": message[:240],
                       "known": KNOWN_EVENTS.get((provider, event_id))})
    return sorted(events, key=lambda e: e["count"], reverse=True)[:limit]


def get_events(days: int = 14) -> list[dict]:
    """Erros e eventos críticos do log do Sistema, agrupados por fonte e ID."""
    command = (
        f"$s=(Get-Date).AddDays(-{int(days)}); "
        "Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2;StartTime=$s} -ErrorAction SilentlyContinue | "
        "Group-Object ProviderName,Id | Sort-Object Count -Descending | Select-Object -First 15 "
        "@{n='provider';e={$_.Group[0].ProviderName}},@{n='id';e={$_.Group[0].Id}},Count,"
        "@{n='last';e={$_.Group[0].TimeCreated.ToString('s')}},"
        "@{n='message';e={(($_.Group[0].Message -split \"`n\")[0])}} | ConvertTo-Json -Compress"
    )
    try:
        data = _powershell_json(command, timeout=120)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return summarize_events([data] if isinstance(data, dict) else data)


def summarize_pagefile(raw: list[dict]) -> list[dict]:
    """Arquivo de paginação (em MB no Windows): quando o disco enche, ele não consegue crescer,
    e quando a limpeza libera espaço o Windows pode aumentá-lo na hora."""
    mb = 1024**2
    return [{"path": p.get("Name"), "allocated": int(p.get("AllocatedBaseSize") or 0) * mb,
             "used": int(p.get("CurrentUsage") or 0) * mb, "peak": int(p.get("PeakUsage") or 0) * mb}
            for p in raw if p.get("Name")]


def get_pagefile() -> list[dict]:
    try:
        data = _powershell_json("Get-CimInstance Win32_PageFileUsage | "
                                "Select-Object Name,AllocatedBaseSize,CurrentUsage,PeakUsage | ConvertTo-Json -Compress")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return summarize_pagefile([data] if isinstance(data, dict) else data)


def fast_startup_enabled() -> bool | None:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\Session Manager\Power") as key:
            return winreg.QueryValueEx(key, "HiberbootEnabled")[0] == 1
    except OSError:
        return None


# --- Varredura completa ---------------------------------------------------------

def _totals(items: list[dict]) -> dict:
    totals = {"safe": 0, "review": 0, "move": 0, "admin": 0}
    for item in items:
        totals[item["risk"]] = totals.get(item["risk"], 0) + item["size"]
    return totals


def cleanup_scan(on_progress=None) -> dict:
    """Varredura do Modo Limpeza. Só leitura: não apaga nem altera nada."""
    home = os.path.expanduser("~")
    started = time.time()
    total_steps = 15
    done_steps = 0
    lock = threading.Lock()

    if on_progress:
        on_progress(0, total_steps, "Iniciando análise do PC...")

    def tracked(label, fn, *args):
        nonlocal done_steps
        result = fn(*args)
        if on_progress:
            with lock:
                done_steps += 1
                on_progress(done_steps, total_steps, label)
        return result

    with ThreadPoolExecutor(max_workers=10) as pool:
        f_processes = pool.submit(tracked, "Processos abertos verificados", running_processes)
        f_known = pool.submit(tracked, "Pastas do Windows localizadas", get_known_folders, home)
        f_recycle = pool.submit(tracked, "Lixeira medida", recycle_bin_size)
        f_android = pool.submit(tracked, "Imagens Android verificadas", lambda: find_android_images(android_sdk_root()))
        f_node = pool.submit(tracked, "node_modules antigos verificados", find_stale_node_modules, home)
        f_steam = pool.submit(tracked, "Bibliotecas do Steam lidas", lambda: steam_libraries(steam_root()))
        f_volumes = pool.submit(tracked, "Espaço dos discos medido", get_volumes)
        f_startup = pool.submit(tracked, "Inicialização do Windows lida", get_startup_entries)
        f_services = pool.submit(tracked, "Serviços automáticos verificados", get_services)
        f_events = pool.submit(tracked, "Logs de eventos analisados", get_events)
        f_disk = pool.submit(tracked, "Saúde dos discos verificada", check_disk_health)
        f_pagefile = pool.submit(tracked, "Arquivo de paginação lido", get_pagefile)

        known = f_known.result()
        f_catalog = pool.submit(tracked, "Caches de sistema e navegadores medidos", measure_catalog, CATALOG, f_processes.result())
        f_downloads = pool.submit(tracked, "Instaladores em Downloads verificados", find_downloads_installers, known.get("pasta_downloads"))
        f_folders = pool.submit(tracked, "Pastas grandes analisadas", large_folder_items, home, known)

        steam = f_steam.result()
        items = [*f_catalog.result(), *f_android.result(), *f_node.result(), *steam_move_items(steam),
                 *f_folders.result()]
        for extra in (f_recycle.result(), f_downloads.result()):
            if extra:
                items.append(extra)
        items.sort(key=lambda i: i["size"], reverse=True)

        return {
            "items": items,
            "totals": _totals(items),
            "steam": steam,
            "move_targets": [d for d in list_drives() if not d["removable"]],
            "downloads_dir": known.get("pasta_downloads"),
            "system_health": {
                "volumes": f_volumes.result(),
                "memory": get_memory(),
                "pagefile": f_pagefile.result(),
                "startup": f_startup.result(),
                "services": f_services.result(),
                "events": f_events.result(),
                "fast_startup": fast_startup_enabled(),
                "disk_health": f_disk.result(),
            },
            "scanned_at": datetime.now().isoformat(timespec="seconds"),
            "duration_s": round(time.time() - started, 1),
        }


if __name__ == "__main__":
    data = cleanup_scan()
    print(f"Varredura do Modo Limpeza em {data['duration_s']} s")
    for risk, total in data["totals"].items():
        print(f"  {risk:7} {total / GB:7.2f} GB")
    for item in data["items"][:40]:
        name = (item.get("details") or {}).get("name") or (item.get("details") or {}).get("project") or ""
        print(f"  [{item['risk']:6}] {item['id']:34} {item['size'] / GB:7.2f} GB  {name}")
    health = data["system_health"]
    for v in health["volumes"]:
        print(f"  Disco {v['drive']} {v['free'] / GB:6.1f} GB livres ({v['free_pct']}%) {v['status']}")
    print(f"  Inicialização habilitada: {[e['name'] for e in health['startup'] if e['enabled']]}")
    print(f"  Entradas mortas: {[e['name'] for e in health['startup'] if e['status'] != 'ok']}")
    print(f"  Serviços p/ Manual: {[s['name'] for s in health['services'] if s['suggest_manual']]}")
    print(f"  Eventos: {[(e['provider'], e['id'], e['count']) for e in health['events'][:8]]}")
    print(f"  Inicialização Rápida: {health['fast_startup']}")
