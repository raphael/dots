#!/usr/bin/env python3
"""Record which agent session runs in each herdr terminal, and resume those
sessions after herdr loses its terminals.

After a crash or a lost terminal holder, herdr-core reopens each kept pane as a
plain shell in its old tab, and ends background terminals. This tool keeps a
small history of what ran where (`snapshot`, run every two minutes by a
LaunchAgent), shows what was lost and how to resume it (`plan`), and resumes it
in place (`restore`).

Supported clients: Claude Code (`claude`), Codex (`codex`), Cursor (`agent`),
and Antigravity (`agy`). Standard library only, and Python 3.9 compatible,
because the LaunchAgent runs the system interpreter.
"""

from __future__ import annotations

import argparse
import fcntl
import glob
import json
import os
import plistlib
import re
import shlex
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".local/state/herdr-agents"
SNAPSHOTS = STATE / "snapshots"
JOB_LABEL = "local.herdr-agent-snapshot"
SNAPSHOT_INTERVAL_S = 120
# Snapshots are rewritten in place while only statuses change, so 500 files
# cover many days of agent starts, stops and moves.
KEEP_SNAPSHOTS = 500
# A loss older than this is listed but not restored: someone has probably
# decided about that terminal already.
RECENT_LOSS_S = 24 * 3600
READY_TIMEOUT_S = 120
REJOIN_TIMEOUT_S = 300
POLL_S = 3
# Fields that change on every turn: a change in these alone updates the newest
# snapshot instead of adding a file.
VOLATILE = ("status",)
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Paths each client holds open while a session runs, from `lsof`.
OPEN_SESSION = {
    "codex": re.compile(r"/rollout-[^/]*-(" + UUID + r")\.jsonl$"),
    "cursor": re.compile(r"/\.cursor/chats/[^/]+/(" + UUID + r")/store\.db$"),
    "agy": re.compile(r"/antigravity-cli/conversations/(" + UUID + r")\.db$"),
}
# How to rebuild each client's command line for one session. `bool` and
# `value` list the flags kept from the original command; every other token is
# dropped and reported, because it may be an initial prompt or a flag whose
# value is unknown. `session` flags select a session and are replaced.
CLIENTS = {
    "claude": {
        "bool": {"--dangerously-skip-permissions", "--allow-dangerously-skip-permissions",
                 "--verbose", "--chrome", "--no-chrome", "--ide"},
        "value": {"--model", "--permission-mode", "--settings", "--agent", "--add-dir",
                  "--mcp-config", "--fallback-model", "--setting-sources", "--plugin-dir"},
        "session_bool": {"-c", "--continue", "--fork-session"},
        "session_value": {"--session-id"},
        "session_optional": {"-r", "--resume"},
        "session_words": set(),
    },
    "codex": {
        "bool": {"--dangerously-bypass-approvals-and-sandbox", "--yolo", "--full-auto",
                 "--no-daemon", "--search", "--oss"},
        "value": {"-m", "--model", "-c", "--config", "-p", "--profile", "-s", "--sandbox",
                  "-a", "--ask-for-approval", "-C", "--cd", "--add-dir"},
        "session_bool": {"--last", "--all"},
        "session_value": set(),
        "session_optional": set(),
        "session_words": {"resume", "fork"},
    },
    "cursor": {
        "bool": {"--force", "-f"},
        "value": {"--model", "--workspace"},
        "session_bool": {"--continue"},
        "session_value": set(),
        "session_optional": {"--resume"},
        "session_words": {"resume"},
    },
    "agy": {
        "bool": {"--dangerously-skip-permissions"},
        "value": {"--model"},
        "session_bool": {"-c", "--continue"},
        "session_value": {"-r", "--resume", "--conversation"},
        "session_optional": set(),
        "session_words": set(),
    },
}
CHORUS_LABELS = ("chorus.handle", "chorus.swarm")


