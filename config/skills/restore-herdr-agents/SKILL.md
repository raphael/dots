---
name: restore-herdr-agents
description: Resume coding-agent sessions (Claude Code, Codex, Cursor, Antigravity) in the herdr panes they ran in after herdr lost its terminals (a crash, a dead battery, a forced reboot, a lost terminal holder), then tell them to rejoin Chorus. Also sets up the snapshot job that records which session runs where. Load when herdr panes came back as plain shells, agent terminals ended without exiting, or someone asks to restore their agents.
---

# Restore herdr agent sessions

After a loss, herdr-core reopens each kept pane in its tab as a login shell in its last directory, so the layout survives but the agent in it is gone. Background terminals (started with `hc run` without `--keep`) end with a reason such as `stopped_by_restart`. `~/.local/state/herdr-core/default/core.log` records the loss as `live terminals lost=N`.

`herdr_agents.py`, in this skill's folder, resumes each lost session in its own pane. It starts each lost background terminal again under its old name, with its labels and parent. It never creates panes or tabs: herdr keeps those, and a terminal that no longer exists was closed on purpose.

It works from snapshots. A LaunchAgent records, every two minutes, each terminal's process, the agent's exact command line, and the session it holds open. To restore, the script finds each pane whose shell changed since an agent was last seen in it.

## Set up the snapshots once

```sh
script=$(realpath ~/.claude/skills/restore-herdr-agents/herdr_agents.py)  # or this skill's folder in your client
plist=~/Library/LaunchAgents/local.herdr-agent-snapshot.plist
/usr/bin/python3 -I -B "$script" launch-agent > "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
/usr/bin/python3 -I -B "$script" plan
```

`plan` should report a newest snapshot from the last two minutes, and no snapshot job errors. Snapshots live in `~/.local/state/herdr-agents/snapshots`, readable only by you, because command lines can hold secrets. To stop the job, run `launchctl bootout "gui/$(id -u)/local.herdr-agent-snapshot"` and delete the plist.

## After a loss

1. Run `/usr/bin/python3 -I -B "$script" plan`. It changes nothing. It prints one entry per lost agent: terminal, client, session, Chorus handle, when it was last seen, where it resumes, and the command that resumes it, with secret values hidden.
   - A `SKIP` entry says why it is not resumed. `SKIP (name it to restore it anyway)` marks a loss more than a day old, or one from an earlier loss that nobody resumed. Name its terminal in step 3 if the person wants it back. Any other skip, such as a session that already runs elsewhere or an option the script does not know, needs the person's decision and a by-hand resume.
   - `left out: the first prompt` is expected: the session already holds that prompt.
   - Leave out agents the person would not want back, such as a finished trial run, by naming only the wanted terminals in step 3.
2. Tell the person which panes restore will type into, and not to type in them until it finishes. herdr holds a typed command until it is sent, then pastes after it, so text typed there would run first.
3. Run `/usr/bin/python3 -I -B "$script" restore [terminal ...]` with a shell timeout of at least ten minutes, or in the background, and read all of its output. It runs these steps:
   1. It types each command into its pane, but only if the pane still runs the shell `plan` saw and that shell waits at its prompt; otherwise it reports the pane as not started. It starts each lost background terminal with `hc run --bg` under the old name.
   2. It waits up to three minutes for each client to take input. It answers Claude Code's "resume from summary" question with the full session.
   3. It messages each agent. An agent in Chorus is told to rejoin its swarm under its handle and resume its work. An agent outside Chorus that was working is told to resume. An idle one is left as it was.
   4. It waits up to five minutes for Chorus to label each terminal with its agent's handle, then prints a result for every terminal.
4. For every result other than `resumed, rejoined Chorus`, `resumed and told to resume its work`, or `resumed`, read the screen with `hc read <terminal>`:
   - `not started: it runs <program> ...`: someone is using the pane. Ask the person before you resume there.
   - `started but not ready`: the client waits on a prompt, failed to start, or is still loading. If it shows a prompt you do not recognize or an error, such as a provider refusal, tell the person what it shows. Do not answer prompts you do not recognize, and do not retry around a refusal.
   - If Cursor shows the message still in its input box, run `hc keys <terminal> enter`.
5. If restore stopped before its result, `plan` no longer lists the agents it started. Its output names each one as it goes: `<old terminal>: started <client> <session> in <terminal>`, then `resumed and told ...` once messaged. An agent that was in Chorus has rejoined when `hc get <terminal> --json` shows its `chorus.handle` label, with `chorus.bound` equal to the agent's process ID. Send any agent that has not rejoined the message restore would have sent: `hc send <terminal> "From the herdr restore script, not the user: herdr lost this terminal and resumed your session. Rejoin Chorus in swarm <swarm> as <handle>, with the same model and channels. Read what you missed and the latest pin, keep one watcher, and resume your work. Recheck the live state of any branch, pull request or CI run before you act on it."`
6. Report to the person: each agent and where it runs now, plus what was skipped and why.

## Without a snapshot

Rebuild the map from evidence and write it down. Then resume each session in its pane with its original options and one of these commands:

| Client | Command |
| --- | --- |
| Claude Code | `claude <options> --resume <session>` |
| Codex | `codex <options> -m <model> -c model_reasoning_effort="<effort>" resume <session>`, with the thread's model and effort, because resume does not restore them |
| Cursor | `agent <options> --resume=<chat>` |
| Antigravity | `agy <options> --conversation <conversation>` |

Where to find the evidence:

- **Launch commands:** `~/.zsh_history` records each command when it starts, with its time, including any resume IDs.
- **Claude Code:** `~/.claude/projects/<directory>/<session>.jsonl`. Use the last line's timestamp, not the file's modification time. Its Chorus `join` calls name the handle.
- **Codex:** `~/.codex/state_*.sqlite`, table `threads`: ID, directory, model, reasoning effort, last update, and the title its footer shows.
- **Cursor:** `~/.cursor/chats/<hash>/<chat>/store.db`, by modification time and the handle strings in it.
- **Matching a session to a pane:** a transcript that prints `HC_TERMINAL_ID=<terminal>`, a session start just after the pane's `created_ms`, and the pane's `turn` count in `hc get --json` against the session's turns.

When typing a shell command into a pane from inside an hc terminal, unset `HC_TERMINAL_ID` and `HC_SCOPE`. Otherwise `hc send` tags the text as a message, and the shell rejects it.
