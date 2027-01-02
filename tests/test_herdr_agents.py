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
TEAM = {"chorus.handle": "lead", "chorus.swarm": "team", "chorus.bound": "11"}


def terminal(address, root, agent=None, keep=True, state="live", lost=False, name=None,
             labels=None, status=None, launch=None):
    """One terminal record in the shape `describe` produces."""
    return {"address": address, "name": name, "keep": keep, "state": state, "lost": lost,
            "where": "space / tab", "cwd": "/work", "root": root, "launch": launch,
            "parent": None, "notify": True, "outlive_parent": False, "labels": labels or {},
            "status": status, "agent": agent}


def claude(session=CLAUDE, process="11@a", *args):
    """A Claude Code agent record."""
    return {"client": "claude", "process": process, "session": session,
            "argv": ["claude", "--dangerously-skip-permissions", *args]}


def codex(session=CODEX, process="31@a"):
    """A Codex agent record started from an explicit resume."""
    return {"client": "codex", "process": process, "session": session,
            "argv": ["/opt/codex/bin/codex", "--no-daemon", "-m", "old-model", "-c",
                     'model_reasoning_effort="low"', "resume", "01234567-89ab-cdef-0123-456789abcdef"]}


def snapshot(seen_ms, *terminals):
    """A history entry last confirmed at seen_ms."""
    return {"since_ms": seen_ms, "seen_ms": seen_ms, "terminals": list(terminals)}


def lost_worker(**fields):
    """The worker background terminal after herdr ended it in a loss."""
    return terminal("t2", None, **{"keep": False, "state": "finished", "lost": True, "name": "worker", **fields})


