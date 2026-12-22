"""Run a command stream on a specific story file and check the result."""
import hashlib
import json
import re
from pathlib import Path

from .zmachine import ZMachine, ZMachineError


# Common walkthrough-word -> Infocom-parser-word fixes (walkthroughs from the
# web often use words the original parser doesn't know).
VOCAB = {
    "upstairs": "up", "downstairs": "down", "go upstairs": "up",
    "go downstairs": "down", "pick up": "take", "look at": "examine",
    "turn on the lamp": "turn on lamp", "n.": "north", "s.": "south",
    "e.": "east", "w.": "west",
}
DEATH_MARKERS = (
    # "eaten by a grue" alone would false-positive on the darkness WARNING
    # ("You are likely to be eaten by a grue."); match the actual kill text.
    # "fills your lungs" alone would false-positive on Enchanter's west gate
    # ("a blast of cold air fills your lungs"); require the drowning phrasing.
    # Bare "you are dead" false-positived on Plundered Hearts' mandatory
    # pre-duel taunt ("You will have no need of her when you are dead.");
    # require the Zork-family kill phrasing ("I'm afraid you are dead.").
    "you have died", "removes your head", "afraid you are dead",
    "slavering fangs of a lurking grue", "water fills your lungs",
    "you have been killed", "*** you have died ***",
)
# Scripted NON-fatal gags that print a death marker in the SAME turn output but
# let play continue (score untouched, no game-over). When one of these appears
# alongside a marker, that turn is not a real death. Ballyhoo's first climb-down
# from the cage prints "**** You have died ****" as a joke ("You fall awkwardly
# down from the cage." ... a couple turns later "the reports of your demise have
# been grossly exaggerated") -- this phrase is Ballyhoo-specific, so it cannot
# suppress a genuine death in any other game.
DEATH_FALSE_POSITIVES = (
    "awkwardly down from the cage",
)


