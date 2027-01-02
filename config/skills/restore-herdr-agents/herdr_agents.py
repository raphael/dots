#!/usr/bin/env python3
"""Record which agent session runs in each herdr terminal, and resume those
sessions after herdr loses its terminals.

After a crash or a lost terminal holder, herdr-core reopens each kept pane as a
plain shell in its old tab, and ends background terminals. This tool keeps a
small history of what ran where (`snapshot`, run every two minutes by a
LaunchAgent), shows what was lost and how to resume it (`plan`), and resumes it
in place (`restore`).

Supported clients: Claude Code (`claude`), Codex (`codex`), Cursor (`agent`),
and Antigravity (`agy`). macOS only. Standard library only, and Python 3.9
compatible, because the LaunchAgent runs the system interpreter.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import fcntl
import glob
import json
import os
import plistlib
import re
import shlex
import sqlite3
import struct
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".local/state/herdr-agents"
SNAPSHOTS = STATE / "snapshots"
# The LaunchAgent's stderr. Each snapshot run empties it first, so it holds the
# errors of the latest run only.
JOB_LOG = STATE / "snapshot.log"
JOB_LABEL = "local.herdr-agent-snapshot"
SNAPSHOT_INTERVAL_S = 120
# Snapshots are rewritten in place while only statuses change, so 500 files
# cover many days of agent starts, stops and moves.
KEEP_SNAPSHOTS = 500
SNAPSHOT_NAME = re.compile(r"^\d{9}\.json$")
# A loss older than this is listed but restored only when named: someone has
# probably decided about that terminal already.
RECENT_LOSS_S = 24 * 3600
READY_TIMEOUT_S = 180
REJOIN_TIMEOUT_S = 300
POLL_S = 3
# Fields and labels that change on every turn: a change in these alone updates
# the newest snapshot instead of adding a file.
VOLATILE = ("status",)
VOLATILE_LABELS = ("herdr.seen",)
# Why herdr-core ends a program nobody asked it to end (its terminals.rs).
# `exited` and `killed` are final, so those terminals stay as they are.
LOSS_REASONS = ("holder_lost", "stopped_by_restart", "server_stop", "host_shutdown")
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Paths each client holds open while a session runs, from `lsof`.
OPEN_SESSION = {
    "codex": re.compile(r"/rollout-[^/]*-(" + UUID + r")\.jsonl$"),
    "cursor": re.compile(r"/\.cursor/chats/[^/]+/(" + UUID + r")/store\.db$"),
    "agy": re.compile(r"/antigravity-cli/conversations/(" + UUID + r")\.db$"),
}
# Option names whose values plan and restore never print.
SECRET = re.compile(r"key|token|secret|passw|auth|header|cookie", re.I)
SECRET_SHORT = ("-H",)
# The input line each client shows when it waits for a message, for clients
# that do not report a status to herdr. A numbered line is a menu, not input.
PROMPT_LINE = {
    "claude": re.compile(r"^\s*❯(?!\s*\d+\.)"),
    "codex": re.compile(r"^\s*›(?!\s*\d+\.)"),
    "cursor": re.compile(r"→ Add a follow-up"),
}
# Claude Code asks whether to resume a long session from a summary; option 2.
RESUME_MENU = "Resume full session as-is"
SUCCESS = ("resumed", "resumed, rejoined Chorus", "resumed and told to resume its work")


def options(**kinds):
    """flag -> how it takes a value, from space-separated flag lists per kind."""
    return {flag: kind for kind, flags in kinds.items() for flag in flags.split()}


# How to resume each client, from its `--help`. `options` lists every flag a
# rebuilt command may carry, by how it takes a value: a command with any other
# flag is not rebuilt, because that flag may restrict the agent or take a
# value. `replaced` flags select a session or belong to the first prompt; the
# recorded session replaces them. `session_words` are subcommands that select a
# session. With `prompt`, bare words are the first prompt, which the session
# already holds, so they are left out.
CLIENTS = {
    "claude": {
        "names": ("claude",),
        "options": options(
            bool="--allow-account-switch --allow-dangerously-skip-permissions --ax-screen-reader "
                 "--bare --brief --chrome --no-chrome --dangerously-skip-permissions "
                 "--disable-slash-commands --exclude-dynamic-system-prompt-sections "
                 "--forward-subagent-text --ide --restricted --safe-mode --strict-mcp-config "
                 "--verbose -c --continue --fork-session",
            value="--agent --agents --append-system-prompt --autocompact --debug-file --effort "
                  "--fallback-model --max-budget-usd --model -n --name --permission-mode "
                  "--plugin-dir --plugin-url --remote-control-session-name-prefix "
                  "--setting-sources --settings --system-prompt --system-prompt-snapshot --session-id",
            optional="-d --debug --prompt-suggestions --remote-control -r --resume --from-pr --teleport",
            variadic="--add-dir --allowedTools --allowed-tools --disallowedTools --disallowed-tools "
                     "--betas --mcp-config --tools"),
        "replaced": set("-c --continue --fork-session --session-id -r --resume --from-pr --teleport".split()),
        "session_words": set(),
        "prompt": True,
        "resume": ["--resume", "{}"],
    },
    "codex": {
        "names": ("codex",),
        "options": options(
            bool="--strict-config --oss --approve-for-me --dangerously-bypass-approvals-and-sandbox "
                 "--dangerously-bypass-hook-trust --search --no-alt-screen --no-daemon "
                 "--last --all --include-non-interactive",
            value="-c --config --enable --disable --remote --remote-auth-token-env --env -m --model "
                  "--local-provider -p --profile -s --sandbox -C --cd --add-dir -a --ask-for-approval",
            variadic="-i --image"),
        "replaced": set("--last --all --include-non-interactive -i --image".split()),
        "session_words": {"resume", "fork"},
        "prompt": True,
        "resume": ["resume", "{}"],
    },
    "cursor": {
        "names": ("agent", "cursor-agent"),
        "options": options(
            bool="-f --force --yolo --auto-review --approve-mcps --trust --plan --continue",
            value="--api-key --api-key-file -H --header -e --endpoint --mode --model --sandbox "
                  "--workspace --add-dir --plugin-dir",
            optional="--resume"),
        "replaced": {"--continue", "--resume"},
        "session_words": {"resume", "ls"},
        "prompt": True,
        "resume": ["--resume={}"],
    },
    "agy": {
        "names": ("agy",),
        # Go flags: one or two dashes, and a bool never takes the next word.
        "single_dash_long": True,
        "options": options(
            bool="--dangerously-skip-permissions --no-server --remote-control --sandbox --server "
                 "-c --continue",
            value="--add-dir --agent --effort --log-file --mode --model --project --settings "
                  "-r --resume --conversation -i --prompt-interactive"),
        "replaced": set("-c --continue -r --resume --conversation -i --prompt-interactive".split()),
        "session_words": set(),
        "prompt": False,
        "resume": ["--conversation", "{}"],
    },
}


def main(argv=None):
    """Dispatch one command; `restore` exits non-zero when an action failed."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="Record live terminals and their agent sessions.")
    commands.add_parser("plan", help="Show the sessions herdr lost and how each resumes.")
    restore_parser = commands.add_parser("restore", help="Resume what plan shows, and tell agents to rejoin Chorus.")
    restore_parser.add_argument("terminals", nargs="*",
                                help="Only these terminal addresses; a named terminal is restored "
                                     "even when plan lists a skip that naming overrides.")
    commands.add_parser("launch-agent", help="Print the LaunchAgent plist that runs snapshot.")
    args = parser.parse_args(argv)
    if args.command == "launch-agent":
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        sys.stdout.buffer.write(agent_plist())
        return 0
    if args.command == "snapshot":
        return snapshot_command()
    history = load_history()
    try:
        terminals, processes = observe()
    except HerdrUnavailable as error:
        print(f"herdr is unavailable: {error}", file=sys.stderr)
        return 2
    actions = plan(history, terminals, running_sessions(terminals, processes), now_ms())
    if args.command == "plan":
        print_plan(history, actions)
        return 0
    named = set(args.terminals)
    chosen = choose(actions, named)
    for address in sorted(named - {a["address"] for a in chosen}):
        found = [a["skip"] for a in actions if a["address"] == address]
        print(f"{address}: not restored: {found[0] if found else 'plan has no lost agent there'}")
    return restore(chosen)


