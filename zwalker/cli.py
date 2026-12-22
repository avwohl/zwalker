#!/usr/bin/env python3
"""
zwalker CLI - Automated walkthrough generator for Z-machine games
"""

import argparse
import json
import re
import sys
from pathlib import Path
from .zmachine import ZMachine, ZMachineError
from .replay import load_commands, normalize, save_solution, solve, story_id
from .search import search
from .walker import GameWalker


def cmd_explore(args):
    """Explore a game and generate a map"""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}", file=sys.stderr)
        return 1

    print(f"Loading {game_path.name}...")
    game_data = game_path.read_bytes()

    walker = GameWalker(game_data)

    print("Starting game...")
    initial_output = walker.start()
    print(initial_output)
    print("-" * 60)

    # Show detected room info
    room_obj = walker.vm.get_current_room()
    player_obj = walker.vm.detect_player_object()
    if room_obj:
        room_name = walker.vm.get_current_room_name()
        print(f"Current room: #{room_obj} ({room_name})")
    if player_obj:
        player_name = walker.vm.get_object_name(player_obj)
        print(f"Player object: #{player_obj} ({player_name})")
    print()

    # Show word categories
    word_cats = walker.get_word_categories()
    print(f"Vocabulary: {len(walker.vocabulary)} words")
    print(f"  Verbs: {len(word_cats.get('verbs', []))}")
    print(f"  Nouns: {len(word_cats.get('nouns', []))}")
    print(f"Exploring up to {args.max_rooms} rooms...")
    print()

    walker.explore_breadth_first(max_rooms=args.max_rooms)

    # Try verb-noun commands if requested
    if hasattr(args, 'commands') and args.commands:
        print("Trying verb-noun combinations in each room...")
        for room_id in list(walker.rooms.keys()):
            room = walker.rooms[room_id]
            if room.state_snapshot:
                walker.vm.restore_state(room.state_snapshot)
                walker.current_room_id = room_id
                results = walker.try_verb_noun_commands(max_commands=100)
                interesting = [r for r in results if r.interesting]
                if interesting:
                    print(f"  Room {room_id}: {len(interesting)} interesting responses")

    # Try all vocabulary if thorough mode
    if hasattr(args, 'thorough') and args.thorough:
        print("Trying all vocabulary words...")
        results = walker.try_single_words(max_words=500)
        interesting = [r for r in results if r.interesting]
        print(f"  Found {len(interesting)} interesting responses")

    # AI-assisted exploration
    if hasattr(args, 'ai') and args.ai:
        print(f"AI-assisted exploration (backend: {args.ai_backend})...")
        try:
            from zwalker.ai_assist import AIAssistant
            ai = AIAssistant(backend=args.ai_backend)

            for room_id in list(walker.rooms.keys()):
                room = walker.rooms[room_id]
                if room.state_snapshot:
                    walker.vm.restore_state(room.state_snapshot)
                    walker.current_room_id = room_id

                    # Get AI analysis
                    analysis = walker.get_ai_analysis(ai)
                    print(f"  Room {room_id} ({room.name}):")
                    print(f"    Priority: {analysis['exploration_priority']}")
                    print(f"    Objects of interest: {analysis['objects_of_interest']}")
                    print(f"    Suggested: {analysis['suggested_commands'][:5]}")

                    # Try AI-suggested commands
                    results = walker.explore_with_ai(ai, max_commands=10)
                    interesting = [r for r in results if r.interesting]
                    if interesting:
                        print(f"    Found {len(interesting)} interesting responses")
        except Exception as e:
            print(f"  AI error: {e}")

    # Print results
    print(walker.get_map_text())

    stats = walker.get_stats()
    print("=" * 60)
    print("STATISTICS")
    print("=" * 60)
    for key, value in stats.items():
        print(f"  {key}: {value}")

    # Save transcript if requested
    if args.transcript:
        transcript_path = Path(args.transcript)
        transcript_path.write_text(walker.get_transcript())
        print(f"\nTranscript saved to: {transcript_path}")

    # Save JSON walkthrough if requested
    if args.json:
        import json
        json_path = Path(args.json)
        walkthrough_data = walker.get_walkthrough_json()
        json_path.write_text(json.dumps(walkthrough_data, indent=2))
        print(f"JSON walkthrough saved to: {json_path}")

    return 0


