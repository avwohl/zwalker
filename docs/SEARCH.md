# Search and replay

Run the commands from the ZWalker directory. Use Python 3 and a raw Z-machine
story file. ZWalker accepts versions 1 through 5 and version 8.

## Find a solution

Run the search without a walkthrough or a network connection.

```bash
python3 -m zwalker.cli solve games/zcode/booth.z5 -o build/booth.json
python3 -m zwalker.cli replay games/zcode/booth.z5 build/booth.json
```

The first command finds `push booth` and `take booth`. ZWalker repeats the
commands in a new interpreter before ZWalker saves the result. The second command
checks the file with the recorded seed. A different story file fails the
SHA-256 check, even if the story header matches.

For a second puzzle, use a game with two objects in one command.

```bash
python3 -m zwalker.cli solve games/zcode/pick_up_the_phone_booth_and_dye.z5 -o build/dye.json
```

### Adjust the search

- Set `--max-depth` to limit the commands per path. The default is 12.
- Set `--max-attempts` to limit all search attempts. The default is 3000.
- Set `--seed` to repeat a random sequence. The default is 1.
- Use `--commands FILE` to supply possible actions, one per line.
  ZWalker can try each action at each prompt, in any order.
- Use `--exact` when a timer or a hidden flag changes the result.
  ZWalker compares full snapshots. The extra states can exhaust the search budget.
- Use `--win-text REGEX` for a game with an unusual victory message.
  The default search recognizes common victory messages.
  For `*** The End ***`, the final score report must also show a positive maximum and full points.
- Use `--max-score N` alone for a score target. Supply both options to require
  the score and the victory message on the same turn.

A failed search returns status 1. Increase the limits or change the possible
actions. A failed search cannot establish that a game has no solution.

### Search for changes in the game

Use the novelty strategy for games with several rooms, keys or containers.
The Python interpreter needs no extra packages.

```bash
python3 -m zwalker.cli solve games/zcode/booth.z5 --strategy novelty
```

The search gives priority to new rooms, new object locations, changes to
attributes and increases in score. For example, after a player finds a key,
the search tries to unlock doors. For an Inform game with blank object names,
ZWalker can identify the player by the dictionary word `yourself`.
The search can continue in the same direction when a corridor repeats a room
heading. The depth and attempt limits still apply.

Before the first command, some stories request a single key. ZWalker tries
the space bar for each request and includes each key in the saved route.
The CLI shows a space as `[space]`. The JSON record contains a literal space.

For some Inform releases, ZWalker checks global variables against the
object tree to identify the active player. The same checks can locate the
score and turn counter. Some games use the usual score slot for the object count.
Check the score against the game output before you use a score target.

Use the standard search for a game without a room or a player.
Only the standard search supports `--exact`.

### Track hidden changes

Add `--track-progress` to the novelty or fast strategy. Use the option when
the player can make progress without a change to the room or inventory.

```bash
python3 -m zwalker.cli solve games/zcode/booth.z5 --strategy novelty --track-progress
```

- The search compares input prompts, Inform object properties and selected
  global variables. The comparison can miss arrays, timers and custom flags.
- The search tries successive waits. For example, a door can open at a specific time.
- The search returns to rooms with new tools. A character with an item can
  supply the item in response to a request.
- The search retains up to three numbers from clues on each path.
  A later command can use a number on a dial or keypad.

The extra states can exhaust the attempt limit sooner. For a short game,
try both modes with the same limit.

### Continue from a partial route

Use `--prefix FILE` with novelty or fast. Supply a text file with one literal
command per line or a JSON route. A recorded digest and seed must match the
story and the search seed. The prefix counts toward both search limits.
The option `--commands` restricts only the actions after the prefix.

```bash
mkdir -p build
printf 'push booth\n' > build/first.txt
python3 -m zwalker.cli solve games/zcode/booth.z5 --strategy novelty --prefix build/first.txt -o build/continued.json
```

ZWalker repeats the full route from the start. The record gives the
prefix length and identifies the solver as `search+prefix`.

### Run the fast search

The fast strategy uses the same priorities with Jericho snapshots.
Install the optional package in a virtual environment. Use a platform
with a C compiler for the native interpreter.

```bash
python3 -m venv build/fast
build/fast/bin/python3 -m pip install --no-binary jericho -e ".[fast]"
build/fast/bin/python3 -m zwalker.cli solve games/zcode/booth.z5 --strategy fast
```

