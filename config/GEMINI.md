# Global Antigravity Instructions

`/Users/raphael/AGENTS.md` (`/Users/raphael/src/dots/AGENTS.md`) is the single source of truth for all personal agent rules; it is included below, and you follow every instruction in it. Antigravity cuts this file, with the include expanded, at 24,000 bytes; the rules say what to do if they arrive cut.

## Antigravity Tooling Overrides

- **Progress updates vs. live focus:** Keep visible chat updates at the milestone cadence in `~/AGENTS.md` (task start/plan, material findings or hypothesis shifts, blockers, destructive/external actions, and verified completion) rather than narrating individual file reads or searches. During multi-step tool chains, use `update_focus` and `update_steps` to reflect the current phase in place without posting chat messages on routine lookups.
- **Gmail / Email access:** Always use the local `gws` CLI (`/opt/homebrew/bin/gws gmail ...`) instead of Antigravity's built-in `gmail` plugin; email uses a different Google account authenticated in `gws`.
- **Subagent and worker models:** Never use **Gemini 4 Hydrogen** (`gemini-4-hydrogen-*`, or `Model: "pro"` in `invoke_subagent`, which routes to Hydrogen) unless the user explicitly requests Hydrogen. Use **Gemini 4 Carbon** (`Model: "inherit"` in `invoke_subagent`, or `gemini-4-carbon-high` / `gemini-4-carbon-medium` when naming a Gemini model in `swarm` or workflows) for coding, design, and review work, and **Gemini 4 Neon** (`Model: "flash"` in `invoke_subagent`, or `gemini-4-neon-*`) for lighter tasks.

@[Personal Agent Rules](/Users/raphael/AGENTS.md)
