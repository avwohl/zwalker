# Architecture

Back to the [README](../README.md).

```
zwalker/
├── zmachine.py        # Z-machine interpreter (1,604/1,604 CZECH tests)
├── walker.py          # Game exploration engine
├── agentic_solver.py  # Agentic solver: perceive→act→verify + navigation + backtracking
├── advanced_solver.py # Strategic LLM solver (multi-turn planning)
├── ai_assist.py       # AI integration (Claude, GPT, local)
├── knowledge.py       # Persistent cross-run knowledge base
└── cli.py             # Command-line interface

scripts/               # (selection)
├── replay_solve.py       # Deterministic seed-search walkthrough verifier
├── solve_zork3_adaptive.py # Adaptive recorder that produced the Zork III solve
├── solve_enchanter_adaptive.py # Adaptive recorder for the Enchanter solve
├── solve_sorcerer_adaptive.py # Adaptive recorder for the Sorcerer solve
├── solve_spellbreaker_adaptive.py # Adaptive recorder for the Spellbreaker solve
├── solve_planetfall_adaptive.py # Adaptive recorder for the Planetfall solve
├── solve_wishbringer_adaptive.py # Adaptive recorder for the Wishbringer solve
├── solve_stationfall_adaptive.py # Adaptive recorder for the Stationfall solve
├── debug_replay.py       # Transcript-printing replayer for walkthrough debugging
├── solve_game.py         # Single game AI solver
├── generate_all_smart_tests.py  # z2js test generation (random-event tolerant)
├── compare_outputs.py    # Output comparison tool
└── generate_docs_pages.py # Regenerates docs/WALKTHROUGHS.html from repo data

docs/                # Documentation + GitHub Pages site
solutions/           # Solution JSONs (50 verified solves + exploration runs)
walkthroughs/        # Human + verified walkthroughs (text + JSON command lists)
games/zcode/         # Game corpus (155 story files)
games/results/       # Exploration walkthrough dumps (43 games)
tests/               # Interpreter regression tests
```
