"""Verify agent history pruning keeps active conversations, artifacts, and SQLite DBs."""

import os
from pathlib import Path
import plistlib
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config"))
import agent_history_cleanup as ahc


class AgentHistoryCleanupTests(unittest.TestCase):
    """Exercise brain and Codex session pruning in an isolated temp home."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.old = time.time() - 20 * 86400
        self.cutoff = time.time() - 14 * 86400

    def test_prunes_only_old_idle_system_generated_and_preserves_artifacts(self):
        brain = self.home / ".gemini/antigravity-cli/brain"
        idle_conv = brain / "idle-conv"
        idle_sg = idle_conv / ".system_generated/steps"
        idle_sg.mkdir(parents=True)
        step = idle_sg / "out.txt"
        step.write_text("log\n")
        artifact = idle_conv / "ux_overhaul_work_index.md"
        artifact.write_text("# Index\n")
        for p in (step, idle_sg, idle_conv / ".system_generated", artifact, idle_conv):
            os.utime(p, (self.old, self.old))

        active_conv = brain / "active-conv"
        active_sg = active_conv / ".system_generated"
        active_sg.mkdir(parents=True)
        (active_sg / "recent.txt").write_text("active\n")

        cands = ahc.scan_gemini_brains(self.home, self.cutoff, set())
        self.assertEqual([c[0] for c in cands], [idle_conv / ".system_generated"])
        # Open process protects even an old idle conversation.
        self.assertEqual(ahc.scan_gemini_brains(self.home, self.cutoff, {idle_conv}), [])

    def test_prunes_only_old_unopened_codex_jsonl_and_ignores_sqlite(self):
        sessions = self.home / ".codex/sessions/2026/11"
        sessions.mkdir(parents=True)
        old_jsonl = sessions / "old.jsonl"
        old_jsonl.write_text("{}\n")
        os.utime(old_jsonl, (self.old, self.old))
        new_jsonl = sessions / "new.jsonl"
        new_jsonl.write_text("{}\n")
        sqlite_file = self.home / ".codex/thread_history_1.sqlite"
        sqlite_file.write_text("db\n")
        os.utime(sqlite_file, (self.old, self.old))

        cands = ahc.scan_codex_sessions(self.home, self.cutoff, set())
        self.assertEqual([c[0] for c in cands], [old_jsonl])
        self.assertEqual(ahc.scan_codex_sessions(self.home, self.cutoff, {old_jsonl}), [])

    def test_launch_agent_plist_schedule_and_logs(self):
        state = self.home / ".config/workspace-cleanup"
        plist = plistlib.loads(ahc.agent_plist(14, state))
        self.assertEqual(plist["StartCalendarInterval"], {"Weekday": 0, "Hour": 3, "Minute": 15})
        self.assertEqual(plist["ProgramArguments"][-3:], ["--days", "14", "--apply"])
        self.assertEqual(plist["StandardErrorPath"], str(state / "agent-history-stderr.log"))
        self.assertNotIn("RunAtLoad", plist)


if __name__ == "__main__":
    unittest.main()