The native interpreter runs in a separate process with a 90-second limit.
ZWalker repeats a candidate in a new Python interpreter with the same seed.
A crash, timeout or failed replay cannot produce a verified record.
Use the [archive test cases](CORPUS.md#repeat-the-search-without-guides) to
measure the search on larger games.

## Why the dictionary helps

The dictionary contains words. The parser decides which words form a command
in the current room. A command can require a specific object, tool or order.
Even 100 choices per turn give 100 million possible sequences in four turns.
A blocked move can advance the clock. A puzzle can change a flag without a
visible change to the room.

ZWalker tries an unknown word on a copy of the initial state. The interpreter
records dictionary addresses in executed equality tests. For small games,
the tests often identify the verbs in the parser. For larger games, ZWalker
also uses the object tree, inventory, room text and common command patterns.

For common Inform games, ZWalker reads two versions of the grammar table.
The table gives the order of objects and prepositions. For example, the
grammar for `unlock` can require a visible door and a key in the inventory.
The name property can supply words absent from the printed object name.
Custom parser routines and free text still require guesses.

ZWalker tries up to 16 commands at a prompt before the search can continue
from a new state. Every fourth group uses an older state if work remains.
The first win can use more commands than the shortest solution.
For example, the search solved the dye puzzle in 195 attempts at seed 1.
ZWalker used `take bucket`, `pour bucket over booth`, `drop bucket`, `take booth`.

ZWalker uses breadth-first search with `--exact` or a command file.
ZWalker also uses breadth-first search for games with no known grammar.

By default, ZWalker combines similar states to limit the search.
For large games, the comparison uses the prompt,
room, score and object records. Timers and some puzzle flags can differ.
Even an exact comparison cannot supply a missing verb or infer a puzzle goal.
Long games such as Zork I still need a known route for reliable tests.

## Replay a known route

```bash
python3 -m zwalker.cli replay games/zcode/zork1.z3 solutions/zork1_verified.json
python3 -m zwalker.cli replay games/zcode/zork1.z3 walkthroughs/zork1_verified_350.txt --seeds 4
```

A text file contains one command per line. ZWalker skips blank lines and
comments. ZWalker replaces some words in old routes. Search
records use the exact commands. For text files, ZWalker tries seeds from 1
through the specified limit. JSON records specify one seed.

Use route directives to define the win test. The following example requires
a score of 100 and the victory message.

```text
#% MAX_SCORE: 100
#% WIN_TEXT: \*{3}\s*You have won\s*\*{3}
move booth
take booth
```

Use `#% WIN_TEXT_SUFFICIENT: 1` with a victory message for games with an
unreliable score. A player can reach the maximum score before the last turn. For example,
`move booth` scores 100, but the victory message follows `take booth`.
A detected death or an interpreter error invalidates the attempt.

## Test a published story and a source build

Put Zorkie in `../zorkie` or set `ZORKIE` to the compiler directory.
Run a small test without historical source files.

```bash
python3 -m pytest -q
python3 scripts/verify_corpus.py --run-pub --run-src cloak
```

For Zork I, get the source revision from the Zorkie submodule.

```bash
git -C ../zorkie submodule update --init -- tests/test-games/infocom-zil/zork1
python3 scripts/verify_corpus.py --run-pub --run-src --out-dir build/verified zork1
```

For the full suite, get the historical sources in the Zorkie checkout.
Run the registered routes with three worker processes.

```bash
git -C ../zorkie submodule update --init --jobs 4 -- tests/test-games/infocom-zil
python3 scripts/verify_corpus.py --run-pub --run-src --jobs 3 --out-dir build/verified
```

The verifier writes one JSON file per successful build. The file name includes
the game, `pub` or `src`, and the first 12 digits of the SHA-256 digest.
The JSON record includes the full digest. The compiler uses temporary files.
To keep compiled stories, run the compiler test with `--keep`.

```bash
python3 scripts/test_zorkie_game.py --keep cloak
```

Use `--src-dir DIR` with `--run-src` to reuse builds such as `DIR/cloak.z3`.
Use a directory of known compiler outputs. A prebuilt test skips compilation.
The version byte alone cannot identify the source revision.

### Add a route

1. Test the route on the intended story file.
2. For a published game, use `walkthroughs/NAME_verified_SCORE.txt` or
   `walkthroughs/NAME_verified_win.txt`. See `scripts/build_manifest.py` for aliases.
3. For a source build, register the source and route in `scripts/test_zorkie_game.py`.
4. Run `python3 scripts/build_manifest.py`. Review the story paths and digests.
5. Run the verifier for each applicable build. Keep separate records even when
   both builds accept the same commands.
6. For a published story, use the replay script to save the record under `solutions/`.
   Use the story name with the suffix `_verified.json`.

```bash
python3 scripts/replay_solve.py games/zcode/booth.z5 walkthroughs/booth_verified_100.txt --out solutions/booth_verified.json
```

## Core results on 2026-12-22

See [Archive tests](CORPUS.md) for the additional games, ZIP files and Blorb files.

- The offline search found seven wins without a route. The games were
  Microquest, MazeKey, Reactor, two builds of Cloak of Darkness and both
  Phone Booth games. The two Phone Booth games also passed in `dfrotz`.
- Replay passed for [52 published stories](VERIFIED_SOLVES.md) and 31
  source builds. All 83 JSON records reproduced the score changes and turn counts.
  These results cover registered routes. Other stories remain unverified.
- Of 28 games with both builds, five used different command sequences.
  Both V3 routes for Zork I now reach the Stone Barrow finale at 350/350.
  The published story took 438 commands. The source build took 409 commands.
  Both runs used seed 3. All three Zork games require the final text and score.
- Direct replay exposed extra commands in A Mind Forever Voyaging and
  The Lurking Horror. The old exploration code reversed some blocked moves.
  Both builds accept the corrected routes with no rollback.
- The manifest skips `beyond.z5` and `the_nine_dancers.z5`. Both files start
  with a ZIP header instead of a raw Z-machine version byte.
