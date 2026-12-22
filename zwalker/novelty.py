"""Prioritize unexplored rooms and new object relationships during search."""
import heapq
from itertools import count, islice
import re

from .grammar import WORD
from .replay import boot, command, is_death, verify
from .search import Commands, DIRECTIONS, LOSS, SearchResult, VICTORY, _children
from .zmachine import ZMachineError


def _targets(vm, parser, parent, player):
    """Use names for objects up to four levels inside a room or inventory."""
    visited = {player, parent}
    layer = [parent]
    for _ in range(4):
        layer = list(islice((obj for owner in layer for obj in _children(vm, owner)
                             if obj not in visited), 18))
        if not layer:
            break
        visited.update(layer)
        for obj in layer:
            names = parser.object_words(vm, obj)
            if names:
                yield names[0]


def actions(vm, parser, text, room, player):
    visible = list(dict.fromkeys(_targets(vm, parser, room, player)))[:10]
    carried = list(dict.fromkeys(_targets(vm, parser, player, player)))[:8]
    objects = list(dict.fromkeys(visible + carried))
    shown = set(WORD.findall(text.lower()))
    for direction in DIRECTIONS:
        if direction in shown:
            yield direction
    for verb in ("open", "take"):
        for target in visible:
            yield f"{verb} {target}"
    for verb in ("open", "wear", "remove"):
        for item in carried:
            yield f"{verb} {item}"
    for direction in DIRECTIONS:
        if parser.known(direction):
            yield direction
    for verb in ("push", "pull", "read", "enter", "move", "turn", "switch on", "search",
                 "attack", "climb"):
        for target in visible:
            yield f"{verb} {target}"
    yield from parser.extra_actions(objects, carried)
    for item in carried:
        for target in visible:
            if item == target:
                continue
            yield f"unlock {target} with {item}"
            yield f"give {item} to {target}"
            yield f"put {item} in {target}"
            yield f"put {item} on {target}"
            yield f"attack {target} with {item}"
            yield f"throw {item} at {target}"
            yield f"show {item} to {target}"
            yield f"tie {item} to {target}"
    for verb in ("drop", "eat", "read", "drink"):
        for item in carried:
            yield f"{verb} {item}"
    yield from ("take all", "wait", "yes", "no", "jump", "sleep", "listen", "think",
                "wave", "swim", "wake", "exit", "get up", "look")
    for verb in ("examine", "kiss", "eat", "touch", "rub", "cut", "break", "turn on",
                 "close", "kick", "smell", "dig", "drink", "wear", "look under", "look in",
                 "sit on", "stand on", "talk to", "wake", "squeeze", "switch off"):
        for obj in objects:
            yield f"{verb} {obj}"
    for pattern in parser.patterns:
        if not pattern.tokens and len(pattern.verb) > 1:
            yield pattern.verb


class PythonEngine:
    def __init__(self, data, seed):
        self.vm, self.opening = boot(data, seed)

    def save(self):
        return self.vm.save_state()

    def needs_key(self):
        return self.vm.pending_input is not None and self.vm.pending_input.text_buffer is None

    def restore(self, state):
        self.vm.restore_state(state)

    def step(self, action):
        return command(self.vm, action)


def _priority(path, first_visit, new_fact, score_delta, output):
    # Revisit older states after the first batch, even when progress stalls.
    rank = len(path) * 0.4
    if first_visit:
        rank -= 4
    elif new_fact:
        rank -= 2
    if 0 < score_delta <= 200:
        rank -= 4
    if "your score has just gone up" in output.lower():
        rank -= 3
    if path[-1].startswith("drop "):
        rank += 1
    return rank


def _continue_walk(vm, path, action, output):
    """A corridor can use one object and print the same heading at every step."""
    if action not in DIRECTIONS or not path or path[-1] != action:
        return False
    name = vm.get_current_room_name()
    # A status line can still show the previous room after a blocked exit.
    return bool(name and any(line.strip() == name for line in output.split(">")[0].splitlines()))


