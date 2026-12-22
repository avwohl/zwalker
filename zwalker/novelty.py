"""Prioritize unexplored rooms and new object relationships during search."""
import heapq
from hashlib import blake2b
from itertools import count, islice
import re

from .grammar import WORD
from .replay import boot, command, is_death, verify
from .search import Commands, DIRECTIONS, LOSS, SearchResult, VICTORY, _children
from .zmachine import ZMachineError


def _targets(vm, parser, parent, player, aliases=None):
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
                if aliases is not None:
                    aliases[obj] = names
                yield names[0]


def _clues(previous, output):
    """Keep a small set of printed numbers on this branch, including leading zeros."""
    found = re.findall(r"(?i)\b(?:code|number|combination|digits|written|reads?)\b"
                       r"[^\d\n]{0,24}\b([0-9]{3,6})\b", output)
    return tuple(dict.fromkeys([*reversed(found), *previous]))[:3]


def _numeric_actions(parser, aliases, numbers):
    for value in numbers:
        for names in aliases.values():
            if not {"lock", "dial", "safe", "panel", "keypad", "button",
                    "combinati", "switch", "console"}.intersection(names):
                continue
            for verb in ("spin", "turn", "set"):
                if parser.known(verb + " to"):
                    yield f"{verb} {names[0]} to {value}"
        for verb in ("type", "enter", "dial"):
            if parser.known(verb):
                yield f"{verb} {value}"


def actions(vm, parser, text, room, player, track_progress=False, numbers=()):
    aliases = {}
    visible = list(dict.fromkeys(_targets(vm, parser, room, player, aliases)))[:10]
    carried = list(dict.fromkeys(_targets(vm, parser, player, player, aliases)))[:8]
    objects = list(dict.fromkeys(visible + carried))
    shown = set(WORD.findall(text.lower()))
    if track_progress:
        yield from _numeric_actions(parser, aliases, numbers)
        if ("yes" in shown and "no" in shown) or "?" in text:
            yield from ("yes", "no")
        for obj, names in aliases.items():
            # The first synonym can be an adjective, e.g. "iron" for a key.
            if names[0] in carried and any("key" in w or "card" in w for w in names):
                for target in visible:
                    yield f"unlock {target} with {names[0]}"
            owner = aliases.get(vm.get_object_parent(obj))
            if owner and owner[0] in visible:
                yield f"ask {owner[0]} for {names[0]}"
                for item in carried[:3]:
                    yield f"give {item} to {owner[0]}"
        yield "wait"
        yield "take all"
        for item in carried:
            if item in ("light", "lamp", "torch", "lantern", "flashligh"):
                yield f"switch on {item}"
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
            if track_progress:
                yield f"open {target} with {item}"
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

    def prompt(self):
        return self.vm.pc, self.needs_key()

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


def _progress_ranges(vm, end, count):
    """Select mutable Inform data outside the object records and parser buffers."""
    base = vm.header.globals
    if not count or vm.get_object_name(1) != "Class" or base + 480 > vm.header.static_memory:
        return []
    # Inform places the property lists after the tree and before the globals.
    ranges = [slice(end, base)] if end < base else []
    # Inform 7 uses a different layout for rule processing and parser data.
    if any(re.match(r"K\d+_", vm.get_object_name(n)) for n in range(5, min(30, count+1))):
        return ranges
    # Some Inform 6 games declare variables before the location/score/turns
    # triple. Later globals can hold puzzle counters and flags. Omit the
    # library's parser scratch space and the compiler's temporary variables.
    for i in range(3, 40):
        if vm._read_global(i+16) == count and vm._read_global(i+17) in (256, 257):
            ranges.extend((slice(base, base + 2*(i-3)), slice(base + 280, base + 460)))
            break
    return ranges


