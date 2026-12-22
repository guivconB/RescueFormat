"""Testes de "O que ficou de fora": busca, exportação dos extras, cópia e restauração."""
import json
import os
import subprocess
from types import SimpleNamespace

import pytest

from conftest import FAKE_SCAN, TOKEN, export_file
from test_phase3 import _prepare_backup_dir, _run_ps

import main
import offline_guide
import scanner


def _write(path, size=10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Um disco falso, com o perfil em Users\\teste."""
    for var in scanner.CLOUD_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    disk = tmp_path / "disco"
    home = disk / "Users" / "teste"
    home.mkdir(parents=True)
    return SimpleNamespace(disk=disk, home=home)


def _uncovered(pc, known_folders=None):
    gems = scanner.find_gems(str(pc.home), known_folders=known_folders or {})
    return gems, {i["name"]: i for i in scanner.find_uncovered(str(pc.home), gems, str(pc.disk))}


# --- Busca --------------------------------------------------------------------

def test_groups_and_covered_items(pc):
    for rel in ("Jogo Ação/save.dat", "notas.txt", ".docker/config.json", ".npmrc", ".cache/a", ".gradle/a", "erro.log",
                ".gemini/antigravity/plano.md", ".gemini/outro.md", "OneDrive/a.txt", ".ssh/id", ".claude/a.md",
                "Documents/a.txt", "AppData/Local/Programa/a", "NTUSER.DAT", "ntuser.ini", "desktop.ini",
                "Contacts/desktop.ini", "Arquivos_de_Backup_Gerados/a"):
        _write(pc.home / rel)
    _write(pc.home / "vazio.txt", 0)
    for rel in ("flutter/bin/a", "solto.txt", "Windows/a", "Program Files/a", "$Recycle.Bin/a", "pagefile.sys",
                "RescueFormat_Backup/a"):
        _write(pc.disk / rel)

    gems, items = _uncovered(pc, {"pasta_documents": str(pc.home / "Documents")})
    assert {n: i["group"] for n, i in items.items()} == {
        "Jogo Ação": "personal", "notas.txt": "personal",
        ".docker": "config", ".npmrc": "config", "erro.log": "config",
        ".cache": "rebuildable", ".gradle": "rebuildable",
        ".gemini": "partial", "OneDrive": "cloud",
        "flutter": "system_root", "solto.txt": "system_root",
    }
    assert "claude_code" in {g["gem_id"] for g in gems}
    assert items["Jogo Ação"]["relative"] == "Jogo Ação" and items["Jogo Ação"]["kind"] == "dir"
    assert items["notas.txt"]["kind"] == "file" and items["notas.txt"]["size"] == 10
    assert items["flutter"]["relative"] is None and items["OneDrive"]["relative"] is None
    # Só o que está fora da gem entra no tamanho
    assert items[".gemini"]["size"] == 10
    assert set(items["flutter"]) == {"gem_id", "name", "path", "kind", "relative", "size", "largest", "group"}


def test_gradle_with_user_settings_is_selectable(pc):
    _write(pc.home / ".gradle" / "gradle.properties")
    assert _uncovered(pc)[1][".gradle"]["group"] == "config"


def test_ids_are_stable_and_safe(pc):
    _write(pc.home / 'Pasta & "ção" 100%'.replace('"', "'") / "a")
    first, second = _uncovered(pc)[1], _uncovered(pc)[1]
    ids = [i["gem_id"] for i in first.values()]
    assert ids == [i["gem_id"] for i in second.values()]
    assert all(i.startswith("extra_") and i.replace("_", "").isalnum() and i.isascii() for i in ids)
    path = str(pc.home / "Pasta")
    assert scanner.extra_id(path) == scanner.extra_id(path.upper())


def test_junctions_are_ignored(pc, tmp_path):
    _write(tmp_path / "fora" / "a")
    for link in (pc.home / "atalho", pc.disk / "atalho2"):
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tmp_path / "fora")], capture_output=True)
        if r.returncode != 0:
            pytest.skip("não foi possível criar junction neste ambiente")
    assert _uncovered(pc)[1] == {}


def test_folder_without_permission_does_not_break_the_scan(pc, monkeypatch):
    _write(pc.home / "Trancada" / "a")
    _write(pc.home / "Livre" / "a")
    real = os.scandir

    def scandir(path):
        if str(path).endswith("Trancada"):
            raise PermissionError("negado")
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)
    items = _uncovered(pc)[1]
    # Continua na lista: não dá para afirmar que está vazia
    assert items["Trancada"]["size"] == 0 and items["Livre"]["size"] == 10


def _entry(tag):
    st = SimpleNamespace(st_file_attributes=0x410, st_reparse_tag=tag)
    return SimpleNamespace(stat=lambda follow_symlinks=False: st)


def test_cloud_folders_are_not_links():
    assert scanner._is_link_dir(_entry(0xA0000003)) and scanner._is_link_dir(_entry(0xA000000C))
    assert not scanner._is_link_dir(_entry(0x9000001A)) and not scanner._is_link_dir(_entry(0x9000301A))


def test_folder_with_synced_children_is_cloud(pc, monkeypatch):
    # Ex.: celular vinculado ao Windows, cujos arquivos não estão no PC
    _write(pc.home / "Servico Qualquer" / "Aparelho" / "foto.jpg")
    monkeypatch.setattr(scanner, "_has_cloud_tag", lambda e: e.name == "Aparelho")
    assert _uncovered(pc)[1]["Servico Qualquer"]["group"] == "cloud"


# --- Junção com as gems -------------------------------------------------------

GEMINI = {"gem_id": "extra_a", "name": ".gemini", "path": r"C:\Users\t\.gemini", "kind": "dir",
          "relative": ".gemini", "size": 5, "group": "partial"}
ANTIGRAVITY = {"gem_id": "antigravity", "path": r"C:\Users\t\.gemini\antigravity", "kind": "dir",
               "relative": r".gemini\antigravity", "size": 100}


def test_merge_absorbs_selected_gem():
    merged = scanner.merge_extras([ANTIGRAVITY], set(), [GEMINI])
    assert [(g["gem_id"], g["size"], g["exclude"]) for g in merged] == [("extra_a", 105, [])]
    assert GEMINI["size"] == 5  # não altera a varredura guardada


def test_merge_excludes_unselected_gem():
    merged = scanner.merge_extras([ANTIGRAVITY], {"antigravity"}, [GEMINI])
    assert [(g["gem_id"], g["size"], g["exclude"]) for g in merged] == [("extra_a", 5, [ANTIGRAVITY["path"]])]


def test_merge_keeps_known_folder_with_its_own_destination():
    docs = {"gem_id": "pasta_documents", "path": r"C:\Users\t\OneDrive\Documentos", "kind": "dir",
            "relative": r"OneDrive\Documentos", "size": 50}
    cloud = {**GEMINI, "path": r"C:\Users\t\OneDrive", "relative": None, "group": "cloud"}
    merged = scanner.merge_extras([docs], set(), [cloud])
    assert [g["gem_id"] for g in merged] == ["pasta_documents", "extra_a"]
    assert merged[1]["exclude"] == [docs["path"]] and merged[1]["size"] == 5


def test_largest_file_is_tracked_for_fat32(pc):
    for name, size in (("a.bin", 30), ("sub/b.iso", 70), ("node_modules/c.bin", 999)):
        _write(pc.home / "Vídeos" / name, size)
    _write(pc.home / "solto.iso", 40)
    items = _uncovered(pc)[1]
    assert (items["Vídeos"]["size"], items["Vídeos"]["largest"]) == (100, 70)  # o node_modules não é copiado
    assert items["solto.iso"]["largest"] == 40


def test_partitions_of_the_windows_disk(tmp_path, monkeypatch):
    for rel in ("cheia/Fotos/a.jpg", "cheia/$RECYCLE.BIN/x", "so_backup/RescueFormat_Backup/a",
                "so_backup/System Volume Information/x", "outro_disco/a", "sem_resposta/a"):
        _write(tmp_path / rel)

    def drive(name, windows_disk):
        return {"id": str(tmp_path / name), "label": name, "used": 500, "windows_disk": windows_disk}

    monkeypatch.setattr(scanner, "list_drives", lambda: [
        drive("cheia", True), drive("so_backup", True), drive("outro_disco", False), drive("sem_resposta", None)])
    item, = scanner.partition_items()
    assert item["name"].endswith(" cheia") and item["size"] == 500 and item["group"] == "partition"


# --- Exportação ---------------------------------------------------------------

EXTRAS = [
    {"gem_id": "extra_1", "name": "Meu Jogo <b>", "path": r"C:\Users\teste\Meu Jogo", "kind": "dir",
     "relative": "Meu Jogo", "size": 70, "group": "personal"},
    {"gem_id": "extra_2", "name": ".cache", "path": r"C:\Users\teste\.cache", "kind": "dir",
     "relative": ".cache", "size": 30, "group": "rebuildable"},
    {"gem_id": "extra_3", "name": "Local", "path": r"C:\Users\teste\AppData\Local", "kind": "dir",
     "relative": r"AppData\Local", "size": 20, "group": "partial"},
]
PARTITION = {"gem_id": "extra_e", "name": "E: Dados", "path": "E:\\", "kind": "dir", "relative": None, "size": 900,
             "group": "partition"}


@pytest.fixture
def scanned(client, monkeypatch):
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: json.loads(
        json.dumps({**FAKE_SCAN, "uncovered": EXTRAS})))
    client.post("/api/scan", json={}, headers=TOKEN)
    return client


def _export(client, **body):
    return client.post("/api/export", json=body, headers=TOKEN)


def _plan():
    with open(export_file(main.PLAN_NAME), encoding="utf-8") as f:
        return json.load(f)


def test_export_with_extra(scanned):
    r = _export(scanned, included_extras=["extra_1", "extra_1"], excluded_gems=["android_sdk"])
    assert r.status_code == 200
    plan = _plan()
    assert [g["gem_id"] for g in plan["gems"]] == ["pasta_documents", "extra_1"]
    assert plan["gems"][1]["path"] == EXTRAS[0]["path"]
    assert "uncovered" not in plan
    assert [(i["name"], i["size"], i["group"]) for i in plan["not_included"]] == [
        ("Bibliotecas Android SDK", 5000, "unselected"), (".cache", 30, "rebuildable"), ("Local", 20, "partial")]


@pytest.mark.parametrize("bad", ["extra_inventado", "extra_2", r"C:\Windows", "pasta_documents"])
def test_export_rejects_unknown_or_rebuildable_extra(scanned, bad):
    assert _export(scanned, included_extras=[bad]).status_code == 400
    assert not os.path.exists(main.DEFAULT_EXPORT_DIR)


def test_export_extra_containing_gem(scanned):
    assert _export(scanned, included_extras=["extra_3"]).status_code == 200
    gems = {g["gem_id"]: g for g in _plan()["gems"]}
    assert set(gems) == {"pasta_documents", "extra_3"} and gems["extra_3"]["size"] == 5020

    # Desmarcada: fica de fora da cópia e aparece no relatório
    assert _export(scanned, included_extras=["extra_3"], excluded_gems=["android_sdk"]).status_code == 200
    plan = _plan()
    gem = next(g for g in plan["gems"] if g["gem_id"] == "extra_3")
    assert gem["exclude"] == [r"C:\Users\teste\AppData\Local\Android"] and gem["size"] == 20
    skipped = next(i for i in plan["not_included"] if i["group"] == "unselected")
    assert skipped["inside"] == "Local"


def test_space_check_counts_extras_and_ignores_old_copies(scanned, monkeypatch):
    free = 6000 + 69  # as duas gems somam 6000; o extra tem 70
    dest = {"id": "project", "label": "X", "path": main.DEFAULT_EXPORT_DIR, "free": free, "system_disk": False}
    monkeypatch.setattr(main, "_destinations", lambda: [dest])
    os.makedirs(export_file(r"Pastas\item_antigo"))
    with open(export_file(r"Pastas\item_antigo\a"), "wb") as f:
        f.write(b"x" * 500)
    assert _export(scanned, included_extras=["extra_1"]).status_code == 400
    assert _export(scanned).status_code == 200


def test_verify_names_the_extra(scanned):
    _export(scanned, included_extras=["extra_1"])
    problems = scanned.get("/api/backup/verify?destination=project", headers=TOKEN).json()["problems"]
    assert {"gem_id": "extra_1", "reason": "not_run", "name": "Meu Jogo <b>"} in problems


def test_partition_only_informs(client, monkeypatch):
    monkeypatch.setattr(main, "fast_scan", lambda path, depth, **_: json.loads(
        json.dumps({**FAKE_SCAN, "uncovered": [PARTITION]})))
    client.post("/api/scan", json={}, headers=TOKEN)
    assert _export(client, included_extras=["extra_e"]).status_code == 400  # o app não copia a partição
    assert _export(client).status_code == 200
    assert client.get("/api/backup/verify?destination=project", headers=TOKEN).json()["partitions"] == ["E: Dados"]
    guide = offline_guide._sanitize_plan(_plan())
    assert guide["checklist"][0]["title"] == "Outras partições do mesmo disco"
    assert "E: Dados" in guide["checklist"][0]["text"]


def test_guide_shows_names_and_escapes_html(scanned):
    _export(scanned, excluded_gems=["android_sdk"], included_extras=["extra_3"])
    with open(export_file(main.GUIDE_NAME), encoding="utf-8") as f:
        html = f.read()
    assert "Não foi salvo neste backup" in html
    assert "Meu Jogo <b>" not in html and "Meu Jogo \\u003cb\\u003e" in html
    data = offline_guide._sanitize_plan(_plan())
    assert "Local" in [g["name"] for g in data["gems"]]
    assert 'mesmo com "Local"' in next(i for i in data["not_included"] if i["name"] == "Bibliotecas Android SDK")["reason"]


def test_guide_accepts_old_plan():
    assert offline_guide._sanitize_plan(FAKE_SCAN)["not_included"] == []


# --- Ciclo completo com os scripts --------------------------------------------

def test_backup_and_restore_extras(pc, tmp_path):
    folder = pc.home / "Jogo do João & Cia [1]"
    _write(folder / "Níveis" / "fase 1.dat").write_text("ação", encoding="utf-8")
    # Destino dentro da origem: o backup não pode copiar a si mesmo
    backup = _prepare_backup_dir(folder, {})
    loose = _write(pc.home / "anotação [final].txt")
    _write(pc.home / ".gemini" / "outro.md")
    _write(pc.home / ".gemini" / "antigravity" / "segredo.md")
    _write(pc.disk / "Ferramentas" / "a.txt")

    gems, items = _uncovered(pc)
    extras = [items[n] for n in (folder.name, loose.name, ".gemini", "Ferramentas")]
    plan = {"backup_id": "x", "gems": scanner.merge_extras(gems, {"antigravity"}, extras)}
    (backup / main.PLAN_NAME).write_text(json.dumps(plan), encoding="utf-8")

    code, out = _run_ps(backup / "backup.ps1", "-NoElevate", "-Yes")
    assert code == 0, out
    pastas = backup / "Pastas"
    copy = pastas / items[folder.name]["gem_id"]
    assert (copy / "Níveis" / "fase 1.dat").exists()
    assert not list(copy.rglob(main.PLAN_NAME))
    gemini = pastas / items[".gemini"]["gem_id"]
    assert (gemini / "outro.md").exists() and not (gemini / "antigravity").exists()

    # Sobra de um backup anterior, de quando a parte ainda estava marcada
    _write(gemini / "antigravity" / "segredo.md")

    new_profile = tmp_path / "perfil novo"
    new_profile.mkdir()
    code, out = _run_ps(backup / "restaurar.ps1", "-NoElevate", "-Yes",
                        env={**os.environ, "USERPROFILE": str(new_profile)})
    assert code == 0, out
    assert (new_profile / folder.name / "Níveis" / "fase 1.dat").read_text(encoding="utf-8") == "ação"
    assert (new_profile / loose.name).exists()
    assert (new_profile / ".gemini" / "outro.md").exists()
    assert not (new_profile / ".gemini" / "antigravity").exists()
    assert "Ferramentas: sem destino" in out  # o console troca os acentos
