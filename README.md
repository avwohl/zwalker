# ZWalker - Automated Z-Machine Walkthrough Generator

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

**ZWalker** is an automated walkthrough generator for Z-machine interactive fiction games. ZWalker can search small games offline and replay known solutions with a fixed random seed.
Use the results to test interpreters and the [Zorkie](https://github.com/avwohl/zorkie) and [z2js](https://github.com/avwohl/z2js) compilers.

The core suite checks 52 published stories and 31 source builds.
The [expanded collection](docs/CORPUS.md) adds 143 wins for **226 verified builds**.
See [Search and replay](docs/SEARCH.md) for examples, limits and test results.

## Installation

Install ZWalker from source.

```bash
git clone https://github.com/avwohl/zwalker.git
cd zwalker
python3 -m pip install -e .

# with AI backends (anthropic, openai)
python3 -m pip install -e ".[ai]"
```

## Quick Start

### Find and replay a solution

```bash
zwalker solve games/zcode/booth.z5 -o build/booth.json
zwalker replay games/zcode/booth.z5 build/booth.json
zwalker solve games/zcode/booth.z5 --strategy novelty
```

### Basic Game Exploration

```bash
# Explore a game and generate a map
zwalker explore game.z5 --max-rooms 50 --json walkthrough.json

# Use AI assistance (requires ANTHROPIC_API_KEY)
zwalker explore game.z5 --ai --ai-backend anthropic --max-rooms 100

# Interactive play mode
zwalker play game.z5
```

### Verify a Walkthrough

```bash
python3 scripts/replay_solve.py games/zcode/zork1.z3 walkthroughs/zork1_verified_350.txt --seeds 4
```

More examples (Python API, test generation, use cases) are in [docs/USAGE.md](https://github.com/avwohl/zwalker/blob/main/docs/USAGE.md).

## Documentation

**[→ View Full Documentation & Game Index](https://avwohl.github.io/zwalker/)**

- [Verified Solves & AI Walkthroughs](https://avwohl.github.io/zwalker/WALKTHROUGHS.html)
- [100+ Game Sources with Download URLs](https://avwohl.github.io/zwalker/GAME_SOURCES.html)
- [Test Suite Results](https://avwohl.github.io/zwalker/#testing)
- [VERIFIED_SOLVES.md](https://github.com/avwohl/zwalker/blob/main/docs/VERIFIED_SOLVES.md) - table of the 52 published results and replay commands
- [USAGE.md](https://github.com/avwohl/zwalker/blob/main/docs/USAGE.md) - Python API, walkthrough generation, use cases
- [ARCHITECTURE.md](https://github.com/avwohl/zwalker/blob/main/docs/ARCHITECTURE.md) - source tree and key scripts
- [PROJECT_STATUS.md](https://github.com/avwohl/zwalker/blob/main/docs/PROJECT_STATUS.md) - features, limits and contributions
- [CHANGELOG.md](https://github.com/avwohl/zwalker/blob/main/docs/CHANGELOG.md) - Z-machine bug fixes
- [ZORKIE_TESTING.md](https://github.com/avwohl/zwalker/blob/main/docs/ZORKIE_TESTING.md) - historical tests of the [Zorkie](https://github.com/avwohl/zorkie) compiler and differences between game versions
- [TEST_GENERATION.md](https://github.com/avwohl/zwalker/blob/main/docs/TEST_GENERATION.md) - z2js test pipeline
- [ADVANCED_SOLVER.md](https://github.com/avwohl/zwalker/blob/main/docs/ADVANCED_SOLVER.md) - strategic solver design (Dec 2025)
- [PROJECT_NOTES.md](https://github.com/avwohl/zwalker/blob/main/docs/PROJECT_NOTES.md) - project overview and approach
- [docs/archive/](https://github.com/avwohl/zwalker/blob/main/docs/archive/) - historical status and progress reports

## License

GPL v3 License - see [LICENSE](https://github.com/avwohl/zwalker/blob/main/LICENSE) file.

## Credits

- **Z-Machine Spec**: Based on the [Z-Machine Standards Document](https://www.inform-fiction.org/zmachine/standards/)
- **CZECH Test Suite**: Compliance tests by Amir Karger
- **AI Assistance**: Powered by Anthropic Claude and OpenAI

## Links

- **Source**: https://github.com/avwohl/zwalker
- **Issues**: https://github.com/avwohl/zwalker/issues
- **z2js Compiler**: https://github.com/avwohl/z2js
- **IF Archive**: https://www.ifarchive.org/
- **IFDB**: https://ifdb.org/

ZWalker is alpha software. Use ZWalker for tests and exploration. Bug reports and contributions are welcome.
