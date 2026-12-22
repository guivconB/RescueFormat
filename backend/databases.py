"""Bancos de dados e distribuições do WSL no disco do Windows, que o backup não copia.

MySQL, MongoDB e parecidos guardam os dados em ProgramData, Program Files ou AppData,
pastas que a lista "O que ficou de fora" não abre. Este módulo só localiza as pastas:
não conecta nos bancos nem lê o conteúdo deles. Copiar os arquivos com o banco ligado
gera uma cópia corrompida, então o app avisa e ensina a exportar. O WSL é o mesmo caso: o winget
reinstala o Ubuntu, mas vazio, porque os arquivos do Linux ficam num disco virtual em AppData.
"""
import os
import re
import winreg
from pathlib import Path

ENGINE_NAMES = {
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "mongodb": "MongoDB",
    "postgresql": "PostgreSQL",
    "sqlserver": "SQL Server",
    "docker": "Docker (contêineres e volumes)",
    "wsl": "WSL",
}

# Locais padrão: (banco, variável de ambiente, padrão da pasta de dados). Acham também os dados de
# versões já desinstaladas, que nenhum serviço usa mais.
DEFAULT_LOCATIONS = (
    ("mysql", "ProgramData", "MySQL/MySQL Server */Data"),
    ("mariadb", "ProgramFiles", "MariaDB */data"),
    ("mongodb", "ProgramFiles", "MongoDB/Server/*/data"),
    ("postgresql", "ProgramFiles", "PostgreSQL/*/data"),
    ("sqlserver", "ProgramFiles", "Microsoft SQL Server/MSSQL*/MSSQL/DATA"),
    ("docker", "LOCALAPPDATA", "Docker/wsl/disk"),
    ("docker", "LOCALAPPDATA", "Docker/wsl/data"),  # versões antigas do Docker Desktop
)

_WSL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Lxss"
_SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
_SERVICE_ENGINES = {"mysqld": "mysql", "mysqld-nt": "mysql", "mariadbd": "mariadb", "mongod": "mongodb",
                    "pg_ctl": "postgresql", "postgres": "postgresql"}
_VERSION = re.compile(r"\d+(?:\.\d+)*")


def _service_commands() -> list[str]:
    """Linha de comando de cada serviço do Windows."""
    commands = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _SERVICES_KEY) as services:
            for i in range(winreg.QueryInfoKey(services)[0]):
                try:
                    with winreg.OpenKey(services, winreg.EnumKey(services, i)) as key:
                        commands.append(str(winreg.QueryValueEx(key, "ImagePath")[0]))
                except OSError:  # serviço sem executável ou sem permissão de leitura
                    continue
    except OSError:
        pass
    return commands


def _split_command(command: str) -> list[str]:
    """Executável e argumentos, respeitando aspas. As barras invertidas ficam como estão.

    Alguns serviços gravam o executável sem aspas mesmo com espaços no caminho
    (C:\\Program Files\\...\\mongod.exe --config ...): nesse caso ele vai até o ".exe".
    """
    head = re.match(r'\s*([^"]+?\.exe)(?=\s|$)', command, re.IGNORECASE)
    rest = command[head.end():] if head else command
    parts = [part.replace('"', "") for part in re.findall(r'(?:[^\s"]|"[^"]*")+', rest)]
    return [head.group(1), *parts] if head else parts


def _option(args: list[str], *names: str) -> str | None:
    """Valor de `--opção valor` ou `--opção=valor`."""
    for i, arg in enumerate(args):
        name, equals, value = arg.partition("=")
        if name.lower() in names:
            return value if equals else (args[i + 1] if i + 1 < len(args) else None)
    return None


def _config_value(path: str | None, pattern: str) -> str | None:
    """Primeiro valor que casa com `pattern` num arquivo de configuração (.ini ou .cfg)."""
    if not path:
        return None
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("mbcs", errors="replace")
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return match.group(1).strip().strip("\"'") if match else None


