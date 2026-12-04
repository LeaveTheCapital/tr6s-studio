# Running TR-6S Studio

TR-6S Studio is a separate editor project. It is not part of live-performance preparation. Prioritize its own roadmap when deciding what to do next here.

Run from the repository root. Use `env PYTHONPATH=src python3 -m tr6s.cli <command>` for every TR-6S CLI invocation so Codex can match the approval prefix.

For panel captures, take a stopped baseline and capture one parameter change at a time. When the user confirms they restored the original panel setting, proceed to the next parameter. Compare a restore dump when the panel value is uncertain or the capture shows unexpected changes.

Run the offline suite with `PYTHONPATH=src .venv/bin/python -m pytest tests --ignore=tests/hardware`. To set up the test environment once, run `python3 -m venv .venv` and `.venv/bin/python -m pip install -e '.[dev]'`.

This repo ports `ideaCompany/tr8s-studio` to the TR-6S, with Codex taking over the assistant role that Claude fills upstream. Use [next-plan.md](next-plan.md) for the Studio roadmap and verified TR-6S parameter locations.

For Roland's manual, parameter guide, and MIDI chart, start with the [shared TR-6S reference](../tda/docs/reference/roland-tr6s/README.md) in the sibling `tda` checkout. Use [the protocol notes](docs/PROTOCOL.md) for hardware captures.

For Hermes Kanban card operations and the `hermes-week` activity command, follow the user-level [Hermes Kanban workflow skill](/home/hellohenry/.codex/skills/hermes-kanban-workflow/SKILL.md).
