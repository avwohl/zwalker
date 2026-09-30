# Usage and Use Cases

Back to the [README](../README.md).

## Quick Start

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

### Python API

```python
from zwalker.zmachine import ZMachine
from zwalker.walker import GameWalker
from zwalker.ai_assist import AIAssistant

# Load and explore a game
game_data = open('game.z5', 'rb').read()
walker = GameWalker(game_data)

# Start game
output = walker.start()
print(output)

# Explore with AI
ai = AIAssistant(backend='anthropic')
results = walker.explore_with_ai(ai, max_commands=20)

# Save walkthrough
walkthrough = walker.get_walkthrough_json()
```

### Generate Walkthroughs for Testing

```bash
# Solve a game (iterations fixed at 50; add --real-ai for LLM assistance)
python scripts/solve_game.py game.z5 --real-ai

# Compare interpreter output against a recorded solution
python scripts/compare_outputs.py solutions/lostpig_solution.json
```

## Use Cases

### 1. Compiler Testing (Primary Use Case)

ZWalker was built to provide regression testing for the [z2js](https://github.com/avwohl/z2js) compiler (ZIL/ZILF to JavaScript).

**The Problem**: z2js was released with bugs that upset users due to lack of testing.

**The Solution**: ZWalker generates comprehensive test walkthroughs that can be:
- Generated from a known-good .z compile
- Replayed on new compiles to detect regressions
- Used to compare output between interpreters

```bash
# Generate JS test scripts from recorded solutions (smart tests handle random events)
python scripts/generate_all_smart_tests.py

# Run the z2js regression suite
./scripts/run_smart_tests.sh
```

See [docs/TEST_GENERATION.md](TEST_GENERATION.md) for the full pipeline.

### 2. Game Analysis

Automatically map and analyze IF games:

```bash
zwalker explore game.z5 --thorough --commands
```

### 3. Automated QA

Generate test coverage for your IF game:

```bash
python scripts/solve_game.py your_game.z5 --real-ai
```
