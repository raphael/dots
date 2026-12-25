"""Preview or remove finished checkouts and explicitly disposable scratch folders."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import dataclass
from datetime import date
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import unquote, urlsplit


# Keep the rules shared between terminal runs and the scheduled job.
IDLE_SECONDS = 3 * 24 * 60 * 60
SCRATCH_IDLE_SECONDS = 7 * 24 * 60 * 60
JOB_LABEL = "local.workspace-cleanup"
GITHUB_REPO = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", re.ASCII)
SHA = re.compile(r"[0-9a-f]{40}")
PR_FIELDS = "number,state,headRefName,headRefOid,isCrossRepository"
REPRODUCIBLE_OUTPUTS = frozenset({"bin", "dist", "build", "go-cache", ".gocache",
                                 "check-gocache", "check-modcache", "test-cache",
                                 ".pytest_cache", ".mypy_cache", ".ruff_cache"})
NODE_LOCKFILES = frozenset({"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml",
                            "yarn.lock", "bun.lock", "bun.lockb"})


class Keep(Exception):
    """A failed safety check leaves the target in place and explains why."""


@dataclass(frozen=True)
class Policy:
    """The workstation owner supplies exact locations outside the repository."""

    home: Path
    primaries: frozenset
    protected: frozenset
    indexes: tuple
    extra_roots: tuple
    state: Path
    config: Path
    config_bytes: bytes

    @property
    def source(self):
        """Only immediate children of this directory can be checkout targets."""
        return self.home / "src"

    @property
    def scratch(self):
        """Only existing agent/task folders can be scratch targets."""
        return self.home / "scratch"


@dataclass(frozen=True)
class Candidate:
    """Record the checked path identity while the batch gathers dependency evidence."""

    path: Path
    is_checkout: bool
    identity: tuple
    pull_request: int | None


def main():
    """Use one lock and one rule set for a single checkout or a scheduled sweep."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path, help="Private JSON configuration.")
    parser.add_argument("--apply", action="store_true", help="Remove folders that pass every check.")
    parser.add_argument("--checkout", type=Path, help="Exact standalone checkout to inspect.")
    parser.add_argument("--pr", type=int, help="Pull request number for --checkout.")
    parser.add_argument("--launch-agent", action="store_true", help="Print the LaunchAgent plist.")
    parser.add_argument("--report", action="store_true", help="Write the latest run to the state folder.")
    parser.add_argument("--nightly", action="store_true", help="Run the scheduled cleanup policy.")
    args = parser.parse_args()
    if (args.checkout is None) != (args.pr is None) or (args.pr is not None and args.pr < 1):
        parser.error("--checkout requires a positive --pr number")
    if args.launch_agent and (args.apply or args.checkout or args.report or args.nightly):
        parser.error("--launch-agent only writes a plist to stdout")
    if args.nightly and (args.apply or args.checkout or args.report):
        parser.error("--nightly owns the scheduled report and starts with seven report-only runs")

    try:
        config = exact(args.config)
        private_file(config.lstat())
        policy = load_policy(config, Path.home().resolve())
        if args.launch_agent:
            sys.stdout.buffer.write(agent_plist(config))
            return 0
        lock_path = policy.scratch / ".workspace-cleanup.lock"
        with os.fdopen(open_private_file(lock_path, os.O_RDWR), "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise Keep("another cleanup run holds the lock") from error
            if args.report or args.nightly:
                apply = nightly_applies(policy.state) if args.nightly else args.apply
                rotate_reports(policy.state)
                fd = open_private_file(policy.state / "latest.jsonl", os.O_WRONLY | os.O_TRUNC)
                with os.fdopen(fd, "w", buffering=1) as report, redirect_stdout(report):
                    if args.nightly:
                        emit("schedule", mode="apply" if apply else "preview",
                             preview_days_completed=len(preview_days(policy.state)))
                    result = sweep(policy, apply, args.checkout, args.pr)
                    if args.nightly and not apply and result == 0:
                        record_preview_day(policy.state)
                    return result
            return sweep(policy, args.apply, args.checkout, args.pr)
    except (Keep, OSError, ValueError) as error:
        print(f"Workspace cleanup stopped: {error}", file=sys.stderr)
        return 1


def sweep(policy, apply, checkout, pr):
    """Verify local and GitHub state, then check the dependency graph once per sweep."""
    start = time.monotonic()
    run = Runner(start + 600)
    emit("disk-before", available=run.command(["df", "-k", str(policy.source)]).strip())
    observed = []
    pending = []
    decided = set()
    eligible = 0
    allocated_kib = 0
    removed = 0
    status = 0
    try:
        observed = targets(policy, checkout)
        active_mentions = index_evidence(policy)
        open_paths = process_paths(run)
        primary_origins = run.primary_origins(policy.primaries)
        prs = open_pull_requests(run, set(primary_origins.values())) if not checkout else {}

        def review(location):
            """Inspect one path without mutating the batch or the checkout."""
            path, is_checkout = location
            try:
                run.remaining()
                identity = inspect_path(policy, path, is_checkout, active_mentions)
                inspect_processes(path, open_paths)
                if is_checkout:
                    pull = verify_checkout(primary_origins, run, path, pr)
                else:
                    verify_scratch(policy, run, path, identity[3], prs)
                    pull = None
                return Candidate(path, is_checkout, identity, pull), None
            except (Keep, OSError, ValueError) as error:
                return None, str(error)

        with ThreadPoolExecutor(max_workers=6) as pool:
            for (path, _), (candidate, reason) in zip(observed, pool.map(review, observed)):
                if candidate is None:
                    emit("kept", path=path, reason=reason)
                    decided.add(path)
                    if reason == "scan deadline reached":
                        status = 1
                else:
                    pending.append(candidate)

        dependencies = dependency_map(policy, run, preview=not apply) if pending else []
        active_mentions = index_evidence(policy)
        for candidate in pending:
            run.remaining()
            path = candidate.path
            try:
                inspect_dependencies(path, dependencies)
                if candidate.identity != inspect_path(policy, path, candidate.is_checkout,
                                                      active_mentions):
                    raise Keep("files changed while proving eligibility")
                allocation = run.command(["du", "-sk", str(path)]).split(maxsplit=1)[0]
                kib = int(allocation)
                if apply:
                    if candidate.is_checkout:
                        live_origins = run.primary_origins(policy.primaries)
                        if candidate.pull_request != verify_checkout(live_origins, run, path, pr):
                            raise Keep("the pull request changed while proving eligibility")
                    else:
                        current_prs = open_pull_requests(run, set(primary_origins.values()))
                        verify_scratch(policy, run, path, candidate.identity[3], current_prs)
                    inspect_processes(path, process_paths(run))
                    if candidate.identity != inspect_path(policy, path, candidate.is_checkout,
                                                          index_evidence(policy)):
                        raise Keep("files changed just before removal")
                    exact(policy.config)
                    if policy.config.read_bytes() != policy.config_bytes:
                        raise Keep("configuration changed during the sweep")
                    run.remaining()
                    emit("removing", path=path, pull_request=candidate.pull_request, allocated_kib=kib)
                    try:
                        remove_exact(path, candidate.identity[0])
                    except OSError as error:
                        emit("removal-failed", path=path, reason=str(error))
                        decided.add(path)
                        raise
                    removed += 1
                eligible += 1
                allocated_kib += kib
                emit("removed" if apply else "eligible", path=path,
                     pull_request=candidate.pull_request, allocated_kib=kib)
            except Keep as error:
                emit("kept", path=path, reason=str(error))
            decided.add(path)
        if checkout and not eligible:
            status = 1
    except (Keep, OSError, ValueError) as error:
        emit("stopped", reason=str(error))
        for path, _ in observed:
            if path not in decided:
                emit("kept", path=path, reason="sweep stopped before the path could be verified")
        status = 1
    finally:
        emit("summary", scanned=len(observed), eligible=eligible, removed=removed,
             allocated_kib=allocated_kib, elapsed_seconds=round(time.monotonic() - start, 2))
        emit("disk-after", available=Runner(time.monotonic() + 20).command(
            ["df", "-k", str(policy.source)]).strip())
    return status


def load_policy(config, home):
    """Require explicit primary paths and a readable active work index."""
    content = config.read_bytes()
    settings = json.loads(content)
    fields = ("primary_checkouts", "protected_paths", "active_indexes", "dependency_roots")
    if not isinstance(settings, dict) or settings.keys() != set(fields):
        raise Keep(f"configuration must contain {', '.join(fields)}")
    if any(not isinstance(settings[key], list) or
           any(not isinstance(value, str) for value in settings[key]) for key in fields):
        raise Keep("each configuration field must contain a list of paths")
    primaries, protected, indexes, roots = (
        tuple(exact(Path(value)) for value in settings[key]) for key in fields
    )
    source = exact(home / "src")
    scratch = exact(home / "scratch")
    durable_state = home / ".config" / "workspace-cleanup"
    state = config.parent
    in_scratch = state.parent.parent == scratch
    in_durable = state == durable_state
    if (not in_scratch and not in_durable) or state.stat().st_uid != os.getuid():
        raise Keep("keep configuration in ~/.config/workspace-cleanup or ~/scratch/<agent>/<task>")
    if stat.S_IMODE(state.stat().st_mode) & 0o077:
        raise Keep("the configuration folder must be private (mode 0700)")
    if not primaries or any(primary.parent != source for primary in primaries):
        raise Keep("primary checkouts must list at least one immediate child of ~/src")
    if not indexes:
        raise Keep("list at least one active work index")
    if any(not folder.is_dir() for folder in (*primaries, *roots, source, scratch)):
        raise Keep("a primary checkout or dependency root is missing")
    return Policy(home, frozenset(primaries), frozenset((*protected, state, *indexes)),
                  indexes, roots, state, config, content)


def targets(policy, checkout):
    """Enumerate workspace locations directly and reject a manual path outside ~/src."""
    if checkout is not None:
        checkout = exact(checkout)
        if checkout.parent != policy.source:
            raise Keep("a manual checkout must be an exact immediate child of ~/src")
        return [(checkout, True)]
    clones = [(path, True) for path in sorted(policy.source.iterdir())]
    scratch = [(folder, False) for agent in sorted(policy.scratch.iterdir())
               if agent.is_dir() and not agent.is_symlink() for folder in sorted(agent.iterdir())]
    return clones + scratch


def inspect_path(policy, path, is_checkout, mentions):
    """Keep live, protected, or unrecognized data regardless of age or Git state."""
    exact(path)
    if path in policy.primaries or any(
        protected == path or protected.is_relative_to(path) or path.is_relative_to(protected)
        for protected in policy.protected
    ):
        raise Keep("primary or explicitly protected")
    name = path.name if is_checkout else str(path.relative_to(policy.home))
    if any(name in part for part in mentions):
        raise Keep("named in an active work index")
    if is_checkout and (not (path / ".git").is_dir() or (path / ".git").is_symlink()):
        raise Keep("not a standalone Git checkout")
    return inspect_files(path, is_checkout)


def inspect_dependencies(path, dependencies):
    """Keep a target with an incoming link, object borrower, worktree, or Git remote."""
    for source, destination in dependencies:
        if not source.is_relative_to(path) and destination.is_relative_to(path):
            raise Keep(f"another workspace depends on this path: {source}")


def inspect_files(path, is_checkout):
    """Use the newest file and discover scratch repositories without following symlinks."""
    root = path.lstat()
    if not stat.S_ISDIR(root.st_mode) or root.st_uid != os.getuid():
        raise Keep("folder is not a directory owned by this user")
    identity = root.st_dev, root.st_ino
    newest = 0
    last_change = root.st_ctime_ns
    days = 3 if is_checkout else 7
    cutoff = time.time() - (IDLE_SECONDS if is_checkout else SCRATCH_IDLE_SECONDS)
    repositories = set()
    pending = [path]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                item = entry.stat(follow_symlinks=False)
                if item.st_dev != root.st_dev or item.st_uid != root.st_uid:
                    raise Keep("contains a mount or files owned by another user")
                name = Path(entry.path)
                if entry.name == ".git":
                    if is_checkout and name.parent != path:
                        raise Keep("contains a nested Git repository")
                    if not is_checkout:
                        repositories.add(name.parent)
                if entry.name == "HEAD" and (name.parent / "objects").is_dir() and (
                    name.parent / "refs"
                ).is_dir() and name.parent.name != ".git":
                    if is_checkout:
                        raise Keep("contains a bare Git repository")
                    repositories.add(name.parent)
                last_change = max(last_change, item.st_ctime_ns)
                if stat.S_ISDIR(item.st_mode):
                    pending.append(name)
                elif stat.S_ISREG(item.st_mode) or stat.S_ISLNK(item.st_mode):
                    if item.st_mtime >= cutoff:
                        raise Keep(f"a file was modified within {days} days")
                    newest = max(newest, item.st_mtime_ns)
                else:
                    raise Keep("contains a socket, device, or other special file")
    if not newest and root.st_mtime >= cutoff:
        raise Keep(f"an empty folder was modified within {days} days")
    return identity, newest, last_change, tuple(sorted(repositories))


def index_evidence(policy):
    """Re-read the current indexes on every apply and fail closed on missing evidence."""
    lines = []
    for index in policy.indexes:
        exact(index)
        content = index.read_text()
        if not content.strip():
            raise Keep("an active work index is empty")
        lines.extend(content.splitlines())
    return lines


def dependency_map(policy, run, *, preview=False):
    """Inspect declared workspace roots for symlinks, worktree pointers and Git borrowers."""
    repositories, links, seen = set(), set(), set()
    roots = {policy.source, policy.scratch, *policy.extra_roots}
    pending = sorted(roots)
    while pending:
        run.remaining()
        folder = pending.pop()
        if folder in seen:
            continue
        seen.add(folder)
        try:
            with os.scandir(folder) as stream:
                entries = list(stream)
        except FileNotFoundError:
            if preview and folder not in roots and disappeared(folder):
                continue
            raise
        names = {entry.name for entry in entries}
        bare = {"HEAD", "config", "objects", "refs"}.issubset(names)
        if bare or ".git" in names:
            repositories.add(folder)
        for entry in entries:
            path = Path(entry.path)
            if entry.is_symlink():
                links.add((path, path.resolve()))
            elif entry.name in ("go.mod", "go.work") and entry.is_file(follow_symlinks=False):
                links.update(go_workspace_dependencies(folder, path))
            elif entry.name != ".git" and not (bare and entry.name == "objects") and (
                entry.is_dir(follow_symlinks=False)
            ):
                pending.append(path)
    def repository_evidence(repository):
        """A missing repository no longer contributes local dependencies to a preview."""
        try:
            return run.repository_dependencies(repository)
        except (Keep, FileNotFoundError) as error:
            if preview and repository not in roots and disappeared(repository):
                return []
            raise Keep(f"dependency evidence is incomplete at {repository}: {error}") from error

    with ThreadPoolExecutor(max_workers=8) as pool:
        for refs in pool.map(repository_evidence, sorted(repositories)):
            links.update(refs)
    return sorted(links)


def go_workspace_dependencies(folder, manifest):
    """Extract local filesystem targets from go.mod replace and go.work use/replace directives."""
    links = set()
    try:
        lines = manifest.read_text(errors="ignore").splitlines()
    except OSError:
        return links
    in_use_block = False
    is_work = manifest.name == "go.work"
    for raw in lines:
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        if "=>" in line:
            rhs = line.split("=>", 1)[1].strip().split()
            if rhs:
                target = rhs[0].strip('"')
                if target.startswith((".", "/", "~")):
                    links.add((folder, (folder / Path(target).expanduser()).resolve()))
            continue
        if not is_work:
            continue
        if line == ")":
            in_use_block = False
            continue
        if line.startswith("use") and "(" in line:
            in_use_block = True
            continue
        if line.startswith("use "):
            parts = line.split()
            if len(parts) >= 2:
                target = parts[1].strip('"')
                if target.startswith((".", "/", "~")):
                    links.add((folder, (folder / Path(target).expanduser()).resolve()))
        elif in_use_block:
            target = line.split()[0].strip('"')
            if target.startswith((".", "/", "~")):
                links.add((folder, (folder / Path(target).expanduser()).resolve()))
    return links


def disappeared(path):
    """Confirm actual absence, leaving permission and other read errors visible."""
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def verify_checkout(primary_origins, run, path, pr):
    """Require a finished PR at the checked-out commit and live hosted Git history."""
    slug = run.origin(path, primary_origins)
    head = run.git(path, "rev-parse", "--verify", "HEAD").strip()
    if not SHA.fullmatch(head):
        raise Keep("could not identify the checked-out commit")
    branch = run.git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if (run.git(path, "rev-parse", "--show-toplevel").strip() != str(path)
            or run.git(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
            != str(path / ".git")):
        raise Keep("Git metadata belongs to a different checkout")
    inspect_git_worktree(run, path)
    if run.git(path, "worktree", "list", "--porcelain").count("worktree ") != 1:
        raise Keep("checkout has linked worktrees")
    hooks = path / ".git/hooks"
    if (path / ".git/lfs").exists() or (hooks.is_dir() and
            any(not hook.name.endswith(".sample") for hook in hooks.iterdir())):
        raise Keep("checkout contains Git LFS storage or custom hooks")

    args = ["gh", "pr"]
    if pr is not None:
        match = run.command([*args, "view", str(pr), "--repo", slug, "--json", PR_FIELDS])
        pulls = [json.loads(match)]
        if branch == "HEAD":
            branch = pulls[0]["headRefName"]
    else:
        pulls = []
    if branch == "HEAD" or not branch:
        if pr is not None:
            raise Keep("detached checkout needs an explicit pull request number")
        open_pulls = json.loads(run.command([*args, "list", "--repo", slug, "--state", "open",
                                             "--limit", "500", "--json", "headRefOid"]))
        if len(open_pulls) >= 500:
            raise Keep("GitHub returned an incomplete open pull request list")
        if any(pull["headRefOid"] == head for pull in open_pulls):
            raise Keep("detached checkout matches an open pull request")
        prove_stored_commits(run, path, slug, head)
        return None
    others = json.loads(run.command([*args, "list", "--repo", slug, "--head", branch, "--state",
                                     "all", "--limit", "100", "--json", PR_FIELDS]))
    if len(others) >= 100:
        raise Keep("GitHub returned an incomplete pull request list")
    if any(pull["state"] == "OPEN" for pull in others):
        raise Keep("branch has an open pull request")
    if not pulls and not others and branch in {"main", "master", "v3"}:
        prove_stored_commits(run, path, slug, head)
        return None
    finished = next((pull for pull in pulls or others if pull["headRefName"] == branch and
                     pull["headRefOid"] == head and pull["state"] in {"CLOSED", "MERGED"} and
                     not pull["isCrossRepository"]), None)
    if finished is None:
        raise Keep("no closed or merged pull request at this exact branch and commit")

    prove_stored_commits(run, path, slug, head)
    return finished["number"]


def inspect_git_worktree(run, path):
    """Preserve local edits and ignored files outside the reproducible output directories."""
    if run.git(path, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
        raise Keep("checkout contains modified or untracked files")
    flags = run.git(path, "ls-files", "-v", "-z").split("\0")
    if any(row and (row[0] == "S" or row[0].islower()) for row in flags):
        raise Keep("Git status does not inspect every tracked file")
    ignored = [item for item in run.git(path, "ls-files", "--others", "--ignored",
                                       "--exclude-standard", "--directory", "-z").split("\0") if item]
    if ignored:
        tracked = {Path(row[2:]) for row in flags if row}
        unknown = [name for name in ignored if not reproducible_output(name, tracked)]
        if unknown:
            raise Keep("ignored paths outside the reproducible outputs list " +
                       json.dumps(unknown[:8], ensure_ascii=True))


def reproducible_output(name, tracked):
    """Match only an approved directory and require a tracked lockfile for node_modules."""
    path = Path(name)
    directories = path.parts if name.endswith("/") else path.parts[:-1]
    for index, directory in enumerate(directories):
        if directory in REPRODUCIBLE_OUTPUTS:
            return True
        if directory == "node_modules":
            parent = Path(*directories[:index])
            return any(parent / lock in tracked for lock in NODE_LOCKFILES)
    return False


def open_pull_requests(run, slugs):
    """Read live open PR citations for scratch folders and record incomplete repository evidence."""
    def read(slug):
        """Return no proof when the host cannot return this repository's full open list."""
        try:
            pulls = json.loads(run.command(["gh", "pr", "list", "--repo", slug, "--state", "open",
                                            "--limit", "500", "--json", "body,headRefName,headRefOid"]))
            return slug, pulls if len(pulls) < 500 else None
        except (Keep, ValueError):
            return slug, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(read, sorted(slugs)))


def verify_scratch(policy, run, path, repositories, prs):
    """Protect open PR citations and published repositories with local-only work."""
    reference = path.relative_to(policy.home).as_posix()
    for pulls in prs.values():
        if pulls is None:
            raise Keep("could not verify open pull request references")
        if any(reference in (pull["body"] or "") for pull in pulls):
            raise Keep("a scratch folder is cited by an open pull request")
    for repository in repositories:
        git_dir = Path(run.git(repository, "rev-parse", "--path-format=absolute",
                               "--git-common-dir").strip()).resolve()
        if not git_dir.is_relative_to(path):
            raise Keep("scratch Git metadata belongs to a different workspace")
        remotes = run.git(repository, "remote").splitlines()
        urls = [url for remote in remotes for url in run.git(
            repository, "remote", "get-url", "--all", remote
        ).splitlines()]
        hosted = set()
        for url in urls:
            match = GITHUB_REPO.fullmatch(url)
            if match:
                hosted.add(match[1].lower())
            else:
                local = local_remote(repository, url)
                if local is None or not local.is_relative_to(path):
                    raise Keep("scratch repository has a remote outside the verified fixture folder")
        if not hosted:
            continue
        if len(hosted) != 1:
            raise Keep("scratch GitHub repository identity is ambiguous")
        slug = next(iter(hosted))
        head = run.git(repository, "rev-parse", "--verify", "HEAD").strip()
        branch = run.git(repository, "rev-parse", "--abbrev-ref", "HEAD").strip()
        pulls = prs.get(slug) if slug in prs else open_pull_requests(run, {slug}).get(slug)
        if pulls is None:
            raise Keep("could not verify open pull requests for a scratch Git repository")
        if any(pull["headRefOid"] == head or pull["headRefName"] == branch or
               reference in (pull["body"] or "") for pull in pulls):
            raise Keep("scratch Git checkout belongs to an open pull request")
        if run.git(repository, "rev-parse", "--is-bare-repository").strip() == "false":
            inspect_git_worktree(run, repository)
        prove_stored_commits(run, repository, slug, head)


def prove_stored_commits(run, path, slug, head):
    """Compare every Git object, including dangling objects, to live GitHub refs."""
    if run.git(path, "for-each-ref", "--format=%(refname)", "refs/stash"):
        raise Keep("checkout has a stash")
    grafts = Path(run.git(path, "rev-parse", "--path-format=absolute", "--git-path",
                          "info/grafts").strip())
    if run.git(path, "rev-parse", "--is-shallow-repository").strip() != "false" or grafts.exists():
        raise Keep("Git history is shallow or rewritten locally")
    advertised = run.command([
        "git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "ls-remote", f"https://github.com/{slug}.git", "refs/heads/*", "refs/tags/*",
        "refs/pull/*/head",
    ], hosted=True)
    refs = {}
    for row in advertised.splitlines():
        oid, ref = row.split("\t", 1)
        if not SHA.fullmatch(oid) or not ref.startswith("refs/"):
            raise Keep("could not validate live GitHub refs")
        refs[ref] = oid
    if not refs:
        raise Keep("GitHub offered no refs")
    for row in run.git(path, "for-each-ref", "--format=%(objectname) %(refname)").splitlines():
        oid, ref = row.split(" ", 1)
        if not ref.startswith(("refs/heads/", "refs/remotes/")) and refs.get(ref) != oid:
            raise Keep("a local tag or other Git ref has no exact hosted copy")
    typed = run.git(path, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                    input_text="\n".join(sorted(set(refs.values()))) + "\n")
    positive = "".join(row.split()[0] + "\n" for row in typed.splitlines()
                       if row.endswith((" commit", " tag")))
    hosted = set(run.git(path, "rev-list", "--objects", "--no-object-names", "--stdin",
                         input_text=positive).splitlines())
    stored = set(run.git(path, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)"
                         ).splitlines())
    reachable = set(run.git(path, "rev-list", "--objects", "--no-object-names", "--all",
                            "--reflog", "HEAD").splitlines())
    if head not in stored or (stored | reachable) - hosted:
        raise Keep("at least one local Git object is unverified on GitHub")


class Runner:
    """Read Git and operating-system facts with a deadline and clean Git environment."""

    def __init__(self, deadline):
        self.deadline = deadline
        self.environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.environment.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
                                GH_PROMPT_DISABLED="1", GH_HOST="github.com")

    def remaining(self):
        """Stop scanning after the run's deadline."""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Keep("scan deadline reached")
        return min(30, remaining)

    def command(self, args, cwd="/", input_text="", hosted=False):
        """Return stdout only and never log command output that may contain credentials."""
        environment = self.environment
        if hosted:
            environment = environment | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        try:
            result = subprocess.run(args, cwd=cwd, env=environment, input=input_text,
                                    capture_output=True, timeout=self.remaining(), text=True,
                                    errors="surrogateescape")
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Keep(f"{args[0]} unavailable or timed out") from error
        if result.returncode or result.stderr:
            raise Keep(f"{args[0]} read failed while checking workspace evidence")
        return result.stdout

    def git(self, path, *args, input_text=""):
        """Read Git state without letting replacement refs affect ancestry."""
        return self.command(["git", "--no-optional-locks", "--no-replace-objects",
                             "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", *args], cwd=path,
                            input_text=input_text)

    def primary_origins(self, primaries):
        """Read the origin of each configured primary once for a verification phase."""
        origins = {}
        for primary in sorted(primaries):
            urls = self.git(primary, "remote", "get-url", "--all", "origin").splitlines()
            match = GITHUB_REPO.fullmatch(urls[0]) if len(urls) == 1 else None
            if match:
                origins[primary] = match[1].lower()
        return origins

    def origin(self, path, primary_origins):
        """Identify a hosted clone by its origin or by a configured primary's verified origin."""
        remote = self.git(path, "remote", "get-url", "--all", "origin").splitlines()
        if len(remote) != 1:
            raise Keep("checkout does not have exactly one origin URL")
        local = local_remote(path, remote[0])
        if local in primary_origins:
            return primary_origins[local]
        match = GITHUB_REPO.fullmatch(remote[0])
        if match is None:
            raise Keep("origin is not a verified GitHub repository")
        slug = match[1].lower()
        if slug not in primary_origins.values():
            raise Keep("repository has no explicitly configured primary checkout")
        return slug

    def repository_dependencies(self, path):
        """Read references that can borrow another checkout's working tree or Git objects."""
        dot = path / ".git"
        if dot.is_file() and not dot.is_symlink():
            match = re.fullmatch(r"gitdir: (.+)", dot.read_text().strip())
            if match:
                target = (path / match[1]).resolve()
                if not target.exists():
                    return [(path, target)]
        store = Path(self.git(path, "rev-parse", "--path-format=absolute",
                              "--git-common-dir").strip()).resolve()
        links = [(path, store)]
        alternates = store / "objects/info/alternates"
        if alternates.is_file():
            for name in alternates.read_text().splitlines():
                if not name or name.startswith('"'):
                    raise Keep("cannot resolve a Git alternate")
                links.append((path, (store / "objects" / name).resolve()))
        remotes = self.git(path, "remote").splitlines()
        for remote in remotes:
            for options in [(), ("--push",)]:
                urls = self.git(path, "remote", "get-url", "--all", *options, remote).splitlines()
                for url in urls:
                    local = local_remote(path, url)
                    if local is not None:
                        links.append((path, local))
        return links


