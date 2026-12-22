"""Read common Inform 6 grammar tables to suggest commands for the parser."""
from dataclasses import dataclass
from itertools import product
import re

WORD = re.compile(r"[a-z][a-z'-]*")
# Administrative commands do not belong in the action search.
SKIP = set("""again g quit q save restore restart script transcript record recording
    score fullscore notify verbose brief normal superbrief version undo oops
    help about menu hints hint credits solution solutions solve walkthrough
    xyzzy plugh test debug win cheat cheats""".split())


def playable(word):
    return (word not in SKIP and not word.startswith(("walkth", "hint", "solut", "credit"))
            and not any(s in word for s in ("chea", "debug")))


NOUN = "{object}"
HELD = "{held}"


@dataclass(frozen=True)
class Pattern:
    verb: str
    tokens: tuple
    extra: bool

    def expand(self, objects, held, *, first_only=False):
        """Fill up to two object slots. Keep alternatives in dictionary order."""
        slots = [objects if token == NOUN else held if token == HELD else
                 token[:1] if first_only else token
                 for token in self.tokens]
        for args in product(*slots):
            nouns = [arg for token, arg in zip(self.tokens, args) if token in (NOUN, HELD)]
            if len(nouns) == 2 and nouns[0] == nouns[1]:
                continue
            yield " ".join((self.verb, *args))


def _gv2(data, start, end, words):
    """Read a verb block with variable-length grammar lines."""
    pos = start + 1
    for _ in range(data[start]):
        pos += 2  # action number and flags
        tokens = []
        usable = True
        while pos < end and data[pos] != 15:
            if pos + 3 > end or len(tokens) >= 10:
                return
            code = data[pos]
            arg = int.from_bytes(data[pos+1:pos+3], "big")
            pos += 3
            if code == 1 and arg <= 6:
                tokens.append(HELD if arg in (1, 3) else NOUN)
            elif code & 15 == 2 and arg in words:
                if code & 16:  # Another spelling of the preceding preposition.
                    if not tokens or not isinstance(tokens[-1], tuple):
                        return
                    tokens[-1] += (words[arg],)
                else:
                    tokens.append((words[arg],))
            else:
                # Numbers, topics and custom routines require parser feedback.
                usable = False
        if pos >= end:
            return
        pos += 1
        if usable and sum(t in (NOUN, HELD) for t in tokens) <= 2:
            yield tuple(tokens)


def _gv1(data, start, end, preps):
    """Read fixed eight-byte grammar lines. A zero can also mean padding."""
    for pos in range(start+1, start+1+8*data[start], 8):
        if pos + 8 > end:
            return
        remaining = data[pos]
        if remaining > 2:
            continue
        tokens = []
        for token in data[pos+1:pos+7]:
            if token == 0 and not remaining:
                break
            if token in preps:
                tokens.append((preps[token],))
            elif token <= 6 and remaining:
                tokens.append(HELD if token in (1, 3) else NOUN)
                remaining -= 1
            else:
                remaining = -1
                break
        if not remaining:
            yield tuple(tokens)


def patterns(vm, addresses):
    """Return an empty list for unrecognized or inconsistent layouts."""
    data = vm.memory
    base, limit = vm.header.static_memory, vm.header.dictionary
    if not 0 < base < base + 2 < limit < len(data):
        return []
    size = limit + 1 + data[limit]
    offset = 4 if vm.header.version <= 3 else 6
    if size >= len(data) or data[size] < offset + 3:
        return []
    first = vm.read_word(base)
    if not base < first < limit or (first - base) % 2 or first - base > 512:
        return []
    blocks = [vm.read_word(i) for i in range(base, first, 2)] + [limit]
    if len(blocks) < 3 or any(a >= b for a, b in zip(blocks, blocks[1:])):
        return []
    fixed = all(a + 1 + 8 * data[a] == b for a, b in zip(blocks, blocks[1:-1]))
    if not fixed and not all(data[b-1] == 15 or (b == a+1 and not data[a])
                             for a, b in zip(blocks, blocks[1:-1])):
        return []
    words = {a: w for a, w in addresses.items() if WORD.fullmatch(w)}
    preps, verbs = {}, {}
    for addr, word in words.items():
        pos = addr + offset
        if pos + 3 > len(data):
            return []
        flags = data[pos]
        if flags & 8 and data[pos+2] >= 180:
            preps[data[pos+2]] = word
        if flags & 0x43 == 0x41 and playable(word):
            index = 255 - data[pos+1]
            if index < len(blocks)-1:
                verbs[word] = index
    # Many English library releases end the standard verbs with Dig.
    # Treat later entries as a ranking hint, never as evidence of a win.
    last = verbs.get("dig", len(blocks))
    entries = []
    for verb, index in verbs.items():
        start, end = blocks[index:index+2]
        rules = (_gv1(data, start, end, preps) if fixed
                 else _gv2(data, start, end, words))
        entries.extend(Pattern(verb, tokens, index > last) for tokens in rules)
    return list(dict.fromkeys(entries))