# ---------------------------------------------------------------- snapshots


def snapshot_command():
    """Write the current state unless herdr is unreachable; one writer at a time."""
    SNAPSHOTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    if JOB_LOG.exists():
        os.truncate(JOB_LOG, 0)
    with open(STATE / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            terminals, _ = observe()
        except HerdrUnavailable as error:
            print(f"{clock(now_ms())} herdr is unavailable, nothing recorded: {error}", file=sys.stderr)
            return 0
        record_snapshot(terminals, now_ms())
    return 0


def record_snapshot(terminals, taken_ms):
    """Update the newest snapshot when only statuses changed; else add a file."""
    files = snapshot_files()
    newest = read_snapshot(files[-1]) if files else None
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
    """The comparable part of a terminal list: everything but the volatile fields and labels."""
    return json.dumps([{**{k: v for k, v in t.items() if k not in VOLATILE},
                        "labels": {k: v for k, v in (t.get("labels") or {}).items() if k not in VOLATILE_LABELS}}
                       for t in terminals], sort_keys=True)


def write_atomic(path, data):
    """Replace a snapshot so that a power loss leaves the old or the new file, whole."""
    temporary = path.with_suffix(".tmp")
    with open(temporary, "w") as handle:
        json.dump(data, handle, sort_keys=True)
        handle.flush()
        # Plain fsync on macOS leaves data in the drive's cache.
        fcntl.fcntl(handle.fileno(), getattr(fcntl, "F_FULLFSYNC", 51))
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def snapshot_files():
    """Snapshot paths in write order."""
    return sorted(p for p in SNAPSHOTS.glob("*.json") if SNAPSHOT_NAME.match(p.name))


def read_snapshot(path):
    """One snapshot, or None with a warning when it cannot be read."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        print(f"Skipping unreadable snapshot {path}: {error}", file=sys.stderr)
        return None


def load_history():
    """Readable snapshots, oldest first."""
    return [s for s in map(read_snapshot, snapshot_files()) if s is not None]


class HerdrUnavailable(Exception):
    """`hc` failed, so the terminal list is unknown, not empty."""


def observe():
    """Every local herdr terminal with its agent session, and the process table read for it."""
    listing = hc_json("ls", "--all")
    processes = process_table()
    terminals = []
    for entry in listing["terminals"]:
        if "/" in entry["address"]:
            continue  # On another machine: its processes are not in this table.
        try:
            detail = hc_json("get", entry["address"])
        except HerdrUnavailable:
            continue  # Removed since the listing.
        terminals.append(describe(entry, detail, processes))
    agents = [t["agent"] for t in terminals if t["agent"]]
    find_sessions(agents)
    for agent in agents:
        agent.pop("holder")
    return terminals, processes


def describe(entry, detail, processes):
    """Reduce one terminal's `hc ls` entry and `hc get` result to what a restore needs."""
    live = detail.get("state") == "live"
    pid = detail.get("pid")
    root = processes.get(pid) if live and pid else None
    found = find_agent(pid, processes) if root else None
    agent = None
    if found:
        holder = found["holder"]
        agent = {"client": found["client"], "process": f"{holder}@{processes[holder]['start']}",
                 "argv": exact_argv(found["pid"]), "session": None, "holder": holder}
    labels = detail.get("labels") or {}
    status = detail.get("status")
    return {
        "address": detail["address"],
        "name": detail.get("name"),
        "keep": bool(detail.get("keep")),
        "state": detail.get("state"),
        "lost": detail.get("state") == "finished" and detail.get("reason") in LOSS_REASONS,
        "where": entry.get("where") or labels.get("where"),
        "cwd": detail.get("cwd"),
        "root": f"{pid}@{root['start']}" if root else None,
        "launch": detail.get("argv"),
        "parent": detail.get("parent"),
        "notify": detail.get("notify", True),
        "outlive_parent": not detail.get("die_with_parent", True),
        "labels": labels,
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
    """pid -> parent, children, start time and argv for every process, from one ps call.

    ps joins argv with spaces, so these argvs only classify processes; the
    command a restore runs comes from exact_argv.
    """
    output = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,lstart=,args="],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"}, check=True, timeout=20).stdout
    table = {}
    for line in output.splitlines():
        fields = line.split(None, 7)
        if len(fields) < 8:
            continue
        table[int(fields[0])] = {"ppid": int(fields[1]), "start": " ".join(fields[2:7]),
                                 "argv": fields[7].split(), "children": []}
    for pid, process in sorted(table.items()):
        if process["ppid"] in table:
            table[process["ppid"]]["children"].append(pid)
    return table


