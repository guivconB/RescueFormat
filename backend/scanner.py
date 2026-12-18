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
HIDDEN_GEMS = {
    "antigravity": (r".gemini\antigravity", "dir", False),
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


def folder_size(path: str, exclude_names=COPY_EXCLUDE_DIRS) -> int:
    """Soma o tamanho dos arquivos, pulando as mesmas pastas que o backup pula."""
    if os.path.isfile(path):
        return os.path.getsize(path)
    exclude = set(exclude_names)
    total, stack = 0, [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not is_reparse_dir(entry) and entry.name not in exclude:
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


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
    if with_sizes:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for gem, size in zip(gems, pool.map(lambda g: folder_size(g["path"]), gems)):
                gem["size"] = size
    return gems


# --- Varredura ----------------------------------------------------------------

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
    total_steps = 7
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

    with ThreadPoolExecutor(max_workers=7) as pool:
        f_walk = pool.submit(tracked, "Arquivos e caches mapeados", walk_files, start_path, max_depth, downloads)
        f_gems = pool.submit(tracked, "Pastas de backup medidas", find_gems, home)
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
