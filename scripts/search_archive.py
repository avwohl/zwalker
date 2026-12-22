#!/usr/bin/env python3
"""Search unverified archive builds. Confirm proposed wins in ZWalker."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from importlib.util import find_spec
from itertools import islice
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from scripts.archive_corpus import CACHE, reduce_route, story_path
from zwalker.grammar import WORD
from zwalker.replay import is_death, save_solution, story_id
from zwalker.search import Commands, DIRECTIONS, LOSS, VICTORY, search
from zwalker.zmachine import ZMachine, ZMachineError

VICTORY_RX = re.compile(VICTORY)
COMMON = ("take", "open", "push", "pull", "turn", "touch", "enter", "read", "eat",
          "drink", "attack", "kiss", "drop", "break", "climb", "cut", "move",
          "search", "examine", "wear", "remove", "kick", "listen to", "switch on")


def stream(story, commands, directory):
    """Keep file I/O in a disposable directory and bound the transcript read."""
    args = ["dfrotz", "-R", directory, "-m", "-p", "-q", "-h", "300", "-w", "160",
            "-s", "1", str(story)]
    with (Path(directory) / "out").open("w+b") as log:
        proc = subprocess.run(args, cwd=directory, timeout=4, stdout=log, stderr=subprocess.DEVNULL,
                              input="".join(c + "\n" for c in commands).encode("ascii"))
        if proc.returncode:
            raise RuntimeError(f"dfrotz exit {proc.returncode}")
        log.seek(0)
        return log.read(512000).decode("ascii", "replace")


def batches(vm, generator, opening):
    """Rank parser names mentioned in the opening. Try independent action orders."""
    shown = set(WORD.findall(opening.lower()))
    visible, rest = [], []
    player = vm.detect_player_object()
    for obj in vm.object_numbers():
        if obj == player or not vm._find_property(obj, 1)[0]:
            continue
        names = generator.object_words(vm, obj)
        if not names or len(names[0]) == 1 or names[0] in (*DIRECTIONS, "ceiling", "floor",
                                                          "ground", "me", "self"):
            continue
        (visible if shown.intersection(names) else rest).append(names[0])
    targets = list(dict.fromkeys(visible + rest))[:7]
    custom = list(dict.fromkeys(islice(generator.extra_actions(targets, targets), 80)))
    simple = [p.verb for p in generator.patterns if not p.tokens and len(p.verb) > 1]
    actions = [v for v in COMMON if generator.known(v)]
    yield custom + ["wait", "jump", "sing", "sleep", "wake", "pray", "think"] + simple
    yield [f"{v} {n}" for v in actions for n in targets] + list(DIRECTIONS)
    yield ["take all"] + custom + [f"{v} {n}" for n in targets for v in actions]
    yield ["look", "open door", "take all", "unlock door with key", "open door",
           "enter door", "out"] + list(DIRECTIONS)
    for obj in targets:
        yield [f"{v} {obj}" for v in actions] + ["take all", "out"]


def shorten(commands, wins):
    """Delete blocks first, then individual commands. Check each deletion."""
    route = list(commands)
    if not route:
        return []
    step = 1 << (len(route).bit_length() - 1)
    while step:
        for i in range(((len(route)-1)//step)*step, -1, -step):
            trial = route[:i] + route[i+step:]
            if trial and wins(trial):
                route = trial
        step //= 2
    return route


def scout(job):
    digest, row, rounds, output = job
    try:
        story = story_path(digest, row)
        data = story.read_bytes()
        if story_id(data) != digest:
            raise ValueError("Story digest mismatch")
        vm = ZMachine(data)
        generator = Commands(vm)
        if not generator.patterns:
            return "no grammar"
        with TemporaryDirectory() as directory:
            def play(actions):
                return stream(story, actions, directory)

            opening = play([])
            if VICTORY_RX.search(opening):
                return "opening banner"
            status = "limit"
            for trial in islice(batches(vm, generator, opening), rounds):
                if not VICTORY_RX.search(play(trial)):
                    continue
                status = "unconfirmed"
                route = shorten(trial, lambda actions: VICTORY_RX.search(play(actions)))
                if len(route) > 24:
                    continue
                result = reduce_route(data, route)
                if result:
                    save_solution(output / f"{digest}.json", story.relative_to(REPO), result)
                    return "verified"
            return status
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, RuntimeError, ValueError, IndexError, ZMachineError) as exc:
        return f"{type(exc).__name__} {exc}"[:160]


def confirm_dfrotz(story, commands):
    """Check the exact route at seed 1 in an independent interpreter."""
    def play(route):
        # dfrotz can leave a prompt directly before a banner on the same line.
        return re.sub(r"(?m)^>+[ \t]*", "", stream(story, route, directory))

    with TemporaryDirectory() as directory:
        if VICTORY_RX.search(play([])):
            return False
        transcript = play(commands)
    return bool(VICTORY_RX.search(transcript) and not is_death(transcript)
                and not LOSS.search(transcript))


def scout_progress(job):
    digest, row, attempts, depth, output, progress, confirm = job
    try:
        story = story_path(digest, row)
        data = story.read_bytes()
        if story_id(data) != digest:
            raise ValueError("Story digest mismatch")
        result = search(data, strategy="fast", max_depth=depth, max_attempts=attempts,
                        track_progress=progress)
        length = 0
        if result.solution:
            if confirm and not confirm_dfrotz(story, result.solution["commands"]):
                return "unconfirmed (dfrotz)", result.attempts, result.states, 0
            save_solution(output / f"{digest}.json", story.relative_to(REPO), result.solution)
            status = "verified"
            length = len(result.solution["commands"])
        elif result.faults:
            status = f"unconfirmed ({result.faults} faults)"
        else:
            status = "limit" if result.attempts >= attempts else "exhausted"
        return status, result.attempts, result.states, length
    except subprocess.TimeoutExpired:
        return "timeout (dfrotz)", "", "", ""
    except (OSError, RuntimeError, ValueError, IndexError, ZMachineError) as exc:
        return f"{type(exc).__name__} {exc}"[:160], "", "", ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--strategy", choices=("streams", "fast"), default="streams",
                        help="Use dfrotz command streams or a search from Jericho snapshots")
    parser.add_argument("--max-attempts", type=int, default=2300, help="Fast search attempts per game")
    parser.add_argument("--max-depth", type=int, default=24, help="Fast search commands per path")
    parser.add_argument("--track-progress", action="store_true",
                        help="Track object properties and puzzle flags with fast")
    parser.add_argument("--confirm-dfrotz", action="store_true",
                        help="Repeat each fast search win in dfrotz before saving the route")
    parser.add_argument("--match", help="Select a path fragment or a digest prefix")
    parser.add_argument("--cases", type=Path, help="Search all stories in a JSON map of names to digests")
    parser.add_argument("--rounds", type=int, default=4, help="Command streams per story")
    parser.add_argument("--limit", type=int, help="Check the smallest N stories")
    parser.add_argument("--out-dir", type=Path, default=REPO / "build/archive/discovery")
    args = parser.parse_args()
    if min(args.jobs, args.rounds, args.max_attempts, args.max_depth) < 1 or (
            args.limit is not None and args.limit < 1):
        parser.error("Use positive limits")
    if args.track_progress and args.strategy != "fast":
        parser.error("Use --track-progress with --strategy fast")
    if args.confirm_dfrotz and args.strategy != "fast":
        parser.error("Use --confirm-dfrotz with --strategy fast")
    if args.strategy == "fast" and not find_spec("jericho"):
        parser.error("Install the fast extra to use Jericho")
    if (args.strategy == "streams" or args.confirm_dfrotz) and not shutil.which("dfrotz"):
        parser.error("Put dfrotz on the search path")
    source = REPO / "build/archive/coverage.csv"
    if not (CACHE / "stories.json").exists() or (not args.cases and not source.exists()):
        parser.error("Run scripts/archive_corpus.py --check first")
    stories = json.loads((CACHE / "stories.json").read_text())
    names = {}
    if args.cases:
        cases = json.loads(args.cases.read_text())
        if not isinstance(cases, dict) or not all(isinstance(h, str) for h in cases.values()):
            parser.error("Each case needs a name and a SHA-256 digest")
        names = {digest: name for name, digest in cases.items()}
        if len(names) != len(cases) or names.keys() - stories.keys():
            parser.error("Use distinct story digests from the local cache")
        digests = list(names)
    else:
        with source.open(encoding="utf-8") as f:
            digests = [r["sha256"] for r in csv.DictReader(f)
                       if r["smoke"] == "prompt" and not r["verified_route"]]
    if args.match:
        term = args.match.casefold()
        digests = [h for h in digests if h.startswith(term) or
                   any(term in name.casefold() for name in stories[h]["sources"])]
    if not digests:
        parser.error("No matching stories")
    digests.sort(key=lambda h: story_path(h, stories[h]).stat().st_size)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    if args.strategy == "fast":
        worker = scout_progress
        jobs = [(h, stories[h], args.max_attempts, args.max_depth, args.out_dir,
                 args.track_progress, args.confirm_dfrotz)
                for h in digests[:args.limit]]
    else:
        worker = scout
        jobs = [(h, stories[h], args.rounds, args.out_dir) for h in digests[:args.limit]]
    counts = Counter()
    with ProcessPoolExecutor(args.jobs) as pool, (args.out_dir / "results.csv").open(
            "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["sha256", "status", "game", "attempts", "states", "commands"])
        for index, (job, outcome) in enumerate(zip(jobs, pool.map(worker, jobs)), 1):
            status, attempts, states, length = (outcome if args.strategy == "fast"
                                                else (outcome, "", "", ""))
            writer.writerow([job[0], status, names.get(job[0], ""), attempts, states, length])
            f.flush()
            counts[status if status in ("no grammar", "opening banner") else status.split()[0]] += 1
            if status == "verified":
                print("Verified", job[0], job[1]["sources"][0], flush=True)
            if index % 100 == 0:
                print(index, dict(counts), flush=True)
    print(len(jobs), dict(counts))
    return int(bool(args.cases) and counts["verified"] != len(jobs))


if __name__ == "__main__":
    sys.exit(main())