_LIBC = None


def exact_argv(pid):
    """A process's argv as it was passed, from the macOS kernel; None if unreadable."""
    global _LIBC
    if _LIBC is None:
        _LIBC = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        _LIBC.sysctl.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
    name = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
    size = ctypes.c_size_t(0)
    if _LIBC.sysctl(name, 3, None, ctypes.byref(size), None, 0) != 0:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    if _LIBC.sysctl(name, 3, ctypes.cast(buffer, ctypes.c_void_p), ctypes.byref(size), None, 0) != 0:
        return None
    data = buffer.raw[:size.value]
    # argc, the executable path, NUL padding, then argc NUL-terminated words.
    argc = struct.unpack("i", data[:4])[0]
    words = data[4:].split(b"\0", 1)[-1].lstrip(b"\0").split(b"\0")
    if argc < 1 or len(words) < argc:
        return None
    return [w.decode("utf-8", "surrogateescape") for w in words[:argc]]


def find_agent(root_pid, processes):
    """The agent process closest to the terminal's root process, and its session holder."""
    queue = [root_pid]
    while queue:
        pid = queue.pop(0)
        process = processes.get(pid)
        if process is None:
            continue
        client = classify(process["argv"])
        if client:
            return {"client": client, "pid": pid, "holder": session_holder(pid, client, processes)}
        queue.extend(process["children"])
    return None


def session_holder(pid, client, processes):
    """Follow a launcher (node, npm) down to the client process that holds the session.

    A launcher's child runs the same arguments; an agent the client itself
    started, such as `codex exec` run as a tool, runs others.
    """
    holder = pid
    while True:
        args = user_args(client, processes[holder]["argv"])
        same = [c for c in processes[holder]["children"]
                if classify(processes[c]["argv"]) == client
                and user_args(client, processes[c]["argv"]) == args]
        if len(same) != 1:
            return holder
        holder = same[0]


def classify(argv):
    """Which supported client an argv starts, looking through a node or bun wrapper."""
    if not argv:
        return None
    base = os.path.basename(argv[0])
    if base in ("node", "bun") and len(argv) > 1:
        return classify(argv[1:])
    if base == "cursor-agent" or (base == "agent" and any("cursor-agent" in a for a in argv[1:4])):
        return "cursor"
    return next((client for client in ("claude", "codex", "agy") if base == client), None)


