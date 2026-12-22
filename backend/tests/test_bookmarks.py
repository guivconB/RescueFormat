"""Testes dos favoritos do Chrome e do Edge: descoberta por perfil, HTML de importação e exportação."""
import json
import os
import time
from html.parser import HTMLParser

import pytest
from conftest import FAKE_SCAN, TOKEN, export_file

import bookmarks
import main
import offline_guide


def link(name, url, **extra):
    return {"type": "url", "name": name, "url": url, **extra}


def folder(name, *children):
    return {"type": "folder", "name": name, "children": list(children)}


@pytest.fixture
def local(tmp_path, monkeypatch):
    path = tmp_path / "localappdata"
    path.mkdir(exist_ok=True)
    monkeypatch.setenv("LOCALAPPDATA", str(path))
    return path


def user_data(local, browser="chrome"):
    parts = ("Google", "Chrome") if browser == "chrome" else ("Microsoft", "Edge")
    return local.joinpath(*parts, "User Data")


def save(local, *bar, browser="chrome", profile="Default", file="Bookmarks", other=(), synced=()):
    path = user_data(local, browser) / profile
    path.mkdir(parents=True, exist_ok=True)
    roots = {"bookmark_bar": folder("Bar", *bar), "other": folder("Other", *other), "synced": folder("Mobile", *synced)}
    (path / file).write_text(json.dumps({"roots": roots}), encoding="utf-8")
    return path


def set_names(local, browser="chrome", **names):
    cache = {d.replace("_", " "): info for d, info in names.items()}
    (user_data(local, browser) / "Local State").write_text(
        json.dumps({"profile": {"info_cache": cache}}), encoding="utf-8")


class Links(HTMLParser):
    """Lê o HTML como um navegador: devolve (pasta, título, url) e as tags usadas."""

    def __init__(self, text):
        super().__init__()
        self.found, self.tags, self.path, self._tag, self._url, self._text = [], set(), [], None, "", ""
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        if tag in ("a", "h3"):
            self._tag, self._text, self._url = tag, "", dict(attrs).get("href")

    def handle_data(self, data):
        self._text += data

    def handle_endtag(self, tag):
        if tag == "h3":
            self.path.append(self._text)
        elif tag == "a":
            self.found.append(("/".join(self.path), self._text, self._url))
        elif tag == "dl" and self.path:
            self.path.pop()


def scan(client):
    r = client.post("/api/scan", json={}, headers=TOKEN)
    assert r.status_code == 200
    return r.json()["data"]["bookmarks"]


def export(client, **body):
    r = client.post("/api/export", json=body, headers=TOKEN)
    assert r.status_code == 200
    plan = json.load(open(export_file("Format_Master_Plan.json"), encoding="utf-8"))
    return r.json()["message"], plan["bookmarks"]


def html_files():
    path = export_file("Favoritos")
    return sorted(os.listdir(path)) if os.path.isdir(path) else []


def read_html(name):
    with open(os.path.join(export_file("Favoritos"), name), encoding="utf-8") as f:
        return f.read()


# --- Descoberta -----------------------------------------------------------------------

@pytest.mark.parametrize("file", ["Bookmarks", "AccountBookmarks"])
def test_single_file(local, file):
    save(local, link("A", "https://a.test/"), file=file, other=[link("B", "https://b.test/")],
         synced=[link("C", "https://c.test/")])
    assert bookmarks.discover() == [
        {"id": "chrome:Default", "browser": "Chrome", "profile": "Default", "count": 3, "partial": False}]


def test_both_files_are_merged_without_repeating_in_the_same_folder(local):
    save(local, link("A", "https://a.test/"), folder("Estudo", link("X", "https://x.test/")))
    path = save(local, link("A de novo", "https://a.test/"),
                folder("Estudo", link("X", "https://x.test/"), link("A", "https://a.test/")), file="AccountBookmarks")
    roots, count, partial = bookmarks._read_profile(str(path))
    assert (count, partial) == (3, False)
    assert Links(bookmarks.render(roots, "x")).found == [
        ("Barra de favoritos", "A", "https://a.test/"),
        ("Barra de favoritos/Estudo", "X", "https://x.test/"),
        ("Barra de favoritos/Estudo", "A", "https://a.test/"),
    ]


