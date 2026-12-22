# ZWalker

## Shared rules for Codex

Read `../awohl-ai/AGENTS.md` and the cross-project rules in
`../awohl-ai/CLAUDE.md` when available. The shared repository still uses the
old names for some paths. Use `../ai-skills` for the skills.

- Keep the configured Git author and committer. For each new commit with
  Codex contributions, add the following trailer once after a blank line.

  ```text
  Co-authored-by: Codex <267193182+codex@users.noreply.github.com>
  ```

- Use plain lists or tabs in terminal output. Avoid frames and terminal
  tables. Repeat the noun for a thing. Avoid standalone pronouns for things.
- Keep the README at 150 lines or fewer. Move detail to `docs/` and link
  from the README. Preserve useful content and update links.
- See `../ai-skills/README.md` for the skill list. Read
  `../ai-skills/skills/simplified-technical-english.md` before edits to
  documentation or CLI help. Apply the tiers for each text type.
  Run `python3 ../ai-skills/tools/ste_check.py --tier B FILE` for descriptions.
  Use tier A for procedures. Review false positives for rules 2.1 and 3.5.
- Use only necessary minimum versions for dependencies. Avoid exact versions
  and upper limits for tools, runners and base images. Use major version tags
  for GitHub Actions. Preserve generated lock files and submodule revisions.
- Use explicit absolute paths for removal. Avoid recursive globs, shell
  substitutions and removal of the current directory or a parent.
- Use `python3` and `python3 -m pip`. Use a virtual environment for local
  dependencies. Build and run the relevant tests before you report success.
  State the scope, failures, skipped tests and remaining work.

## ZWalker work

- Read `docs/SEARCH.md` for the search, replay and compiler checks.
  Earlier notes in `WIP.md` and `../awohl-ai/memory/home-src-zwalker/`
  describe previous experiments. Verify results against the current code.
- Keep published stories and Zorkie builds separate. Use the exact story
  digest, seed, commands and win test. Test both builds before you share a route.
  A room count, an arbitrary end banner or a crash cannot establish a win.
- Use `zwalker.replay` for deterministic commands. A blocked move can
  advance the clock. Keep exploration heuristics out of replay.
- Run `python3 -m pytest -q` and `python3 -m pip wheel --no-deps -w build/wheels .`.
  Use `python3 scripts/verify_corpus.py --run-pub --run-src cloak` for a
  paired test with Zorkie. Rebuild the manifest after changes
  to story files or route registration. Review any change in story identity.