def local_remote(workspace, url):
    """Resolve Git's local paths without treating network URLs as filesystem paths."""
    if url.startswith("file://"):
        parsed = urlsplit(url)
        if parsed.netloc not in ("", "localhost") or not parsed.path.startswith("/"):
            raise Keep("cannot resolve a file remote")
        url = unquote(parsed.path)
    if "://" in url or ":" in url.split("/", 1)[0]:
        return None
    return (workspace / Path(url).expanduser()).resolve()


def process_paths(run):
    """Index open paths and their parents once for every candidate in the sweep."""
    records = run.command(["lsof", "-nP", "-F0n"])
    opened = set()
    for field in records.split("\0"):
        value = field.lstrip("\n")
        if value.startswith("n/"):
            path = Path(value[1:].removeprefix("/System/Volumes/Data"))
            opened.update((path, *path.parents))
    return opened


def inspect_processes(path, opened):
    """Keep folders with a current working directory or an open file."""
    if path in opened:
        raise Keep("folder or a descendant is open in a process")


def remove_exact(path, identity):
    """Verify the path through an open parent directory before removing this one tree."""
    if not shutil.rmtree.avoids_symlink_attacks:
        raise Keep("this Python build cannot safely remove a directory by descriptor")
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != identity or not stat.S_ISDIR(current.st_mode):
            raise Keep("removal target was replaced")
        shutil.rmtree(path.name, dir_fd=parent)
        if path.exists() or path.is_symlink():
            raise Keep("the target exists after removal")
    finally:
        os.close(parent)


