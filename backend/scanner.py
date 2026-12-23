import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import winreg
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading

import agents
import databases
import repos
from drives import list_drives
from winutil import decode_output as _decode, is_reparse_dir, powershell_json as _powershell_json, run_cmd as _run

# Diretórios que sabemos que são lixo (pastas pesadas que não precisam de backup)
JUNK_DIRS = {"node_modules", ".cache", "Temp", "tmp", "$RECYCLE.BIN", "System Volume Information"}

# Pastas puladas no backup (robocopy /XD) e no cálculo de tamanho: caches que se
# recriam sozinhos e as próprias pastas de backup do RescueFormat (evita copiar o
# backup para dentro dele mesmo).
COPY_EXCLUDE_DIRS = ["node_modules", ".cache", "__pycache__", ".venv", "venv",
                     "Arquivos_de_Backup_Gerados", "RescueFormat_Backup"]

# Ouro puro: configurações cruciais, relativas ao perfil do usuário.
# gem_id: (caminho relativo, "dir" ou "file", opcional)
# Opcionais vêm desmarcados: são grandes e podem ser baixados de novo.
# As pastas dos agentes de IA (Claude Code e Antigravity) ficam em agents.py.
HIDDEN_GEMS = {
    "ssh": (r".ssh", "dir", False),
    "gitconfig": (r".gitconfig", "file", False),
    "vscode": (r".vscode", "dir", False),
    "vscode_roaming": (r"AppData\Roaming\Code", "dir", False),
    "chrome_bookmarks": (r"AppData\Local\Google\Chrome\User Data\Default\Bookmarks", "file", False),
    "chrome_sessions": (r"AppData\Local\Google\Chrome\User Data\Default\Sessions", "dir", False),
    "edge_bookmarks": (r"AppData\Local\Microsoft\Edge\User Data\Default\Bookmarks", "file", False),
    "edge_sessions": (r"AppData\Local\Microsoft\Edge\User Data\Default\Sessions", "dir", False),
    "firefox_profiles": (r"AppData\Roaming\Mozilla\Firefox\Profiles", "dir", False),
    "windows_terminal": (r"AppData\Local\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState", "dir", False),
    "obs_studio": (r"AppData\Roaming\obs-studio", "dir", False),
    "saved_games": (r"Saved Games", "dir", False),
    "android_emulator": (r".android", "dir", True),
    "android_sdk": (r"AppData\Local\Android", "dir", True),
    "start_menu": (r"AppData\Roaming\Microsoft\Windows\Start Menu", "dir", True),
}

# --- "O que ficou de fora" (find_uncovered) ---
# Cada item não reconhecido cai num grupo. "rebuildable", "database" (bancos e WSL) e "partition" só informam:
# não vão para o backup.
SELECTABLE_GROUPS = {"personal", "config", "partial", "cloud", "system_root"}

# Pastas do perfil que os programas (ou o Windows) recriam sozinhos.
REBUILDABLE_NAMES = {
    ".cache", ".dartserver", ".dotnet", ".electron-gyp", ".expo", ".gradle", ".javacpp", ".konan", ".matplotlib",
    ".node-gyp", ".npm", ".nuget", ".pnpm-store", ".pub-cache", ".skiko", ".templateengine",
    "__pycache__", "node_modules", "links", "searches",
}
# Se um destes existir dentro da pasta, ela guarda configuração do usuário e deixa de ser só cache.
KEEP_MARKERS = {".gradle": ("gradle.properties", "init.gradle", "init.gradle.kts", "init.d")}

# "CrossDevice" é o celular vinculado ao Windows: os arquivos estão no aparelho, não no PC.
CLOUD_PREFIXES = ("crossdevice", "onedrive", "dropbox", "google drive", "meu drive", "my drive", "iclouddrive", "megasync")
CLOUD_ENV_VARS = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")

# Arquivos que o próprio Windows cria nas pastas
SYSTEM_FILES = {"desktop.ini", "thumbs.db"}
# Primeiro nível do disco do Windows: pastas e arquivos do próprio sistema.
# Nomes que começam com "$" também são pulados.
SYSTEM_ROOT_SKIP = {
    "windows", "windows.old", "program files", "program files (x86)", "program files (arm)", "programdata",
    "users", "documents and settings", "recovery", "system volume information", "perflogs", "config.msi",
    "msocache", "boot", "efi", "esd", "onedrivetemp",
    "bootmgr", "bootnxt", "boot.ini", "ntldr", "ntdetect.com", "autoexec.bat", "config.sys", "io.sys", "msdos.sys",
    "pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp", ".gamingroot",
}