def load_commands(path):
    """Read a plain walkthrough or a JSON command list."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        d = json.loads(text)
        steps = d.get("main_steps") or d.get("commands") or []
        return [s["command"] if isinstance(s, dict) else s
                for s in steps if (s.get("command") if isinstance(s, dict) else s)]
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def load_directives(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        return json.loads(text).get("directives", {})
    result = {}
    for line in text.splitlines():
        if line.strip().startswith("#%"):
            key, _, val = line.strip()[2:].partition(":")
            result[key.strip().upper().replace(" ", "_")] = val.strip()
    return result


def normalize(cmd):
    c = cmd.strip().lower()
    if c in VOCAB:
        return VOCAB[c]
    for a, b in VOCAB.items():
        if " " not in a and (c == a or c.startswith(a + " ")):
            c = b + c[len(a):]
    return c


def boot(data, seed, machine=ZMachine):
    if len(data) < 64 or data[0] not in (1, 2, 3, 4, 5, 8):
        raise ValueError("Expected a raw V1–V5 or V8 Z-machine story")
    vm = machine(data)
    vm.deterministic = True
    vm.rng.seed(seed)
    vm.run()
    banner = vm.get_output()
    if not vm.waiting_for_input:
        raise ZMachineError("Story did not reach an input prompt")
    # Historical walkthroughs start their gameplay RNG stream at the prompt.
    vm.rng.seed(seed)
    return vm, banner


def command(vm, text):
    """Execute one real turn. Never undo a move on the basis of its text."""
    if not vm.waiting_for_input:
        raise ZMachineError("Story stopped before the next command")
    vm.send_input(text)
    vm.run()
    if not (vm.waiting_for_input or vm.finished):
        raise ZMachineError("Instruction limit reached before the next prompt")
    return vm.get_output()


def is_death(out):
    low = out.lower()
    return (any(m in low for m in DEATH_MARKERS)
            and not any(p in low for p in DEATH_FALSE_POSITIVES))


def run_once(data, cmds, seed, win_rx=None, max_override=None, *, literal=False):
    vm, banner = boot(data, seed)
    timeline = []
    prev = vm.get_score()
    died = win_seen = False
    for i, raw in enumerate(cmds):
        try:
            out = command(vm, raw if literal else normalize(raw))
        except (ZMachineError, IndexError, ValueError) as exc:
            raise ZMachineError(f"Command {i + 1} {raw!r} failed ({exc})") from exc
        score = vm.get_score()
        if score != prev:
            timeline.append({"step": i, "command": raw, "score": score})
            prev = score
        if win_rx is not None and win_rx.search(out):
            win_seen = True
        if is_death(out):
            died = True
    maximum = max_override if max_override is not None else vm.get_max_score(banner)
    return vm.get_score(), maximum, died, timeline, vm.get_turns(), win_seen


def is_won(score, maxs, died, win_seen, win_rx, text_sufficient=False):
    """The win criterion: reach max score when one is known; when the
    walkthrough declares a WIN_TEXT, that text must also have appeared
    (and it alone decides for scoreless games, or when the walkthrough marks
    the WIN_TEXT as sufficient for a time-game whose score var isn't readable)."""
    if died:
        return False
    if win_rx is not None:
        if text_sufficient:
            return win_seen
        return win_seen and (maxs is None or score == maxs)
    return maxs is not None and score == maxs


def story_id(data):
    return hashlib.sha256(data).hexdigest()


def verify(data, cmds, directives, seeds, *, literal=False):
    """Return the first win or the best failed replay across the requested seeds."""
    if not cmds:
        raise ValueError("Empty walkthrough")
    win_rx = (re.compile(directives["WIN_TEXT"], re.I | re.S)
              if "WIN_TEXT" in directives else None)
    if win_rx and win_rx.search(""):
        raise ValueError("The win expression matches empty text")
    maximum = int(directives["MAX_SCORE"]) if "MAX_SCORE" in directives else None
    sufficient = str(directives.get("WIN_TEXT_SUFFICIENT", "0")) == "1"
    best = None
    error = None
    for seed in seeds:
        try:
            score, maxs, died, tl, turns, seen = run_once(
                data, cmds, seed, win_rx, maximum, literal=literal)
        except ZMachineError as exc:
            # Another seed can avoid a fault. Never classify a VM fault as a win.
            error = exc
            continue
        won = is_won(score, maxs, died, seen, win_rx, sufficient)
        if won or best is None or (not died, score) > (not best["died"], best["score"]):
            best = {"seed": seed, "score": score, "max_score": maxs, "died": died,
                    "timeline": tl, "turns": turns, "win_seen": seen, "won": won,
                    "commands": list(cmds), "directives": directives, "literal": literal,
                    "story_sha256": story_id(data)}
        if won:
            break
    if best is None:
        raise error or ValueError("At least one seed is required")
    return best


def solve(game_path, wt_path, seeds=24):
    data = Path(game_path).read_bytes()
    wt_path = Path(wt_path)
    meta = json.loads(wt_path.read_text(encoding="utf-8")) if wt_path.suffix == ".json" else {}
    if "story_sha256" in meta and meta["story_sha256"] != story_id(data):
        raise ValueError("Walkthrough belongs to a different story file (SHA-256 mismatch)")
    if seeds < 1:
        raise ValueError("At least one seed is required")
    choices = [meta["rng_seed"]] if "rng_seed" in meta else range(1, seeds + 1)
    return verify(data, load_commands(wt_path), load_directives(wt_path), choices,
                  literal=meta.get("literal", False))


def save_solution(path, game, best, *, walkthrough=None):
    """Write a replayable record with its seed, win test and story digest."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "game": str(game), "story_sha256": best["story_sha256"],
        "walkthrough": str(walkthrough) if walkthrough else None,
        "solver": "replay+seed" if walkthrough else "search",
        "directives": best["directives"], "literal": best["literal"],
        "rng_seed": best["seed"], "score": best["score"],
        "max_score": best["max_score"], "won": best["won"], "died": best["died"],
        "win_text_seen": best["win_seen"],
        "turns": best["turns"], "num_commands": len(best["commands"]),
        "score_timeline": best["timeline"], "commands": best["commands"],
    }
    if best.get("prefix_length"):
        record["solver"] = "search+prefix"
        record["prefix_length"] = best["prefix_length"]
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