def test_profiles_and_display_names(local):
    save(local, link("A", "https://a.test/"))
    save(local, link("A", "https://a.test/"), profile="Profile 1")
    save(local, link("A", "https://a.test/"), profile="Profile 2")
    save(local, link("A", "https://a.test/"), profile="Profile 10")
    save(local, link("A", "https://a.test/"), profile="System Profile")
    save(local, link("A", "https://a.test/"), browser="edge")
    (user_data(local) / "Profile 3").mkdir()  # sem favoritos: não aparece
    set_names(local, Default={"name": "Pessoal", "user_name": "eu@exemplo.test"}, Profile_1={"name": "Trabalho"},
              Profile_2={"name": "trabalho"}, Profile_10={"name": "eu@exemplo.test"})
    found = bookmarks.discover()
    assert [(p["id"], p["profile"]) for p in found] == [
        ("chrome:Default", "Pessoal"), ("chrome:Profile 1", "Trabalho (Profile 1)"),
        ("chrome:Profile 2", "trabalho (Profile 2)"), ("chrome:Profile 10", "Profile 10"), ("edge:Default", "Default")]
    assert "@" not in json.dumps(found)


@pytest.mark.parametrize("content", [b"{ corrompido", b"\xff\xfe\x00", b"[]", b'{"roots": 3}', b"[" * 200_000],
                         ids=["json", "utf16", "lista", "roots", "profundo"])
def test_corrupted_file_does_not_break_the_other(local, content):
    path = save(local, link("A", "https://a.test/"))
    (path / "AccountBookmarks").write_bytes(content)
    found = bookmarks.discover()
    assert [(p["count"], p["partial"]) for p in found] == [(1, True)]


def test_malformed_nodes_are_ignored(local):
    save(local, 7, None, {"type": "url"}, link(None, "https://a.test/"), link("x", 5), {"type": "folder", "children": "x"})
    assert bookmarks.discover()[0]["count"] == 1


def test_no_browser_or_variable(local, monkeypatch):
    assert bookmarks.discover() == []
    monkeypatch.delenv("LOCALAPPDATA")
    assert bookmarks.discover() == []


# --- HTML ------------------------------------------------------------------------------

def test_html_escapes_everything_and_keeps_bookmarklets(local):
    script = "<script>alert('oi')</script>"
    bookmarklet = "javascript:(function(){var a='x  y';alert(\"<b>\"+a&&1)})()"
    path = save(local, link(script, 'https://a.test/?q="><script>1</script>', date_added="13380000000000000"),
                folder("</H3>" + script, link("linha 1\nlinha 2", bookmarklet)), link("d'água \ud83d", "https://c.test/"))
    roots, _, _ = bookmarks._read_profile(str(path))
    text = bookmarks.render(roots, "chrome:Default")
    parsed = Links(text)
    assert "script" not in parsed.tags and "b" not in parsed.tags
    assert parsed.found == [
        ("Barra de favoritos", script, 'https://a.test/?q="><script>1</script>'),
        ("Barra de favoritos/</H3>" + script, "linha 1 linha 2", bookmarklet),
        ("Barra de favoritos", "d'água", "https://c.test/"),
    ]
    assert text.startswith("<!DOCTYPE NETSCAPE-Bookmark-file-1>\n")
    assert 'ADD_DATE="1735526400"' in text
    assert "&#39;" in text and "&#x27;" not in text  # o Chrome não decodifica &#x27;
    text.encode("utf-8")


def test_deep_folders_do_not_overflow():
    node = link("fundo", "https://a.test/")
    for i in range(5000):
        node = folder(f"p{i}", node)
    root = bookmarks._new_folder("Barra de favoritos")
    assert bookmarks._merge(root, folder("", node)) == 1
    empty = bookmarks._new_folder()
    assert "fundo" in bookmarks.render({"bookmark_bar": root, "other": empty, "synced": empty}, "x")


# --- Varredura e exportação --------------------------------------------------------------

def test_scan_returns_only_counts(client, local):
    save(local, link("Título secreto", "https://segredo.test/"))
    found = scan(client)
    assert found == [{"id": "chrome:Default", "browser": "Chrome", "profile": "Default", "count": 1, "partial": False}]
    assert "segredo.test" not in json.dumps(main._last_scan) and "secreto" not in json.dumps(main._last_scan)


def test_async_scan_includes_bookmarks(client, local):
    save(local, link("A", "https://a.test/"))
    client.post("/api/scan/start", json={}, headers=TOKEN)
    for _ in range(200):
        snap = client.get("/api/scan/status", headers=TOKEN).json()
        if snap["status"] != "running":
            break
        time.sleep(0.02)
    assert snap["data"]["bookmarks"][0]["count"] == 1


