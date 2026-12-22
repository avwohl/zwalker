#!/usr/bin/env python3
"""Verify published stories and source builds with separate walkthroughs."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from scripts.test_zorkie_game import GAMES, compile_zorkie  # noqa: E402
from zwalker import replay  # noqa: E402

MANIFEST = REPO / "corpus_manifest.json"


def check(job):
    """Run one track. Never substitute the other build after a failure."""
    row, track, work, prebuilt, output = job
    name = row["game"]
    routes = row[f"{track}_walkthroughs"]
    try:
        if track == "pub":
            story = REPO / row["pub_path"]
            if replay.story_id(story.read_bytes()) != row["pub_sha256"]:
                raise ValueError("Published story differs from the manifest")
            seeds = 4
        else:
            spec = GAMES[name]
            if (spec["walkthrough"].name not in routes or spec["version"] != row["src_version"]
                    or spec["zil"].name != row["src_entry"]):
                raise ValueError("Source registry changed. Rebuild the manifest.")
            story = (prebuilt or work) / f"{name}.z{spec['version']}"
            if prebuilt is None:
                ok, detail = compile_zorkie(spec["zil"], story, spec["version"])
                if not ok:
                    raise ValueError(detail)
            if story.read_bytes()[:1] != bytes([spec["version"]]):
                raise ValueError("Wrong Z-machine version for the source target")
            seeds = spec["seeds"]

        failures = []
        for route in routes:
            walkthrough = REPO / "walkthroughs" / route
            try:
                result = replay.solve(story, walkthrough, seeds)
            except (OSError, ValueError, replay.ZMachineError) as exc:
                failures.append(f"{route} ({exc})")
                continue
            if result["won"]:
                digest = result["story_sha256"]
                if output:
                    out = output / f"{name}.{track}.{digest[:12]}.json"
                    replay.save_solution(out, story.name, result, walkthrough=route)
                return True, f"{route} seed {result['seed']} SHA-256 {digest[:12]}"
            failures.append(f"{route} (win condition absent)")
        return False, ", ".join(failures)
    except Exception as exc:
        return False, f"{type(exc).__name__} {exc}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games", nargs="*", help="Manifest names (default all registered routes)")
    parser.add_argument("--run-pub", action="store_true", help="Replay published stories")
    parser.add_argument("--run-src", action="store_true", help="Compile and replay source targets")
    parser.add_argument("--src-dir", type=Path, help="Use existing source builds such as zork1.z3")
    parser.add_argument("--out-dir", type=Path, help="Save separate verified records for each build")
    parser.add_argument("--jobs", type=int, default=1, help="Concurrent games (default 1)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.src_dir and not args.run_src:
        parser.error("--src-dir requires --run-src")
    rows = json.loads(MANIFEST.read_text())["games"]
    unknown = set(args.games) - {r["game"] for r in rows}
    if unknown:
        parser.error(f"Unknown games {sorted(unknown)}")
    if args.games:
        rows = [r for r in rows if r["game"] in args.games]
    tracks = [t for t in ("pub", "src") if getattr(args, f"run_{t}")]
    if not tracks:
        for version in range(1, 9):
            counts = []
            for t in ("pub", "src"):
                group = [r for r in rows if r.get(f"{t}_version") == version]
                count = sum(bool(r[f"{t}_walkthroughs"]) for r in group)
                counts.append(f"{t} {count}/{len(group)}")
            print(f"V{version} registered routes  " + "  ".join(counts))
        print("Use --run-pub or --run-src to measure wins.")
        return 0

    totals, wins = Counter(), Counter()
    failed = False
    with TemporaryDirectory(prefix="zwalker-") as tmp:
        jobs = []
        for row in rows:
            for track in tracks:
                if row[f"{track}_walkthroughs"]:
                    jobs.append((row, track, Path(tmp), args.src_dir, args.out_dir))
                elif args.games:
                    print(f"{row['game']} {track} has no registered route")
                    failed = True
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for job, (ok, detail) in zip(jobs, pool.map(check, jobs)):
                row, track = job[:2]
                totals[track] += 1
                wins[track] += ok
                failed |= not ok
                print(f"{row['game']} {track} {'PASS' if ok else 'FAIL'} {detail}", flush=True)
    for track in tracks:
        print(f"{track} verified {wins[track]}/{totals[track]}")
    return int(failed or not jobs)


if __name__ == "__main__":
    sys.exit(main())
