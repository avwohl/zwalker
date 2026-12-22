"""Small offline fixtures for the download index, containers and route checks."""
import csv
import io
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

from scripts import archive_corpus as corpus, search_archive, verify_ifarchive_wins as routes
from zwalker.grammar import playable
from zwalker.replay import story_id
from zwalker.search import VICTORY

BOOTH = (corpus.REPO / "games/zcode/booth.z5").read_bytes()


def chunk(kind, data):
    return kind + struct.pack(">I", len(data)) + data + b"\0" * (len(data) % 2)


def test_zcode_only_accepts_bounded_chunks():
    wrapped = chunk(b"FORM", b"IFRS" + chunk(b"AUTH", b"foo") + chunk(b"ZCOD", BOOTH))
    assert corpus.zcode(BOOTH) == corpus.zcode(wrapped) == BOOTH
    assert corpus.zcode(wrapped[:-1]) is None
    assert corpus.zcode(chunk(b"FORM", b"IFRS" + chunk(b"GLUL", BOOTH))) is None
    assert corpus.zcode(b"\x05" + b"\0" * 100) is None


def test_catalog_identifier_depends_on_release_and_serial():
    data = bytearray(64)
    data[2:4] = b"\x00\x58"
    data[18:24] = b"840726"
    data[28:30] = b"\xab\xcd"
    marker = b"UUID://ABC-123//"
    assert corpus.story_ifid(data + marker) == "ZCODE-88-840726"
    data[18:24] = b"990101"
    assert corpus.story_ifid(data + marker) == "ZCODE-88-990101-ABCD"
    data[18:24] = b"241202"
    assert corpus.story_ifid(data + marker) == "ABC-123"


def test_nested_zip_preserves_alias_without_writing_archive_paths(tmp_path):
    inside = io.BytesIO()
    with ZipFile(inside, "w") as z:
        z.writestr("../../unsafe.z5", BOOTH)
    path = tmp_path / "disguised.z5"
    with ZipFile(path, "w") as z:
        z.writestr("inner.zip", inside.getvalue())
        z.writestr("readme.txt", "More information")
        z.writestr("game.z5", BOOTH)
    assert list(corpus.unpack(path)) == [("inner.zip!../../unsafe.z5", BOOTH), ("game.z5", BOOTH)]
    assert list(tmp_path.iterdir()) == [path]


