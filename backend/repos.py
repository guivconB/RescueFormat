"""Projetos Git do PC e o que existe neles que ainda não está em nenhum servidor.

Só leitura: nenhum comando daqui muda o repositório, acessa a rede ou pede senha. O app avisa e
mostra os comandos; commit e push são decisão da pessoa.
"""
import fnmatch
import hashlib
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

# Pastas em que não vale procurar projetos, em minúsculas
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "site-packages", ".cache", ".gradle", "appdata",
    "$recycle.bin", "system volume information", "arquivos_de_backup_gerados", "rescueformat_backup",
}
MAX_DEPTH = 8
GIT_TIMEOUT = 20
MAX_BRANCHES = 30

# Arquivos que costumam ficar no .gitignore e fazem falta: o `git clone` não os traz de volta
IGNORED_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "*.jks", "*.keystore",
                    "google-services.json", "googleservice-info.plist", "local.settings.json")
MAX_IGNORED = 10

# Variáveis que fariam o Git olhar outro repositório em vez do que foi pedido
_GIT_ENV = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE"}


class RepoError(Exception):
    """O repositório não pôde ser lido. A mensagem é um código, traduzido na interface."""


# --- Busca --------------------------------------------------------------------------

def repo_id(path: str) -> str:
    key = os.path.normcase(os.path.abspath(path))
    return "repo_" + hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def find_repos(folders: list[tuple[str, bool]], is_link_dir) -> list[str]:
    """Pastas com `.git` a partir de (pasta, procurar dentro dela?). `.git` pode ser arquivo, no caso
    de worktrees e submódulos. `is_link_dir` diz quais pastas são atalhos e não devem ser seguidas."""
    found, stack = [], [(path, 0 if deep else MAX_DEPTH) for path, deep in folders]
    while stack:
        path, depth = stack.pop()
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError:
            continue
        if any(e.name == ".git" for e in entries):
            found.append(path)
        if depth >= MAX_DEPTH:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False) and entry.name.lower() not in SKIP_DIRS and not is_link_dir(entry):
                    stack.append((entry.path, depth + 1))
            except OSError:
                continue
    return sorted(set(found), key=str.lower)


# --- Situação de cada repositório ---------------------------------------------------

def _git(path: str, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise RepoError("no_git")
    env = {k: v for k, v in os.environ.items() if k.upper() not in _GIT_ENV}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    # fsmonitor é um programa que o próprio repositório pode mandar executar
    command = [git, "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", "-C", path, *args]
    try:
        result = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, env=env,
                                timeout=GIT_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise RepoError("timeout")
    except OSError:
        raise RepoError("failed")
    if result.returncode != 0:
        # Nunca mexer em safe.directory por conta própria: é uma proteção do Git
        raise RepoError("owner" if b"dubious ownership" in result.stderr else "failed")
    return result.stdout.decode("utf-8", errors="replace")


def _is_worktree(path: str) -> bool:
    """Cópia de trabalho extra: as branches e o stash pertencem ao repositório principal."""
    try:
        with open(os.path.join(path, ".git"), "r", encoding="utf-8", errors="replace") as f:
            return "/worktrees/" in f.read(4096).replace("\\", "/")
    except OSError:  # .git é uma pasta
        return False


def _ignored_files(path: str) -> list[str]:
    names = []
    for line in _git(path, "ls-files", "-z", "-o", "-i", "--exclude-standard", "--directory").split("\0"):
        name = os.path.basename(line).lower()  # pastas terminam em "/" e ficam sem nome
        if name and any(fnmatch.fnmatchcase(name, p) for p in IGNORED_PATTERNS):
            names.append(line)
    return names[:MAX_IGNORED]


def inspect(path: str) -> dict:
    """O que só existe neste PC. `error` diz por que não deu para verificar."""
    repo = {"id": repo_id(path), "name": os.path.basename(path.rstrip("\\/")) or path, "path": path,
            "branch": None, "changed": 0, "untracked": 0, "unpushed": 0, "branches": [], "stashes": 0,
            "remote": None, "ignored": [], "pending": False, "error": None}
    try:
        unborn = False
        for line in _git(path, "status", "--porcelain=v2", "--branch", "-z").split("\0"):
            if line.startswith("# branch.oid "):
                unborn = line.endswith("(initial)")
            elif line.startswith("# branch.head "):
                name = line.removeprefix("# branch.head ")
                repo["branch"] = None if name == "(detached)" else name
            elif line.startswith(("1 ", "2 ", "u ")):
                repo["changed"] += 1
            elif line.startswith("? "):
                repo["untracked"] += 1
        remotes = _git(path, "remote").split()
        repo["remote"] = "origin" if "origin" in remotes else next(iter(remotes), None)

        worktree = _is_worktree(path)
        # Sem --remotes que bata, tudo conta como não enviado, inclusive quando não há servidor nenhum
        refs = ([] if unborn else ["HEAD"]) + ([] if worktree else ["--branches"])
        if refs:
            repo["unpushed"] = int(_git(path, "rev-list", "--count", *refs, "--not", "--remotes") or 0)
        if repo["unpushed"] and not worktree:
            heads = _git(path, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
            repo["branches"] = [b for b in heads[:MAX_BRANCHES] if int(
                _git(path, "rev-list", "--count", f"refs/heads/{b}", "--not", "--remotes") or 0)]
        elif repo["unpushed"] and repo["branch"]:
            repo["branches"] = [repo["branch"]]
        if not worktree:
            repo["stashes"] = len(_git(path, "stash", "list").splitlines())
        repo["ignored"] = _ignored_files(path)
    except RepoError as e:
        repo["error"] = str(e) if os.path.isdir(path) else "missing"
    except ValueError:
        repo["error"] = "failed"
    repo["pending"] = any(repo[k] for k in ("changed", "untracked", "unpushed", "stashes"))
    return repo


def inspect_all(paths: list[str]) -> list[dict]:
    """Pendentes primeiro, depois os que não deu para verificar, e o resto em ordem alfabética."""
    with ThreadPoolExecutor(max_workers=6) as pool:
        found = list(pool.map(inspect, paths))
    return sorted(found, key=lambda r: (not r["pending"], r["error"] is None, r["name"].lower()))