def running_sessions(terminals, processes):
    """Session -> where it runs now: a terminal address, or a process outside herdr."""
    running = {t["agent"]["session"]: t["address"] for t in terminals
               if t["state"] == "live" and t["agent"] and t["agent"]["session"]}
    known = {int(t["agent"]["process"].split("@")[0]) for t in terminals if t["agent"]}
    others = []
    for pid, process in processes.items():
        client = classify(process["argv"])
        parent = processes.get(process["ppid"])
        if not client or (parent and classify(parent["argv"]) == client):
            continue
        holder = session_holder(pid, client, processes)
        if holder not in known:
            others.append({"client": client, "holder": holder, "session": None})
    find_sessions(others)
    for agent in others:
        if agent["session"]:
            running.setdefault(agent["session"], f"process {agent['holder']}")
    return running


def find_sessions(agents):
    """Fill each agent's session ID from its client's own records."""
    open_files = lsof_paths([a["holder"] for a in agents if a["client"] in OPEN_SESSION])
    for agent in agents:
        if agent["client"] == "claude":
            agent["session"] = claude_session(agent["holder"])
            continue
        for path in open_files.get(agent["holder"], []):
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
    """pid -> open file paths, from one lsof call; empty when lsof cannot answer."""
    if not pids:
        return {}
    try:
        # lsof exits 1 when one of the processes has gone; the rest still count.
        output = subprocess.run(["lsof", "-n", "-P", "-Fpn", "-p", ",".join(map(str, pids))],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"lsof failed, so Codex, Cursor and Antigravity sessions are unknown this time: {error}",
              file=sys.stderr)
        return {}
    paths, pid = {}, None
    for line in output.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            paths.setdefault(pid, []).append(line[1:])
    return paths


# --------------------------------------------------------------------- plan


def plan(history, terminals, running, now):
    """One action per terminal whose agent herdr lost, with the reason when it is skipped.

    A kept pane lost its agent when the newest record of an earlier root
    process shows one, and no root since then has run one. A background
    terminal lost its agent when herdr ended it for one of LOSS_REASONS while
    an agent ran in it. A loss whose session ran again later, anywhere, was
    already resumed or moved, and is left out.
    """
    names = {t["name"]: t["address"] for t in terminals if t["state"] == "live" and t["name"]}
    newest_loss = max(loss_points(history, terminals), default=0)
    actions = []
    for terminal in terminals:
        found = lost_agent(history, terminal, newest_loss)
        if found and not ran_later(history, found[0], found[3]):
            actions.append(action(terminal, *found, shared_with(history, found[3]), running, names, now))
    return actions


def choose(actions, named):
    """The actions restore runs: what plan resumes, or the named terminals, never one session twice."""
    chosen = [a for a in actions if a["command"] and (not named or a["address"] in named)
              and (not a["skip"] or (a["soft"] and a["address"] in named))]
    uses = Counter(a["session"] for a in chosen)
    return [a for a in chosen if uses[a["session"]] == 1]


def loss_points(history, terminals):
    """The states that show a loss, as indexes into the history followed by the current state.

    Snapshot order, not time, places a loss: the clock can be wrong after a boot.
    """
    states = [s["terminals"] for s in history] + [terminals]
    points = []
    for k in range(1, len(states)):
        before = {t["address"]: t for t in states[k - 1]}
        if any(shows_loss(before.get(t["address"]), t) for t in states[k]):
            points.append(k)
    return points


def shows_loss(before, after):
    """Whether one terminal changed by a loss: herdr replaced a pane's shell, or ended a terminal."""
    if not before or before["state"] != "live":
        return False
    if after["keep"] and after["state"] == "live":
        return before["root"] is not None and after["root"] != before["root"]
    return after["lost"]


def lost_agent(history, terminal, newest_loss):
    """(snapshot index, seen_ms, record, agent, after an earlier loss) for this terminal, or None.

    newest_loss is the newest of loss_points: a background terminal lost
    before it was lost in an earlier loss, and nobody resumed it then.
    """
    records = [(i, s["seen_ms"], t) for i, s in enumerate(history) for t in s["terminals"]
               if t["address"] == terminal["address"]]
    records.reverse()
    if terminal["keep"] and terminal["state"] == "live":
        current = terminal["root"]
        if terminal["agent"] or (current and any(t["root"] == current and t["agent"] for _, _, t in records)):
            return None
        earlier, seen_roots = False, set()
        for i, seen, record in records:
            root = record["root"]
            # A record without a root was taken while herdr restarted the pane.
            if root is None or root == current or root in seen_roots:
                continue
            seen_roots.add(root)
            same_root = [r for r in records if r[2]["root"] == root]
            if record["agent"]:
                return i, seen, record, complete(record["agent"], same_root), earlier
            if any(r[2]["agent"] for r in same_root):
                return None  # Its agent ended before the shell did.
            earlier = True  # A shell herdr restarted after an earlier loss, never used.
        return None
    if not terminal["keep"] and terminal["state"] == "finished" and terminal["lost"]:
        live = [r for r in records if r[2]["state"] == "live" and r[2]["root"]]
        if live and live[0][2]["agent"]:
            i, seen, record = live[0]
            same_root = [r for r in live if r[2]["root"] == record["root"]]
            first_lost = next((j for j, _, t in reversed(records) if t["state"] == "finished" and t["lost"]),
                              len(history))
            return i, seen, record, complete(record["agent"], same_root), first_lost < newest_loss
    return None