class PlanTests(unittest.TestCase):
    """Each case is one terminal's history and its state after a loss."""

    def setUp(self):
        for patcher in (patch.object(herdr, "codex_threads", return_value={CODEX: ("new-model", "high")}),
                        patch.object(herdr, "claude_effort", return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def plan(self, history, current, running=None):
        return herdr.plan(history, current, running or {}, NOW)

    def test_pane_with_a_new_root_resumes_its_agent_in_place(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(), labels=TEAM, status="working"))]
        [action] = self.plan(history, [terminal("t1", "20@b")])
        self.assertEqual(("pane", None, "lead"), (action["mode"], action["skip"], action["handle"]))
        self.assertEqual(["claude", "--dangerously-skip-permissions", "--resume", CLAUDE], action["command"])
        self.assertTrue(action["was_working"])

    def test_pane_is_left_alone_when_its_agent_had_already_exited(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "10@a"))]
        self.assertEqual([], self.plan(history, [terminal("t1", "20@b")]))

    def test_pane_is_left_alone_once_its_new_shell_ran_an_agent(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "20@b", claude(process="21@b")))]
        self.assertEqual([], self.plan(history, [terminal("t1", "20@b")]))

    def test_pane_with_the_same_root_was_not_lost(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude()))]
        self.assertEqual([], self.plan(history, [terminal("t1", "10@a")]))

    def test_a_snapshot_taken_while_herdr_restarted_the_pane_is_ignored(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS + 1, terminal("t1", None))]
        [action] = self.plan(history, [terminal("t1", "20@b")])
        self.assertIsNone(action["skip"])

    def test_a_second_loss_before_any_restore_is_listed_for_restore_by_name(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "20@b"))]
        [action] = self.plan(history, [terminal("t1", "30@c")])
        self.assertEqual((CLAUDE, True), (action["session"], action["soft"]))
        self.assertTrue(action["skip"].startswith("lost in an earlier loss"), action["skip"])

    def test_a_snapshot_that_missed_the_session_uses_another_of_the_same_process(self):
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude())),
                   snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(session=None)))]
        [action] = self.plan(history, [terminal("t1", "20@b")])
        self.assertEqual((CLAUDE, None), (action["session"], action["skip"]))

    def test_lost_background_terminal_restarts_under_its_name_with_the_thread_model(self):
        labels = {**TEAM, "role": "worker"}
        launch = ["env", "-u", "TOKEN", "CODEX_HOME=/x/codex", "codex", "--no-daemon"]
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker",
                                                    labels=labels, launch=launch))]
        [action] = self.plan(history, [lost_worker()])
        self.assertEqual(("new", "worker", None), (action["mode"], action["name"], action["skip"]))
        self.assertEqual(["env", "-u", "TOKEN", "CODEX_HOME=/x/codex", "codex", "--no-daemon", "-m", "new-model",
                          "-c", 'model_reasoning_effort="high"', "resume", CODEX], action["command"])
        self.assertEqual({"role": "worker"}, action["labels"])

    def test_a_background_terminal_left_out_after_one_loss_is_listed_after_the_next(self):
        """Loss 1 ended the worker and nobody resumed it; loss 2 then replaced a pane's shell."""
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a"),
                            terminal("t2", "30@a", codex(), keep=False, name="worker")),
                   snapshot(NOW - HOUR_MS, terminal("t1", "10@a"), lost_worker())]
        [action] = self.plan(history, [terminal("t1", "20@b"), lost_worker()])
        self.assertEqual(("lost in an earlier loss and not resumed since", True), (action["skip"], action["soft"]))
        [action] = self.plan(history, [terminal("t1", "10@a"), lost_worker()])
        self.assertIsNone(action["skip"])

    def test_background_terminal_that_was_not_lost_is_not_restored(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker"))]
        self.assertEqual([], self.plan(history, [lost_worker(lost=False)]))

    def test_unnamed_background_terminal_gets_a_name_that_is_not_an_address(self):
        history = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False))]
        [action] = self.plan(history, [lost_worker(name=None)])
        self.assertEqual("restored-t2", action["name"])

    def test_a_session_that_ran_again_after_the_loss_is_left_out(self):
        """Restored once as t3 and then quit: the old terminal must not bring it back."""
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker")),
                   snapshot(NOW - HOUR_MS, lost_worker(),
                            terminal("t3", "40@b", codex(process="41@b"), keep=False, name="worker"))]
        current = [lost_worker(), terminal("t3", None, keep=False, state="finished", name="worker")]
        self.assertEqual([], self.plan(history, current))

    def test_two_terminals_on_one_session_resume_only_the_one_the_person_names(self):
        """Resuming opens one of the two conversations, whenever each terminal was lost."""
        t1, t3 = terminal("t1", "10@a", claude()), terminal("t3", "30@a", claude(process="31@a"))
        both = snapshot(NOW - 2 * HOUR_MS, t1, t3)
        current = [terminal("t1", "20@b"), terminal("t3", "40@b")]
        cases = [
            ("lost together", [both], ["t1", "t3"]),
            ("lost one after the other", [both, snapshot(NOW - HOUR_MS, terminal("t1", "20@b"), t3)], ["t1", "t3"]),
            ("the other agent quit first", [both, snapshot(NOW - HOUR_MS, t1, terminal("t3", "30@a"))], ["t1"]),
        ]
        for label, history, lost in cases:
            with self.subTest(label):
                actions = self.plan(history, current)
                self.assertEqual([(address, True) for address in lost], [(a["address"], a["soft"]) for a in actions])
                self.assertTrue(actions[0]["skip"].startswith("t3 ran this session at the same time"),
                                actions[0]["skip"])
                self.assertEqual([], herdr.choose(actions, set()))
                self.assertEqual(["t1"], [a["address"] for a in herdr.choose(actions, {"t1"})])
                if len(lost) == 2:
                    self.assertEqual([], herdr.choose(actions, {"t1", "t3"}))

    def test_a_lost_terminal_is_listed_while_another_still_runs_its_session(self):
        t3 = terminal("t3", "30@a", claude(process="31@a"))
        history = [snapshot(NOW - 2 * HOUR_MS, terminal("t1", "10@a", claude()), t3),
                   snapshot(NOW - HOUR_MS, terminal("t1", "20@b"), t3)]
        [action] = self.plan(history, [terminal("t1", "20@b"), t3], {CLAUDE: "t3"})
        self.assertEqual(("already running in t3", False), (action["skip"], action["soft"]))

    def test_skips(self):
        """Each reason a found loss is listed but not resumed."""
        pane_loss = [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude()))]
        worker_loss = [snapshot(NOW - HOUR_MS, terminal("t2", "30@a", codex(), keep=False, name="worker"))]
        cases = {
            "already running in t9": (pane_loss, [terminal("t1", "20@b")], {CLAUDE: "t9"}),
            "worker already runs in t8": (
                worker_loss, [lost_worker(), terminal("t8", "80@b", keep=False, name="worker")], {}),
            "herdr has not restarted this pane yet": (pane_loss, [terminal("t1", None)], {}),
            "lost more than a day ago": (
                [snapshot(NOW - 25 * HOUR_MS, terminal("t1", "10@a", claude()))], [terminal("t1", "20@b")], {}),
            "session unknown": (
                [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(session=None)))],
                [terminal("t1", "20@b")], {}),
            "unsupported option --print": (
                [snapshot(NOW - HOUR_MS, terminal("t1", "10@a", claude(CLAUDE, "11@a", "--print")))],
                [terminal("t1", "20@b")], {}),
        }
        for reason, (history, current, running) in cases.items():
            with self.subTest(reason):
                skips = [a["skip"] for a in self.plan(history, current, running) if a["skip"]]
                self.assertEqual(1, len(skips), skips)
                self.assertTrue(skips[0].startswith(reason), skips[0])


