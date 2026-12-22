"""Bounded, offline search from VM snapshots. No walkthrough or source input."""
from collections import deque
from dataclasses import dataclass
import hashlib
from itertools import islice
import pickle
import re
from typing import Optional

from .grammar import WORD, patterns, playable
from .replay import boot, command, is_death, verify
from .zmachine import ZMachine, ZMachineError

# Accept a generic Inform ending only with a final, positive, perfect score.
PERFECT_END = (r"^\s*\*{3,}\s*the end[.!]?\s*\*{3,}\s+"
               r"in that game you scored (?P<points>[1-9]\d*) out of a possible (?P=points)\b")
VICTORY = (r"(?im)(?:^\s*\*{3,}\s*(?:you (?:have )?won|you win|victory)[.!]?\s*\*{3,}"
           r'|^you (?:win|have won)[.!]\s*$'
           r'|["“]you (?:win|have won)[.!]["”]\s*Are you sure you want to quit\?|'
           + PERFECT_END + ")")
LOSS = re.compile(r"\*{3,}[^*\n]*\b(?:lost|lose|dead|died|captured|failed|defeated)\b", re.I)
DIRECTIONS = ("north", "south", "east", "west", "up", "down",
              "ne", "nw", "se", "sw", "in", "out")
ACTIONS = ("read", "open", "move", "enter", "examine", "push", "pull",
           "turn on", "wear", "remove", "drop", "close", "search", "touch")
PAIRS = (("put", "on"), ("put", "in"), ("pour", "on"), ("hang", "on"), ("unlock", "with"),
         ("give", "to"), ("tie", "to"), ("attack", "with"))


@dataclass
class SearchResult:
    attempts: int = 0
    states: int = 1
    faults: int = 0
    solution: Optional[dict] = None


class ProbeVM(ZMachine):
    """Observe actual JE comparisons without disassembling data as code."""
    comparisons = None

    def decode_instruction(self):
        instruction = super().decode_instruction()
        if self.comparisons is not None and instruction[0] == "je":
            self.comparisons.extend(op for op in instruction[1] if isinstance(op, int))
        return instruction


def _children(vm, parent):
    seen = set()
    child = vm.get_object_child(parent) if parent else 0
    while child and child not in seen and vm.get_object_parent(child) == parent:
        seen.add(child)
        yield child
        child = vm.get_object_sibling(child)


