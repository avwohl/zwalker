"""Check the search priority, real parser behavior and native replay boundary."""
from pathlib import Path

import pytest

from zwalker import native
from zwalker.novelty import PythonEngine, _continue_walk, _priority, plan
from zwalker.replay import boot
from zwalker.search import Commands, VICTORY, search

GAMES = Path(__file__).resolve().parents[1] / "games/zcode"
BOOTH = (GAMES / "booth.z5").read_bytes()


def test_novelty_discovers_a_win_on_the_python_vm():
    result = search(BOOTH, strategy="novelty", max_attempts=60, max_depth=2)
    assert result.solution and result.solution["win_seen"] and result.solution["score"] == 100
    assert len(result.solution["commands"]) == 2
    assert result.attempts <= 60 and result.states > 1 and result.faults == 0
    assert not search(BOOTH, strategy="novelty", max_depth=1).solution


def test_novelty_limits_and_custom_commands():
    commands = ["take booth", "push booth"]
    limited = search(BOOTH, strategy="novelty", commands=commands, max_attempts=2)
    assert limited.solution is None and limited.attempts == 2
    solved = search(BOOTH, strategy="novelty", commands=commands, max_attempts=3)
    assert solved.solution["commands"] == ["push booth", "take booth"]
    with pytest.raises(ValueError, match="exact"):
        search(BOOTH, strategy="fast", exact=True)


def test_native_candidate_cannot_certify_a_win(monkeypatch):
    monkeypatch.setattr(native, "propose", lambda *_: (1, 1, 0, ["take booth"]))
    result = search(BOOTH, strategy="fast")
    assert result.solution is None and result.faults == 1
    monkeypatch.setattr(native, "propose", lambda *_: (2, 2, 0, ["move booth", "take booth"]))
    result = search(BOOTH, strategy="fast", seed=4)
    assert result.solution["won"] and result.solution["seed"] == 4


def test_anonymous_inform_room_and_player_use_dictionary_alias():
    vm, _ = boot((GAMES / "asylum.z5").read_bytes(), 1)
    parser = Commands(vm)
    player, room = vm.detect_player_object(), vm.get_current_room()
    assert player == 42 and room == 44
    assert not vm.get_object_name(player) and not vm.get_object_name(room)
    assert parser.object_words(vm, player) == ["yourself"]
    assert "closet" in parser.objects(vm, room)


def test_fresh_room_object_and_score_become_priorities():
    def cost(room=False, item=False, delta=0):
        return _priority(("open box",), room, item, delta, "")
    assert cost(room=True) < cost(item=True) < cost()
    assert cost(delta=5) < cost()


def test_walk_can_cross_repeated_rooms_but_honors_both_limits():
    class Corridor(PythonEngine):
        def save(self):
            return super().save(), self.steps

        def restore(self, state):
            parent, self.steps = state
            super().restore(parent)

        def step(self, action):
            # Distinct entry to the corridor, followed by indistinguishable prompts.
            self.steps += 1
            self.vm.write_word(self.vm.header.globals + 2, 1)
            if self.steps == 6:
                return "*** You have won ***"
            return self.vm.get_current_room_name() + "\n>"

    engine = Corridor(BOOTH, 1)
    engine.steps = 0
    blocked = "You can't go that way.\n> " + engine.vm.get_current_room_name()
    assert not _continue_walk(engine.vm, ("east",), "east", blocked)
    for attempts, depth in ((6, 6), (5, 6), (6, 5)):
        engine.steps = 0
        engine.vm.write_word(engine.vm.header.globals + 2, 0)
        used, _, _, route = plan(engine, max_depth=depth, max_attempts=attempts,
                                 directives={"WIN_TEXT": VICTORY}, commands=["east"])
        assert used == min(attempts, depth)
        assert route == (("east",) * 6 if used == 6 else None)


def test_single_key_prologue_counts_toward_both_budgets():
    game = (GAMES / "Ralph.z5").read_bytes()
    result = search(game, strategy="novelty", max_depth=1, max_attempts=1, win_text="Your Hut")
    assert result.attempts == 1 and result.solution["commands"] == [" "]
    assert not search(game, strategy="novelty", max_depth=1, win_text="Time passes").solution
    engine = PythonEngine(game, 1)
    assert engine.needs_key()
    engine.step(" ")
    assert not engine.needs_key()
    assert engine.vm.detect_player_object() == 66 and engine.vm.get_current_room() == 29
    assert (engine.vm.get_score(), engine.vm.get_turns()) == (0, 0)
    engine.step("wait")
    assert (engine.vm.get_score(), engine.vm.get_turns()) == (0, 1)


def test_inform7_score_and_turns_are_not_the_object_count():
    engine = PythonEngine((GAMES / "egyptian_walking_simulator.z8").read_bytes(), 1)
    vm = engine.vm
    assert vm._read_global(17) == len(vm.object_numbers()) == 67
    assert vm.detect_player_object() == 41 and vm.get_current_room() == 43
    assert (vm.get_score(), vm.get_turns()) == (0, 1)
    engine.step("wait")
    assert (vm.get_score(), vm.get_turns()) == (0, 2)