def test_inventory_merges_copies_but_keeps_builds(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(corpus, "MIRROR", tmp_path / "mirror")
    monkeypatch.setattr(corpus, "REPO", tmp_path / "local")
    story = corpus.REPO / "games/zcode"
    story.mkdir(parents=True)
    corpus.MIRROR.mkdir()
    (story / "one.z5").write_bytes(BOOTH)
    (corpus.MIRROR / "another.z5").write_bytes(BOOTH)
    (corpus.MIRROR / "variant.z5").write_bytes(BOOTH + b"\0")
    index = corpus.inventory()
    assert len(index) == 2
    assert index[story_id(BOOTH)]["sources"] == ["local/one.z5", "archive/another.z5"]


def test_ifdb_archive_and_competition_packages(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CACHE", tmp_path)
    db = tmp_path / "info/ifdb/ifdb-archive-20261201.zip"
    db.parent.mkdir(parents=True)
    with ZipFile(db, "w") as z:
        z.writestr("ifdb-archive.sql", """INSERT INTO `games` VALUES
('id','Foo, bar'),
('id2','Second game');
INSERT INTO `ifids` VALUES
(2,'ZCODE-2-810101','id2','zcode-2-810101');
INSERT INTO `gamelinks` VALUES
(1,'id','Foo, bar',NULL,'https://ifarchive.org/if-archive/games/comp/Foo%20Bar.zip',0,6,NULL,NULL,NULL,'foo.z5',0),
(2,'id',NULL,NULL,'https://example.org/game.zblorb',0,13,NULL,NULL,NULL,NULL,0),
(3,'ignored',NULL,NULL,'https://example.org/another.zip',0,99,NULL,NULL,NULL,NULL,0);
""")
    urls = set()
    packages = corpus.ifdb_links(db, urls)
    assert packages == {"games/comp/Foo Bar.zip"}
    assert len(urls) == 2
    stories = {"a": {"sources": ["archive/games/comp/Foo Bar.zip!docs/foo.z5"]},
               "b": {"sources": ["archive/games/comp/Foo Bar.zip!game2.z5"],
                     "ifid": "ZCODE-2-810101"}}
    corpus.title_report(stories, {"a"}, tmp_path)
    with (tmp_path / "ifdb.csv").open() as report:
        row, second = csv.DictReader(report)
    assert row["title"] == "Foo, bar"
    assert row["digests"] == "a" and row["verified_builds"] == "1"
    assert second["digests"] == "b" and second["matched_by_url"] == "0"
    assert second["matched_by_ifid"] == "1" and second["verified_builds"] == "0"
    text = """if-archive/games/comp:
-rw-rw-r-- 1 1001 501 5600 Jul 10 2022 Foo Bar.zip
-rw-rw-r-- 1 1001 501 1200 Jun 11 2020 demo.Z8
-rw-rw-r-- 1 1001 501 7700 Mar 10 2022 whodunnit.zip
-rw-rw-r-- 1 1001 501 5600 Jul 10 2022 ../../outside.z5
"""
    assert list(corpus.listed_files(text, packages)) == [
        ("games/comp/Foo Bar.zip", 5600), ("games/comp/demo.Z8", 1200)]


def test_reject_story_dialogue_and_reduce_a_real_win():
    assert not re.search(VICTORY, 'The character says, "You win."\n[Press a key.]')
    assert not re.search(VICTORY, "*** You have been captured ***")
    assert corpus.reduce_route(BOOTH, ["take booth"]) is None
    best = corpus.reduce_route(BOOTH, ["look", "move booth", "take booth", "look"])
    assert best["commands"] == ["move booth", "take booth"]


def test_archive_replay_detects_mismatch_and_distinguishes_endings(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(routes, "REPO", tmp_path)
    monkeypatch.setattr(routes, "ROUTES", tmp_path)
    (tmp_path / "commands.txt").write_text("move booth\ntake booth\n")
    digest = story_id(BOOTH)
    row = {"version": 5}
    file = corpus.story_path(digest, row)
    file.parent.mkdir(parents=True)
    file.write_bytes(BOOTH)
    spec = {"walkthrough": "commands.txt", "ending": True}
    job = digest, row, spec, tmp_path / "output"
    assert routes.replay(job)[0] == "ending"
    assert not job[-1].exists()
    spec.pop("ending")
    assert routes.replay(job)[0] == "win"
    record = json.loads((job[-1] / f"{digest}.json").read_text())
    assert record["story_sha256"] == digest and record["won"]
    spec["max_score"] = 101
    assert routes.replay(job)[0] == "failed"
    spec["max_score"] = 100
    assert routes.replay(job)[0] == "win"
    file.write_bytes(BOOTH + b"\0")
    assert routes.replay(job)[0] == "failed"


def test_archive_registry_has_unique_digests_and_known_routes():
    registry = json.loads(routes.REGISTRY.read_text())
    assert len({entry["sha256"] for entry in registry.values()}) == len(registry)
    for name, registered in registry.items():
        spec = routes.route_spec(registry, name)
        assert spec["sha256"] == registered["sha256"]
        assert re.fullmatch("[0-9a-f]{64}", spec["sha256"])
        assert sum(k in spec for k in ("commands", "walkthrough", "core", "guide")) == 1
        if "commands" in spec:
            assert spec["commands"] and all(s == " " or (s.split() and playable(s.split()[0]))
                                            for s in spec["commands"])
        elif "core" in spec:
            commands, directives, seed, literal, path = routes.route_data(spec)
            assert commands and directives and seed and (corpus.REPO / path).exists()
        elif "walkthrough" in spec:
            assert (routes.ROUTES / spec["walkthrough"]).is_file()
        else:
            guide, _, member = spec["guide"].partition("!")
            assert guide.startswith(("games/", "solutions/"))
            assert ".." not in Path(guide).parts
            if member:
                assert guide.lower().endswith(".zip")
            else:
                assert spec["format"] in ("plain", "transcript")


def test_archive_reads_plain_guides_and_transcripts(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "CACHE", tmp_path)
    guide = tmp_path / "guides/games/commands.txt"
    guide.parent.mkdir(parents=True)
    guide.write_text("! title\nlook\nmove booth\ntake booth\n> north\n>> west\n")
    spec = {"guide": "games/commands.txt", "format": "plain", "skip": 1, "stop": 3}
    assert routes.read_steps(spec) == ["move booth", "take booth"]
    assert routes.read_steps({"guide": spec["guide"], "format": "transcript",
                              "prefix": ["look"]}) == ["look", "north", "west"]


def test_release_replays_commands_against_target_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(routes, "REPO", tmp_path)
    (tmp_path / "solutions").mkdir()
    src = corpus.REPO / "solutions/booth_verified.json"
    (tmp_path / "solutions" / src.name).write_bytes(src.read_bytes())
    data = BOOTH + b"\0"
    digest = story_id(data)
    row = {"version": 5}
    file = corpus.story_path(digest, row)
    file.parent.mkdir(parents=True)
    file.write_bytes(data)
    dest = tmp_path / "out"
    spec = {"core": "booth", "stop": 1}
    assert routes.replay((digest, row, spec, dest))[0] == "failed"
    spec.pop("stop")
    assert routes.replay((digest, row, spec, dest))[0] == "win"
    assert json.loads((dest / f"{digest}.json").read_text())["story_sha256"] == digest


def test_scout_reduces_a_command_stream_without_reordering():
    trial = ["look", "move booth", "wait", "take booth", "wait", "north"]

    def wins(cmds):
        return ("take booth" in cmds and "move booth" in cmds and
                cmds.index("move booth") < cmds.index("take booth"))

    assert search_archive.shorten(trial, wins) == ["move booth", "take booth"]
    assert len(trial) == 6
    assert search_archive.shorten([], wins) == []


def test_scout_requires_a_win_after_input_and_independent_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(search_archive, "REPO", tmp_path)
    digest = story_id(BOOTH)
    row = {"version": 5}
    file = corpus.story_path(digest, row)
    file.parent.mkdir(parents=True)
    file.write_bytes(BOOTH)
    job = digest, row, 1, tmp_path / "output"
    banner = "*** You have won ***"
    monkeypatch.setattr(search_archive, "stream", lambda *_: banner)
    assert search_archive.scout(job) == "opening banner"
    monkeypatch.setattr(search_archive, "stream", lambda _, trial, folder: banner if trial else ">")
    monkeypatch.setattr(search_archive, "batches", lambda *_: [["take booth"]])
    assert search_archive.scout(job) == "unconfirmed"
    assert not job[-1].exists()
    monkeypatch.setattr(search_archive, "batches", lambda *_: [["move booth", "take booth"]])
    monkeypatch.setattr(search_archive, "stream",
                        lambda _, trial, folder: banner if len(trial) == 2 else ">")
    assert search_archive.scout(job) == "verified"
    assert (job[-1] / f"{digest}.json").is_file()


def test_independent_confirmation_requires_a_new_win_and_no_death(monkeypatch):
    def check(opening, ending):
        responses = iter((opening, ending))
        monkeypatch.setattr(search_archive, "stream", lambda *_: next(responses))
        return search_archive.confirm_dfrotz(Path("game.z5"), ["take key"])

    win = "*** You have won ***"
    assert check("Welcome", win)
    assert check("Do you want to win?\n>>", "Do you want to win?\n>>    " + win)
    assert not check(">>  " + win, win)
    assert not check(win, win)
    assert not check("Welcome", "*** The End ***")
    assert not check("Welcome", "*** You have died ***\n" + win)


def test_failed_second_interpreter_cannot_save_a_candidate(tmp_path, monkeypatch):
    from types import SimpleNamespace

    story = tmp_path / "game.z5"
    story.write_bytes(BOOTH)
    result = SimpleNamespace(solution={"commands": ["take booth"]}, attempts=2, states=2)
    monkeypatch.setattr(search_archive, "story_path", lambda *_: story)
    monkeypatch.setattr(search_archive, "search", lambda *_args, **_kwargs: result)
    monkeypatch.setattr(search_archive, "confirm_dfrotz", lambda *_: False)
    job = story_id(BOOTH), {}, 10, 4, tmp_path, True, True
    assert search_archive.scout_progress(job) == ("unconfirmed (dfrotz)", 2, 2, 0)
    assert not list(tmp_path.glob("*.json"))