def plan(engine, *, max_depth, max_attempts, directives, commands=None):
    """Return an untrusted candidate. Only the caller's replay can certify a win."""
    vm = engine.vm
    win_text = directives.get("WIN_TEXT")
    win = re.compile(win_text, re.I | re.S) if win_text else None
    if win_text == VICTORY and win.search(engine.opening):
        raise ValueError("The opening already contains the victory message")
    maximum = directives.get("MAX_SCORE")
    # A prologue can precede the creation of the player object. Only send a
    # space at an actual read_char, and keep every key in the replay.
    prefix = ()
    opening = engine.opening
    if commands is None:
        while engine.needs_key():
            if len(prefix) >= min(max_depth, max_attempts) or vm.finished:
                return len(prefix), 1, 0, None
            opening = engine.step(" ")
            prefix += (" ",)
            if is_death(opening) or LOSS.search(opening):
                return len(prefix), 1, 0, None
            if ((win is None or win.search(opening)) and
                    (maximum is None or vm.get_score() == maximum)):
                return len(prefix), 1, 0, prefix
    if len(prefix) >= min(max_depth, max_attempts) or vm.finished:
        return len(prefix), 1, 0, None
    parser = Commands(vm)
    player = vm.detect_player_object()
    room = vm.get_current_room()
    if not room or not player:
        raise ValueError("No room or player at the first prompt. Try the standard search.")
    start = vm._get_object_address(1)
    size = 9 if vm.header.version <= 3 else 14
    end = start + len(vm.object_numbers()) * size
    # Parent and attribute bytes are meaningful even when the sibling list
    # gets reordered. Use the full records for duplicate state detection.
    def key():
        return vm.get_current_room(), vm.get_score(), bytes(vm.memory[start:end])

    heap = []
    serial = count()

    def enqueue(rank, state, path, output, rest=None):
        heapq.heappush(heap, (rank, next(serial), state, path, output, rest))

    seen = {key(): len(prefix)}
    walks = set()
    rooms = {room}
    known = set()
    attempts, faults = len(prefix), 0
    enqueue(0, engine.save(), prefix, opening)
    while heap and attempts < max_attempts:
        rank, _, parent, path, text, choices = heapq.heappop(heap)
        engine.restore(parent)
        room, score, before = key()
        if choices is None:
            options = commands if commands is not None else actions(vm, parser, text, room, player)
            choices = list(dict.fromkeys(options))
        if len(choices) > 42:
            enqueue(rank + 2.5, parent, path, text, choices[42:])
        for action in choices[:42]:
            if attempts >= max_attempts:
                break
            attempts += 1
            engine.restore(parent)
            try:
                output = engine.step(action)
            except (IndexError, ValueError, ZMachineError):
                faults += 1
                continue
            if is_death(output) or LOSS.search(output):
                continue
            trail = path + (action,)
            if ((win is None or win.search(output)) and
                    (maximum is None or vm.get_score() == maximum)):
                return attempts, len(seen), faults, trail
            if vm.finished or len(trail) >= max_depth or "RESTART" in output:
                continue
            current = key()
            if len(trail) >= seen.get(current, max_depth):
                if current == (room, score, before) and _continue_walk(vm, path, action, output):
                    # Follow only this direction. Leave other branches on the heap.
                    walk = (current, action, len(trail))
                    if walk not in walks:
                        walks.add(walk)
                        enqueue(rank, engine.save(), trail, output, [action])
                continue
            seen[current] = len(trail)
            location, points, after = current
            facts = [(i, b) for i, (a, b) in enumerate(zip(before, after))
                     if a != b and i % size < (5 if size == 9 else 8)]
            priority = _priority(trail, location not in rooms, any(f not in known for f in facts),
                                 points - score, output)
            rooms.add(location)
            known.update(facts)
            enqueue(priority, engine.save(), trail, output)
    return attempts, len(seen), faults, None


def search_progress(data, *, seed, fast, **options):
    if fast:
        from .native import propose
        outcome = propose(data, seed, options)
    else:
        outcome = plan(PythonEngine(data, seed), **options)
    attempts, states, faults, route = outcome
    result = SearchResult(attempts, states, faults)
    if route:
        replay = verify(data, route, options["directives"], [seed], literal=True)
        if replay["won"]:
            result.solution = replay
        else:
            result.faults += 1
    return result
