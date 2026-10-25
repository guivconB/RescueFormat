import json
import os
import subprocess
import tempfile
import time
import winreg
import xml.etree.ElementTree as ET
from pathlib import Path

# Diretórios que sabemos que são lixo (pastas pesadas que não precisam de backup)
JUNK_DIRS = {"node_modules", ".cache", "Temp", "tmp", "$RECYCLE.BIN", "System Volume Information"}

# Ouro puro: pastas de configurações cruciais (Hidden Gems), relativas ao perfil do usuário
HIDDEN_GEMS = {
    "antigravity": r".gemini\antigravity",
    "android_emulator": r".android",
    "android_sdk": r"AppData\Local\Android",
    "vscode": r".vscode",
    "vscode_roaming": r"AppData\Roaming\Code",
    "chrome_sessions": r"AppData\Local\Google\Chrome\User Data\Default\Sessions",
    "edge_sessions": r"AppData\Local\Microsoft\Edge\User Data\Default\Sessions",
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


def get_windows_product_key():
    """Tenta recuperar a chave original do Windows do registro."""
    try:
        path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SoftwareProtectionPlatform"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            product_key = winreg.QueryValueEx(key, "BackupProductKeyDefault")[0]
            return product_key
    except Exception:
        return "Não encontrada ou não autorizada"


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
    command = ("Get-PhysicalDisk | Select-Object FriendlyName,MediaType,HealthStatus "
               "| ConvertTo-Json -Compress")
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, timeout=60, check=True,
        )
        raw = result.stdout.decode("oem", errors="replace").strip()
        data = json.loads(raw) if raw else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"status": "unknown", "message": "Não foi possível verificar a saúde do disco.", "disks": []}
    if isinstance(data, dict):  # um único disco vem como objeto, não lista
        data = [data]
    return summarize_disk_health(data)


def get_installed_apps():
    """Busca aplicativos instalados lendo o registro do Windows."""
    apps = set()
    paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")
    ]
    for hkey, path in paths:
        try:
            with winreg.OpenKey(hkey, path) as key:
                for i in range(0, winreg.QueryInfoKey(key)[0]):
                    try:
                        skey_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, skey_name) as skey:
                            name = winreg.QueryValueEx(skey, "DisplayName")[0]
                            if name and not name.startswith("Update"):
                                apps.add(name)
                    except OSError:
                        pass
        except OSError:
            pass
    return sorted(list(apps))


def get_known_folders(home: str) -> dict:
    """Caminho real de cada pasta padrão (Documentos, Área de Trabalho...)."""
    registry = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, USER_SHELL_FOLDERS) as key:
            for gem_id, (value_name, _) in KNOWN_FOLDERS.items():
                try:
                    registry[gem_id] = os.path.expandvars(winreg.QueryValueEx(key, value_name)[0])
                except OSError:
                    pass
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


def find_gems(home: str, known_folders: dict | None = None) -> list[dict]:
    """Localiza as pastas de backup por caminho exato (não por busca no disco),
    evitando pegar toda pasta `.vscode` de projeto. Remove pastas que já estão
    dentro de outra da lista, para não copiar duas vezes."""
    if known_folders is None:
        known_folders = get_known_folders(home)
    candidates = list(known_folders.items())
    candidates += [(gem_id, os.path.join(home, rel)) for gem_id, rel in HIDDEN_GEMS.items()]

    found, seen = [], set()
    for gem_id, path in candidates:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or not os.path.isdir(path):
            continue
        seen.add(key)
        found.append({"path": path, "gem_id": gem_id})

    return [g for g in found if not any(_is_inside(g["path"], other["path"]) for other in found)]


def fast_scan(start_path, max_depth=6):
    """
    Realiza uma varredura profunda e mapeia TODOS os programas instalados e pastas de backup.
    """
    results = {
        "junk": [],
        "gems": find_gems(os.path.expanduser("~")),
        "large_files": [],
        "installed_apps": get_installed_apps(),
        "windows_key": get_windows_product_key(),
        "wifi_passwords": get_wifi_passwords(),
        "disk_health": check_disk_health(),
        "files_by_category": {
            "documents": [],
            "media": [],
            "code": [],
            "archives": []
        }
    }

    # Mapa simples de categorias por extensão
    categories = {
        ".pdf": "documents", ".docx": "documents", ".txt": "documents", ".xlsx": "documents",
        ".mp4": "media", ".jpg": "media", ".png": "media", ".mp3": "media", ".mkv": "media",
        ".py": "code", ".js": "code", ".html": "code", ".jsx": "code", ".ts": "code", ".json": "code",
        ".zip": "archives", ".rar": "archives", ".7z": "archives", ".tar": "archives", ".gz": "archives"
    }

    try:
        # Usamos uma pilha (stack) em vez de recursão para melhor controle de profundidade e memória
        stack = [(start_path, 0)]

        while stack:
            current_path, depth = stack.pop()

            if depth > max_depth:
                continue

            try:
                with os.scandir(current_path) as it:
                    for entry in it:
                        # Ignorar atalhos de sistema para evitar loops infinitos
                        if entry.is_symlink():
                            continue

                        if entry.is_dir():
                            # Verificar se é lixo (Junk)
                            if entry.name in JUNK_DIRS:
                                results["junk"].append({"path": entry.path, "type": "dir", "name": entry.name})
                                continue  # Não entra na pasta de lixo

                            stack.append((entry.path, depth + 1))

                        elif entry.is_file():
                            try:
                                size = entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                size = 0

                            # Caçador de arquivos pesados (> 100MB)
                            if size > 100 * 1024 * 1024:
                                results["large_files"].append({"path": entry.path, "size": size})

                            # Identificar arquivos Lixo isolados (Ex: Instaladores velhos em Downloads)
                            ext = Path(entry.name).suffix.lower()
                            if ext in {".exe", ".msi"} and "Downloads" in current_path:
                                results["junk"].append({"path": entry.path, "type": "file", "size": size, "name": entry.name})

                            # Categorização normal
                            if ext in categories:
                                cat = categories[ext]
                                results["files_by_category"][cat].append({"path": entry.path, "size": size})

            except PermissionError:
                continue
            except OSError:
                continue
    except Exception as e:
        print(f"Erro crítico ao escanear {start_path}: {e}")

    # Ordenar os arquivos pesados (Top maiores primeiro)
    results["large_files"].sort(key=lambda x: x["size"], reverse=True)
    results["large_files"] = results["large_files"][:50]  # Pega apenas os Top 50

    return results


if __name__ == "__main__":
    print("Iniciando varredura rápida na pasta de Usuário...")
    user_home = os.path.expanduser("~")
    start = time.time()

    # Rodando um teste local rápido (profundidade 4 para não demorar no teste)
    data = fast_scan(user_home, max_depth=4)

    print(f"\nVarredura finalizada em {time.time() - start:.2f} segundos!")
    print(f"Lixo encontrado: {len(data['junk'])} pastas/arquivos")
    print(f"Configurações ocultas (Gems) encontradas: {len(data['gems'])}")
    print(f"Arquivos Gigantes (>100MB): {len(data['large_files'])}")
    print(f"Redes Wi-Fi: {len(data['wifi_passwords'])} | Disco: {data['disk_health']['status']}")
    if data['gems']:
        print("\nGems detalhadas:")
        for gem in data['gems']:
            print(f" - {gem['gem_id']}: {gem['path']}")