class Commands:
    def __init__(self, vm):
        self.width = 6 if vm.header.version <= 3 else 9
        base = vm.header.dictionary
        words = vm.get_dictionary_words() if base else []
        size = base + 1 + vm.read_byte(base)
        stride = vm.read_byte(size)
        self.addresses = {size + 3 + i * stride: word for i, word in enumerate(words)}
        self.words = {w for w in words if WORD.fullmatch(w)}
        self.nouns = set(vm.get_dictionary_words_by_type()["nouns"]) if words else set()
        self.nouns.difference_update(("a an the self my me it its that this all and them you myself "
                                      "of to some other another or but any their your then").split())
        self.small = len(self.words) <= 32
        self.dispatch = []
        self.patterns = patterns(vm, self.addresses)

    def observe(self, vm):
        # One non-word traverses the parser's rejection path. Small READ
        # loops often compare a token directly with every accepted verb.
        state = vm.save_state()
        vm.comparisons = []
        try:
            command(vm, "zzzzzzzzz")
            self.dispatch = list(dict.fromkeys(self.addresses[a] for a in vm.comparisons
                                                if self.addresses.get(a) in self.words))
        finally:
            vm.comparisons = None
            vm.restore_state(state)

    def known(self, text):
        return all(w[:self.width] in self.words for w in text.split())

    def object_words(self, vm, child):
        """Prefer a parser synonym from the printed name to a display-only word."""
        name = WORD.findall(vm.get_object_name(child).lower())
        aliases = []
        if self.patterns:
            # Inform property 1 contains dictionary addresses for the object's name.
            addr, length = vm._find_property(child, 1)
            for pos in range(addr, addr + length - 1, 2):
                word = self.addresses.get(vm.read_word(pos))
                if word in self.words:
                    aliases.append(word)
        display = [w for w in reversed(name) if self.known(w)
                   and (not aliases or w[:self.width] in aliases)]
        return list(dict.fromkeys(display + aliases))

    def objects(self, vm, parent):
        children = [obj for obj in _children(vm, parent) if obj != vm.detect_player_object()]
        nested = [obj for container in children for obj in _children(vm, container)]
        for child in children + nested:
            words = self.object_words(vm, child)
            if words:
                yield words[0]

    def extra_actions(self, objects, held):
        # Consider short forms before combinations of two objects. Bound the
        # expansion even when a story contains many alternative prepositions.
        for rule in sorted((p for p in self.patterns if p.extra), key=lambda p: len(p.tokens)):
            yield from islice(rule.expand(objects, held), 12)

    def priority(self, visible, carried, objects):
        """Give each object a turn before trying synonyms for the same action."""
        if self.known("take"):
            for item in visible[:6]:
                yield "take " + item
        if self.known("drop"):
            for item in carried[:4]:
                yield "drop " + item
        rules = sorted((p for p in self.patterns if p.extra), key=lambda p: len(p.tokens))
        for rule in rules:
            yield from rule.expand(objects, carried, first_only=True)
        for verb in ("open", "push", "enter", "attack"):
            if self.known(verb):
                for item in visible[:4]:
                    yield f"{verb} {item}"

    def candidates(self, vm, text):
        if vm.pending_input.text_buffer is None:
            yield from ("enter", " ", "y", "n", "1", "2")
            return
        if self.small:
            yield from self.dispatch
            yield from sorted(self.words)
            if self.words.issubset(self.dispatch):
                return
        room = vm.get_current_room()
        carried = list(dict.fromkeys(self.objects(vm, vm.detect_player_object())))
        visible = list(dict.fromkeys(self.objects(vm, room)))
        objects = list(dict.fromkeys(carried + visible))[:8]
        if self.patterns:
            yield from islice(self.priority(visible, carried, objects), 16)
            yield from islice(self.extra_actions(objects, carried), 24)
        for word in WORD.findall(text.lower()):
            if word[:self.width] in self.nouns:
                if word not in visible and word not in carried:
                    visible.append(word)
        # Prefer explicit objects to incidental nouns from descriptive prose.
        visible = visible[:8]
        if self.known("take"):
            for target in visible:
                yield "take " + target
        for direction in DIRECTIONS:
            if self.known(direction):
                yield direction
        for verb in ACTIONS:
            if self.known(verb):
                targets = carried if verb in ("wear", "remove", "drop") else visible
                for noun in targets:
                    yield f"{verb} {noun}"
        for verb, prep in PAIRS:
            if self.known(verb) and self.known(prep):
                for item in carried:
                    for target in visible:
                        a, b = (target, item) if prep == "with" else (item, target)
                        yield f"{verb} {a} {prep} {b}"
        if self.patterns:
            for verb in ("attack", "eat", "drink", "climb", "kiss"):
                if self.known(verb):
                    for target in objects:
                        yield f"{verb} {target}"
            for pattern in self.patterns:
                if not pattern.tokens and len(pattern.verb) > 1:
                    yield pattern.verb
        if not self.small:
            yield from (w for w in self.dispatch if playable(w))
        for verb in ("look", "wait", "inventory", "jump", "listen", "yes", "no"):
            if self.known(verb):
                yield verb


def _key(vm, small, exact):
    request = vm.pending_input
    if exact:
        # Include undo history, input mode, RNG, streams and all suspended
        # frames. Only the digest needs to stay in the visited set.
        return hashlib.sha256(pickle.dumps(vm.save_state(), protocol=4)).digest()
    # A small READ loop can keep the entire puzzle in arbitrary globals.
    # Ignore the previous spelling and tokens left in its input buffers.
    if small or not vm.get_current_room():
        mem = vm.memory[:vm.header.static_memory]
        if request.text_buffer is not None:
            for addr, scale, header in ((request.text_buffer, 1, 2), (request.parse_buffer, 4, 2)):
                if addr:
                    end = min(len(mem), addr + header + scale * mem[addr])
                    mem[addr + 1:end] = bytes(max(0, end - addr - 1))
        return vm.pc, request, bytes(mem)
    # On library games, ignore parser scratch space and the turn clock.
    # Object flags and links distinguish an opened door or a moved item.
    start = vm._get_object_address(1)
    end = vm.get_object_prop_addr(1)
    if not start or end <= start:
        return _key(vm, True, False)
    return vm.pc, request, vm.get_current_room(), vm.get_score(), bytes(vm.memory[start:end])


