# Running TR-6S Studio

Run from the repository root. Use `PYTHONPATH=src python3 -m tr6s.cli <command>` for the CLI.

Run the offline suite with `PYTHONPATH=src .venv/bin/python -m pytest tests --ignore=tests/hardware`. To set up the test environment once, run `python3 -m venv .venv` and `.venv/bin/python -m pip install -e '.[dev]'`.

This repo ports `ideaCompany/tr8s-studio` to the TR-6S, with Codex taking over the assistant role that Claude fills upstream. Use [next-plan.md](next-plan.md) for the Studio roadmap and verified TR-6S parameter locations.