def service_data_dir(command: str) -> tuple[str, str] | None:
    """(banco, pasta de dados) de um serviço, pela linha de comando e pela configuração que ela indica."""
    args = _split_command(os.path.expandvars(command))
    if not args:
        return None
    program = os.path.basename(args[0]).lower().removesuffix(".exe")
    engine = _SERVICE_ENGINES.get(program)
    if engine is None:
        return None
    if engine in ("mysql", "mariadb"):
        if "mariadb" in command.lower():  # o MariaDB também usa o nome mysqld.exe
            engine = "mariadb"
        path = _option(args, "--datadir") or _config_value(
            _option(args, "--defaults-file"), r"^[ \t]*datadir[ \t]*=[ \t]*([^\r\n#]+)")
    elif engine == "mongodb":
        path = _option(args, "--dbpath") or _config_value(
            _option(args, "--config", "-f"), r"^[ \t]*dbPath[ \t]*[:=][ \t]*([^\r\n#]+)")
    else:
        path = next((args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "-D"), None)  # -d é outra opção
    if not path or not os.path.isabs(path):
        return None
    return engine, os.path.normpath(path)


def _default_data_dirs() -> list[tuple[str, str]]:
    found = []
    for engine, variable, pattern in DEFAULT_LOCATIONS:
        base = os.environ.get(variable)
        if not base:
            continue
        try:
            found += [(engine, str(path)) for path in sorted(Path(base).glob(pattern))]
        except OSError:
            continue
    return found


def _wsl_distros() -> list[tuple[str, str]]:
    """(nome, pasta) de cada distribuição do WSL deste usuário."""
    distros = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WSL_KEY) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, i)) as key:
                        distros.append((str(winreg.QueryValueEx(key, "DistributionName")[0]),
                                        str(winreg.QueryValueEx(key, "BasePath")[0])))
                except OSError:  # instalação do WSL pela metade
                    continue
    except OSError:
        pass
    return distros


def find_wsl(drive: str) -> list[dict]:
    """Distribuições do WSL guardadas na unidade. As do Docker ficam de fora: já aparecem como Docker."""
    found = []
    for name, path in _wsl_distros():
        path = os.path.normpath(path.removeprefix("\\\\?\\"))
        if name.lower().startswith("docker-desktop") or os.path.splitdrive(path)[0].upper() != drive:
            continue
        if os.path.isdir(path):
            found.append({"engine": "wsl", "name": f"{name} (WSL)", "path": path, "in_use": None, "distro": name})
    return found


def _is_empty(path: str) -> bool:
    """Pasta protegida (a do MySQL só abre como administrador) não conta como vazia."""
    try:
        with os.scandir(path) as entries:
            return next(entries, None) is None
    except OSError:
        return False


def _name(engine: str, path: str) -> str:
    """Nome com a versão, quando ela está na pasta de cima: "MySQL 8.0"."""
    version = _VERSION.search(os.path.basename(os.path.dirname(path))) if engine not in ("docker", "sqlserver") else None
    return f"{ENGINE_NAMES[engine]} {version.group()}" if version else ENGINE_NAMES[engine]


def find_databases(system_drive: str | None = None) -> list[dict]:
    """Pastas de dados que existem no disco do Windows, e as distribuições do WSL.

    `in_use` diz se um serviço do Windows aponta para a pasta. None quando não se aplica
    (Docker e WSL) ou quando os serviços não indicam a pasta (SQL Server).
    """
    drive = (system_drive or os.environ.get("SystemDrive", "C:")).upper().rstrip("\\")
    in_service = [found for found in map(service_data_dir, _service_commands()) if found]
    service_keys = {os.path.normcase(path) for _, path in in_service}

    databases, seen = [], set()
    for engine, path in in_service + _default_data_dirs():
        key = os.path.normcase(os.path.normpath(path))
        if key in seen or os.path.splitdrive(path)[0].upper() != drive:
            continue
        seen.add(key)
        if not os.path.isdir(path) or _is_empty(path):
            continue
        databases.append({
            "engine": engine,
            "name": _name(engine, path),
            "path": path,
            "in_use": None if engine in ("docker", "sqlserver") else key in service_keys,
        })
    return databases + find_wsl(drive)