def cmd_info(args):
    """Show information about a Z-machine game file"""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}", file=sys.stderr)
        return 1

    game_data = game_path.read_bytes()
    vm = ZMachine(game_data)
    h = vm.header

    print(f"File: {game_path.name}")
    print(f"Size: {len(game_data)} bytes")
    print()
    print("Z-Machine Header:")
    print(f"  Version: {h.version}")
    print(f"  Release: {h.release}")
    print(f"  Serial: {h.serial}")
    print(f"  File length: {h.file_length}")
    print(f"  Checksum: 0x{h.checksum:04X}")
    print()
    print("Memory Layout:")
    print(f"  Initial PC: 0x{h.initial_pc:04X}")
    print(f"  High memory: 0x{h.high_memory:04X}")
    print(f"  Static memory: 0x{h.static_memory:04X}")
    print(f"  Dictionary: 0x{h.dictionary:04X}")
    print(f"  Object table: 0x{h.object_table:04X}")
    print(f"  Globals: 0x{h.globals:04X}")
    print(f"  Abbreviations: 0x{h.abbreviations:04X}")

    if h.version in (6, 7):
        print(f"  Routines offset: 0x{h.routines_offset:04X}")
        print(f"  Strings offset: 0x{h.strings_offset:04X}")

    # Show dictionary sample
    words = vm.get_dictionary_words()
    print()
    print(f"Dictionary: {len(words)} words")
    if words:
        sample = words[:20]
        print(f"  Sample: {', '.join(sample)}...")

    return 0


def cmd_vocab(args):
    """List vocabulary words from a game"""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}", file=sys.stderr)
        return 1

    game_data = game_path.read_bytes()
    vm = ZMachine(game_data)
    words = vm.get_dictionary_words()

    if args.sort:
        words = sorted(words)

    for word in words:
        print(word)

    print(f"\nTotal: {len(words)} words", file=sys.stderr)
    return 0


def cmd_play(args):
    """Interactive play session (for testing)"""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}", file=sys.stderr)
        return 1

    game_data = game_path.read_bytes()
    vm = ZMachine(game_data)
    vm.debug = args.debug

    # Initial run
    vm.run()
    print(vm.get_output())

    # Interactive loop
    try:
        while not vm.finished:
            try:
                cmd = input("> ")
            except EOFError:
                break

            if cmd.lower() in ('quit', 'q'):
                break

            vm.send_input(cmd)
            vm.run()
            print(vm.get_output())
    except KeyboardInterrupt:
        print("\nInterrupted")

    return 0


def cmd_solve(args):
    """Find a command sequence and verify the result in a new VM."""
    inputs = [args.game]
    data = args.game.read_bytes()
    prefix = ()
    if args.prefix:
        inputs.append(args.prefix)
        prefix = load_commands(args.prefix)
        if not prefix:
            raise ValueError("The prefix must contain at least one command")
        if args.prefix.suffix == ".json":
            record = json.loads(args.prefix.read_text(encoding="utf-8"))
            if "story_sha256" in record and record["story_sha256"] != story_id(data):
                raise ValueError("The prefix belongs to a different story file")
            if "rng_seed" in record and record["rng_seed"] != args.seed:
                raise ValueError("Set --seed to the seed in the prefix")
            if record.get("literal") is False:
                prefix = [normalize(command) for command in prefix]
    if args.commands:
        inputs.append(args.commands)
    if args.out and args.out.resolve() in [p.resolve() for p in inputs]:
        raise ValueError("Choose an output file separate from the inputs")
    result = search(
        data, seed=args.seed, max_depth=args.max_depth,
        prefix=prefix,
        max_attempts=args.max_attempts, win_text=args.win_text,
        max_score=args.max_score, exact=args.exact, strategy=args.strategy,
        track_progress=args.track_progress,
        commands=load_commands(args.commands) if args.commands else None,
    )
    print(f"{result.attempts} attempts, {result.states} states, {result.faults} VM errors")
    if result.solution is None:
        print("No verified solution within the search limits.")
        return 1
    best = result.solution
    print(f"Verified {len(best['commands'])} commands at seed {best['seed']}")
    for cmd in best["commands"]:
        print("[space]" if cmd == " " else cmd)
    if args.out:
        save_solution(args.out, args.game, best, walkthrough=args.prefix)
        print(f"Saved {args.out}")
    return 0