class ResumeCommandTests(unittest.TestCase):
    """Each client keeps every option verbatim and replaces only the session and first prompt."""

    def test_commands(self):
        restricted = ["--disallowedTools", "Bash(git push:*)", "Edit", "--strict-mcp-config",
                      "--mcp-config", "a.json", "b.json", "--effort", "high"]
        cases = [
            ("claude", ["claude", "--model", "opus", "--resume", "old", "fix the bug", "--continue"],
             ["claude", "--model", "opus", "--resume", CLAUDE], 3),
            ("claude", ["claude", "--effort", "low", "--model", "opus"],
             ["claude", "--model", "opus", "--effort", "xhigh", "--resume", CLAUDE], 0, (None, "xhigh")),
            ("claude", ["claude", *restricted, "--resume", "old"],
             ["claude", *restricted, "--resume", CLAUDE], 0),
            ("cursor", ["/bin/agent", "--disable-sigusr1", "/opt/cursor-agent/index.js", "--force",
                        "--sandbox", "enabled", "--mode", "plan", "--api-key", "secret", f"--resume={CODEX}"],
             ["agent", "--force", "--sandbox", "enabled", "--mode", "plan", "--api-key", "secret",
              f"--resume={CLAUDE}"], 0),
            ("agy", ["agy", "--dangerously-skip-permissions", "--sandbox", "-mode", "plan", "--conversation", "old"],
             ["agy", "--dangerously-skip-permissions", "--sandbox", "-mode", "plan", "--conversation", CLAUDE], 0),
            ("codex", ["node", "/opt/bin/codex", "--dangerously-bypass-approvals-and-sandbox", "--model=m1",
                       "-c", 'model_reasoning_effort="low"', "-s", "read-only", "resume", "--last"],
             ["codex", "--dangerously-bypass-approvals-and-sandbox", "-s", "read-only", "-m", "new-model",
              "-c", 'model_reasoning_effort="high"', "resume", CODEX], 0),
        ]
        for client, argv, command, prompt_words, *settings in cases:
            with self.subTest(argv):
                session = CODEX if client == "codex" else CLAUDE
                [last_used] = settings or [("new-model", "high") if client == "codex" else (None, None)]
                self.assertEqual((command, prompt_words), herdr.resume_command(client, argv, session, last_used))

    def test_commands_restore_cannot_rebuild_are_refused(self):
        cases = [
            ("claude", ["claude", "--print", "hello there"]),
            ("codex", ["codex", "exec", "fix the bug"]),
            ("agy", ["agy", "hello"]),
            ("cursor", ["agent", "--model"]),
        ]
        for client, argv in cases:
            with self.subTest(argv), self.assertRaises(herdr.Unsupported):
                herdr.resume_command(client, argv, CLAUDE, (None, None))

    def test_display_hides_secret_values(self):
        shown = herdr.display(["agent", "--api-key", "sk-1", "-H", "X-Auth: sk-2", "--header=sk-3",
                               "-c", "provider.api_key=sk-4", "--settings", '{"env":{"API_KEY":"sk-5"}}',
                               '--settings={"env":{"TOKEN":"sk-6"}}', "--model", "fast"])
        self.assertNotIn("sk-", shown)
        self.assertIn("--model fast", shown)


class ClaudeEffortTests(unittest.TestCase):
    """The effort comes from the latest main-conversation reply, however much follows it."""

    def test_effort(self):
        def reply(effort, model="claude-model", **fields):
            return json.dumps({"type": "assistant", "effort": effort, "message": {"model": model}, **fields})

        tool_result = json.dumps({"type": "user", "message": {"content": "x" * (3 << 20)}})
        cases = [
            ("latest reply", [reply("low"), reply("xhigh")], "xhigh"),
            ("before a result larger than the first window", [reply("low"), reply("xhigh"), tool_result], "xhigh"),
            ("before a subagent, a notice and a cut line",
             [reply("xhigh"), reply("low", isSidechain=True), reply(None, model="<synthetic>"), '{"type":"assi'], "xhigh"),
            ("older client records none", [reply("low"), json.dumps({"type": "assistant", "message": None})], None),
            ("no reply yet", [json.dumps({"type": "user"})], None),
        ]
        for label, lines, effort in cases:
            with self.subTest(label), tempfile.TemporaryDirectory() as home, \
                    patch.object(herdr, "HOME", Path(home)):
                folder = Path(home) / ".claude/projects/work"
                folder.mkdir(parents=True)
                (folder / f"{CLAUDE}.jsonl").write_text("\n".join(lines))
                self.assertEqual((None, effort), herdr.unrestored_settings("claude", CLAUDE))


