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