def main(argv=None):
    """Dispatch one command; `restore` exits non-zero when an action failed."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="Record live terminals and their agent sessions.")
    commands.add_parser("plan", help="Show the sessions herdr lost and how each resumes.")
    restore_parser = commands.add_parser("restore", help="Resume what plan shows, and tell agents to rejoin Chorus.")
    restore_parser.add_argument("terminals", nargs="*", help="Only these terminal addresses.")
    commands.add_parser("launch-agent", help="Print the LaunchAgent plist that runs snapshot.")
    args = parser.parse_args(argv)
    if args.command == "launch-agent":
        sys.stdout.buffer.write(agent_plist())
        return 0
    if args.command == "snapshot":
        return snapshot_command()
    history = load_history()
    try:
        actions = plan(history, current_terminals(), now_ms())
    except HerdrUnavailable as error:
        print(f"herdr is unavailable: {error}", file=sys.stderr)
        return 2
    if args.command == "plan":
        print_plan(history, actions)
        return 0
    chosen = [a for a in actions if a["command"] and not a["skip"]
              and (not args.terminals or a["address"] in args.terminals)]
    for address in sorted(set(args.terminals) - {a["address"] for a in chosen}):
        found = [a["skip"] for a in actions if a["address"] == address]
        print(f"{address}: not restored: {found[0] if found else 'plan has no lost agent there'}")
    return restore(chosen)


# ---------------------------------------------------------------- snapshots


def snapshot_command():
    """Write the current state unless herdr is unreachable; one writer at a time."""
    SNAPSHOTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(STATE / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            terminals = current_terminals()
        except HerdrUnavailable as error:
            print(f"herdr is unavailable, nothing recorded: {error}", file=sys.stderr)
            return 0
        record_snapshot(terminals, now_ms())
    return 0


def record_snapshot(terminals, taken_ms):
    """Update the newest snapshot when only statuses changed; else add a file."""
    files = sorted(SNAPSHOTS.glob("*.json"))
    newest = json.loads(files[-1].read_text()) if files else None
    if newest and stable(newest["terminals"]) == stable(terminals):
        newest.update(terminals=terminals, seen_ms=taken_ms)
        write_atomic(files[-1], newest)
        return
    # Files are numbered in write order: the clock can be wrong right after a
    # boot, so times alone would not order them.
    sequence = int(files[-1].stem) + 1 if files else 1
    write_atomic(SNAPSHOTS / f"{sequence:09d}.json",
                 {"since_ms": taken_ms, "seen_ms": taken_ms, "terminals": terminals})
    for old in files[:max(0, len(files) + 1 - KEEP_SNAPSHOTS)]:
        old.unlink()


def stable(terminals):
    """The comparable part of a terminal list: everything but the volatile fields."""
    return json.dumps([{k: v for k, v in t.items() if k not in VOLATILE} for t in terminals],
                      sort_keys=True)


def write_atomic(path, data):
    """Readers never see a half-written snapshot."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, sort_keys=True))
    os.replace(temporary, path)


def load_history():
    """Snapshots oldest first."""
    return [json.loads(p.read_text()) for p in sorted(SNAPSHOTS.glob("*.json"))]


class HerdrUnavailable(Exception):
    """`hc` failed, so the terminal list is unknown, not empty."""


def current_terminals():
    """Every herdr terminal with its agent session, from hc, ps and lsof."""
    listing = hc_json("ls", "--all")
    processes = process_table()
    terminals = []
    for entry in listing["terminals"]:
        detail = hc_json("get", entry["address"])
        terminals.append(describe(detail, processes))
    agents = [t["agent"] for t in terminals if t["agent"]]
    find_sessions(agents)
    for agent in agents:
        agent.pop("pid")
    return terminals


def describe(detail, processes):
    """Reduce one `hc get` result to what a restore needs."""
    live = detail.get("state") == "live"
    labels = detail.get("labels") or {}
    root = processes.get(detail.get("pid")) if live else None
    agent = find_agent(detail["pid"], processes) if root else None
    status = detail.get("status")
    return {
        "address": detail["address"],
        "name": detail.get("name"),
        "keep": bool(detail.get("keep")),
        "state": detail.get("state"),
        "lost": detail.get("state") == "finished" and detail.get("exit_code") is None
        and detail.get("signal") is None,
        "where": labels.get("where"),
        "cwd": detail.get("cwd"),
        "root": f"{detail['pid']}@{root['start']}" if root else None,
        "chorus": {k: labels[k] for k in CHORUS_LABELS if k in labels},
        "status": status.get("state") if isinstance(status, dict) else status,
        "agent": agent,
    }