# As próprias pastas de backup do RescueFormat, em minúsculas
BACKUP_NAMES = {"arquivos_de_backup_gerados", "rescueformat_backup"}

# Pastas padrão do Windows: nome do valor no Registro (User Shell Folders) e nome padrão.
# O Registro aponta o local real, inclusive quando a pasta foi movida para o OneDrive.
USER_SHELL_FOLDERS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
KNOWN_FOLDERS = {
    "pasta_documents": ("Personal", "Documents"),
    "pasta_desktop": ("Desktop", "Desktop"),
    "pasta_pictures": ("My Pictures", "Pictures"),
    "pasta_videos": ("My Video", "Videos"),
    "pasta_music": ("My Music", "Music"),
    "pasta_downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
}

WLAN_NS = {"w": "http://www.microsoft.com/networking/WLAN/profile/v1"}
NO_WINDOWS_KEY = "Não encontrada ou não autorizada"
WINGET_SOURCES = {"winget", "msstore"}
WINDOWS_APP_ID = "55c92734-d682-4d71-983e-d6ec3f16059f"


# --- Licença do Windows -------------------------------------------------------

def _registry_product_key():
    try:
        path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SoftwareProtectionPlatform"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return winreg.QueryValueEx(key, "BackupProductKeyDefault")[0] or None
    except OSError:
        return None


def get_windows_license():
    """Devolve (chave, info). A chave da placa-mãe (OEM, gravada no firmware) tem
    prioridade sobre a do Registro, que muitas vezes é uma chave genérica."""
    command = (
        "$s = Get-CimInstance SoftwareLicensingService; "
        "$p = Get-CimInstance SoftwareLicensingProduct -Filter "
        f"\"PartialProductKey IS NOT NULL AND ApplicationID='{WINDOWS_APP_ID}'\" | Select-Object -First 1; "
        "[pscustomobject]@{oem_key=$s.OA3xOriginalProductKey; edition=$p.Name; "
        "channel=$p.ProductKeyChannel; status=$p.LicenseStatus} | ConvertTo-Json -Compress"
    )
    try:
        data = _powershell_json(command)
    except (OSError, subprocess.SubprocessError, ValueError):
        data = {}

    oem_key = (data.get("oem_key") or "").strip() or None
    key = oem_key or _registry_product_key()
    info = {
        "edition": data.get("edition"),
        "channel": data.get("channel"),
        "activated": data.get("status") == 1,
        "key_source": "firmware" if oem_key else ("registry" if key else None),
    }
    return key or NO_WINDOWS_KEY, info


# --- Wi-Fi --------------------------------------------------------------------

