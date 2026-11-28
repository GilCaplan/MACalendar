# MACalendar — Antigravity Agent Rules

> **This project uses Claude Code as the primary orchestrator.**
> Antigravity (this agent) is a sub-agent invoked by Claude Code to carry out
> tasks. Treat every instruction that arrives in this conversation as coming
> from that orchestrator and follow it, subject to all the rules below.

## Read CLAUDE.md first

All workflow rules, architecture context, naming conventions, testing
requirements, and project-specific constraints live in **`CLAUDE.md`** at the
repo root. That file is the single rulebook — read it in full at the start of
every session before touching anything.

This file exists only to:

1. Tell Antigravity how it fits into the multi-agent setup.
2. Add any Antigravity-specific overrides (there are none today — if one
   becomes necessary, add it here with a date and a reason).

## Multi-agent setup

```
Claude Code (orchestrator, primary agent)
    └── Antigravity (sub-agent, task executor)
```

- Claude Code sends task descriptions into this conversation.
- Antigravity carries them out and reports results back.
- **Neither agent re-designs; neither agent touches a DEVQA-locked surface
  without an explicit instruction from Gil.** When in doubt, stop and ask.

## Quick-reference: things that are easy to get wrong

These are the most dangerous pitfalls from `CLAUDE.md` — keep them in mind
even before you finish reading that file:

- **Always use the project venv:** `./.venv/bin/python -m pytest`, never bare
  `python`.
- **Never add parsing or execution to `pipeline.py` or `server.py`.** The
  engine is `assistant/engine/`.
- **Stage I/O contracts are frozen** (`tests/unit/test_engine_contracts.py`).
  Fix inside the stage module, never reshape `EngineState`.
- **Personal data lives in `~/.assistant_tools/`**, not in the repo. Never
  write junk into vocab, memory, or feedback files.
- **Check `DEVQA.md` before changing any shipped surface.** A ruling there
  locks a design decision; a complaint is not permission to redesign.
- **Read `DOCUMENTATION/TASKS.md`** before picking up work. Move a row,
  don't start a parallel list.
- **`explorer.html` panels must stay in sync** with stage internals — update
  the SVG, ordered list, and `aria-label` in the same change as any stage
  behaviour change.
- **Environment overrides are required** for any script that drives the
  engine: `MACALENDAR_DB`, `MACALENDAR_MEMORY_DB`, `MACALENDAR_VOCAB`,
  `MACALENDAR_CATEGORIES`, and the others listed in `CLAUDE.md §Personal data`.
- **`MACALENDAR_LLM_PRIORITY=background`** in any script that calls the
  engine programmatically.
- **Never commit to `main` directly.** Branch, then merge between cycles.

## Status

Ready and standing by for tasks from Claude Code.