def test_export_rereads_files_and_never_puts_urls_in_plan_or_guide(client, local):
    save(local, link("Velho", "https://velho.test/"))
    scan(client)
    save(local, link("Segredo", "https://segredo.test/"), link("Bm", "javascript:alert(1)"))
    _, saved = export(client)
    assert saved == [{"id": "chrome:Default", "browser": "Chrome", "profile": "Default", "count": 2,
                      "file": "Chrome - Default.html"}]
    assert "https://segredo.test/" in read_html("Chrome - Default.html")
    for name in ("Format_Master_Plan.json", "Guia_de_Sobrevivencia.html"):
        text = open(export_file(name), encoding="utf-8").read()
        assert "Chrome - Default.html" in text
        assert "segredo.test" not in text and "javascript:" not in text


def test_new_export_removes_only_files_the_app_created(client, local):
    save(local, link("A", "https://a.test/"))
    save(local, link("B", "https://b.test/"), browser="edge")
    scan(client)
    export(client)
    mine = os.path.join(export_file("Favoritos"), "Edge - meus.html")
    with open(mine, "w", encoding="utf-8") as f:
        f.write("do usuário")
    _, saved = export(client, excluded_bookmarks=["edge:Default", "desconhecido"])
    assert [b["id"] for b in saved] == ["chrome:Default"]
    assert html_files() == ["Chrome - Default.html", "Edge - meus.html"]
    _, saved = export(client, excluded_bookmarks=["edge:Default", "chrome:Default"])
    assert saved == [] and html_files() == ["Edge - meus.html"]


def test_renamed_profile_replaces_its_old_file(client, local):
    save(local, link("A", "https://a.test/"))
    scan(client)
    export(client)
    set_names(local, Default={"name": "Pessoal"})
    scan(client)
    export(client)
    assert html_files() == ["Chrome - Pessoal.html"]


def test_file_names_are_safe_and_do_not_collide(client, local):
    for profile in ("Default", "Profile 1", "Profile 2"):
        save(local, link(profile, f"https://{profile[-1]}.test/"), profile=profile)
    set_names(local, Default={"name": "a/b"}, Profile_1={"name": "a:b"}, Profile_2={"name": "..\\..\\fora. "})
    os.makedirs(export_file("Favoritos"))
    with open(os.path.join(export_file("Favoritos"), "Chrome - a_b.html"), "w", encoding="utf-8") as f:
        f.write("do usuário")
    scan(client)
    _, saved = export(client)
    assert [b["file"] for b in saved] == ["Chrome - a_b (2).html", "Chrome - a_b (3).html", "Chrome - _.._fora.html"]
    assert read_html("Chrome - a_b.html") == "do usuário"
    assert len(html_files()) == 4


def test_failure_in_one_profile_becomes_a_note_and_keeps_the_previous_file(client, local):
    path = save(local, link("A", "https://a.test/"))
    save(local, link("B", "https://b.test/"), browser="edge")
    scan(client)
    export(client)
    (path / "Bookmarks").write_text("{ corrompido", encoding="utf-8")
    message, saved = export(client)
    assert [b["id"] for b in saved] == ["edge:Default"]
    assert "favoritos de Chrome - Default NÃO salvos" in message
    assert "https://a.test/" in read_html("Chrome - Default.html")


def test_write_failure_does_not_break_the_export(client, local, monkeypatch):
    save(local, link("A", "https://a.test/"))
    scan(client)

    def fail(*_):
        raise PermissionError("em uso")

    monkeypatch.setattr(bookmarks, "_write", fail)
    message, saved = export(client)
    assert saved == [] and "falha ao gravar" in message
    os.makedirs(main.DEFAULT_EXPORT_DIR, exist_ok=True)
    with open(export_file("Favoritos.txt"), "w", encoding="utf-8"):
        pass
    monkeypatch.setattr(bookmarks, "FOLDER_NAME", "Favoritos.txt")  # existe um arquivo no lugar da pasta
    message, saved = export(client)
    assert saved == [] and "favoritos NÃO salvos" in message


def test_excluded_bookmarks_is_limited(client):
    client.post("/api/scan", json={}, headers=TOKEN)
    r = client.post("/api/export", json={"excluded_bookmarks": ["x"] * 501}, headers=TOKEN)
    assert r.status_code == 422


def test_guide_has_import_steps_and_checklist():
    text = offline_guide.render_guide({**FAKE_SCAN, "bookmarks": [
        {"id": "x", "browser": "Chrome", "profile": "</script><script>alert(1)</script>", "count": 2, "file": "Chrome - x.html"}]})
    assert "Importar favoritos" in text and "Antes de formatar, confira" in text and "BitLocker" in text
    assert "</script><script>alert" not in text


