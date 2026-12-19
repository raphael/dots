"""Check which lost agent sessions the herdr restore plan resumes, and how.

Run with: python3 -B -m unittest tests/test_herdr_agents.py
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/skills/restore-herdr-agents"))
import herdr_agents as herdr

HOUR_MS = 3600 * 1000
NOW = 1_000 * HOUR_MS
CLAUDE = "11111111-2222-3333-4444-555555555555"
CODEX = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def terminal(address, root, agent=None, keep=True, state="live", lost=False, name=None,
             chorus=None, status=None):
    """One terminal record in the shape `describe` produces."""
    return {"address": address, "name": name, "keep": keep, "state": state, "lost": lost,
            "where": "space / tab", "cwd": "/work", "root": root, "chorus": chorus or {},
            "status": status, "agent": agent}


def claude(session=CLAUDE, *args):
    """A Claude Code agent record."""
    return {"client": "claude", "argv": ["claude", "--dangerously-skip-permissions", *args],
            "session": session}


def codex(session=CODEX):
    """A Codex agent record started from an explicit resume."""
    return {"client": "codex",
            "argv": ["/opt/codex/bin/codex", "--no-daemon", "-m", "old-model", "-c",
                     'model_reasoning_effort="low"', "resume", "01234567-89ab-cdef-0123-456789abcdef"],
            "session": session}


def snapshot(seen_ms, *terminals):
    """A history entry last confirmed at seen_ms."""
    return {"since_ms": seen_ms, "seen_ms": seen_ms, "terminals": list(terminals)}


class PlanTests(unittest.TestCase):
    """Each case is one terminal before and after a loss."""

    def setUp(self):
        patcher = patch.object(herdr, "codex_threads", return_value={CODEX: ("new-model", "high")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pane_with_a_new_root_resumes_its_agent_in_place(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(), chorus={
            "chorus.handle": "lead", "chorus.swarm": "team"}, status="working"))]
        [action] = herdr.plan(history, [terminal("t1", "20@b")], NOW)
        self.assertEqual(("pane", None), (action["mode"], action["skip"]))
        self.assertEqual(["claude", "--dangerously-skip-permissions", "--resume", CLAUDE], action["command"])
        self.assertEqual("lead", action["chorus"]["chorus.handle"])
        self.assertTrue(action["was_working"])

    def test_pane_is_left_alone_when_its_agent_had_already_exited(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "10@a"))]
        self.assertEqual([], herdr.plan(history, [terminal("t1", "20@b")], NOW))

    def test_pane_is_left_alone_once_its_new_shell_ran_an_agent(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "20@b", claude("99999999-2222-3333-4444-555555555555")))]
        self.assertEqual([], herdr.plan(history, [terminal("t1", "20@b")], NOW))

    def test_pane_with_the_same_root_was_not_lost(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude()))]
        self.assertEqual([], herdr.plan(history, [terminal("t1", "10@a")], NOW))

    def test_lost_background_terminal_restarts_under_its_name_with_the_thread_model(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker"))]
        current = [terminal("t2", None, keep=False, state="finished", lost=True, name="worker")]
        [action] = herdr.plan(history, current, NOW)
        self.assertEqual(("new", "worker", None), (action["mode"], action["name"], action["skip"]))
        self.assertEqual(["codex", "--no-daemon", "-m", "new-model", "-c", 'model_reasoning_effort="high"',
                          "resume", CODEX], action["command"])

    def test_background_terminal_that_exited_normally_is_not_restored(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False))]
        current = [terminal("t2", None, keep=False, state="finished", lost=False)]
        self.assertEqual([], herdr.plan(history, current, NOW))

    def test_unnamed_background_terminal_gets_a_name_that_is_not_an_address(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False))]
        current = [terminal("t2", None, keep=False, state="finished", lost=True)]
        [action] = herdr.plan(history, current, NOW)
        self.assertEqual("restored-t2", action["name"])

    def test_skips(self):
        """Each reason a found loss is listed but not resumed."""
        lost_codex = [terminal("t2", None, keep=False, state="finished", lost=True, name="worker")]
        cases = {
            "already running in t9": (
                [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude()))],
                [terminal("t1", "20@b"), terminal("t9", "90@b", claude())]),
            "worker already runs in t8": (
                [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker"))],
                lost_codex + [terminal("t8", "80@b", None, keep=False, name="worker")]),
            "lost more than a day ago": (
                [snapshot(NOW - 25 * HOUR_MS, terminal("t1", "10@a", claude()))],
                [terminal("t1", "20@b")]),
            "session unknown": (
                [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(session=None)))],
                [terminal("t1", "20@b")]),
        }
        for reason, (history, current) in cases.items():
            with self.subTest(reason):
                [action] = [a for a in herdr.plan(history, current, NOW) if a["address"] in ("t1", "t2")]
                self.assertTrue(action["skip"].startswith(reason), action["skip"])


class ResumeCommandTests(unittest.TestCase):
    """Each client keeps known flags, replaces session selection, and reports the rest."""

    def test_commands(self):
        cases = [
            ({"client": "claude", "session": CLAUDE,
              "argv": ["claude", "--model", "opus", "--resume", "old", "fix the bug", "--continue"]},
             ["claude", "--model", "opus", "--resume", CLAUDE], ["fix the bug"]),
            ({"client": "cursor", "session": CLAUDE,
              "argv": ["/bin/agent", "--disable-sigusr1", "/opt/cursor-agent/index.js", "--force",
                       f"--resume={CODEX}", "--api-key", "secret"]},
             ["agent", "--force", f"--resume={CLAUDE}"], ["--api-key", "secret"]),
            ({"client": "agy", "session": CLAUDE,
              "argv": ["agy", "--dangerously-skip-permissions", "--conversation", "old"]},
             ["agy", "--dangerously-skip-permissions", "--conversation", CLAUDE], []),
            ({"client": "codex", "session": CODEX,
              "argv": ["node", "/opt/bin/codex", "--dangerously-bypass-approvals-and-sandbox", "-m", "m1",
                       "resume", "--last"]},
             ["codex", "--dangerously-bypass-approvals-and-sandbox", "-m", "m1", "resume", CODEX], []),
        ]
        for agent, command, dropped in cases:
            with self.subTest(agent["client"]):
                self.assertEqual((command, dropped), herdr.resume_command(agent, {}))

    def test_unknown_session_has_no_command(self):
        self.assertEqual((None, []), herdr.resume_command(claude(session=None), {}))


class SnapshotTests(unittest.TestCase):
    """History grows only when something other than a status changed."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        patcher = patch.object(herdr, "SNAPSHOTS", Path(temporary.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_status_change_updates_the_newest_file_and_other_changes_add_one(self):
        herdr.record_snapshot([terminal("t1", "10@a", claude(), status="working")], 1)
        herdr.record_snapshot([terminal("t1", "10@a", claude(), status="idle")], 2)
        self.assertEqual(["000000001.json"], sorted(p.name for p in herdr.SNAPSHOTS.iterdir()))
        newest = json.loads((herdr.SNAPSHOTS / "000000001.json").read_text())
        self.assertEqual((1, 2, "idle"), (newest["since_ms"], newest["seen_ms"],
                                          newest["terminals"][0]["status"]))
        herdr.record_snapshot([terminal("t1", "20@b")], 0)
        self.assertEqual(2, len(herdr.load_history()))
        self.assertIsNone(herdr.load_history()[-1]["terminals"][0]["agent"])

    def test_oldest_files_are_pruned(self):
        with patch.object(herdr, "KEEP_SNAPSHOTS", 2):
            for root in ("1@a", "2@a", "3@a"):
                herdr.record_snapshot([terminal("t1", root)], 1)
        self.assertEqual(["000000002.json", "000000003.json"],
                         sorted(p.name for p in herdr.SNAPSHOTS.iterdir()))


class MessageTests(unittest.TestCase):
    """Agents in Chorus rejoin; others are nudged only if they were working."""

    def action(self, chorus=None, working=False):
        return {"mode": "pane", "terminal": "t1", "name": None, "address": "t1", "seen_ms": NOW,
                "chorus": chorus or {}, "was_working": working}

    def test_messages(self):
        joined = herdr.rejoin_message(self.action({"chorus.handle": "lead", "chorus.swarm": "team"}))
        self.assertIn("Rejoin Chorus in swarm team as lead", joined)
        self.assertIn("resume that work", herdr.rejoin_message(self.action(working=True)))
        self.assertIsNone(herdr.rejoin_message(self.action()))


if __name__ == "__main__":
    unittest.main()