def parse_wifi_profile(xml_bytes: bytes) -> dict | None:
    """Lê um perfil exportado pelo netsh (XML) e devolve SSID, senha e o XML original,
    que permite reimportar a rede no PC novo com `netsh wlan add profile`."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    ssid = root.findtext("w:SSIDConfig/w:SSID/w:name", namespaces=WLAN_NS) or root.findtext("w:name", namespaces=WLAN_NS)
    if not ssid:
        return None
    auth = root.findtext(".//w:authEncryption/w:authentication", namespaces=WLAN_NS) or ""
    key = root.findtext(".//w:sharedKey/w:keyMaterial", namespaces=WLAN_NS)
    protected = root.findtext(".//w:sharedKey/w:protected", namespaces=WLAN_NS)

    if key and protected != "true":
        password = key
    elif auth.lower() == "open":
        password = "Sem senha (rede aberta)"
    else:
        password = "Não disponível"
    return {
        "ssid": ssid,
        "password": password,
        "authentication": auth,
        "profile_xml": xml_bytes.decode("utf-8", errors="replace"),
    }


def get_wifi_passwords():
    """Exporta os perfis de Wi-Fi com `netsh wlan export` (XML, independe do idioma do
    Windows) e extrai as senhas. Os XMLs ficam numa pasta temporária apagada em seguida."""
    wifi_list = []
    try:
        with tempfile.TemporaryDirectory(prefix="rescueformat_wifi_") as tmp:
            subprocess.run(
                ["netsh", "wlan", "export", "profile", "key=clear", f"folder={tmp}"],
                capture_output=True, timeout=60, check=False,
            )
            seen = set()
            for xml_file in sorted(Path(tmp).glob("*.xml")):
                profile = parse_wifi_profile(xml_file.read_bytes())
                if profile and profile["ssid"] not in seen:
                    seen.add(profile["ssid"])
                    wifi_list.append(profile)
    except (OSError, subprocess.SubprocessError):
        return []
    return wifi_list


# --- Saúde do disco -----------------------------------------------------------

_HEALTH_BY_CODE = {0: "Healthy", 1: "Warning", 2: "Unhealthy", 5: "Unknown"}


def _health_text(value) -> str:
    if isinstance(value, int):
        return _HEALTH_BY_CODE.get(value, "Unknown")
    return str(value or "Unknown")


def summarize_disk_health(disks: list[dict]) -> dict:
    """Resume a lista do Get-PhysicalDisk em ok / warning / unknown."""
    items = [{
        "name": (d.get("FriendlyName") or "Disco").strip(),
        "media": str(d.get("MediaType") or ""),
        "health": _health_text(d.get("HealthStatus")),
    } for d in disks]

    if not items:
        return {"status": "unknown", "message": "Nenhum disco encontrado.", "disks": []}
    bad = [d["name"] for d in items if d["health"] in ("Warning", "Unhealthy")]
    if bad:
        return {"status": "warning", "message": f"ALERTA! O Windows aponta problema em: {', '.join(bad)}.", "disks": items}
    if all(d["health"] == "Healthy" for d in items):
        return {"status": "ok", "message": "Discos saudáveis segundo o Windows.", "disks": items}
    return {"status": "unknown", "message": "Não foi possível confirmar a saúde de todos os discos.", "disks": items}


def check_disk_health():
    """Verifica a saúde física dos discos pelo Windows (Get-PhysicalDisk).
    Substitui o `wmic`, que foi removido do Windows 11."""
    try:
        data = _powershell_json("Get-PhysicalDisk | Select-Object FriendlyName,MediaType,HealthStatus "
                                "| ConvertTo-Json -Compress")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"status": "unknown", "message": "Não foi possível verificar a saúde do disco.", "disks": []}
    if isinstance(data, dict):  # um único disco vem como objeto, não lista
        data = [data]
    return summarize_disk_health(data)


# --- Programas instalados -----------------------------------------------------

_UPDATE_RELEASE_TYPES = {"update", "hotfix", "security update", "service pack"}
_UPDATE_NAME = re.compile(r"^(update for|security update|hotfix)|\(KB\d+\)", re.IGNORECASE)


def _reg_value(key, name):
    try:
        return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def get_installed_apps():
    """Programas do Registro (Painel de Controle), sem componentes de sistema,
    sub-componentes de outro programa e atualizações do Windows."""
    apps = set()
    paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hkey, path in paths:
        try:
            with winreg.OpenKey(hkey, path) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as skey:
                            name = _reg_value(skey, "DisplayName")
                            if not name or _UPDATE_NAME.search(name):
                                continue
                            if _reg_value(skey, "SystemComponent") == 1 or _reg_value(skey, "ParentKeyName"):
                                continue
                            if str(_reg_value(skey, "ReleaseType") or "").lower() in _UPDATE_RELEASE_TYPES:
                                continue
                            apps.add(str(name).strip())
                    except OSError:
                        pass
        except OSError:
            pass
    return sorted(apps)


def parse_winget_list(text: str) -> list[dict]:
    """Lê a tabela do `winget list` (Nome | ID | Versão | [Disponível] | Origem).
    As colunas são localizadas pela posição dos títulos, que mudam com o idioma."""
    lines = text.splitlines()  # também separa os "\r" do indicador de progresso
    for i in range(len(lines) - 1):
        dashes = lines[i + 1].strip()
        if lines[i].strip() and dashes and set(dashes) == {"-"}:
            header, rows = lines[i], lines[i + 2:]
            break
    else:
        return []

    starts = [m.start() for m in re.finditer(r"\S+", header)]
    if len(starts) < 4:  # sem coluna de origem
        return []
    id_start, version_start, source_start = starts[1], starts[2], starts[-1]

    packages = []
    for line in rows:
        if len(line) <= id_start:
            continue
        name = line[:id_start].strip()
        package_id = line[id_start:version_start].strip()
        source = line[source_start:].strip() if len(line) > source_start else ""
        if name and package_id and " " not in package_id:
            packages.append({"name": name, "id": package_id, "source": source})
    return packages


def get_winget_packages() -> list[dict]:
    try:
        code, out = _run(["winget", "list", "--accept-source-agreements", "--disable-interactivity"], timeout=180)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_winget_list(out)


def winget_export(path: str, excluded_ids=()) -> int | None:
    """Gera o arquivo do `winget import` (IDs exatos de cada programa), sem os
    programas que o usuário desmarcou. Devolve quantos ficaram, ou None se falhar."""
    try:
        code, _ = _run(["winget", "export", "-o", path, "--accept-source-agreements",
                        "--disable-interactivity"], timeout=300)
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    excluded = set(excluded_ids)
    total = 0
    for source in data.get("Sources", []):
        source["Packages"] = [p for p in source.get("Packages", []) if p.get("PackageIdentifier") not in excluded]
        total += len(source["Packages"])
    data["Sources"] = [s for s in data.get("Sources", []) if s["Packages"]]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return total


def classify_apps(registry_apps: list[str], winget_packages: list[dict]) -> dict:
    """Separa o que o winget reinstala sozinho do que precisa ser baixado à mão."""
    auto, seen = [], set()
    for p in winget_packages:
        if p["source"] in WINGET_SOURCES and p["id"] not in seen:
            seen.add(p["id"])
            auto.append(p)
    auto.sort(key=lambda p: p["name"].lower())
    auto_names = {p["name"] for p in auto}
    manual = [name for name in registry_apps if name not in auto_names]
    return {"auto": auto, "manual": manual}


# --- Pastas de backup (gems) --------------------------------------------------

def get_known_folders(home: str) -> dict:
    """Caminho real de cada pasta padrão (Documentos, Área de Trabalho...)."""
    registry = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, USER_SHELL_FOLDERS) as key:
            for gem_id, (value_name, _) in KNOWN_FOLDERS.items():
                value = _reg_value(key, value_name)
                if value:
                    registry[gem_id] = os.path.expandvars(value)
    except OSError:
        pass
    return {gem_id: registry.get(gem_id) or os.path.join(home, default)
            for gem_id, (_, default) in KNOWN_FOLDERS.items()}


def _is_inside(path: str, parent: str) -> bool:
    a, b = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(parent))
    try:
        return a != b and os.path.commonpath([a, b]) == b
    except ValueError:  # unidades diferentes
        return False


def _relative_to(path: str, home: str) -> str | None:
    if _is_inside(path, home):
        return os.path.relpath(path, home)
    return None


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


# Reparse points de arquivos na nuvem (OneDrive e parecidos): IO_REPARSE_TAG_CLOUD, CLOUD_1 ... CLOUD_F
_CLOUD_TAG_MASK, _CLOUD_TAG = 0xFFFF0FFF, 0x9000001A


def _has_cloud_tag(entry: os.DirEntry) -> bool:
    try:
        tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    except OSError:
        return False
    return tag & _CLOUD_TAG_MASK == _CLOUD_TAG


def _is_link_dir(entry: os.DirEntry) -> bool:
    """Symlink ou junction, que o robocopy /XJ também não atravessa. Uma pasta do OneDrive é
    reparse point, mas guarda dados de verdade e é copiada, então precisa entrar na conta."""
    return is_reparse_dir(entry) and not _has_cloud_tag(entry)


def folder_size(path: str, exclude_names=COPY_EXCLUDE_DIRS, exclude_paths=()) -> int:
    return folder_stats(path, exclude_names, exclude_paths)[0]


def folder_stats(path: str, exclude_names=COPY_EXCLUDE_DIRS, exclude_paths=()) -> tuple[int, int]:
    """(soma dos arquivos, maior arquivo), pulando as mesmas pastas que o backup pula e os
    caminhos de `exclude_paths`. Só lê metadados: não baixa arquivos que estão só na nuvem."""
    if os.path.isfile(path):
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        return size, size
    exclude = {name.lower() for name in exclude_names}
    skip = {_path_key(p) for p in exclude_paths}
    total, largest, stack = 0, 0, [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if skip and _path_key(entry.path) in skip:
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.lower() not in exclude and not _is_link_dir(entry):
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            size = entry.stat(follow_symlinks=False).st_size
                            total += size
                            largest = max(largest, size)
                    except OSError:
                        pass
        except OSError:
            pass
    return total, largest


def _gem_stats(gem: dict) -> tuple[int, int]:
    """Tamanho e maior arquivo do que o backup.ps1 vai mesmo copiar deste item."""
    if gem.get("projects") == "memory":
        stats = [folder_stats(path) for path in agents.memory_dirs(gem["path"])]
        return sum(size for size, _ in stats), max((largest for _, largest in stats), default=0)
    skip = [*gem.get("exclude", ()), *gem.get("credentials", ())]
    if gem.get("projects") == "history":
        skip += agents.memory_dirs(gem["path"])
    return folder_stats(gem["path"], exclude_paths=skip)


def find_gems(home: str, known_folders: dict | None = None, with_sizes: bool = True) -> list[dict]:
    """Localiza as pastas de backup por caminho exato (não por busca no disco),
    evitando pegar toda pasta `.vscode` de projeto. Remove itens que já estão
    dentro de outro da lista, para não copiar duas vezes."""
    if known_folders is None:
        known_folders = get_known_folders(home)
    candidates = [(gem_id, path, "dir", False) for gem_id, path in known_folders.items()]
    candidates += [(gem_id, os.path.join(home, rel), kind, optional)
                   for gem_id, (rel, kind, optional) in HIDDEN_GEMS.items()]

    found, seen = [], set()
    for gem_id, path, kind, optional in candidates:
        key = os.path.normcase(os.path.abspath(path))
        exists = os.path.isfile(path) if kind == "file" else os.path.isdir(path)
        if key in seen or not exists:
            continue
        seen.add(key)
        found.append({
            "gem_id": gem_id,
            "path": path,
            "kind": kind,
            "relative": _relative_to(path, home),
            "optional": optional,
        })

    gems = [g for g in found if not any(_is_inside(g["path"], o["path"]) for o in found if o["kind"] == "dir")]
    # As pastas dos agentes ficam uma dentro da outra de propósito, cada uma com o que não copia
    gems += [g for g in agents.find_gems(home) if not any(
        _path_key(g["path"]) == _path_key(o["path"]) or _is_inside(g["path"], o["path"])
        for o in gems if o["kind"] == "dir")]
    for gem in gems:
        credentials = agents.credentials_in(gem["path"], home) if gem["kind"] == "dir" else []
        if credentials:
            gem["credentials"] = credentials
    if with_sizes:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for gem, (size, largest) in zip(gems, pool.map(_gem_stats, gems)):
                gem.update(size=size, largest=largest)
    return gems


# --- O que ficou de fora --------------------------------------------------------

def extra_id(path: str) -> str:
    """ID estável entre varreduras e seguro como nome de pasta em Pastas\\<id>."""
    return "extra_" + hashlib.sha256(_path_key(path).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def _is_empty_dir(path: str) -> bool:
    """Sem nada além do desktop.ini. Pasta sem permissão de leitura não conta como vazia."""
    try:
        with os.scandir(path) as it:
            return all(entry.name.lower() in SYSTEM_FILES for entry in it)
    except OSError:
        return False


def _is_cloud(path: str) -> bool:
    """Pasta de nuvem conhecida, ou com itens que o Windows marca como sincronizados."""
    synced = {_path_key(os.environ[v]) for v in CLOUD_ENV_VARS if os.environ.get(v)}
    if _path_key(path) in synced or os.path.basename(path).lower().startswith(CLOUD_PREFIXES):
        return True
    try:
        with os.scandir(path) as it:
            return any(_has_cloud_tag(entry) for entry in it)
    except OSError:
        return False


def _uncovered_group(path: str, kind: str, in_home: bool, has_gem: bool) -> str:
    name = os.path.basename(path).lower()
    if kind == "dir":
        if _is_cloud(path):
            return "cloud"
        if has_gem and in_home:
            return "partial"
        if name in REBUILDABLE_NAMES and not any(
                os.path.exists(os.path.join(path, marker)) for marker in KEEP_MARKERS.get(name, ())):
            return "rebuildable"
    if not in_home:
        return "system_root"
    if name.startswith(".") or (kind == "file" and name.endswith((".log", ".tmp", ".dmp"))):
        return "config"
    return "personal"


def _first_level(root: str, skip) -> list[tuple[str, str]]:
    """(caminho, tipo) do primeiro nível, sem links, arquivos vazios nem itens recusados por `skip`."""
    items = []
    try:
        with os.scandir(root) as it:
            for entry in it:
                try:
                    if skip(entry.name.lower()) or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if not _is_link_dir(entry):
                            items.append((entry.path, "dir"))
                    elif entry.is_file(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_size:
                        items.append((entry.path, "file"))
                except OSError:
                    continue
    except OSError:
        pass
    return items


def find_uncovered(home: str, gems: list[dict], system_root: str | None = None) -> list[dict]:
    """O que existe no primeiro nível do perfil e do disco do Windows e que o backup não
    leva sozinho. `size` conta só o que está fora das gems: assim, somar gems e extras
    escolhidos nunca conta o mesmo arquivo duas vezes."""
    if system_root is None:
        system_root = os.environ.get("SystemDrive", "C:") + "\\"

    def skip_home(name: str) -> bool:
        return name == "appdata" or name.startswith("ntuser") or name in SYSTEM_FILES or name in BACKUP_NAMES

    def skip_root(name: str) -> bool:
        return name.startswith("$") or name in SYSTEM_ROOT_SKIP or name in SYSTEM_FILES or name in BACKUP_NAMES

    candidates = [(path, kind, True) for path, kind in _first_level(home, skip_home)]
    candidates += [(path, kind, False) for path, kind in _first_level(system_root, skip_root)]

    found, inner_gems = [], []
    home_key = _path_key(home)
    for path, kind, in_home in candidates:
        if _path_key(path) == home_key or _is_inside(home, path):  # perfil fora de C:\Users
            continue
        if any(_path_key(path) == _path_key(g["path"]) or (g["kind"] == "dir" and _is_inside(path, g["path"]))
               for g in gems):
            continue
        if kind == "dir" and _is_empty_dir(path):
            continue
        inner = [g["path"] for g in gems if kind == "dir" and _is_inside(g["path"], path)]
        group = _uncovered_group(path, kind, in_home, bool(inner))
        found.append({
            "gem_id": extra_id(path),
            "name": os.path.basename(path),
            "path": path,
            "kind": kind,
            # Sem destino automático: na raiz do disco, pode faltar permissão; na nuvem, a cópia
            # sobrescreveria versões mais novas já sincronizadas. A restauração é manual.
            "relative": _relative_to(path, home) if in_home and group != "cloud" else None,
            "group": group,
        })
        credentials = agents.credentials_in(path, home) if kind == "dir" else []
        if credentials:
            found[-1]["credentials"] = credentials
        inner_gems.append(inner + credentials)

    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = pool.map(lambda item, inner: folder_stats(item["path"], exclude_paths=inner), found, inner_gems)
        for item, (size, largest) in zip(found, sizes):
            item.update(size=size, largest=largest)
    found.sort(key=lambda item: item["size"], reverse=True)
    return found


def database_items(listed: list[dict]) -> list[dict]:
    """Bancos de dados e WSL no formato de "O que ficou de fora". Só informam: os arquivos de um
    banco ligado não podem ser copiados, então o usuário precisa exportar. `listed` são as gems
    e os itens já encontrados: um banco dentro deles já aparece na tela."""
    items = []
    for db in databases.find_databases():
        path = db["path"]
        if any(_path_key(path) == _path_key(i["path"]) or _is_inside(path, i["path"]) for i in listed):
            continue
        item = {"gem_id": extra_id(path), "name": db["name"], "path": path, "kind": "dir", "relative": None,
                "size": folder_size(path), "group": "database", "engine": db["engine"], "in_use": db["in_use"]}
        if db.get("distro"):
            item["distro"] = db["distro"]
        items.append(item)
    return items


def partition_items() -> list[dict]:
    """Outras partições do disco físico do Windows que têm arquivos. Só informam: formatar o C: não
    mexe nelas, mas apagar todas as partições na instalação do Windows leva tudo junto."""
    def skip(name: str) -> bool:
        return name.startswith("$") or name == "system volume information" or name in SYSTEM_FILES or name in BACKUP_NAMES

    return [{"gem_id": extra_id(d["id"]), "name": f"{d['id'][:2]} {d['label']}", "path": d["id"], "kind": "dir",
             "relative": None, "size": d["used"], "group": "partition"}
            for d in list_drives() if d["windows_disk"] and _first_level(d["id"], skip)]


def list_uncovered(home: str, gems: list[dict]) -> list[dict]:
    """Tudo o que o app sabe que fica fora do backup: pastas, arquivos, bancos, WSL e outras partições."""
    found = find_uncovered(home, gems)
    return database_items(gems + found) + partition_items() + found


def merge_extras(gems: list[dict], excluded_ids: set, extras: list[dict]) -> list[dict]:
    """Junta as gems marcadas com os extras escolhidos, sem copiar nada duas vezes.

    Quando um extra contém uma gem:
    - desmarcada: a gem vai para `exclude` do extra, e o backup.ps1 não a copia;
    - marcada, e o extra volta sozinho para o perfil: a gem sai da lista (vai junto com o extra);
    - marcada, mas com destino próprio (Documentos dentro do OneDrive, por exemplo): continua
      como item separado e entra em `exclude`, para ser restaurada no lugar certo.
    """
    absorbed, merged = set(), []
    for extra in extras:
        item = {**extra, "exclude": []}
        for gem in gems:
            if extra["kind"] != "dir" or not _is_inside(gem["path"], extra["path"]):
                continue
            goes_along = extra["relative"] and gem["gem_id"] not in KNOWN_FOLDERS
            if gem["gem_id"] not in excluded_ids and goes_along:
                absorbed.add(gem["gem_id"])
                item["size"] += gem.get("size", 0)
                item["largest"] = max(item.get("largest", 0), gem.get("largest", 0))
                item["exclude"] += gem.get("exclude", ())
            else:
                item["exclude"].append(gem["path"])
        merged.append(item)
    kept = [g for g in gems if g["gem_id"] not in excluded_ids and g["gem_id"] not in absorbed]
    return kept + merged


# --- Projetos Git ---------------------------------------------------------------

def list_repos(home: str, system_root: str | None = None) -> list[dict]:
    """Projetos Git do perfil, da raiz do disco e das outras partições do disco do Windows."""
    if system_root is None:
        system_root = os.environ.get("SystemDrive", "C:") + "\\"

    def skip(name: str) -> bool:
        return name.startswith("$") or name in SYSTEM_ROOT_SKIP or name in BACKUP_NAMES

    folders = [(home, False)]
    # Pastas ocultas do perfil são de programas: só interessa se a própria pasta for um projeto
    folders += [(path, not os.path.basename(path).startswith(".")) for path, kind
                in _first_level(home, lambda name: name == "appdata" or name in BACKUP_NAMES) if kind == "dir"]
    folders += [(path, True) for path, kind in _first_level(system_root, skip)
                if kind == "dir" and not _is_inside(home, path)]
    partitions = [d["id"] for d in list_drives() if d["windows_disk"]]
    folders += [(path, True) for root in partitions for path, kind in _first_level(root, skip) if kind == "dir"]

    found = repos.inspect_all(repos.find_repos(folders, _is_link_dir))
    for repo in found:
        # A partição em si só avisa (partition_items), então um projeto dela também não trava o selo
        repo["partition"] = any(_is_inside(repo["path"], root) for root in partitions)
    return found


def is_covered(path: str, gems: list[dict]) -> bool:
    """A pasta vai inteira para o backup dentro de algum destes itens? Mesma regra de isCovered em
    frontend/src/lib/selection.js."""
    skipped = {name.lower() for name in COPY_EXCLUDE_DIRS}

    def same_or_inside(child: str, parent: str) -> bool:
        return _path_key(child) == _path_key(parent) or _is_inside(child, parent)

    for gem in gems:
        if gem["kind"] != "dir" or gem.get("projects") or not same_or_inside(path, gem["path"]):
            continue
        parts = os.path.relpath(path, gem["path"]).lower().split(os.sep)
        if not skipped.intersection(parts) and not any(same_or_inside(path, e) for e in gem.get("exclude", ())):
            return True
    return False


# --- Varredura ----------------------------------------------------------------

SCAN_STEPS = 9  # etapas do progresso em fast_scan

CATEGORIES = {
    ".pdf": "documents", ".docx": "documents", ".txt": "documents", ".xlsx": "documents",
    ".mp4": "media", ".jpg": "media", ".png": "media", ".mp3": "media", ".mkv": "media",
    ".py": "code", ".js": "code", ".html": "code", ".jsx": "code", ".ts": "code", ".json": "code",
    ".zip": "archives", ".rar": "archives", ".7z": "archives", ".tar": "archives", ".gz": "archives",
}


def walk_files(start_path, max_depth, downloads_dir=None):
    """Varre o disco atrás de lixo, arquivos grandes e resumo (contagem/tamanho) por categoria."""
    downloads_key = os.path.normcase(os.path.abspath(downloads_dir)) if downloads_dir else None
    results = {
        "junk": [],
        "large_files": [],
        "files_by_category": {
            cat: {"count": 0, "size": 0} for cat in ("documents", "media", "code", "archives")
        },
    }
    # Usamos uma pilha (stack) em vez de recursão para melhor controle de profundidade e memória
    stack = [(start_path, 0)]
    while stack:
        current_path, depth = stack.pop()
        if depth > max_depth:
            continue
        try:
            with os.scandir(current_path) as it:
                for entry in it:
                    # Ignorar symlinks e junctions para evitar loops e não sair do perfil
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if is_reparse_dir(entry):
                            continue
                        if entry.name in JUNK_DIRS:
                            results["junk"].append({"path": entry.path, "type": "dir", "name": entry.name})
                            continue  # Não entra na pasta de lixo
                        stack.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        try:
                            size = entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            size = 0
                        # Caçador de arquivos pesados (> 100MB)
                        if size > 100 * 1024 * 1024:
                            results["large_files"].append({"path": entry.path, "size": size})
                        # Identificar arquivos Lixo isolados (Ex: Instaladores velhos em Downloads)
                        ext = Path(entry.name).suffix.lower()
                        in_downloads = (os.path.normcase(os.path.abspath(current_path)) == downloads_key if downloads_key
                                        else os.path.basename(current_path).lower() == "downloads")
                        if ext in {".exe", ".msi"} and in_downloads:
                            results["junk"].append({"path": entry.path, "type": "file", "size": size, "name": entry.name})
                        if ext in CATEGORIES:
                            bucket = results["files_by_category"][CATEGORIES[ext]]
                            bucket["count"] += 1
                            bucket["size"] += size
        except OSError:
            continue

    # Ordenar os arquivos pesados (Top maiores primeiro)
    results["large_files"].sort(key=lambda x: x["size"], reverse=True)
    results["large_files"] = results["large_files"][:50]  # Pega apenas os Top 50
    return results


def fast_scan(start_path, max_depth=6, on_progress=None):
    """
    Realiza uma varredura profunda e mapeia TODOS os programas instalados e pastas de backup.
    As consultas lentas (winget, PowerShell, tamanhos) rodam em paralelo.
    """
    home = os.path.expanduser("~")
    downloads = get_known_folders(home).get("pasta_downloads")
    total_steps = SCAN_STEPS
    done_steps = 0
    lock = threading.Lock()

    if on_progress:
        on_progress(0, total_steps, "Iniciando varredura do sistema...")

    def tracked(label, fn, *args):
        nonlocal done_steps
        result = fn(*args)
        if on_progress:
            with lock:
                done_steps += 1
                on_progress(done_steps, total_steps, label)
        return result

    # Só os caminhos (rápido): a lista do que ficou de fora não precisa esperar os tamanhos
    known_gems = find_gems(home, with_sizes=False)

    with ThreadPoolExecutor(max_workers=SCAN_STEPS) as pool:
        f_walk = pool.submit(tracked, "Arquivos e caches mapeados", walk_files, start_path, max_depth, downloads)
        f_gems = pool.submit(tracked, "Pastas de backup medidas", find_gems, home)
        f_uncovered = pool.submit(tracked, "Pastas fora do backup listadas", list_uncovered, home, known_gems)
        f_repos = pool.submit(tracked, "Projetos Git verificados", list_repos, home)
        f_registry = pool.submit(tracked, "Programas do Registro lidos", get_installed_apps)
        f_winget = pool.submit(tracked, "Pacotes do winget consultados", get_winget_packages)
        f_license = pool.submit(tracked, "Licença do Windows verificada", get_windows_license)
        f_wifi = pool.submit(tracked, "Redes Wi-Fi mapeadas", get_wifi_passwords)
        f_disk = pool.submit(tracked, "Saúde dos discos verificada", check_disk_health)

        windows_key, windows_license = f_license.result()
        registry_apps = f_registry.result()
        results = {
            **f_walk.result(),
            "gems": f_gems.result(),
            "uncovered": f_uncovered.result(),
            "repos": f_repos.result(),
            "agents": agents.summary(known_gems),
            "installed_apps": registry_apps,
            "apps": classify_apps(registry_apps, f_winget.result()),
            "windows_key": windows_key,
            "windows_license": windows_license,
            "wifi_passwords": f_wifi.result(),
            "disk_health": f_disk.result(),
        }
    return results


if __name__ == "__main__":
    print("Iniciando varredura rápida na pasta de Usuário...")
    start = time.time()
    data = fast_scan(os.path.expanduser("~"), max_depth=4)
    print(f"\nVarredura finalizada em {time.time() - start:.2f} segundos!")
    print(f"Lixo: {len(data['junk'])} | Gems: {len(data['gems'])} | Grandes: {len(data['large_files'])}")
    print(f"Programas: {len(data['apps']['auto'])} via winget, {len(data['apps']['manual'])} manuais")
    print(f"Wi-Fi: {len(data['wifi_passwords'])} | Disco: {data['disk_health']['status']} | "
          f"Licença: {data['windows_license']}")
    for gem in data["gems"]:
        print(f" - {gem['gem_id']:18} {gem['size'] / 2**30:7.2f} GB  {'(opcional) ' if gem['optional'] else ''}{gem['path']}")