def complete(agent, records):
    """Fill a session or command line one snapshot missed from other records of the same process."""
    agent = dict(agent)
    for _, _, record in records:
        other = record["agent"]
        if other and other["process"] == agent["process"]:
            for key in ("session", "argv"):
                if agent.get(key) is None and other.get(key) is not None:
                    agent[key] = other[key]
    return agent


def ran_later(history, index, agent):
    """Whether a new process ran this session after the snapshot that last saw it here.

    A process that already ran it by then shared the session; it did not resume it.
    """
    if not agent["session"]:
        return False
    runs = [session_runs(snapshot, agent["session"]) for snapshot in history]
    earlier = {process for run in runs[:index + 1] for process in run}
    return any(process not in earlier for run in runs[index + 1:] for process in run)


def shared_with(history, agent):
    """The other terminals that ran this agent's session while it did.

    Two clients on one session append two conversations to its one record, and
    a resume opens only the newest. Nothing recorded here says whose that is,
    so a guess could give one agent the other's conversation.
    """
    if not agent["session"]:
        return []
    runs = [session_runs(snapshot, agent["session"]) for snapshot in history]
    return sorted({address for run in runs if agent["process"] in run
                   for process, address in run.items() if process != agent["process"]})


def session_runs(snapshot, session):
    """process -> terminal address, for each agent that ran the session in one snapshot."""
    return {t["agent"]["process"]: t["address"] for t in snapshot["terminals"]
            if t["agent"] and t["agent"]["session"] == session}


def action(terminal, index, seen_ms, record, agent, earlier, shared, running, names, now):
    """What restore would do for one lost agent, and why it would not."""
    mode = "pane" if terminal["keep"] else "new"
    name = terminal["name"] or record["name"] or f"restored-{terminal['address']}"
    command, prompt_words, unsupported = None, 0, None
    if agent["session"] and agent["argv"]:
        try:
            command, prompt_words = resume_command(agent["client"], agent["argv"], agent["session"],
                                                   unrestored_settings(agent["client"], agent["session"]))
        except Unsupported as error:
            unsupported = str(error)
    if command and mode == "new":
        command = env_prefix(record.get("launch"), agent["client"]) + command
    skip, soft = None, False
    if mode == "pane" and not terminal["root"]:
        skip = "herdr has not restarted this pane yet; run plan again in a minute"
    elif agent["session"] in running:
        skip = f"already running in {running[agent['session']]}"
    elif mode == "new" and name in names:
        skip = f"{name} already runs in {names[name]}"
    elif not agent["session"]:
        skip = "session unknown; see the skill's fallback"
    elif not agent["argv"]:
        skip = "its command line is unknown; resume it by hand"
    elif unsupported:
        skip = f"{unsupported}; resume it by hand"
    elif shared:
        skip, soft = (f"{', '.join(shared)} ran this session at the same time, and resuming it opens only the "
                      "newest of their conversations; see \"Two terminals, one session\" in the skill"), True
    elif now - seen_ms > RECENT_LOSS_S * 1000:
        skip, soft = "lost more than a day ago", True
    elif earlier:
        skip, soft = "lost in an earlier loss and not resumed since", True
    labels = record.get("labels") or {}
    return {
        "address": terminal["address"], "mode": mode, "name": name, "index": index,
        "root": terminal["root"], "where": record.get("where"), "cwd": record["cwd"] or terminal["cwd"],
        "parent": record.get("parent"), "notify": record.get("notify", True),
        "outlive_parent": record.get("outlive_parent", False),
        "labels": {k: v for k, v in labels.items() if not k.startswith(("chorus.", "herdr.")) and k != "where"},
        "handle": labels.get("chorus.handle"), "swarm": labels.get("chorus.swarm"),
        "client": agent["client"], "session": agent["session"],
        "was_working": record.get("status") == "working", "seen_ms": seen_ms,
        "command": command, "prompt_words": prompt_words, "skip": skip, "soft": soft,
    }


class Unsupported(Exception):
    """A command line that restore cannot rebuild safely; the message says why."""


