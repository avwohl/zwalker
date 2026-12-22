#!/usr/bin/env python3
"""Replay the archive routes on the matching story files."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from scripts.archive_corpus import CACHE, MIRROR, ROUTES, story_path
from zwalker.replay import load_commands, load_directives, save_solution, story_id, verify

REGISTRY = ROUTES / "verified.json"
DEFAULT_WIN = r"\*{3}\s*you have won[.!]?\s*\*{3}"


def read_steps(spec):
    if "commands" in spec:
        return spec["commands"]
    if "walkthrough" in spec:
        return load_commands(ROUTES / spec["walkthrough"])
    if "!" in spec["guide"]:
        archive, member = spec["guide"].split("!", 1)
        with ZipFile(MIRROR / archive) as package:
            if package.getinfo(member).file_size > 1024**2:
                raise ValueError("Unexpected walkthrough size")
            data = package.read(member)
    else:
        data = (CACHE / "guides" / spec["guide"]).read_bytes()
    lines = [s.strip() for s in data.decode("latin-1").splitlines()]
    if spec.get("format") == "transcript":
        steps = [s.lstrip("> ").strip() for s in lines
                 if s.startswith(">") and len(s) < 72 and s.lstrip("> ").strip()]
    elif spec.get("format") == "plain":
        steps = [s for s in lines if s and len(s) < 70 and not s.startswith(("#", "!", "*", "[", ";", "(", ">", "\\"))]
    else:
        steps = [s for s in lines if s and not s.startswith("!")]
    return spec.get("prefix", []) + steps[spec.get("skip", 0):spec.get("stop")]


def route_spec(registry, name):
    """Reuse the commands for another release. Always check the target digest."""
    spec = registry[name]
    if "from_route" not in spec:
        return spec
    source = registry[spec["from_route"]]
    if source.get("ending") or "from_route" in source:
        raise ValueError("A release must reference a direct winning route")
    return {**source, **spec}


def route_data(spec):
    if "core" in spec:
        # The original record still belongs to the original release. Only
        # import the command stream, seed and criteria for a fresh replay.
        record = json.loads((REPO / "solutions" / (spec["core"] + "_verified.json")).read_text())
        if not record["won"] or record["died"]:
            raise ValueError("Expected a verified core route")
        commands = record["commands"][:spec.get("stop")]
        directives = record["directives"].copy()
        if "target" in spec:
            directives["WIN_TEXT"] = re.escape(spec["target"])
        if "max_score" in spec:
            directives["MAX_SCORE"] = spec["max_score"]
            directives.pop("WIN_TEXT_SUFFICIENT", None)
        return commands, directives, record["rng_seed"], record["literal"], record["walkthrough"]
    key = spec.get("target")
    directives = {"WIN_TEXT": re.escape(key) if key else DEFAULT_WIN,
                  "WIN_TEXT_SUFFICIENT": "1"}
    guide = spec.get("walkthrough") or spec.get("guide")
    if "derived_from" in spec:
        directives = load_directives(ROUTES / spec["walkthrough"])
        if "WIN_TEXT" not in directives:
            raise ValueError("An adapted walkthrough requires a victory message")
    if "max_score" in spec:
        directives["MAX_SCORE"] = spec["max_score"]
        directives.pop("WIN_TEXT_SUFFICIENT", None)
    return read_steps(spec), directives, spec.get("seed", 1), True, guide


def replay(job):
    digest, row, spec, output = job
    try:
        game = story_path(digest, row)
        data = game.read_bytes()
        if story_id(data) != digest:
            raise ValueError("Story digest mismatch")
        commands, directives, seed, literal, guide = route_data(spec)
        result = verify(data, commands, directives, [seed], literal=literal)
        if not result["won"]:
            return "failed", "Death or unmet text or score requirement"
        if spec.get("ending"):
            # A reproducible story ending can have no victory condition.
            return "ending", f"{len(result['commands'])} commands"
        if "prefix_length" in spec:
            if not 0 < spec["prefix_length"] < len(commands):
                raise ValueError("The prefix must leave at least one command for search")
            result["prefix_length"] = spec["prefix_length"]
        save_solution(output / f"{digest}.json", game.relative_to(REPO), result, walkthrough=guide)
        return "win", f"{len(result['commands'])} commands"
    except Exception as exc:
        return "failed", f"{type(exc).__name__} {exc}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, default=REPO / "build/archive/replays")
    parser.add_argument("games", nargs="*", help="Route names from walkthroughs/ifarchive/verified.json")
    args = parser.parse_args()
    registry = json.loads(REGISTRY.read_text())
    if args.jobs < 1 or set(args.games) - registry.keys():
        parser.error("Use known route names and a positive worker count")
    if not (CACHE / "stories.json").is_file():
        parser.error("Run python3 scripts/archive_corpus.py --fetch first")
    stories = json.loads((CACHE / "stories.json").read_text())
    names = args.games or sorted(registry)
    jobs = []
    for name in names:
        spec = route_spec(registry, name)
        digest = spec["sha256"]
        jobs.append((digest, stories.get(digest, {}), spec, args.out_dir))
    wins = endings = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name, (state, detail) in zip(names, pool.map(replay, jobs)):
            if not args.quiet or state == "failed":
                print(state, name, detail, flush=True)
            wins += state == "win"
            endings += state == "ending"
    failures = len(names) - wins - endings
    print(f"{wins} verified wins, {endings} other endings, {failures} failed")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
