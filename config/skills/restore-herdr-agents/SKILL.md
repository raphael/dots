---
name: restore-herdr-agents
description: Resume coding-agent sessions (Claude Code, Codex, Cursor, Antigravity) in the herdr panes they ran in after herdr lost its terminals (a crash, a dead battery, a forced reboot, a lost terminal holder), then tell them to rejoin Chorus. Also sets up the snapshot job that records which session runs where. Load when herdr panes came back as plain shells, agent terminals ended without exiting, or someone asks to restore their agents.
---

# Restore herdr agent sessions

After a loss, herdr-core reopens each kept pane in its tab as a login shell in its last directory, so the layout survives but the agent in it is gone. Background terminals (started with `hc run` without `--keep`) end without an exit code. `~/.local/state/herdr-core/default/core.log` records the loss as `live terminals lost=N`.

`herdr_agents.py`, in this skill's folder, resumes each lost session in its own pane. It starts each lost background terminal again under its old name. It never creates panes or tabs: herdr keeps those, and a terminal that no longer exists was closed on purpose.

It works from snapshots. A LaunchAgent records, every two minutes, each terminal's process and the session its agent holds open. To restore, the script finds each pane whose shell changed since an agent was last seen in it.

## Set up the snapshots once

```sh
script=$(realpath ~/.claude/skills/restore-herdr-agents/herdr_agents.py)  # or this skill's folder in your client
plist=~/Library/LaunchAgents/local.herdr-agent-snapshot.plist
/usr/bin/python3 -I -B "$script" launch-agent > "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
/usr/bin/python3 -I -B "$script" plan
```

`plan` should report a newest snapshot from the last two minutes. Snapshots live in `~/.local/state/herdr-agents/snapshots`. To stop the job, run `launchctl bootout "gui/$(id -u)/local.herdr-agent-snapshot"` and delete the plist.

## After a loss

1. Run `/usr/bin/python3 -I -B "$script" plan`. It changes nothing. It prints the newest snapshot's time, then one entry per lost agent: terminal, client, session, Chorus handle, when it was last seen, and the exact command that resumes it.
   - Check that the newest snapshot predates the loss. If there is none, use the fallback below.
   - A `SKIP` entry says why it is not resumed: the session already runs elsewhere, the name is in use, the loss is more than a day old, or the session is unknown. Resume one by hand only if the person wants it.
   - `dropped from the original command` lists words left out, such as an initial prompt or an unknown flag. Add one back by hand only if the session needs it.
   - Leave out agents the person would not want back, such as a finished trial run. To do that, pass the wanted terminal addresses to `restore`.
2. Run `/usr/bin/python3 -I -B "$script" restore [terminal ...]`. It types each command into its pane, or starts it with `hc run --bg --no-parent --name <old name>`. It then waits until each client is ready, and answers Claude Code's "resume from summary" question with the full session. Next it messages each agent. An agent in Chorus is told to rejoin its swarm under its handle and resume its work. An agent outside Chorus that was working is told to resume. An idle one is left as it was. Last, it waits up to five minutes for Chorus to label each terminal with its agent's handle, and prints a result for every terminal.
3. For every result other than `resumed, rejoined Chorus` (or `resumed` for an agent outside Chorus), read the screen with `hc read <terminal>`:
   - If Cursor shows the message still in its input box, run `hc keys <terminal> enter`.
   - If the client waits on a prompt or shows an error, such as a provider refusal, tell the person what it shows. Do not answer prompts you do not recognize, and do not retry around a refusal.
4. Report to the person: each agent and where it runs now, plus what was skipped and why.

## Without a snapshot

Rebuild the map from evidence, write it down, and then resume each session with the command shape `plan` would print (see `resume_command` in the script):

- **Launch commands:** `~/.zsh_history` records each command when it starts, with its time, including any resume IDs.
- **Claude Code:** `~/.claude/projects/<directory>/<session>.jsonl`. Use the last line's timestamp, not the file's modification time. Its Chorus `join` calls name the handle.
- **Codex:** `~/.codex/state_*.sqlite`, table `threads`: ID, directory, model, reasoning effort, last update, and the title its footer shows. Pass the thread's model and effort when resuming, because resume does not restore them.
- **Cursor:** `~/.cursor/chats/<hash>/<chat>/store.db`, by modification time and the handle strings in it.
- **Matching a session to a pane:** a transcript that prints `HC_TERMINAL_ID=<terminal>`, a session start just after the pane's `created_ms`, and the pane's `turn` count in `hc get --json` against the session's turns.

When typing a shell command into a pane from inside an hc terminal, unset `HC_TERMINAL_ID` and `HC_SCOPE`. Otherwise `hc send` tags the text as a message, and the shell rejects it.