class ReadinessTests(unittest.TestCase):
    """restore messages an agent only once it waits for input."""

    def test_readiness(self):
        claude_input = "history\n────\n❯ \n────\n  ~/work │ model"
        cursor_input = "history\n  → Add a follow-up\n  model"
        cases = [
            ("shell", "claude", None, "% ", "% ", False, "wait"),
            ("resume menu", "claude", None, "❯ 1. Resume from summary\n  2. Resume full session as-is", "", True, "menu"),
            ("idle", "codex", "idle", "anything", "", True, "ready"),
            ("dialog", "codex", "blocked", "› 1. Yes", "› 1. Yes", True, "wait"),
            ("silent at input", "cursor", None, cursor_input, cursor_input, True, "ready"),
            ("silent, still drawing", "cursor", None, cursor_input, "", True, "wait"),
            ("silent at input line", "claude", None, claude_input, claude_input, True, "ready"),
            ("silent menu", "claude", None, "Trust this folder?\n❯ 1. Yes\n  2. No", "Trust this folder?\n❯ 1. Yes\n  2. No",
             True, "wait"),
        ]
        for label, client, status, screen, previous, running, step in cases:
            with self.subTest(label):
                self.assertEqual(step, herdr.readiness(client, status, screen, previous, running))

    def test_restore_types_only_into_a_shell_at_its_prompt(self):
        processes = {10: {"start": "a"}}
        action = {"root": "10@a"}
        cases = [
            ({"state": "live", "pid": 10, "foreground": {"pid": 10, "name": "zsh"}}, None),
            ({"state": "live", "pid": 10, "foreground": {"pid": 12, "name": "vim"}}, "it runs vim"),
            ({"state": "live", "pid": 11, "foreground": {"pid": 11}}, "its shell changed"),
            (None, "the pane is gone"),
        ]
        for detail, problem in cases:
            with self.subTest(problem):
                found = herdr.pane_problem(action, detail, processes)
                self.assertTrue(found.startswith(problem) if problem else found is None, found)


class SnapshotTests(unittest.TestCase):
    """History grows only when something other than a status changed."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        patcher = patch.object(herdr, "SNAPSHOTS", Path(temporary.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_status_change_updates_the_newest_file_and_other_changes_add_one(self):
        herdr.record_snapshot([terminal("t1", "10@a", claude(), status="working", labels={"herdr.seen": "1"})], 1)
        herdr.record_snapshot([terminal("t1", "10@a", claude(), status="idle", labels={"herdr.seen": "2"})], 2)
        self.assertEqual(["000000001.json"], sorted(p.name for p in herdr.SNAPSHOTS.iterdir()))
        newest = json.loads((herdr.SNAPSHOTS / "000000001.json").read_text())
        self.assertEqual((1, 2, "idle"), (newest["since_ms"], newest["seen_ms"],
                                          newest["terminals"][0]["status"]))
        herdr.record_snapshot([terminal("t1", "20@b")], 0)
        self.assertEqual(2, len(herdr.load_history()))
        self.assertIsNone(herdr.load_history()[-1]["terminals"][0]["agent"])

    def test_an_unreadable_snapshot_is_skipped_and_kept(self):
        herdr.record_snapshot([terminal("t1", "10@a", claude())], 1)
        (herdr.SNAPSHOTS / "000000001.json").write_text("{")
        with patch("sys.stderr"):
            herdr.record_snapshot([terminal("t1", "10@a", claude())], 2)
            self.assertEqual(1, len(herdr.load_history()))
        self.assertEqual(["000000001.json", "000000002.json"], sorted(p.name for p in herdr.SNAPSHOTS.iterdir()))

    def test_oldest_files_are_pruned(self):
        with patch.object(herdr, "KEEP_SNAPSHOTS", 2):
            for root in ("1@a", "2@a", "3@a"):
                herdr.record_snapshot([terminal("t1", root)], 1)
        self.assertEqual(["000000002.json", "000000003.json"],
                         sorted(p.name for p in herdr.SNAPSHOTS.iterdir()))


class MessageTests(unittest.TestCase):
    """Agents in Chorus rejoin; others are nudged only if they were working."""

    def action(self, handle=None, working=False):
        return {"mode": "pane", "terminal": "t1", "name": None, "address": "t1", "seen_ms": NOW,
                "handle": handle, "swarm": "team" if handle else None, "was_working": working}

    def test_messages(self):
        self.assertIn("Rejoin Chorus in swarm team as lead", herdr.rejoin_message(self.action("lead")))
        self.assertIn("resume that work", herdr.rejoin_message(self.action(working=True)))
        self.assertIsNone(herdr.rejoin_message(self.action()))


if __name__ == "__main__":
    unittest.main()
