# Project Status

Back to the [README](../README.md).

**Version**: 0.1.0 (Alpha)

See [Search and replay](SEARCH.md) for the latest test results.

**What Works**
- ✅ Z-machine interpreter (1,604/1,604 CZECH tests across v3/v4/v5/v8)
- ✅ Verified complete solves: Zork I 350/350, Zork II 400/400, Zork III 7/7,
  Enchanter 400/400, Sorcerer 400/400, Spellbreaker 600/600,
  Planetfall 80/80, Wishbringer 100/100, Stationfall 80/80
  (deterministic replay)
- ✅ Replay/verification harness (`scripts/replay_solve.py`)
- ✅ Agentic solver with navigation, world model, and backtracking
- ✅ Walkthrough generation and z2js test-script generation
- ✅ Output comparison tools

**Current Limitations**:
- Most games beyond the 52 published results have exploration coverage only, not verified wins
- Menu-based IF and Y/N prompts need special handling
- Complex opening puzzles can stall the AI solvers

See [TODO.md](../TODO.md) for current status and [docs/CHANGELOG.md](CHANGELOG.md) for
interpreter fixes. Historical reports live in [docs/archive/](archive/).

## Contributing

Contributions welcome! Areas needing improvement:

1. **More Verified Solves**: extend the adaptive-recorder treatment to other games
2. **Menu Detection**: better handling of menu-based IF and Y/N prompts
3. **Puzzle Solving**: improved AI strategies for complex puzzles
4. **More Games**: test coverage for additional IF games

## Acknowledgments

Built to prevent "pissing off users" by providing comprehensive testing for the z2js compiler. Thanks to the Interactive Fiction community for their feedback and patience.

---

**Note**: This is alpha software under active development. Use for testing and exploration. Bug reports and contributions welcome!

## Features

- 🎮 **Z-Machine Interpreter**: 100% CZECH compliance — 1,604/1,604 tests passing
  across versions 3, 4, 5, and 8 (v3: 368, v4: 386, v5: 425, v8: 425)
  - Plays Z-machine versions 1–5 and 8 (v6/v7 screen model not supported); CZECH-verified on 3, 4, 5, 8
  - Accurate opcode implementation, full state save/restore

- ✅ **Deterministic Replay Verification**: `scripts/replay_solve.py` replays a walkthrough
  with a pinned RNG seed and searches seeds until random events (combat, thief, wizard)
  line up — making "did we really win?" a reproducible yes/no

- 🤖 **AI-Assisted Solving**: multiple solver generations
  - Agentic solver (`zwalker/agentic_solver.py`): perceive→decide→act→verify loop with
    BFS navigation, world model, and checkpoint backtracking; runs free with a local
    decider or with Claude via API
  - Strategic LLM solver (`zwalker/advanced_solver.py`) and assist layer (`zwalker/ai_assist.py`)
  - Persistent cross-run knowledge base (`zwalker/knowledge.py`)

- 🧪 **Compiler Testing**: validate z2js and other compilers
  - Convert solutions into Node.js replay test scripts (155 tracked, including 73 "smart"
    tests that tolerate random events)
  - Compare outputs between interpreters, detect regressions automatically

- 📊 **Game Exploration**: automated mapping and analysis
  - Room discovery and mapping, object detection and tracking
  - Command success/failure analysis
