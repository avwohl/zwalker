#!/usr/bin/env python3
"""Generic adaptive route re-derivation for zorkie source builds.

When a zorkie build of a game is behaviorally correct but its RNG stream differs
from the official binary's, the official verified walkthrough stalls (a fight
takes one more blow, a random drift needs another wait). This harness replays a
route in which the RNG-sensitive spots are written as @-steps, retries each one
until its success condition holds, searches seeds, and RECORDS the exact command
stream that won -- which then replays deterministically through replay_solve.

Generalized from scripts/solve_zork1_zorkie_adaptive.py (which produced the
zork1 350/350 recording) and the zork2 equivalent.

@-step syntax in a route file (one per line; '#' lines are comments):

    @repeat <until-substring> | <command>            send until output matches
    @repeat-max<N> <until> | <command>               ... with an explicit cap
    @until <substring> | <probe-cmd> | <filler-cmd>  probe; filler until match
    @try <substring> | <cmd> | <filler>              alias of @until

Examples:
    @repeat breathes his last | kill troll with sword
    @until perfect health | diagnose | wait
    @repeat taken | take buoy

Usage:
    python3 scripts/rederive_route.py GAME.z3 route.txt --seeds 1-24 \
            --max-score 400 --win-text "rank of Master" --out recording.txt
    python3 scripts/rederive_route.py GAME.z3 route.txt --seed 3 --verbose
"""
import argparse
import os
from pathlib import Path
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from zwalker.replay import (  # noqa: E402
    boot, command, is_death, load_directives, normalize, verify,
)


class Died(Exception):
    pass


class Runner:
    def __init__(self, game, seed, verbose=False):
        self.data = Path(game).read_bytes()
        self.vm, _ = boot(self.data, seed)
        self.seed = seed
        self.verbose = verbose
        self.sent = []
        self.last = ''

    def score(self):
        return self.vm.get_score()

    def send(self, cmd):
        out = command(self.vm, normalize(cmd))
        self.sent.append(cmd)
        self.last = out
        if self.verbose:
            print(f"[{len(self.sent):4}] {cmd!r} -> {out.strip()[:70]!r}")
        if is_death(out):
            raise Died(f"died at cmd {len(self.sent)} {cmd!r}: {out.strip()[:90]}")
        return out

    def step(self, line):
        m = re.match(r'@repeat(?:-max(\d+))?\s+(.*?)\s*\|\s*(.*)$', line)
        if m:
            cap = int(m.group(1) or 25)
            want, cmd = m.group(2).lower(), m.group(3)
            for _ in range(cap):
                if want in self.send(cmd).lower():
                    return
            raise Died(f'@repeat never matched {want!r} in {cap} tries')
        m = re.match(r'@(?:until|try)\s+(.*?)\s*\|\s*(.*?)\s*\|\s*(.*)$', line)
        if m:
            want, probe, filler = m.group(1).lower(), m.group(2), m.group(3)
            for _ in range(40):
                if want in self.send(probe).lower():
                    return
                self.send(filler)
            raise Died(f'@until never matched {want!r} in 40 probes')
        if line.startswith('@'):
            raise ValueError(f'unknown @-step: {line}')
        self.send(line)


def load_route(path):
    out = []
    for line in open(path):
        line = line.strip()
        if line and not line.startswith('#'):
            out.append(line)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('game')
    ap.add_argument('route')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--seeds', default='1-24')
    ap.add_argument('--max-score', type=int)
    ap.add_argument('--win-text')
    ap.add_argument('--out')
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    lo, hi = (a.seed, a.seed) if a.seed else (
        int(a.seeds.split('-')[0]), int(a.seeds.split('-')[-1]))
    route = load_route(a.route)
    directives = load_directives(a.route)
    if a.win_text:
        directives["WIN_TEXT"] = a.win_text
    if a.max_score is not None:
        directives["MAX_SCORE"] = a.max_score
        directives.pop("WIN_TEXT_SUFFICIENT", None)
    if a.out and Path(a.out).resolve() in (Path(a.game).resolve(), Path(a.route).resolve()):
        ap.error("Choose an output file separate from the inputs")

    best = None
    for seed in range(lo, hi + 1):
        r = Runner(a.game, seed, a.verbose)
        won = False
        try:
            for line in route:
                r.step(line)
            won = verify(r.data, r.sent, directives, [seed])["won"]
            status = 'completed'
        except Died as e:
            status = f'DIED: {e}'
        except Exception as e:  # noqa: BLE001
            status = f'FAULT: {type(e).__name__}: {e}'
        sc = r.score()
        print(f"seed {seed}: {status} | score {sc}"
              + (f"/{a.max_score}" if a.max_score else "")
              + f" | {len(r.sent)} cmds"
              + (" | WIN" if won else ""))
        if best is None or sc > best[1]:
            best = (seed, sc, r)
        if won:
            if a.out:
                with open(a.out, 'w') as f:
                    for key, value in directives.items():
                        f.write(f"#% {key}: {value}\n")
                    f.write(f"# Recorded by scripts/rederive_route.py from {a.route}\n"
                            f"# at interpreter RNG seed {seed}; {len(r.sent)} commands.\n"
                            f"# Replays deterministically (every adaptive retry baked in).\n")
                    f.write('\n'.join(r.sent) + '\n')
                print(f"WROTE {a.out} ({len(r.sent)} cmds, seed {seed})")
            return 0
    if best:
        print(f"no win; best seed {best[0]} score {best[1]}, last output: "
              f"{best[2].last.strip()[:120]!r}")
    return 1


if __name__ == '__main__':
    sys.exit(main())