def resume_command(client, argv, session, settings):
    """The argv that resumes a session with the original command's options, verbatim.

    settings is this session's unrestored_settings: a model or effort there
    replaces the command line's, and None keeps it. Returns (argv, words of
    the first prompt left out). Raises Unsupported for an option the client
    spec does not list, or a subcommand or one-word prompt, which cannot be
    told apart.
    """
    spec = CLIENTS[client]
    args = user_args(client, argv)
    groups, prompt_words, selecting, bare_seen = [], 0, False, False
    i = 0
    while i < len(args):
        token = args[i]
        i += 1
        if token == "--":
            raise Unsupported("the command uses --")
        if not token.startswith("-") or token == "-":
            if selecting:
                continue  # The session ID or prompt of a session subcommand.
            if not bare_seen and token in spec["session_words"]:
                selecting = True
                continue
            if not bare_seen and not any(c.isspace() for c in token):
                raise Unsupported(f"subcommand or one-word prompt {token[:40]!r}")
            if not spec["prompt"]:
                raise Unsupported(f"unexpected word {token[:40]!r}")
            bare_seen = True
            prompt_words += len(token.split())
            continue
        name, has_value, inline = token.partition("=")
        if spec.get("single_dash_long") and not name.startswith("--") and len(name) > 2:
            name = "-" + name
        kind = spec["options"].get(name)
        if kind is None or (kind == "bool" and has_value):
            raise Unsupported(f"unsupported option {name}")
        taken, value = [token], inline if has_value else None
        if kind == "value" and not has_value:
            if i >= len(args):
                raise Unsupported(f"{name} has no value")
            value = args[i]
            taken.append(value)
            i += 1
        elif kind == "optional" and not has_value and i < len(args) and not args[i].startswith("-"):
            value = args[i]
            taken.append(value)
            i += 1
        elif kind == "variadic":
            while i < len(args) and not args[i].startswith("-"):
                taken.append(args[i])
                i += 1
        if name not in spec["replaced"]:
            groups.append((name, value, taken))
    model, effort = settings
    if client == "codex" and model:
        groups = [g for g in groups if g[0] not in ("-m", "--model") and not (
            g[0] in ("-c", "--config") and (g[1] or "").startswith("model_reasoning_effort"))]
        groups.append(("-m", model, ["-m", model]))
        if effort:
            groups.append(("-c", None, ["-c", f'model_reasoning_effort="{effort}"']))
    if client == "claude" and effort:
        groups = [g for g in groups if g[0] != "--effort"]
        groups.append(("--effort", effort, ["--effort", effort]))
    kept = [token for _, _, taken in groups for token in taken]
    return [spec["names"][0], *kept, *(part.format(session) for part in spec["resume"])], prompt_words


def user_args(client, argv):
    """The arguments the person typed, without a runtime's own launcher arguments."""
    args = argv[1:]
    if os.path.basename(argv[0]) in ("node", "bun"):
        args = argv[2:]
    if client == "cursor":
        scripts = [i for i, a in enumerate(args) if a.endswith(".js")]
        if scripts:
            return args[scripts[0] + 1:]
        return [a for a in args if a not in ("--disable-sigusr1", "--use-system-ca")]
    return args


def env_prefix(launch, client):
    """The `env ...` words a background terminal's launch command put before its agent."""
    if not launch or os.path.basename(launch[0]) != "env":
        return []
    i = 1
    while i < len(launch):
        word = launch[i]
        if word in ("-u", "-P", "-S"):
            i += 2  # Options that take a value.
        elif word.startswith("-") or "=" in word:
            i += 1  # Other options, and NAME=VALUE assignments.
        else:
            break
    return launch[:i] if i < len(launch) and os.path.basename(launch[i]) in CLIENTS[client]["names"] else []


def unrestored_settings(client, session):
    """The (model, effort) a session last used that its client does not restore on resume.

    Codex restores neither, and Claude Code restores only the model. The
    command line can be out of date: a person can change both while the client
    runs, and a default can change after it started. None means the client
    restores it or no record has it.
    """
    if client == "codex":
        return codex_threads().get(session, (None, None))
    if client == "claude":
        return None, claude_effort(session)
    return None, None


def claude_effort(session):
    """The effort of a Claude Code session's latest reply, from its transcript; None if it records none.

    A transcript can hold gigabytes, so this reads back from its end, in
    growing windows, until one holds a reply.
    """
    paths = glob.glob(str(HOME / f".claude/projects/*/{session}.jsonl"))
    for path in sorted(paths, key=os.path.getmtime, reverse=True):
        try:
            with open(path, "rb") as transcript:
                size, window = os.path.getsize(path), 1 << 20
                while True:
                    transcript.seek(max(0, size - window))
                    for line in reversed(transcript.read(window).splitlines()):
                        reply = claude_reply(line)
                        if reply:
                            return reply.get("effort")
                    if window >= size:
                        break
                    window *= 8
        except OSError as error:
            print(f"Effort of Claude Code session {session} unavailable, using the command line's: {error}",
                  file=sys.stderr)
    return None


def claude_reply(line):
    """A transcript line's row when it is a model reply in the main conversation, else None."""
    try:
        row = json.loads(line)
    except ValueError:
        return None  # Cut by the start of the window, or by the crash.
    if not isinstance(row, dict) or row.get("type") != "assistant" or row.get("isSidechain"):
        return None
    # Claude Code writes its own notices, such as an API error, as replies.
    return None if (row.get("message") or {}).get("model") == "<synthetic>" else row


_THREADS = None


def codex_threads():
    """Codex thread ID -> (model, reasoning effort), read-only from its newest state database."""
    global _THREADS
    if _THREADS is None:
        _THREADS = {}

        def version(path):
            match = re.search(r"state_(\d+)\.sqlite$", path)
            return int(match.group(1)) if match else -1

        databases = sorted(glob.glob(str(HOME / ".codex/state_*.sqlite")), key=version)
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


