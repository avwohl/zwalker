# Archive tests

## Results on 2026-12-22

ZWalker verified wins on **247 distinct builds**. The [core suite](SEARCH.md)
covers 52 published builds and 31 builds from Zorkie. The archive tests add
164 wins. Three other endings do not count as wins.

- A fixed set of commands in `dfrotz` found five wins.
- The search with Inform grammar found 15 more wins without a guide.
- The novelty search found 42 more wins without a guide.
- The next search found 20 more wins without a guide.
- The search completed one partial route for Locked Door IV.
- Guides supplied 44 routes.
- Another 37 releases accepted existing routes or variants of those routes.
  For example, [Zork III release 17](../walkthroughs/ifarchive/zork3-r17.txt)
  needed one fewer wait before the sword fight. The original commands reached
  7 points. Only the revised route reached the Treasury at seed 1.

Each build has a different SHA-256 digest of the Z-machine story bytes.
Different releases of a game can have different puzzles. Copies in ZIP files
or Blorb files count once when the story bytes match.

- The original game directory contained 148 builds and six known test programs.
  The downloads and the historical binaries added 2,361 builds.
  The 2,509 builds include demos. The 31 local Zorkie builds form a separate set.
- The [IFDB export](https://ifarchive.org/indexes/if-archive/info/ifdb/)
  for December 1 lists 2,019 entries with Z-code or Z-code Blorb links.
  The [story identifiers](https://babel.ifarchive.org/) added 83 entries
  without those links. Of the 2,102 entries, 1,887 matched a download path
  or a story identifier. Of the matches, 171 had a verified win.
  A single build can match several listings. For example, the catalog can
  list a translation under both the original title and the translated title.
  The [IF Archive](https://ifarchive.org/indexes/if-archive/games/zcode/)
  also contains releases outside the IFDB list.
- ZWalker sent `look` and `inventory` to each supported story when possible.
  A total of 2,441 builds returned to a prompt. Four stopped during the test.
  Another 26 had errors. ZWalker skips 37 V6 builds and one V7 build.
- The separate `dfrotz` test used a fixed command list on all 2,509 builds.
  The interpreter exited normally for 2,482 builds and returned errors for four.
  The interpreter crashed on 23 V6 builds. The test used the story bytes
  without the pictures and sounds from Blorb files.

The first search reached the limit of six attempts on 2,445 builds.
The next search tried up to three command sequences on 2,340 builds without
a verified route. The search found 15 wins and reached the limit on 2,068 builds.
The grammar reader skipped 244 builds. Two stories printed a victory message
before play. Four tests exceeded the time limit and seven had interpreter errors.

A story can lack a victory condition. A victory can give less than full points.
For example, The House reported a win with 20 points out of 100.
Only a replay with the expected story digest, seed and victory text or score
can confirm a win. A prompt or a normal exit cannot confirm a win.

## Repeat the tests

Run the commands from the ZWalker directory. For a quick test with the local
cache, run two routes.

```bash
python3 scripts/verify_ifarchive_wins.py camping 9Dancers
python3 scripts/verify_ifarchive_wins.py zork3-r17-840727 gourmet-gaffe-r1-120624
```

For a new cache, get the archive files and guides. The cache used 1.7 GB in
`games/ifarchive/`. Git ignores the cache. The second command tries direct
HTTPS downloads from selected hosts in the IFDB export.

```bash
python3 scripts/archive_corpus.py --fetch --guides
python3 scripts/fetch_ifdb_stories.py
```

Use the [core test instructions](SEARCH.md) to get the historical sources.
Run the prompt test and a short search. Remove `--resume` to repeat previous
checks. Run the second command only when `dfrotz` is on the search path.

```bash
python3 scripts/archive_corpus.py --check --attempts 6 --seconds 120 --resume --jobs 3
python3 scripts/archive_corpus.py --dfrotz --confirm
```

Run the [registered routes](../walkthroughs/ifarchive/verified.json).
Run the last command to update the reports without further downloads.

```bash
python3 scripts/verify_ifarchive_wins.py --jobs 3
python3 scripts/verify_corpus.py --run-pub --run-src --jobs 3 --out-dir build/verified
python3 scripts/archive_corpus.py
```

To search the remaining builds, put `dfrotz` on the search path.
Run the following command. Add `--limit 100` to start with the 100 smallest files.

```bash
python3 scripts/search_archive.py --jobs 3 --rounds 3
```

The search tries commands from the grammar and object names. After a victory
message, the search removes unnecessary commands and repeats the route in
ZWalker. Review the records in `build/archive/discovery/` before registration.
Check for jokes and debug commands. For an accepted route, add the digest
and commands to the registry. Run the archive verifier and update the reports.

## Repeat the search without guides

The first two runs of the novelty search selected 928 distinct V5 and V8 builds.
Each build had a small object table and the English verb `take`. The runs found 37 wins.
The second run included retries after a fix for blank object names.
Three native processes crashed and one exceeded the time limit.
A deeper search on 113 of the remaining games found five more wins.

ZWalker and `dfrotz` confirmed all 42 routes. Eleven routes used more than
seven commands. The longest route used 15 commands in Pryde and the Pink
Flamingo. The 42 cases measure repeatability on known successes.
The sample cannot predict the success rate on new games.

Install the [fast strategy](SEARCH.md#run-the-fast-search) and prepare the archive cache.
Run the search on the [list of names and digests](../tests/novelty_cases.json).
The list contains no commands. The command returns status 1 if any case fails.

```bash
build/fast/bin/python3 scripts/search_archive.py --strategy fast --jobs 3 --confirm-dfrotz \
  --cases tests/novelty_cases.json --max-depth 32 --max-attempts 12000 \
  --out-dir build/archive/benchmark
```

### Repeat the tests for hidden changes

During development, 1,198 search runs covered 1,059 distinct builds.
The searches found 17 wins. Three native processes
crashed and one exceeded the time limit. Separate tests added wins for
Locked Door, Locked Door II and Locked Door III.

The [20 cases](../tests/progress_cases.json) include two releases of Elephants
and the Afterlife. ZWalker and `dfrotz` confirmed all 20 routes.
The first successful path in Bored Ladders used 18 commands.

```bash
build/fast/bin/python3 scripts/search_archive.py --strategy fast --jobs 2 \
  --track-progress --confirm-dfrotz --cases tests/progress_cases.json \
  --max-depth 36 --max-attempts 15000 --out-dir build/archive/progress
```

The option `--confirm-dfrotz` checks the opening and the complete route in
`dfrotz`. The script saves a new route only after both interpreters confirm
the win. A timeout or crash counts as a failure.

At 2,500 attempts and 36 commands per path, the fast search solved three
of the 20 cases. The same search with `--track-progress` solved 17.
The sample contains known successes. Some games fare better without the
extra checks. For example, Guss's Death required more than 10,000 attempts
with the option.

For the comparison, repeat the command twice with `--max-attempts 2500`.
Omit `--track-progress` on the first run. Use a different output directory
for each run. Both commands return status 1 because some cases remain unsolved.

### Repeat the assisted search

The [Locked Door IV route](../walkthroughs/ifarchive/locked-door-iv-safety-in-numbers.txt)
has 36 commands. The first 27 commands supply a path to the office.
The search uses a number from the paper and finds the last nine commands.
Both interpreters confirmed six points out of six. The report lists the
assisted search separately.

```bash
head -n 27 walkthroughs/ifarchive/locked-door-iv-safety-in-numbers.txt > build/office.txt
build/fast/bin/python3 -m zwalker.cli solve games/ifarchive/stories/cfee3ace6d85*.z8 \
  --strategy fast --track-progress --prefix build/office.txt --max-depth 43 \
  --max-attempts 5500 -o build/office.json
```

### Search other games

To search games without recorded wins, omit `--cases`. Use a separate output
directory. For example, restrict the search to 20 SpeedIF builds.

```bash
build/fast/bin/python3 scripts/search_archive.py --strategy fast --match SpeedIF \
  --limit 20 --max-depth 32 --max-attempts 12000 --out-dir build/archive/speedif
```

## Read the reports

- `build/archive/wins.csv` lists all verified builds, including Zorkie.
  Each row gives the command count, seed, story digest and replay file.
- `build/archive/benchmark/results.csv` gives attempts, distinct states and
  commands for each search case.
- `build/archive/progress/results.csv` gives the same data for the extra cases.
- `build/archive/ifdb.csv` lists the IFDB entries with Z-code links,
  Z-code identifiers or an identifier from a local story file.
  Filter on zero in `matched_builds` to find entries without a match.
- `build/archive/coverage.csv` lists each build and all file names.
  Exclude `test` in the `smoke` column. A blank `verified_route` means
  that the build has no recorded win. See `build/verified/` for the records
  from Zorkie.
- `games/ifarchive/download_errors.json` lists archive download failures.
  `ifdb-downloads.json` in the same directory gives the result for each
  external link. `skipped.json` lists files without a readable story.
