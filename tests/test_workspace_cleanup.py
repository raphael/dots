"""Check that one eligible target can be removed and uncertain work is retained."""

import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config"))
import workspace_cleanup as cleanup


class WorkspaceTests(unittest.TestCase):
    """Use an isolated home layout and real Git storage without a network connection."""

    def setUp(self):
        scratch_root = os.environ["WORKSPACE_CLEANUP_TEST_DIR"]
        temporary = tempfile.TemporaryDirectory(dir=scratch_root)
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.source = self.home / "src"
        self.source.mkdir()
        self.scratch = self.home / "scratch/agent"
        self.state = self.scratch / "state"
        self.state.mkdir(mode=0o700, parents=True)
        self.config = self.state / "cleanup.json"
        self.primary = self.source / "project"
        self.primary.mkdir()
        self.target = self.scratch / "demo"
        self.target.mkdir()
        self.index = self.state / "index.md"
        self.index.write_text("Current work\n")
        self.settings = {
            "primary_checkouts": [str(self.primary)],
            "protected_paths": [],
            "active_indexes": [str(self.index)],
            "disposable_scratch": [str(self.target)],
            "dependency_roots": [],
        }
        self.config.write_text(json.dumps(self.settings))
        self.config.chmod(0o600)
        self.policy = cleanup.load_policy(self.config, self.home)
        self.run = cleanup.Runner(time.monotonic() + 30)
        self.run.git(self.primary, "init", "--initial-branch=main")
        self.run.git(self.primary, "remote", "add", "origin", "https://github.com/sample/project.git")
        self.file = self.target / "nested" / "artifact.txt"
        self.file.parent.mkdir()
        self.file.write_text("test artifact\n")
        old = time.time() - 4 * 86400
        os.utime(self.file, (old, old))

    def test_preview_keeps_files_and_apply_removes_only_exact_target(self):
        """The terminal and nightly workflows share their eligibility checks."""
        neighbor = self.scratch / "another-task"
        neighbor.mkdir()
        with (patch.object(cleanup, "process_paths", return_value=set()),
              patch.object(cleanup, "dependency_map", wraps=cleanup.dependency_map) as scan):
            self.assertEqual(cleanup.sweep(self.policy, False, None, None), 0)
            self.assertTrue(self.file.exists())
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(cleanup.sweep(self.policy, True, None, None), 0)
            self.assertEqual(scan.call_count, 2)
        self.assertFalse(self.target.exists())
        self.assertTrue(neighbor.is_dir())
        self.assertTrue(self.primary.is_dir())

    def test_recent_deep_file_blocks_removal(self):
        """A recently edited descendant protects the whole folder."""
        os.utime(self.file, None)
        with self.assertRaisesRegex(cleanup.Keep, "modified within three days"):
            cleanup.inspect_path(self.policy, self.target, False, [])

    def test_scratch_requires_approval_and_preserves_git(self):
        """Even explicitly disposable scratch must retain nested Git work."""
        other = self.scratch / "uncategorized"
        other.mkdir()
        with self.assertRaisesRegex(cleanup.Keep, "no explicit disposal approval"):
            cleanup.inspect_path(self.policy, other, False, [])
        (self.file.parent / ".git").mkdir()
        with self.assertRaisesRegex(cleanup.Keep, "nested Git repository"):
            cleanup.inspect_path(self.policy, self.target, False, [])

    def test_index_missing_or_mentions_target(self):
        """An unreadable index aborts evidence collection and a mention keeps its target."""
        self.index.write_text(f"Current work uses {self.target}\n")
        with self.assertRaisesRegex(cleanup.Keep, "active work index"):
            cleanup.inspect_path(self.policy, self.target, False, cleanup.index_evidence(self.policy))
        self.index.unlink()
        with self.assertRaises(FileNotFoundError):
            cleanup.index_evidence(self.policy)

    def test_current_dependencies_block_targets(self):
        """Find actual symlinks, Git alternates, and local remote paths."""
        link = self.source / "shortcut"
        link.symlink_to(self.file)
        references = cleanup.dependency_map(self.policy, self.run)
        with self.assertRaisesRegex(cleanup.Keep, "another workspace depends"):
            cleanup.inspect_dependencies(self.target, references)
        checkout = self.git_checkout()
        repo = self.source / "other"
        self.run.git(self.source, "clone", "--quiet", "--shared", str(checkout), str(repo))
        refs = cleanup.dependency_map(self.policy, self.run)
        self.assertIn((repo, checkout), refs)
        self.assertIn((repo, checkout / ".git/objects"), refs)

    def test_replaced_target_is_retained(self):
        """The delete call refuses a different inode at a reviewed workspace path."""
        identity = cleanup.inspect_files(self.target, False)[0]
        self.target.rename(self.scratch / "previous")
        self.target.mkdir()
        with self.assertRaisesRegex(cleanup.Keep, "target was replaced"):
            cleanup.remove_exact(self.target, identity)
        self.assertTrue(self.target.is_dir())

    def test_live_process_path_blocks_removal(self):
        """Read a file name from lsof's NUL-separated output."""
        with patch.object(self.run, "command", return_value=f"p5\0\nn{self.file}\0\n"):
            with self.assertRaisesRegex(cleanup.Keep, "open in a process"):
                cleanup.inspect_processes(self.target, cleanup.process_paths(self.run))

    def test_hosted_proof_rejects_unadvertised_objects(self):
        """Real Git object traversal includes detached, dangling, and reflog-only work."""
        repo = self.git_checkout()
        head = self.run.git(repo, "rev-parse", "HEAD").strip()
        advertise = f"{head}\trefs/heads/main\n"
        real_command = self.run.command

        def git_hub(args, **kwargs):
            if "ls-remote" in args:
                return advertise
            return real_command(args, **kwargs)

        with patch.object(self.run, "command", side_effect=git_hub):
            cleanup.prove_stored_commits(self.run, repo, "sample/project", head)
            self.run.git(repo, "hash-object", "-w", "--stdin", input_text="unpublished draft")
            with self.assertRaisesRegex(cleanup.Keep, "unverified on GitHub"):
                cleanup.prove_stored_commits(self.run, repo, "sample/project", head)

    def test_checkout_requires_matching_finished_pr_and_clean_git(self):
        """Names and branch age cannot replace an exact completed PR or a clean tree."""
        repo = self.git_checkout()
        head = self.run.git(repo, "rev-parse", "HEAD").strip()
        pull = {"number": 12, "state": "MERGED", "headRefName": "main",
                "headRefOid": head, "isCrossRepository": False}
        real_command = self.run.command

        def git_hub(args, **kwargs):
            if args[:3] == ["gh", "pr", "list"]:
                return json.dumps([pull] if "--head" in args else [])
            if args[:2] == ["git", "-c"]:
                return f"{head}\trefs/heads/main\n"
            return real_command(args, **kwargs)

        origins = self.run.primary_origins(self.policy.primaries)
        with patch.object(self.run, "command", side_effect=git_hub):
            self.assertEqual(cleanup.verify_checkout(origins, self.run, repo, None), 12)
            pull["state"] = "OPEN"
            with self.assertRaisesRegex(cleanup.Keep, "open pull request"):
                cleanup.verify_checkout(origins, self.run, repo, None)
            pull["state"] = "MERGED"
            pull["headRefOid"] = "0" * 40
            with self.assertRaisesRegex(cleanup.Keep, "exact branch and commit"):
                cleanup.verify_checkout(origins, self.run, repo, None)
            self.run.git(repo, "update-index", "--assume-unchanged", "file.txt")
            (repo / "file.txt").write_text("local edit hidden from status")
            with self.assertRaisesRegex(cleanup.Keep, "does not inspect every tracked file"):
                cleanup.verify_checkout(origins, self.run, repo, None)
            self.run.git(repo, "update-index", "--no-assume-unchanged", "file.txt")
            (repo / "draft.txt").write_text("local work")
            with self.assertRaisesRegex(cleanup.Keep, "modified, untracked, or ignored"):
                cleanup.verify_checkout(origins, self.run, repo, None)

    def test_plist_runs_once_nightly_with_same_cli(self):
        """The user can install the 02:35 schedule after their preview."""
        plist = plistlib.loads(cleanup.agent_plist(self.config))
        self.assertEqual(plist["StartCalendarInterval"], {"Hour": 2, "Minute": 35})
        self.assertEqual(plist["ProgramArguments"][-4:], [
            "--config", str(self.config), "--apply", "--report",
        ])
        self.assertNotIn("RunAtLoad", plist)

    def test_report_rotation_keeps_seven_previous_runs(self):
        """The newest report becomes previous-1, and the older reports move down."""
        files = [self.state / "latest.jsonl", *(self.state / f"previous-{i}.jsonl"
                                                 for i in range(1, 8))]
        for index, path in enumerate(files):
            path.write_text(f"report {index}\n")
            path.chmod(0o600)
        cleanup.rotate_reports(self.state)
        self.assertFalse(files[0].exists())
        self.assertEqual([path.read_text() for path in files[1:]],
                         [f"report {index}\n" for index in range(7)])

    def git_checkout(self):
        """Make a real checkout with a single main commit and a verified primary origin."""
        repo = self.source / "closed-project"
        repo.mkdir()
        self.run.git(repo, "init", "--initial-branch=main")
        self.run.git(repo, "remote", "add", "origin", "https://github.com/sample/project.git")
        (repo / "file.txt").write_text("published\n")
        self.run.git(repo, "add", "file.txt")
        result = subprocess.run([
            "git", "-c", "user.name=Test", "-c", "user.email=test@example.net",
            "-c", "commit.gpgsign=false", "commit", "-m", "Initial commit",
        ], cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return repo


if __name__ == "__main__":
    unittest.main()
