"""Preview or prune old inactive agent step logs and Codex session transcripts."""

import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import time


DEFAULT_DAYS = 14
JOB_LABEL = "local.agent-history-cleanup"


def open_paths():
    """Return every file and ancestor directory currently open in a local process."""
    result = subprocess.run(["lsof", "-nP", "-F0n"], capture_output=True, text=True,
                            errors="surrogateescape", timeout=30)
    opened = set()
    if result.returncode != 0:
        return opened
    for field in result.stdout.split("\0"):
        value = field.lstrip("\n")
        if value.startswith("n/"):
            path = Path(value[1:].removeprefix("/System/Volumes/Data"))
            opened.update((path, *path.parents))
    return opened


def newest_mtime(directory):
    """Return the newest mtime under directory without following symlinks."""
    newest = directory.lstat().st_mtime
    for root, dirs, files in os.walk(directory, followlinks=False):
        for name in (*dirs, *files):
            try:
                newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
            except OSError:
                continue
    return newest


def dir_bytes(directory):
    """Return allocated bytes under directory."""
    total = 0
    for root, _, files in os.walk(directory, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_blocks * 512
            except OSError:
                continue
    return total


def scan_gemini_brains(home, cutoff, opened):
    """Find .system_generated directories inside completely idle brain conversations."""
    candidates = []
    for base in (home / ".gemini/antigravity-cli/brain", home / ".gemini/antigravity/brain"):
        if not base.is_dir():
            continue
        for conv in sorted(base.iterdir()):
            if not conv.is_dir() or conv.is_symlink():
                continue
            sg = conv / ".system_generated"
            if not sg.is_dir() or sg.is_symlink():
                continue
            if conv in opened or sg in opened:
                continue
            if newest_mtime(conv) >= cutoff:
                continue
            candidates.append((sg, True, dir_bytes(sg)))
    return candidates


def scan_codex_sessions(home, cutoff, opened):
    """Find old inactive Codex .jsonl session files (never touches SQLite DBs)."""
    candidates = []
    root = home / ".codex/sessions"
    if not root.is_dir():
        return candidates
    for dirpath, _, files in os.walk(root, followlinks=False):
        for name in sorted(files):
            if not name.endswith(".jsonl"):
                continue
            fp = Path(dirpath) / name
            if fp.is_symlink() or fp in opened:
                continue
            try:
                st = fp.lstat()
            except OSError:
                continue
            if st.st_mtime < cutoff:
                candidates.append((fp, False, st.st_blocks * 512))
    return candidates


def agent_plist(days, state_dir):
    """Generate a weekly Sunday 03:15 LaunchAgent plist for pruning old agent history."""
    path = os.pathsep.join(entry for entry in os.get_exec_path() if Path(entry).is_absolute())
    return plistlib.dumps({
        "Label": JOB_LABEL,
        "ProgramArguments": [sys.executable, "-B", str(Path(__file__).resolve()),
                             "--days", str(days), "--apply"],
        "EnvironmentVariables": {"PATH": path},
        "StandardOutPath": str(state_dir / "agent-history-latest.jsonl"),
        "StandardErrorPath": str(state_dir / "agent-history-stderr.log"),
        "StartCalendarInterval": {"Weekday": 0, "Hour": 3, "Minute": 15},
        "Umask": 0o077,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Retention window in days.")
    parser.add_argument("--apply", action="store_true", help="Remove eligible old logs/sessions.")
    parser.add_argument("--launch-agent", action="store_true", help="Print weekly LaunchAgent plist.")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")

    home = Path.home().resolve()
    state_dir = home / ".config/workspace-cleanup"
    if args.launch_agent:
        sys.stdout.buffer.write(agent_plist(args.days, state_dir))
        return 0

    cutoff = time.time() - args.days * 86400
    opened = open_paths()
    candidates = scan_gemini_brains(home, cutoff, opened) + scan_codex_sessions(home, cutoff, opened)
    removed = 0
    reclaimed_bytes = 0
    for path, is_dir, size_bytes in candidates:
        if args.apply:
            try:
                if is_dir:
                    shutil.rmtree(path)
                else:
                    path.unlink()
                removed += 1
                reclaimed_bytes += size_bytes
                print(json.dumps({"event": "removed", "path": str(path), "bytes": size_bytes}))
            except OSError as error:
                print(json.dumps({"event": "error", "path": str(path), "reason": str(error)}))
        else:
            reclaimed_bytes += size_bytes
            print(json.dumps({"event": "eligible", "path": str(path), "bytes": size_bytes}))
    print(json.dumps({
        "event": "summary",
        "mode": "apply" if args.apply else "preview",
        "days": args.days,
        "candidates": len(candidates),
        "removed": removed,
        "bytes": reclaimed_bytes,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