def hc_json(*args):
    """Run one hc query; a failure means herdr is unavailable."""
    try:
        result = subprocess.run(["hc", *args, "--json"], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HerdrUnavailable(str(error)) from error
    if result.returncode != 0:
        raise HerdrUnavailable(result.stderr.strip() or f"hc {args[0]} exited {result.returncode}")
    return json.loads(result.stdout)


def process_table():
    """pid -> parent, children, start time and argv for every process, from one ps call."""
    output = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,lstart=,args="],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"}, check=True).stdout
    table = {}
    for line in output.splitlines():
        fields = line.split(None, 7)
        if len(fields) < 8:
            continue
        table[int(fields[0])] = {"ppid": int(fields[1]), "start": " ".join(fields[2:7]),
                                 "argv": split_args(fields[7]), "children": []}
    for pid, process in sorted(table.items()):
        if process["ppid"] in table:
            table[process["ppid"]]["children"].append(pid)
    return table


def split_args(text):
    """ps joins argv with spaces; quoting is lost, so fall back to plain words."""
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def find_agent(root_pid, processes):
    """The agent process closest to the terminal's root process, if any."""
    queue = [root_pid]
    while queue:
        pid = queue.pop(0)
        process = processes.get(pid)
        if process is None:
            continue
        client = classify(process["argv"])
        if client:
            # A wrapper (node, npm) keeps the typed flags; the client process
            # under it holds the session files.
            holder = pid
            while True:
                same = [c for c in processes[holder]["children"] if classify(processes[c]["argv"]) == client]
                if len(same) != 1:
                    break
                holder = same[0]
            return {"client": client, "pid": holder, "argv": process["argv"], "session": None}
        queue.extend(process["children"])
    return None


def classify(argv):
    """Which supported client an argv starts, looking through a node or bun wrapper."""
    if not argv:
        return None
    base = os.path.basename(argv[0])
    if base in ("node", "bun") and len(argv) > 1:
        return classify(argv[1:])
    if base == "claude":
        return "claude"
    if base == "codex":
        return "codex"
    if base == "cursor-agent" or (base == "agent" and any("cursor-agent" in a for a in argv[1:4])):
        return "cursor"
    if base == "agy":
        return "agy"
    return None


def find_sessions(agents):
    """Fill each agent's session ID from its client's own records."""
    open_files = lsof_paths([a["pid"] for a in agents if a["client"] in OPEN_SESSION])
    for agent in agents:
        if agent["client"] == "claude":
            agent["session"] = claude_session(agent["pid"])
            continue
        for path in open_files.get(agent["pid"], []):
            match = OPEN_SESSION[agent["client"]].search(path)
            if match:
                agent["session"] = match.group(1)
                break


def claude_session(pid):
    """Claude Code keeps the session of each running process in sessions/<pid>.json."""
    try:
        return json.loads((HOME / f".claude/sessions/{pid}.json").read_text()).get("sessionId")
    except (OSError, ValueError):
        return None