def cmd_replay(args):
    best = solve(args.game, args.walkthrough, args.seeds)
    verdict = "Verified" if best["won"] else "Failed"
    print(f"{verdict} at seed {best['seed']} after {len(best['commands'])} commands")
    return 0 if best["won"] else 1


def main():
    parser = argparse.ArgumentParser(
        description="zwalker - Automated walkthrough generator for Z-machine games"
    )
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    search_parser = subparsers.add_parser("solve", help="Search for a win without a walkthrough")
    search_parser.add_argument("game", type=Path)
    search_parser.add_argument("--out", "-o", type=Path, help="Write a verified JSON walkthrough")
    search_parser.add_argument("--seed", type=int, default=1, help="RNG seed (default 1)")
    search_parser.add_argument("--max-depth", type=int, default=12, help="Command limit per path (default 12)")
    search_parser.add_argument("--max-attempts", type=int, default=3000, help="Total command limit (default 3000)")
    search_parser.add_argument("--win-text", help="Regular expression for the victory text")
    search_parser.add_argument("--max-score", type=int, help="Required final score")
    search_parser.add_argument("--commands", type=Path, help="Use only the actions in a file, one per line")
    search_parser.add_argument("--prefix", type=Path, help="Run fixed commands before novelty or fast search")
    search_parser.add_argument("--strategy", choices=("standard", "novelty", "fast"), default="standard",
                               help="Prioritize new rooms and object changes with novelty or fast. Fast requires Jericho.")
    search_parser.add_argument("--exact", action="store_true", help="Keep distinct timers, input buffers and RNG states")
    search_parser.add_argument("--track-progress", action="store_true",
                               help="Track object properties and puzzle flags with novelty or fast")
    search_parser.set_defaults(func=cmd_solve)

    replay_parser = subparsers.add_parser("replay", help="Check a text or JSON walkthrough")
    replay_parser.add_argument("game", type=Path)
    replay_parser.add_argument("walkthrough", type=Path)
    replay_parser.add_argument("--seeds", type=int, default=4, help="Seeds to try for an unseeded route (default 4)")
    replay_parser.set_defaults(func=cmd_replay)

    # explore command
    explore_parser = subparsers.add_parser(
        "explore", help="Explore a game and generate a map"
    )
    explore_parser.add_argument("game", help="Z-machine game file (.z3, .z5, etc)")
    explore_parser.add_argument(
        "-m", "--max-rooms", type=int, default=50,
        help="Maximum number of rooms to explore (default: 50)"
    )
    explore_parser.add_argument(
        "-t", "--transcript", help="Save transcript to file"
    )
    explore_parser.add_argument(
        "-j", "--json", help="Save JSON walkthrough for replay testing"
    )
    explore_parser.add_argument(
        "--thorough", action="store_true",
        help="Try all vocabulary words (slower but more thorough)"
    )
    explore_parser.add_argument(
        "--commands", action="store_true",
        help="Try verb-noun combinations in each room"
    )
    explore_parser.add_argument(
        "--ai", action="store_true",
        help="Use AI to suggest commands (uses local heuristics by default)"
    )
    explore_parser.add_argument(
        "--ai-backend", choices=["local", "anthropic", "openai"],
        default="local",
        help="AI backend to use (default: local heuristics)"
    )
    explore_parser.set_defaults(func=cmd_explore)

    # info command
    info_parser = subparsers.add_parser(
        "info", help="Show information about a game file"
    )
    info_parser.add_argument("game", help="Z-machine game file")
    info_parser.set_defaults(func=cmd_info)

    # vocab command
    vocab_parser = subparsers.add_parser(
        "vocab", help="List vocabulary words from a game"
    )
    vocab_parser.add_argument("game", help="Z-machine game file")
    vocab_parser.add_argument(
        "-s", "--sort", action="store_true", help="Sort alphabetically"
    )
    vocab_parser.set_defaults(func=cmd_vocab)

    # play command
    play_parser = subparsers.add_parser(
        "play", help="Interactive play session (for testing)"
    )
    play_parser.add_argument("game", help="Z-machine game file")
    play_parser.add_argument(
        "-d", "--debug", action="store_true", help="Enable debug output"
    )
    play_parser.set_defaults(func=cmd_play)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    try:
        return args.func(args)
    except (OSError, ValueError, re.error, ZMachineError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