def display(argv):
    """The command as shell text, with the values of secret-looking options hidden."""
    shown, hide = [], False
    for token in argv:
        if token.startswith("-"):
            name, has_value, _ = token.partition("=")
            shown.append(f"{name}=<redacted>" if has_value and SECRET.search(token) else token)
            hide = not has_value and bool(SECRET.search(token) or token in SECRET_SHORT)
        else:
            # A value can nest a secret, as in JSON settings or a TOML table.
            shown.append("<redacted>" if hide or SECRET.search(token) else token)
            hide = False
    return shlex.join(shown)


def print_plan(history, actions):
    """A list a person or an agent can check before restore."""
    if history:
        print(f"Newest snapshot: {clock(history[-1]['seen_ms'])} "
              f"({len(history)} kept in {SNAPSHOTS}).")
    else:
        print(f"No snapshots in {SNAPSHOTS}: install the LaunchAgent (see the skill).")
    errors = JOB_LOG.read_text().strip().splitlines() if JOB_LOG.exists() else []
    if errors:
        print("The snapshot job's latest run reported:\n  " + "\n  ".join(errors[-3:]))
    if not actions:
        print("Nothing to restore: no terminal lost an agent session.")
        return
    for a in actions:
        target = f"in {a['address']} ({a['where'] or 'no tab'})" if a["mode"] == "pane" else \
            f"in a new background terminal named {a['name']} (was {a['address']})"
        print(f"\n{a['address']}: {a['client']} session {a['session'] or 'unknown'}, "
              f"Chorus handle {a['handle'] or 'none'}, last seen {clock(a['seen_ms'])}")
        if a["skip"]:
            print(f"  SKIP{' (name it to restore it anyway)' if a['soft'] else ''}: {a['skip']}")
        else:
            print(f"  resume {target}")
        if a["command"]:
            print(f"  $ {display(a['command'])}")
        if a["prompt_words"]:
            print(f"  left out: the first prompt ({a['prompt_words']} words), which the session holds")


# ------------------------------------------------------------------ restore


