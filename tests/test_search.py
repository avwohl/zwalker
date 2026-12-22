"""Exercise discovery, replay and snapshot isolation with real story files."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import build_manifest, test_zorkie_game as compiler, verify_corpus
from zwalker.replay import (
    boot, command, load_commands, load_directives, save_solution, solve, verify,
)
from zwalker.search import Commands, ProbeVM, search
from zwalker.zmachine import InputRequest, ZMachine, ZMachineError

ROOT = Path(__file__).resolve().parents[1]
GAMES = ROOT / "games/zcode"
CLOAK = GAMES / "cloak.z3"
BOOTH = GAMES / "booth.z5"


@pytest.mark.parametrize("version,count", [(3, 368), (4, 386), (5, 425), (8, 425)])
def test_czech(version, count):
    vm = ZMachine((GAMES / f"czech.z{version}").read_bytes())
    vm.run()
    output = vm.get_output()
    assert vm.finished
    assert f"Performed {count} tests." in output
    assert "Failed: 0," in output


def test_branch_restores_input_after_quit():
    vm, _ = boot(CLOAK.read_bytes(), 1)
    state = vm.save_state()
    command(vm, "quit")
    command(vm, "yes")
    assert vm.finished
    vm.restore_state(state)
    assert not vm.finished
    assert "Cloakroom" in command(vm, "west")
    vm.restore_state(state)
    assert "Cloakroom" in command(vm, "west")


def test_snapshot_isolates_nested_locals_random_io_and_undo():
    vm, _ = boot(CLOAK.read_bytes(), 1)
    vm._stream3_stack = [[100, bytearray(b"A")]]
    vm._undo_snapshots.append((vm.save_state(include_undo=False), 1))
    state = vm.save_state()
    expected = vm.rng.random()
    vm.call_stack[-1].locals[0] ^= 1
    vm.pending_input = InputRequest(1)
    vm.send_input("xyz")
    vm._undo_snapshots.clear()
    vm.print_text("B")
    vm.restore_state(state)
    assert vm.rng.random() == expected
    assert vm.pending_input.text_buffer
    assert vm._char_input_buffer == ""
    assert vm._stream3_stack == [[100, bytearray(b"A")]]
    assert len(vm._undo_snapshots) == 1
    original = state.call_stack[-1].locals[0]
    assert vm.call_stack[-1].locals[0] == original
    vm._return(0)
    vm.locals[0] ^= 1
    vm.restore_state(state)
    assert vm.call_stack[-1].locals[0] == original


def test_inform_object_list_stops_at_properties():
    vm, _ = boot((GAMES / "pick_up_the_phone_booth_and_dye.z5").read_bytes(), 1)
    assert list(vm.object_numbers())[-1] == 29
    assert vm.detect_player_object() == 20
    command(vm, "take bucket")
    assert (27, "bucket") in vm.get_inventory()


@pytest.mark.parametrize("game,depth", [(CLOAK, 3), (BOOTH, 2)])
def test_blind_search_and_independent_replay(game, depth, tmp_path):
    result = search(game.read_bytes(), max_depth=depth, max_attempts=500, seed=7)
    assert result.faults == 0
    assert result.solution and len(result.solution["commands"]) <= depth
    path = tmp_path / "route.json"
    save_solution(path, game, result.solution)
    best = solve(game, path)
    assert best["won"] and best["seed"] == 7
    variant = tmp_path / game.name
    data = bytearray(game.read_bytes())
    data[-1] ^= 1  # Same name, release, serial and header checksum.
    variant.write_bytes(data)
    with pytest.raises(ValueError, match="different story"):
        solve(variant, path)
    if shutil.which("dfrotz"):
        script = "\n".join(best["commands"] + ["quit", "y", ""])
        run = subprocess.run(["dfrotz", "-m", "-q", "-p", str(game)],
                             input=script, text=True, capture_output=True, timeout=10, check=True)
        assert ("You win." if game == CLOAK else "You have won") in run.stdout


def test_death_is_not_a_win_and_search_respects_limits():
    result = search(BOOTH.read_bytes(), commands=["take booth"], win_text="You have died")
    assert not result.solution
    assert result.attempts == 1
    assert not search(CLOAK.read_bytes(), max_depth=1).solution
    limited = search(CLOAK.read_bytes(), max_attempts=3)
    assert limited.attempts == 3
    assert not limited.solution
    with pytest.raises(ValueError, match="empty text"):
        search(CLOAK.read_bytes(), win_text=".*")


def test_replay_records_a_blocked_turn():
    data = BOOTH.read_bytes()
    result = verify(data, ["north", "push booth", "look"], {"MAX_SCORE": 100}, [1])
    assert result["won"]
    assert result["turns"] == 4
    with pytest.raises(ZMachineError, match="Command 3"):
        verify(CLOAK.read_bytes(), ["quit", "yes", "look"], {"WIN_TEXT": "quit"}, [1])


@pytest.mark.parametrize("name,depth", [("reactor", 6), ("mazekey", 5), ("microquest", 3)])
def test_solve_compiled_game_from_dictionary(name, depth, tmp_path):
    if not (compiler.ZORKIE / "zorkie").exists():
        pytest.skip("Requires the sibling Zorkie checkout")
    story = tmp_path / "unknown.z3"
    ok, details = compiler.compile_zorkie(compiler.GAMES[name]["zil"], story, 3)
    assert ok, details
    data = story.read_bytes()
    vm, _ = boot(data, 1, ProbeVM)
    gen = Commands(vm)
    gen.observe(vm)
    assert set(gen.dispatch) == gen.words
    result = search(data, max_depth=depth, max_attempts=50)
    assert result.solution and len(result.solution["commands"]) == depth
    assert result.solution["win_seen"]


def test_manifest_distinguishes_names_releases_and_tracks(tmp_path):
    manifest = build_manifest.build()
    assert manifest == json.loads(verify_corpus.MANIFEST.read_text())
    rows = {row["game"]: row for row in manifest["games"]}
    assert rows["zork1"]["pub_path"] == "games/zcode/zork1.z3"
    assert rows["zork1"]["pub_walkthroughs"] == ["zork1_verified_350.txt"]
    assert rows["zork1"]["src_walkthroughs"] == ["zork1_zorkie_350.txt"]
    assert rows["zork1-r5"]["pub_walkthroughs"] == ["zork1-r5_verified_350.txt"]
    assert rows["advent"]["pub_path"] == "games/zcode/advent.z3"
    assert rows["advent"]["pub_walkthroughs"] == ["advent_verified_350.txt"]
    assert not rows["advent.z6"]["pub_walkthroughs"]
    assert rows["adventureland"]["pub_walkthroughs"] == ["adventureland_verified_100.txt"]
    assert rows["minizork"]["pub_walkthroughs"] == rows["minizork"]["src_walkthroughs"]
    assert not rows["minizork2"]["pub_walkthroughs"]
    bad = dict(rows["cloak"], pub_sha256="wrong")
    assert not verify_corpus.check((bad, "pub", tmp_path, None, None))[0]


def test_replay_cli_never_overwrites_a_win_with_a_loss(tmp_path):
    output = tmp_path / "saved.json"
    output.write_text("keep")
    route = tmp_path / "lose.txt"
    route.write_text("#% WIN_TEXT: You win\nlook\n")
    run = subprocess.run([sys.executable, str(ROOT / "scripts/replay_solve.py"),
                          str(CLOAK), str(route), "--out", output.name, "--seeds", "1"],
                         cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode == 1 and "FAILED" in run.stdout
    assert output.read_text() == "keep"


def test_published_records_match_registered_stories_and_routes():
    for row in json.loads(verify_corpus.MANIFEST.read_text())["games"]:
        for route in row["pub_walkthroughs"]:
            source = ROOT / "walkthroughs" / route
            name = route.split("_verified_")[0]
            record = json.loads((ROOT / "solutions" / f"{name}_verified.json").read_text())
            assert record["game"] == row["pub_path"]
            assert record["story_sha256"] == row["pub_sha256"]
            assert record["won"] and not record["died"]
            assert record["walkthrough"] == str(source.relative_to(ROOT))
            assert record["commands"] == load_commands(source)
            assert record["directives"] == load_directives(source)


def test_exact_search_uses_candidate_set_in_any_order():
    result = search(BOOTH.read_bytes(), commands=["take booth", "move booth"],
                    exact=True, max_attempts=3)
    assert result.solution["commands"] == ["move booth", "take booth"]
    assert result.attempts == 3


def test_full_score_before_victory_message_is_incomplete():
    route = ROOT / "walkthroughs/booth_verified_100.txt"
    result = verify(BOOTH.read_bytes(), ["move booth"], load_directives(route), [1])
    assert result["score"] == result["max_score"] == 100
    assert not result["win_seen"] and not result["won"]


@pytest.mark.parametrize("game", [BOOTH, GAMES / "pick_up_the_phone_booth_and_dye.z5"])
def test_inform_grammar_versions_and_held_objects(game):
    from zwalker.grammar import patterns
    vm, _ = boot(game.read_bytes(), 1)
    parser = Commands(vm)
    unlock = next(rule for rule in parser.patterns if rule.verb == "unlock")
    assert list(unlock.expand(["door", "key"], ["key"])) == ["unlock door with key"]
    assert not list(unlock.expand(["door"], []))
    assert not any(rule.verb in {"quit", "save", "restore"} for rule in parser.patterns)
    vm.memory[vm.header.static_memory:vm.header.static_memory+2] = b"\xff\xff"
    assert patterns(vm, parser.addresses) == []


def test_story_verbs_prepositions_and_object_aliases():
    from zwalker.grammar import playable
    vm, text = boot((GAMES / "pick_up_the_phone_booth_and_dye.z5").read_bytes(), 1)
    parser = Commands(vm)
    assert parser.object_words(vm, 27) == ["bucket", "white", "pail"]
    actions = list(parser.extra_actions(["dye", "booth"], []))
    assert {"pour dye over booth", "pour dye on booth", "pour dye onto booth"} <= set(actions)
    assert "pour dye on dye" not in actions
    assert "pour dye over booth" in list(parser.candidates(vm, text))[:16]
    assert not playable("advcheat") and not playable("debug")


def test_grammar_search_reaches_a_four_turn_win_before_exhausting_synonyms():
    data = (GAMES / "pick_up_the_phone_booth_and_dye.z5").read_bytes()
    result = search(data, max_attempts=250)
    assert result.solution and result.solution["score"] == 20
    assert len(result.solution["commands"]) == 4
    assert result.solution["win_seen"] and not result.faults