def lsof_paths(pids):
    """pid -> open file paths, from one lsof call."""
    if not pids:
        return {}
    output = subprocess.run(["lsof", "-n", "-P", "-Fpn", "-p", ",".join(map(str, pids))],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
    paths, pid = {}, None
    for line in output.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            paths.setdefault(pid, []).append(line[1:])
    return paths


# --------------------------------------------------------------------- plan


def plan(history, current, now):
    """One action per terminal whose agent herdr lost.

    A kept pane is lost when the newest record of its previous root process
    shows an agent, and its current root has never run one. A
    background terminal is lost when herdr ended it without an exit code or a
    signal. A session that already runs elsewhere, or a lost background
    terminal whose name is in use, is skipped.
    """
    running = {t["agent"]["session"]: t["address"] for t in current
               if t["state"] == "live" and t["agent"] and t["agent"]["session"]}
    names = {t["name"]: t["address"] for t in current if t["state"] == "live" and t["name"]}
    actions = []
    for terminal in current:
        address = terminal["address"]
        if terminal["state"] == "live" and terminal["keep"] and terminal["root"] and not terminal["agent"]:
            if any(t["root"] == terminal["root"] and t["agent"] for _, t in records(history, address)):
                continue
            before = last_record(history, address, lambda t: t["root"] != terminal["root"])
            mode = "pane"
        elif terminal["lost"] and not terminal["keep"]:
            before = last_record(history, address, lambda t: t["state"] == "live")
            mode = "new"
        else:
            continue
        if not before or not before[1]["agent"]:
            continue
        seen_ms, record = before
        agent = record["agent"]
        command, dropped = resume_command(agent, codex_threads())
        skip = None
        if agent["session"] in running:
            skip = f"already running in {running[agent['session']]}"
        elif mode == "new" and terminal["name"] in names:
            skip = f"{terminal['name']} already runs in {names[terminal['name']]}"
        elif now - seen_ms > RECENT_LOSS_S * 1000:
            skip = "lost more than a day ago; resume it by hand if it is still wanted"
        elif not command:
            skip = "session unknown; see the skill's fallback"
        actions.append({
            "address": address, "mode": mode,
            "name": terminal["name"] or record["name"] or f"restored-{address}",
            "where": record["where"], "cwd": record["cwd"] or terminal["cwd"],
            "client": agent["client"], "session": agent["session"], "chorus": record["chorus"],
            "was_working": record.get("status") == "working", "seen_ms": seen_ms,
            "command": command, "dropped": dropped, "skip": skip,
        })
    return actions


def records(history, address):
    """(seen_ms, record) for one address, newest first."""
    for snapshot in reversed(history):
        for terminal in snapshot["terminals"]:
            if terminal["address"] == address:
                yield snapshot["seen_ms"], terminal


def last_record(history, address, condition):
    """The newest record of an address that meets a condition."""
    return next(((seen, t) for seen, t in records(history, address) if condition(t)), None)


def resume_command(agent, threads):
    """The argv that resumes this agent's session, and the tokens left out."""
    if not agent["session"]:
        return None, []
    spec = CLIENTS[agent["client"]]
    kept, dropped = [], []
    tokens = user_args(agent["client"], agent["argv"])
    i = 0
    while i < len(tokens):
        token = tokens[i]
        flag, _, inline = token.partition("=")
        has_value = "=" in token
        following = tokens[i + 1] if i + 1 < len(tokens) else None
        if flag in spec["bool"] and not has_value:
            kept.append(token)
        elif flag in spec["value"]:
            kept.append(token)
            if not has_value and following is not None:
                kept.append(following)
                i += 1
        elif flag in spec["session_value"]:
            i += 0 if has_value or following is None else 1
        elif flag in spec["session_optional"] or token in spec["session_words"]:
            # An optional session ID or search term may follow; the
            # recorded session replaces it.
            if not has_value and following is not None and not following.startswith("-"):
                i += 1
        elif flag not in spec["session_bool"]:
            dropped.append(token)
        i += 1
    if agent["client"] == "codex" and agent["session"] in threads:
        model, effort = threads[agent["session"]]
        kept = without_model(kept)
        kept += ["-m", model] + (["-c", f'model_reasoning_effort="{effort}"'] if effort else [])
    session = agent["session"]
    return {
        "claude": ["claude", *kept, "--resume", session],
        "codex": ["codex", *kept, "resume", session],
        "cursor": ["agent", *kept, f"--resume={session}"],
        "agy": ["agy", *kept, "--conversation", session],
    }[agent["client"]], dropped


def user_args(client, argv):
    """The arguments the person typed, without a runtime's own launcher flags."""
    args = argv[1:]
    if os.path.basename(argv[0]) in ("node", "bun"):
        args = argv[2:]
    if client == "cursor":
        scripts = [i for i, a in enumerate(args) if a.endswith(".js")]
        if scripts:
            return args[scripts[0] + 1:]
        return [a for a in args if a not in ("--disable-sigusr1", "--use-system-ca")]
    return args


def without_model(tokens):
    """Drop Codex model and reasoning flags, which the thread's own values replace."""
    out, i = [], 0
    while i < len(tokens):
        token = tokens[i]
        value = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in ("-m", "--model"):
            i += 2
            continue
        if token in ("-c", "--config") and value.startswith("model_reasoning_effort"):
            i += 2
            continue
        out.append(token)
        i += 1
    return out


_THREADS = None


def codex_threads():
    """Codex thread ID -> (model, reasoning effort), read-only from its state database."""
    global _THREADS
    if _THREADS is None:
        _THREADS = {}
        databases = sorted(glob.glob(str(HOME / ".codex/state_*.sqlite")))
        if databases:
            try:
                db = sqlite3.connect(f"file:{databases[-1]}?mode=ro", uri=True)
                try:
                    for thread_id, model, effort in db.execute(
                            "select id, model, reasoning_effort from threads where model is not null"):
                        _THREADS[thread_id] = (model, effort)
                finally:
                    db.close()
            except sqlite3.Error as error:
                print(f"Codex models unavailable, using the command line's: {error}", file=sys.stderr)
    return _THREADS


def print_plan(history, actions):
    """A table a person or an agent can check before restore."""
    if history:
        print(f"Newest snapshot: {clock(history[-1]['seen_ms'])} "
              f"({len(history)} kept in {SNAPSHOTS}).")
    else:
        print(f"No snapshots in {SNAPSHOTS}: install the LaunchAgent (see the skill).")
    if not actions:
        print("Nothing to restore: no terminal lost an agent session.")
        return
    for a in actions:
        where = f"in {a['address']} ({a['where']})" if a["mode"] == "pane" else \
            f"new background terminal named {a['name']} (was {a['address']})"
        who = a["chorus"].get("chorus.handle", "-")
        print(f"\n{a['address']}: {a['client']} {a['session'] or '(session unknown)'} "
              f"handle={who} last seen {clock(a['seen_ms'])}")
        print(f"  {'SKIP: ' + a['skip'] if a['skip'] else 'resume ' + where}")
        if a["command"]:
            print(f"  $ {shlex.join(a['command'])}")
        if a["dropped"]:
            print(f"  dropped from the original command: {shlex.join(a['dropped'])}")


# ------------------------------------------------------------------ restore


def restore(actions):
    """Start each session, wait until it is ready, then message and verify it."""
    if not actions:
        print("Nothing to restore.")
        return 0
    untagged = {k: v for k, v in os.environ.items() if k not in ("HC_TERMINAL_ID", "HC_SCOPE")}
    failed = False
    for a in actions:
        if a["mode"] == "pane":
            old = hc("get", a["address"], "--json")
            a["old_bound"] = json.loads(old.stdout).get("labels", {}).get("chorus.bound") \
                if old.returncode == 0 else None
            # From inside an hc terminal, hc send tags text as a message, which
            # a shell cannot parse, so the shell command goes untagged.
            result = hc("send", a["address"], shlex.join(a["command"]), env=untagged)
            a["terminal"] = a["address"]
        else:
            result = hc("run", "--bg", "--no-parent", "--name", a["name"],
                        "--cwd", a["cwd"], "--", *a["command"])
            if result.returncode == 0:
                a["terminal"] = json.loads(result.stdout)["address"]
        if result.returncode != 0:
            a["result"] = f"failed to start: {(result.stderr or result.stdout).strip()}"
            failed = True
        print(f"{a['address']}: started {a['client']} {a['session']} in {a.get('terminal', '-')}")
    started = [a for a in actions if a.get("terminal")]
    wait_ready(started)
    for a in started:
        text = rejoin_message(a)
        if a.get("ready") and text:
            hc("send", a["terminal"], text)
            if a["client"] == "cursor":
                # Cursor pastes the text into its input box; Enter submits it.
                time.sleep(2)
                hc("keys", a["terminal"], "enter")
    wait_rejoined([a for a in started if a.get("ready") and a["chorus"].get("chorus.handle")])
    print("\nResult:")
    for a in actions:
        print(f"  {a['address']} -> {a.get('terminal', '-')}: {a['client']} "
              f"{a['chorus'].get('chorus.handle', '')} {a.get('result', 'resumed')}")
        failed = failed or a.get("result", "resumed") not in ("resumed", "resumed, rejoined Chorus")
    return 1 if failed else 0


def hc(*args, env=None):
    """Run one hc action and keep its output for the report."""
    return subprocess.run(["hc", *args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env=env, timeout=60)


def wait_ready(actions):
    """Poll until each client waits for input; answer Claude's resume menu with the full session."""
    deadline = time.monotonic() + READY_TIMEOUT_S
    pending = list(actions)
    screens, quiet_reads = {}, {}
    while pending and time.monotonic() < deadline:
        time.sleep(POLL_S)
        processes = process_table()
        for a in list(pending):
            screen = hc("read", a["terminal"], "--lines", "0").stdout
            detail = hc("get", a["terminal"], "--json")
            detail = json.loads(detail.stdout) if detail.returncode == 0 else {}
            status = detail.get("status") or {}
            status = status.get("state") if isinstance(status, dict) else status
            if not find_agent(detail.get("pid"), processes):
                # Not started yet, or it exited back to the shell: never type a
                # message into a shell.
                screens[a["terminal"]] = screen
                continue
            if "Resume full session as-is" in screen:
                # Claude Code asks whether to resume a long session from a
                # summary. Restoring means the session as it was.
                hc("keys", a["terminal"], "down")
                hc("keys", a["terminal"], "enter")
                screens.pop(a["terminal"], None)
                continue
            same = status is None and screens.get(a["terminal"]) == screen
            quiet_reads[a["terminal"]] = quiet_reads.get(a["terminal"], 0) + 1 if same else 0
            if status == "idle" or quiet_reads[a["terminal"]] >= 2:
                a["ready"] = True
                pending.remove(a)
            screens[a["terminal"]] = screen
    for a in pending:
        last = [line for line in screens.get(a["terminal"], "").splitlines() if line.strip()][-3:]
        a["result"] = "not ready (no agent running, or still loading); its screen ends: " + \
            " | ".join(line.strip() for line in last)


def rejoin_message(a):
    """What a resumed agent is told, or None to leave an idle non-Chorus agent as it was."""
    if a["mode"] == "pane":
        where = f"in the same terminal, {a['terminal']}"
    else:
        where = f"in a new terminal, {a['terminal']}, named {a['name']}, because the old one ended"
    opening = (f"From the herdr restore script, not the user: herdr lost this terminal after "
               f"{clock(a['seen_ms'])} and resumed your session {where}.")
    recheck = "Recheck the live state of any branch, pull request or CI run before you act on it."
    handle, swarm = a["chorus"].get("chorus.handle"), a["chorus"].get("chorus.swarm")
    if handle:
        return (f"{opening} Rejoin Chorus in swarm {swarm} as {handle}, with the same model and "
                f"channels. Read what you missed and the latest pin, keep one watcher, and resume "
                f"your work. {recheck}")
    if a["was_working"]:
        return f"{opening} You were working when it stopped: resume that work. {recheck}"
    return None


def wait_rejoined(actions):
    """Chorus labels a terminal with its agent's handle when the agent joins."""
    deadline = time.monotonic() + REJOIN_TIMEOUT_S
    pending = list(actions)
    while pending and time.monotonic() < deadline:
        time.sleep(10)
        for a in list(pending):
            detail = hc("get", a["terminal"], "--json")
            labels = json.loads(detail.stdout).get("labels", {}) if detail.returncode == 0 else {}
            if (labels.get("chorus.handle") == a["chorus"]["chorus.handle"]
                    and labels.get("chorus.bound") not in (None, a.get("old_bound"))):
                a["result"] = "resumed, rejoined Chorus"
                pending.remove(a)
    for a in pending:
        a["result"] = "resumed, but Chorus did not confirm the rejoin; read its screen"


# -------------------------------------------------------------------- misc


def agent_plist():
    """Run snapshot every two minutes with the system Python, which upgrades do not move."""
    path = os.pathsep.join(entry for entry in os.get_exec_path() if Path(entry).is_absolute())
    return plistlib.dumps({
        "Label": JOB_LABEL,
        "ProgramArguments": ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "snapshot"],
        "EnvironmentVariables": {"PATH": path},
        "StartInterval": SNAPSHOT_INTERVAL_S,
        "RunAtLoad": True,
        "Umask": 0o077,
    })


def now_ms():
    """Wall-clock milliseconds, as herdr reports times."""
    return int(time.time() * 1000)


def clock(ms):
    """Local date and time for a person reading the plan."""
    return datetime.fromtimestamp(ms / 1000).strftime("%m-%d %H:%M")


if __name__ == "__main__":
    sys.exit(main())