def search(data, *, seed=1, max_depth=12, max_attempts=3000, win_text=None,
           max_score=None, commands=None, exact=False, strategy="standard",
           track_progress=False, prefix=()):
    """Search snapshots and replay each candidate victory on a fresh VM."""
    if max_depth < 1 or max_attempts < 1:
        raise ValueError("Depth and attempt limits must be positive")
    if win_text is None and max_score is None:
        win_text = VICTORY
    win = re.compile(win_text, re.I | re.S) if win_text is not None else None
    if win and win.search(""):
        raise ValueError("The win expression matches empty text")
    directives = {}
    if win:
        directives["WIN_TEXT"] = win_text
        if max_score is None:
            directives["WIN_TEXT_SUFFICIENT"] = "1"
    if max_score is not None:
        directives["MAX_SCORE"] = max_score
    if track_progress and strategy == "standard":
        raise ValueError("Use --track-progress with novelty or fast.")
    if prefix and strategy == "standard":
        raise ValueError("Use --prefix with novelty or fast.")
    if len(prefix) > min(max_attempts, max_depth):
        raise ValueError("The prefix exceeds the depth or attempt limit.")
    if strategy != "standard":
        if strategy not in ("novelty", "fast") or exact:
            raise ValueError("Use standard, novelty or fast. Only standard supports --exact.")
        from .novelty import search_progress
        return search_progress(data, seed=seed, fast=strategy == "fast", directives=directives,
                               max_depth=max_depth, max_attempts=max_attempts, commands=commands,
                               track_progress=track_progress, prefix=prefix)
    vm, banner = boot(data, seed, ProbeVM)
    result = SearchResult()
    generator = Commands(vm)
    if commands is None and vm.pending_input.text_buffer is not None:
        result.attempts += 1
        try:
            generator.observe(vm)
        except (ZMachineError, IndexError, ValueError):
            result.faults += 1
    seen = {_key(vm, generator.small, exact): 0}
    queue = deque([(vm.save_state(), (), banner, None)])
    deferred = deque()
    grouped = bool(generator.patterns and commands is None and not exact)
    batches = 0
    while (queue or deferred) and result.attempts < max_attempts:
        # Let promising child states compete with the remaining spellings
        # at the parent prompt. Reserve every fourth batch for older states.
        pending = deferred if deferred and (not queue or batches % 4 == 3) else queue
        state, path, output, options = pending.popleft()
        batches += 1
        if options is None:
            vm.restore_state(state)
            actions = commands if commands is not None else generator.candidates(vm, output)
            options = list(dict.fromkeys(actions))
        if grouped and len(options) > 16:
            deferred.append((state, path, output, options[16:]))
            options = options[:16]
        for cmd in options:
            if result.attempts >= max_attempts:
                break
            vm.restore_state(state)
            result.attempts += 1
            try:
                out = command(vm, cmd)
            except (ZMachineError, IndexError, ValueError):
                result.faults += 1
                continue
            if is_death(out) or LOSS.search(out):
                continue
            route = path + (cmd,)
            if ((win is None or win.search(out)) and
                    (max_score is None or vm.get_score() == max_score)):
                best = verify(data, route, directives, [seed], literal=True)
                if best["won"]:
                    result.solution = best
                    return result
            if vm.finished or len(route) >= max_depth:
                continue
            key = _key(vm, generator.small, exact)
            if key not in seen or len(route) < seen[key]:
                result.states += key not in seen
                seen[key] = len(route)
                queue.append((vm.save_state(), route, out, None))
    return result