@pytest.mark.parametrize("region", ["property", "global", "prompt"])
def test_hidden_progress_survives_duplicate_check(region):
    class Puzzle(PythonEngine):
        def step(self, action):
            if region == "prompt":
                if action == "press":
                    self.vm.pc += 1
                ready = self.vm.pc != initial_pc
            else:
                slot = (self.vm.get_object_prop_addr(1) + 10 if region == "property"
                        else self.vm.header.globals + 320)
                if action == "press":
                    self.vm.write_word(slot, 1234)
                ready = self.vm.read_word(slot) == 1234
            return "*** You have won ***" if ready and action == "pull" else ">"

    for enabled in (False, True):
        engine = Puzzle((GAMES / "apartment_f209.z5").read_bytes(), 1)
        initial_pc = engine.vm.pc
        used, _, faults, route = plan(engine, max_depth=2, max_attempts=4,
                                      directives={"WIN_TEXT": VICTORY},
                                      commands=["press", "pull"], track_progress=enabled)
        assert used <= 4 and not faults
        assert route == (("press", "pull") if enabled else None)


def test_clock_sampling_keeps_the_attempt_limit_and_action_whitelist():
    class Timer(PythonEngine):
        def step(self, action):
            assert action == "wait"
            self.vm.write_word(self.vm.header.globals + 4, self.vm.get_turns() + 1)
            return "*** You have won ***" if self.vm.get_turns() == 5 else "Time passes."

    for budget in (3, 4):
        used, _, _, route = plan(Timer(BOOTH, 1), max_attempts=budget, max_depth=4,
                                 directives={"WIN_TEXT": VICTORY}, commands=["wait"],
                                 track_progress=True)
        assert used == budget and route == (("wait",) * 4 if budget == 4 else None)
    with pytest.raises(ValueError, match="track-progress"):
        search(BOOTH, track_progress=True)


def test_generic_end_requires_a_positive_perfect_final_score():
    import re

    def finale(points, total):
        return f"*** The End ***\n\nIn that game you scored {points} out of a possible {total}, in 4 turns."

    assert re.search(VICTORY, finale(10, 10))
    for text in (finale(1, 10), finale(10, 1), finale(0, 0), finale(-1, -1),
                 "*** The End ***", "In that game you scored 1 out of a possible 1."):
        assert not re.search(VICTORY, text)


def test_prefix_is_included_in_the_replay_and_both_limits():
    opts = dict(strategy="novelty", prefix=["push booth"], commands=["take booth"])
    assert not search(BOOTH, max_depth=1, **opts).solution
    assert not search(BOOTH, max_attempts=1, **opts).solution
    result = search(BOOTH, max_depth=2, max_attempts=2, **opts)
    assert result.attempts == 2
    assert result.solution["commands"] == ["push booth", "take booth"]
    assert result.solution["prefix_length"] == 1
    with pytest.raises(ValueError, match="prefix"):
        search(BOOTH, prefix=["look"])
    with pytest.raises(ValueError, match="limit"):
        search(BOOTH, strategy="novelty", max_depth=1, prefix=["look", "look"])


def test_number_clue_belongs_to_the_branch_and_keeps_leading_zeros(monkeypatch):
    from zwalker import novelty

    class Dial(PythonEngine):
        def step(self, action):
            if action == "read":
                return "The number written on the slip is 0472."
            if action == "spin dial to 0472":
                return "*** You have won ***"
            return "No effect."

    def choices(vm, parser, text, room, player, tracked, numbers):
        yield "read"
        yield from novelty._numeric_actions(parser, {2: ["dial"]}, numbers)

    monkeypatch.setattr(novelty, "actions", choices)
    monkeypatch.setattr(Commands, "known", lambda self, text: True)
    opts = dict(max_attempts=6, max_depth=2, directives={"WIN_TEXT": VICTORY})
    assert not plan(Dial(BOOTH, 1), **opts)[-1]
    expected = ("read", "spin dial to 0472")
    assert plan(Dial(BOOTH, 1), track_progress=True, **opts)[-1] == expected
    assert plan(Dial(BOOTH, 1), track_progress=True, prefix=["read"], **opts)[-1] == expected
    assert novelty._clues((), "Release 1 / Serial 990101") == ()


def test_prefix_cli_checks_story_and_seed_and_labels_result(tmp_path, monkeypatch):
    import json
    import sys
    from zwalker import cli
    from zwalker.replay import solve, story_id

    game = GAMES / "booth.z5"
    prefix, result = tmp_path / "first.json", tmp_path / "route.json"
    record = {"commands": ["push booth"], "story_sha256": "0" * 64, "rng_seed": 2}
    argv = ["zwalker", "solve", str(game), "--strategy", "novelty", "--prefix", str(prefix),
            "--max-depth", "2", "-o", str(result)]
    monkeypatch.setattr(sys, "argv", argv)
    for field, value in (("story_sha256", story_id(BOOTH)), ("rng_seed", 1)):
        prefix.write_text(json.dumps(record))
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == 2 and not result.exists()
        record[field] = value
    prefix.write_text(json.dumps(record))
    assert cli.main() == 0
    saved = json.loads(result.read_text())
    assert saved["solver"] == "search+prefix" and saved["prefix_length"] == 1
    assert saved["commands"][0] == "push booth" and solve(game, result)["won"]


def test_inform_status_triple_takes_precedence_over_a_scenery_object():
    vm, _ = boot((GAMES / "deephome.z5").read_bytes(), 1)
    assert vm.get_object_name(vm._read_global(16)) == "west wall"
    assert vm.get_current_room_name() == "Secret Entrance"
    assert vm.get_current_room() == vm._read_global(20)
    assert vm._score_vars() == (21, 22)


def test_old_inform_override_requires_checksum_as_well_as_serial():
    from zwalker.zmachine import ZMachine

    data = bytearray(BOOTH)
    data[2:4] = (1).to_bytes(2, "big")
    data[18:24] = b"961015"
    data[28:30] = bytes.fromhex("64ae")
    assert ZMachine(data)._score_vars() == (31, 32)
    data[28:30] = bytes.fromhex("868c")
    assert ZMachine(data)._score_vars() != (31, 32)
