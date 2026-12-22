#!/usr/bin/env python3
"""Replay a walkthrough with one or more seeds. Exit 0 only for a verified win."""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Keep the public functions available to existing recorders.
from zwalker.replay import (  # noqa: E402,F401
    DEATH_FALSE_POSITIVES, DEATH_MARKERS, VOCAB, is_won, load_commands,
    load_directives, normalize, run_once, save_solution, solve,
)
from zwalker.zmachine import ZMachineError  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("game", type=Path)
    ap.add_argument("walkthrough", type=Path)
    ap.add_argument("--seeds", type=int, default=24)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    try:
        best = solve(a.game, a.walkthrough, a.seeds)
        verdict = "VERIFIED" if best["won"] else "FAILED"
        print(f"{a.walkthrough.name}: {verdict} {best['score']}/{best['max_score']} "
              f"at seed {best['seed']} | {len(best['commands'])} cmds | "
              f"died={best['died']} | won={best['won']}")
        if not best["won"]:
            return 1
        out = a.out or Path("solutions") / f"{a.game.stem}_{best['story_sha256'][:12]}_verified.json"
        if out.resolve() in (a.game.resolve(), a.walkthrough.resolve()):
            raise ValueError("Choose an output file separate from the inputs")
        save_solution(out, a.game, best, walkthrough=a.walkthrough)
        print("wrote", out)
        return 0
    except (OSError, ValueError, re.error, ZMachineError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