def exact(path):
    """Preserve the caller's exact path and reject symlink aliases and relative paths."""
    path = path.expanduser()
    if not path.is_absolute() or path.resolve() != path:
        raise Keep(f"path must be absolute with no symlink aliases: {path}")
    return path


def private_file(info):
    """Allow only private regular files that have no other hard links."""
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or info.st_nlink != 1):
        raise Keep("configuration and state files must be private regular files")


def open_private_file(path, flags):
    """Open a single-owner file without following a link or truncating another path."""
    flags_without_truncation = flags & ~os.O_TRUNC
    fd = os.open(path, flags_without_truncation | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        private_file(os.fstat(fd))
        if flags & os.O_TRUNC:
            os.ftruncate(fd, 0)
    except BaseException:
        os.close(fd)
        raise
    return fd


def rotate_reports(directory):
    """Keep the current report and its previous seven runs in the private state folder."""
    names = ["latest.jsonl", *(f"previous-{index}.jsonl" for index in range(1, 8))]
    for old_name, new_name in reversed(list(zip(names, names[1:]))):
        old, new = directory / old_name, directory / new_name
        if os.path.lexists(old):
            private_file(old.lstat())
            if os.path.lexists(new):
                private_file(new.lstat())
            old.replace(new)


def preview_days(directory):
    """Read the distinct calendar days on which a nightly preview completed."""
    path = directory / "nightly-preview-days.json"
    if not os.path.lexists(path):
        return set()
    private_file(path.lstat())
    values = json.loads(path.read_bytes())
    if not isinstance(values, list) or len(values) > 7:
        raise Keep("invalid first-week preview record")
    return {date.fromisoformat(value).isoformat() for value in values}


def nightly_applies(directory):
    """Enable scheduled removal only after seven previous dates had complete reports."""
    return len(preview_days(directory) - {date.today().isoformat()}) == 7


def record_preview_day(directory):
    """Record a successful preview while holding the sweep lock."""
    history = preview_days(directory)
    history.add(date.today().isoformat())
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, prefix=".preview-days.",
                                     delete=False) as report:
        json.dump(sorted(history), report)
        output = Path(report.name)
    output.replace(directory / "nightly-preview-days.json")


def agent_plist(config):
    """Use the same command line for the local nightly job at 02:35."""
    path = os.pathsep.join(entry for entry in os.get_exec_path() if Path(entry).is_absolute())
    return plistlib.dumps({
        "Label": JOB_LABEL,
        "ProgramArguments": [sys.executable, "-B", str(Path(__file__).resolve()),
                             "--config", str(config), "--nightly"],
        "EnvironmentVariables": {"PATH": path},
        "StandardErrorPath": str(config.parent / "stderr.log"),
        "StartCalendarInterval": {"Hour": 2, "Minute": 35},
        "Umask": 0o077,
    })


def emit(event, **fields):
    """Keep a private, line-by-line record of decisions and disk measurements."""
    print(json.dumps({"event": event, **fields}, default=str), flush=True)


if __name__ == "__main__":
    sys.exit(main())