def restore(actions):
    """Start each session, message it once it takes input, then check that it rejoined Chorus."""
    if not actions:
        print("Nothing to restore.")
        return 0
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(STATE / ".restore.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("Another restore is running; wait for it, then run plan again.")
            return 1
        for a in actions:
            start(a)
        started = [a for a in actions if a.get("terminal")]
        bring_up(started)
        wait_rejoined([a for a in started if a.get("messaged") and a["handle"]])
    print("\nResult:")
    for a in actions:
        print(f"  {a['address']} -> {a.get('terminal', '-')}: {a['client']} "
              f"{a['handle'] or ''} {a['result']}")
    return 0 if all(a["result"] in SUCCESS for a in actions) else 1


def start(a):
    """Type the command into its pane, or start a background terminal; record the outcome."""
    if a["mode"] == "pane":
        detail = hc_get(a["address"])
        problem = pane_problem(a, detail, process_table())
        if problem:
            a["result"] = f"not started: {problem}"
            print(f"{a['address']}: {a['result']}", flush=True)
            return
        a["baseline_ms"] = detail.get("status_ms")
        a["old_bound"] = (detail.get("labels") or {}).get("chorus.bound")
        # From inside an hc terminal, hc send tags text as a message, which a
        # shell cannot parse, so the shell command goes untagged.
        untagged = {k: v for k, v in os.environ.items() if k not in ("HC_TERMINAL_ID", "HC_SCOPE")}
        result = hc("send", a["address"], shlex.join(a["command"]), env=untagged, timeout=90)
        terminal = a["address"] if result.returncode == 0 else None
    else:
        parent = a["parent"] if a["parent"] and (hc_get(a["parent"]) or {}).get("state") == "live" else None
        args = ["run", "--bg", "--json", "--name", a["name"], "--cwd", a["cwd"]]
        if parent:
            args += ["--parent", parent] + (["--outlive-parent"] if a["outlive_parent"] else [])
        else:
            args.append("--no-parent")
        if not a["notify"]:
            args.append("--no-notify")
        for key, value in sorted(a["labels"].items()):
            args += ["--label", f"{key}={value}"]
        result = hc(*args, "--", *a["command"])
        try:
            terminal = json.loads(result.stdout)["address"] if result.returncode == 0 else None
        except (ValueError, KeyError):
            terminal = None
        a["baseline_ms"], a["old_bound"] = None, None
    if not terminal:
        a["result"] = f"not started: {(result.stderr or result.stdout).strip() or 'hc gave no terminal'}"
        print(f"{a['address']}: {a['result']}", flush=True)
        return
    a["terminal"] = terminal
    print(f"{a['address']}: started {a['client']} {a['session']} in {terminal}", flush=True)


def pane_problem(a, detail, processes):
    """Why restore must not type into this pane now, or None."""
    if not detail or detail.get("state") != "live":
        return "the pane is gone"
    pid = detail.get("pid")
    root = processes.get(pid)
    if not root or f"{pid}@{root['start']}" != a["root"]:
        return "its shell changed since plan; run plan again"
    foreground = detail.get("foreground") or {}
    if foreground.get("pid") != pid:
        return f"it runs {foreground.get('name') or 'another program'} instead of waiting at its shell prompt"
    return None


def bring_up(actions):
    """Wait until each started client takes input, then message it at once."""
    deadline = time.monotonic() + READY_TIMEOUT_S
    pending = list(actions)
    screens = {}
    while pending and time.monotonic() < deadline:
        time.sleep(POLL_S)
        processes = process_table()
        for a in list(pending):
            detail = hc_get(a["terminal"]) or {}
            screen = hc("read", a["terminal"], "--lines", "0").stdout
            status = detail.get("status") or {}
            status = status.get("state") if isinstance(status, dict) else status
            if a["baseline_ms"] is not None and (detail.get("status_ms") or 0) <= a["baseline_ms"]:
                status = None  # Left over from before the agent started.
            agent = find_agent(detail.get("pid"), processes) if detail.get("pid") else None
            step = readiness(a["client"], status, screen, screens.get(a["terminal"]),
                             bool(agent and agent["client"] == a["client"]))
            screens[a["terminal"]] = screen
            if step == "menu" and not a.get("answered"):
                hc("keys", a["terminal"], "down")
                hc("keys", a["terminal"], "enter")
                a["answered"] = True
                screens.pop(a["terminal"], None)
            elif step == "ready":
                pending.remove(a)
                send_message(a)
    for a in pending:
        last = [line.strip() for line in screens.get(a["terminal"], "").splitlines() if line.strip()][-3:]
        a["result"] = "started but not ready (no agent running, a prompt, or still loading); " \
                      "its screen ends: " + " | ".join(last)


def readiness(client, status, screen, previous, agent_running):
    """The next step for one starting agent: "wait", "menu" (Claude Code's resume question) or "ready".

    A client that reports its status is ready when idle. One that does not is
    ready when its screen has stopped changing and shows its input line.
    Anything else, such as a dialog or a shell, waits, and is reported.
    """
    if not agent_running:
        return "wait"
    if RESUME_MENU in screen:
        return "menu"
    if status in ("idle", "done"):
        return "ready"
    if status is not None or screen != previous or client not in PROMPT_LINE:
        return "wait"
    tail = [line for line in screen.splitlines() if line.strip()][-6:]
    return "ready" if any(PROMPT_LINE[client].search(line) for line in tail) else "wait"


def send_message(a):
    """Tell a resumed agent what happened; leave an idle agent outside Chorus as it was."""
    text = rejoin_message(a)
    if not text:
        a["result"] = "resumed"
        return
    sent = hc("send", a["terminal"], text, timeout=90)
    if sent.returncode != 0:
        a["result"] = f"resumed, but herdr refused the message: {(sent.stderr or sent.stdout).strip()}"
        return
    if a["client"] == "cursor":
        # Cursor pastes the text into its input box; Enter submits it.
        time.sleep(2)
        hc("keys", a["terminal"], "enter")
    a["messaged"] = True
    a["result"] = "resumed and told to rejoin Chorus" if a["handle"] else "resumed and told to resume its work"
    print(f"{a['address']}: {a['result']}", flush=True)


def rejoin_message(a):
    """What a resumed agent is told, or None to leave an idle non-Chorus agent as it was."""
    if a["mode"] == "pane":
        where = f"in the same terminal, {a['terminal']}"
    else:
        where = f"in a new terminal, {a['terminal']}, named {a['name']}, because the old one ended"
    opening = (f"From the herdr restore script, not the user: herdr lost this terminal after "
               f"{clock(a['seen_ms'])} and resumed your session {where}.")
    recheck = "Recheck the live state of any branch, pull request or CI run before you act on it."
    if a["handle"]:
        return (f"{opening} Rejoin Chorus in swarm {a['swarm']} as {a['handle']}, with the same model "
                f"and channels. Read what you missed and the latest pin, keep one watcher, and resume "
                f"your work. {recheck}")
    if a["was_working"]:
        return f"{opening} You were working when it stopped: resume that work. {recheck}"
    return None


def wait_rejoined(actions):
    """Chorus labels a terminal with the handle and pid of the agent that joined from it."""
    deadline = time.monotonic() + REJOIN_TIMEOUT_S
    pending = list(actions)
    while pending and time.monotonic() < deadline:
        time.sleep(10)
        for a in list(pending):
            detail = hc_get(a["terminal"]) or {}
            labels = detail.get("labels") or {}
            foreground = (detail.get("foreground") or {}).get("pid")
            bound = labels.get("chorus.bound")
            if (labels.get("chorus.handle") == a["handle"] and foreground
                    and bound == str(foreground) and bound != a["old_bound"]):
                a["result"] = "resumed, rejoined Chorus"
                pending.remove(a)
    for a in pending:
        a["result"] = "resumed and told to rejoin, but Chorus has not confirmed it; read its screen"


def hc(*args, env=None, timeout=60):
    """Run one hc action; a timeout comes back as a failed result, not an exception."""
    try:
        return subprocess.run(["hc", *args], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(["hc", *args], 124, "", f"hc {args[0]} timed out after {timeout} s")


def hc_get(address):
    """One terminal's `hc get` result, or None when it is gone or herdr does not answer."""
    result = hc("get", address, "--json", timeout=20)
    try:
        return json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        return None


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
        "StandardErrorPath": str(JOB_LOG),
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
