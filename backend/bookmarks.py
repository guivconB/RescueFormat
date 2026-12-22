"""Favoritos do Chrome e do Edge, de todos os perfis, em HTML que qualquer navegador importa.

Com a conta conectada, o navegador guarda favoritos em `AccountBookmarks`, além do
`Bookmarks` de sempre. Os dois são lidos (nunca alterados) e viram um arquivo só por
perfil. Senhas do navegador (`Login Data`) ficam de fora: este módulo não abre esse arquivo.
"""
import hashlib
import html
import json
import os
import re
import tempfile
import unicodedata

FOLDER_NAME = "Favoritos"
_BROWSERS = (
    ("chrome", "Chrome", ("Google", "Chrome", "User Data")),
    ("edge", "Edge", ("Microsoft", "Edge", "User Data")),
)
_FILES = ("Bookmarks", "AccountBookmarks")
_ROOTS = (("bookmark_bar", "Barra de favoritos"), ("other", "Outros favoritos"), ("synced", "Favoritos do celular"))
# O arquivo leva o perfil de origem (em hash): só o que tem esta marca pode ser substituído ou apagado.
_MARKER = re.compile(r"<!-- Gerado pelo RescueFormat: ([0-9a-f]{16}) -->")
_CHROME_EPOCH_SECONDS = 11644473600  # o Chrome conta microssegundos desde 1601


def _clean(value, max_length: int | None = None) -> str:
    """Texto em uma linha só, sem caracteres de controle nem surrogates soltos."""
    if not isinstance(value, str):
        return ""
    text = "".join(c for c in value if c.isspace() or unicodedata.category(c) not in ("Cc", "Cs"))
    text = " ".join(text.split())
    return text[:max_length].rstrip() if max_length else text


def _clean_url(value) -> str:
    """URL em uma linha só. Os espaços internos ficam: fazem parte dos bookmarklets."""
    if not isinstance(value, str):
        return ""
    return "".join(c for c in value if unicodedata.category(c) not in ("Cc", "Cs")).strip()


def _escape(text: str) -> str:
    # O importador do Chrome só entende a aspa simples como &#39;, não como &#x27;.
    return html.escape(text, quote=True).replace("&#x27;", "&#39;")


def _read_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Leitura dos perfis -------------------------------------------------------------

def _display_names(user_data: str) -> dict[str, str]:
    """Nome que o usuário vê no navegador. Nunca devolve o e-mail da conta."""
    try:
        cache = _read_json(os.path.join(user_data, "Local State"))["profile"]["info_cache"]
        names = {d: _clean(info.get("name"), 80) for d, info in cache.items() if isinstance(info, dict)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}
    return {d: name for d, name in names.items() if name and "@" not in name}


def _profiles() -> list[dict]:
    """Pastas de perfil existentes: id, navegador, nome de exibição e caminho."""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return []
    found = []
    for key, browser, parts in _BROWSERS:
        user_data = os.path.join(local, *parts)
        try:
            with os.scandir(user_data) as entries:
                dirs = [e.name for e in entries
                        if (e.name == "Default" or e.name.startswith("Profile ")) and e.is_dir()]
        except OSError:  # navegador não instalado
            continue
        dirs.sort(key=lambda d: (d != "Default", len(d), d))
        names = _display_names(user_data)
        shown = [names.get(d) or _clean(d, 80) for d in dirs]
        for directory, name in zip(dirs, shown):
            repeated = sum(n.casefold() == name.casefold() for n in shown) > 1
            found.append({
                "id": f"{key}:{_clean(directory)}",
                "browser": browser,
                "profile": f"{name} ({_clean(directory, 80)})" if repeated and name != directory else name,
                "path": os.path.join(user_data, directory),
            })
    return found


def _new_folder(title: str = "") -> dict:
    return {"title": title, "items": [], "urls": set(), "folders": {}}


def _merge(target: dict, source: dict) -> int:
    """Junta uma pasta do navegador em `target`; devolve quantos favoritos novos entraram.

    Pastas de mesmo nome no mesmo lugar viram uma só, e a mesma URL não se repete nela.
    Usa pilha em vez de recursão: a profundidade vem do arquivo do usuário.
    """
    added = 0
    pending = [(target, source)]
    while pending:
        folder, node = pending.pop()
        children = node.get("children")
        for child in children if isinstance(children, list) else []:
            if not isinstance(child, dict):
                continue
            title = _clean(child.get("name"))
            if child.get("type") == "folder":
                sub = folder["folders"].get(title)
                if sub is None:
                    sub = folder["folders"][title] = _new_folder(title)
                    folder["items"].append(sub)
                pending.append((sub, child))
                continue
            url = _clean_url(child.get("url"))
            if not url or url in folder["urls"]:
                continue
            folder["urls"].add(url)
            folder["items"].append((title or url, url, child.get("date_added")))
            added += 1
    return added


def _read_profile(path: str) -> tuple[dict[str, dict], int, bool]:
    """Favoritos unidos de um perfil, a contagem e se algum arquivo não pôde ser lido."""
    roots = {key: _new_folder(title) for key, title in _ROOTS}
    count, partial = 0, False
    for name in _FILES:
        try:
            data = _read_json(os.path.join(path, name))
            source = data["roots"]
            if not isinstance(source, dict):
                raise TypeError("roots inválido")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError, RecursionError):  # em uso ou corrompido
            partial = True
            continue
        for key, _ in _ROOTS:
            if isinstance(source.get(key), dict):
                count += _merge(roots[key], source[key])
    return roots, count, partial


