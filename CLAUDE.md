# Glade: rules for anyone working on this repo (humans and agents)

Glade is a peer-to-peer chat that works over several networks. Read `docs/06-plan.md` for where we are, and `docs/01` to `docs/05` for the design.

## Branch and commits
- Work on the branch you were given. Never touch `main`, push, amend or force-push unless asked.
- Commit every time a part works, so each step is rollback-safe. Message format:

```
<Summary: one short line, imperative, about 50 characters>

<Description: 1 to 3 short lines, only what is not obvious from the diff>

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
```

- Keep both short. Summary example: `Fix hop overflow at 255`. No file lists, no test counts, no play-by-play. Longer detail belongs in the docs, not the commit.

- Stage only the files for the part. Tests must pass before each commit.

## Tests
- **Before every check-in run `scripts/check.sh`** (the commit suite): about 6 seconds, no real RNS, no network, exits non-zero on failure. `scripts/check.sh --all` also runs the slow and live tests (about 40 seconds). `scripts/install-hooks.sh` installs a git `pre-commit` hook that runs it (the user decides whether to install it; do not install it yourself).
- Mark a slow or live test with `@slow` (from `tests/__init__.py`): it stays out of the commit suite and runs only with `--all`.
- Run one module: `.venv/bin/python -m unittest tests.test_forager` (unittest, not pytest). The whole suite in one process: `.venv/bin/python -m unittest discover -s tests -t .`.
- Tests never touch the real data folder. Use `GLADE_HOME` with a temporary directory (`tests/__init__.py` does it and checks it).

## Before adding a feature: model it in TLA+
Features that change message state, delivery, dedup, retry, relaying or the crypto flow get a TLA+ model first. Pure UI or docs changes can skip it.

1. Write `specs/<feature>.tla` and `specs/<feature>.cfg`: the states, the actions, and the properties that must always hold (for example "a message is shown at most once", "a SENT message never goes back to PENDING").
2. Run TLC on it and fix the model or the design until the properties hold. Keep the TLC output summary in the commit description.
3. Implement the feature, and make the code and the tests follow the model. Add a test for each property that can be checked in code.
4. Commit the spec together with the feature.

Cost: write the model with a delegated agent on **Claude Sonnet 5.5 at low effort** (`delegate_task` with `target.model = claude-sonnet-5-5` and `target.options = {effort: "low"}`). If that is not available, use the cheapest model that still reasons well. A single session cannot change its own model, so launch a delegate for this step.

TLC needs Java (installed) and `tla2tools.jar` (not installed yet; download it from the TLA+ releases into `tools/`, which is not committed).

## Safety
- Never commit identity keys or `contacts.json`.
- Never use the signing key directly for another purpose. Derive subkeys with a label.
- Internet mode is opt-in and off by default.