def plan(engine, *, max_depth, max_attempts, directives, commands=None, track_progress=False,
         prefix=()):
    """Return an untrusted candidate. Only the caller's replay can certify a win."""
    vm = engine.vm
    win_text = directives.get("WIN_TEXT")
    win = re.compile(win_text, re.I | re.S) if win_text else None
    if win_text == VICTORY and win.search(engine.opening):
        raise ValueError("The opening already contains the victory message")
    maximum = directives.get("MAX_SCORE")
    # A prologue can precede the creation of the player object. Only send a
    # space at an actual read_char, and keep every key in the replay.
    supplied = tuple(prefix)
    prefix = ()
    opening = engine.opening
    numbers = ()
    while len(prefix) < len(supplied) or (commands is None and engine.needs_key()):
        if len(prefix) >= min(max_depth, max_attempts) or vm.finished:
            return len(prefix), 1, 0, None
        action = supplied[len(prefix)] if len(prefix) < len(supplied) else " "
        opening = engine.step(action)
        prefix += (action,)
        if track_progress:
            numbers = _clues(numbers, opening)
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
    count_objects = len(vm.object_numbers())
    end = start + count_objects * size
    ranges = _progress_ranges(vm, end, count_objects) if track_progress else []
    # Parent and attribute bytes are meaningful even when the sibling list
    # gets reordered. Use the full records for duplicate state detection.
    def key(clues):
        extra = None
        if track_progress:
            # Keep the visited set small even on games with large property lists.
            signature = blake2b(digest_size=16)
            for region in ranges:
                signature.update(vm.memory[region])
            extra = engine.prompt(), signature.digest(), clues
        return vm.get_current_room(), vm.get_score(), bytes(vm.memory[start:end]), extra

    heap = []
    serial = count()

    def enqueue(rank, state, path, output, clues, rest=None):
        heapq.heappush(heap, (rank, next(serial), state, path, output, clues, rest))

    seen = {key(numbers): len(prefix)}
    walks = set()
    waited = set()
    rooms = {room}
    # A room visited with a new tool can now expose a different puzzle.
    def equipment(location):
        return location, tuple(sorted(_children(vm, player)))

    visits = {equipment(room)}
    initial_score = vm.get_score()
    known = set()
    attempts, faults = len(prefix), 0
    enqueue(0, engine.save(), prefix, opening, numbers)
    while heap and attempts < max_attempts:
        rank, _, parent, path, text, numbers, choices = heapq.heappop(heap)
        engine.restore(parent)
        previous = key(numbers)
        room, score, before, hidden = previous
        if choices is None:
            if commands is not None:
                options = commands
            elif engine.needs_key():
                options = (" ", "y", "n", "1", "2")
            else:
                options = actions(vm, parser, text, room, player, track_progress, numbers)
            choices = list(dict.fromkeys(options))
        batch = 24 if track_progress else 42
        if len(choices) > batch:
            enqueue(rank + 2.5, parent, path, text, numbers, choices[batch:])
        for action in choices[:batch]:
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
            next_numbers = _clues(numbers, output) if track_progress else ()
            current = key(next_numbers)
            if (track_progress and maximum is None and current[1] > score
                    and current[0] == room and current[2:] == previous[2:] and action in path):
                # Some games award the same point for each failed attempt.
                # Test victory first, but do not expand a score-only loop.
                continue
            if len(trail) >= seen.get(current, max_depth):
                if current == previous and _continue_walk(vm, path, action, output):
                    # Follow only this direction. Leave other branches on the heap.
                    walk = (current, action, len(trail))
                    if walk not in walks:
                        walks.add(walk)
                        enqueue(rank, engine.save(), trail, output, numbers, [action])
                elif track_progress and current == previous and action == "wait":
                    # Sample the clock once per room and depth. Do not create
                    # an entire new action tree for every tick of the clock.
                    tick = (room, len(trail))
                    if tick not in waited:
                        waited.add(tick)
                        enqueue(rank + 0.1, engine.save(), trail, output, numbers, [action])
                continue
            seen[current] = len(trail)
            location, points, after, progress = current
            facts = [(i, b) for i, (a, b) in enumerate(zip(before, after))
                     if a != b and i % size < (5 if size == 9 else 8)]
            branch = trail[len(prefix):]
            priority = _priority(branch, location not in rooms, any(f not in known for f in facts),
                                 points - score, output)
            if hidden != progress and before == after:
                priority -= 1
            if track_progress:
                visit = equipment(location)
                if visit not in visits and visit[1]:
                    priority -= 5
                visits.add(visit)
                # Preserve progress as the player returns through old rooms.
                # Limit the reward for a puzzle that grants points repeatedly.
                if points > initial_score:
                    priority -= 2 * min(points - initial_score, 3)
                    priority -= 0.3 * max(len(branch) - 5, 0)
                    if points > score and action in path:
                        priority += 7
                if action.startswith(("unlock ", "give ", "ask ")) and before != after:
                    priority -= 3
            rooms.add(location)
            known.update(facts)
            enqueue(priority, engine.save(), trail, output, next_numbers)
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
            if options.get("prefix"):
                replay["prefix_length"] = min(len(route), len(options["prefix"]))
            result.solution = replay
        else:
            result.faults += 1
    return result