def discover() -> list[dict]:
    """Perfis com favoritos, só com a contagem: títulos e URLs não saem daqui.

    `partial` avisa que um dos arquivos do perfil não pôde ser lido.
    """
    result = []
    for profile in _profiles():
        _, count, partial = _read_profile(profile["path"])
        if count or partial:
            result.append({"id": profile["id"], "browser": profile["browser"], "profile": profile["profile"],
                           "count": count, "partial": partial})
    return result


# --- Exportação ---------------------------------------------------------------------

def _owner(profile_id: str) -> str:
    return hashlib.sha256(profile_id.encode("utf-8")).hexdigest()[:16]


def _add_date(raw) -> str:
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,18}", raw):
        return ""
    seconds = int(raw) // 1_000_000 - _CHROME_EPOCH_SECONDS
    return f' ADD_DATE="{seconds}"' if seconds > 0 else ""


def render(roots: dict[str, dict], profile_id: str) -> str:
    """HTML no formato Netscape Bookmark, com um item por linha (o importador lê linha a linha)."""
    lines = [
        "<!DOCTYPE NETSCAPE-Bookmark-file-1>",
        f"<!-- Gerado pelo RescueFormat: {_owner(profile_id)} -->",
        '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
        "<TITLE>Bookmarks</TITLE>",
        "<H1>Bookmarks</H1>",
        "<DL><p>",
    ]
    for key, _ in _ROOTS:
        if not roots[key]["items"]:
            continue
        toolbar = ' PERSONAL_TOOLBAR_FOLDER="true"' if key == "bookmark_bar" else ""
        lines += [f"<DT><H3{toolbar}>{_escape(roots[key]['title'])}</H3>", "<DL><p>"]
        stack = [iter(roots[key]["items"])]
        while stack:
            item = next(stack[-1], None)
            if item is None:
                stack.pop()
                lines.append("</DL><p>")
            elif isinstance(item, dict):
                lines += [f"<DT><H3>{_escape(item['title'])}</H3>", "<DL><p>"]
                stack.append(iter(item["items"]))
            else:
                title, url, date = item
                lines.append(f'<DT><A HREF="{_escape(url)}"{_add_date(date)}>{_escape(title)}</A>')
    lines.append("</DL><p>")
    return "\n".join(lines) + "\n"


def _existing_files(folder: str) -> dict[str, tuple[str, str | None]]:
    """Arquivos já na pasta: nome em minúsculas -> (nome real, dono), com dono None se não é do app."""
    found = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            owner = None
            if entry.name.lower().endswith(".html") and entry.is_file(follow_symlinks=False):
                try:
                    with open(entry.path, "r", encoding="utf-8", errors="replace") as f:
                        match = _MARKER.search(f.read(300))
                    owner = match.group(1) if match else None
                except OSError:
                    pass
            found[entry.name.casefold()] = (entry.name, owner)
    return found


def _file_name(browser: str, profile: str, unavailable) -> str:
    safe = re.sub(r'[<>:"/\\|?*]', "_", profile).strip(" .") or "perfil"
    base = f"{browser} - {safe}"
    name, n = f"{base}.html", 2
    while unavailable(name.casefold()):
        name, n = f"{base} ({n}).html", n + 1
    return name


def _write(path: str, text: str) -> None:
    """Grava ao lado e troca no fim, para não perder o arquivo anterior se a gravação falhar."""
    fd, temp = tempfile.mkstemp(prefix=".favoritos-", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(temp, path)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


def export(export_dir: str, scanned: list[dict], excluded_ids=()) -> tuple[list[dict], list[str]]:
    """Relê os perfis da varredura e grava um HTML por perfil marcado.

    Devolve o que vai para o plano e os avisos. Uma falha nunca derruba a exportação.
    """
    excluded = set(excluded_ids)
    chosen = [p for p in scanned if p["id"] not in excluded]
    folder = os.path.join(export_dir, FOLDER_NAME)
    if not chosen and not os.path.isdir(folder):
        return [], []
    try:
        os.makedirs(folder, exist_ok=True)
        existing = _existing_files(folder)
    except OSError:
        return [], [f"favoritos NÃO salvos (não foi possível usar a pasta {FOLDER_NAME})"]

    discarded = {_owner(p["id"]) for p in scanned if p["id"] in excluded}
    paths = {p["id"]: p["path"] for p in _profiles()}
    saved, notes, used = [], [], set()
    replaced = set(discarded)
    for profile in chosen:
        label = f"{profile['browser']} - {profile['profile']}"
        owner = _owner(profile["id"])
        roots, count, partial = _read_profile(paths[profile["id"]]) if profile["id"] in paths else ({}, 0, True)
        if not count:
            notes.append(f"favoritos de {label} NÃO salvos (não foi possível ler)" if partial
                         else f"{label} não tem mais favoritos para salvar")
            continue

        def unavailable(key):
            return key in used or (key in existing and existing[key][1] not in {owner, *discarded})

        name = _file_name(profile["browser"], profile["profile"], unavailable)
        try:
            _write(os.path.join(folder, name), render(roots, profile["id"]))
        except (OSError, ValueError):
            notes.append(f"favoritos de {label} NÃO salvos (falha ao gravar)")
            continue
        used.add(name.casefold())
        replaced.add(owner)
        saved.append({"id": profile["id"], "browser": profile["browser"], "profile": profile["profile"],
                      "count": count, "file": name})
        if partial:
            notes.append(f"parte dos favoritos de {label} não pôde ser lida")

    # Sai o HTML de perfis desmarcados e o de nomes antigos. Se a leitura falhou agora,
    # o arquivo da exportação anterior fica: é a única cópia que resta.
    for key, (name, owner) in existing.items():
        if owner in replaced and key not in used:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                notes.append(f"não foi possível apagar o arquivo antigo {FOLDER_NAME}\\{name}")
    return saved, notes
