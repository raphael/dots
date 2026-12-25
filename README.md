# dots

Personal configuration for my current macOS development setup. Keep this as a
normal Git checkout at `~/src/dots`; install selected files and skill folders as symlinks.
There are no submodules, plugin downloads, or system-level setup scripts.

## What's here

| Component | Files installed | Purpose |
| --- | --- | --- |
| `agents` | `~/AGENTS.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, and nine skills (`author-prompts-and-tools`, `author-pull-request`, `design-services`, `restore-herdr-agents`, `rethink-ux`, `review-to-falsify`, `ux-fix-protocol`, `write-code-and-tests`, `write-docs`), each in `~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills`, `~/.cursor/skills`, `~/.gemini/config/skills`, and `~/.gemini/skills` | Shared personal instructions for every coding agent, the skills those instructions tell an agent to load for one kind of work, and the herdr agent restore procedure |
| `tmux` | `~/.tmux.conf` | Current Mac configuration: Ctrl-a prefix, vi navigation, clipboard copying, minimal status bar |
| `starship` | `~/.config/starship.toml` | Current Gruvbox directory and Git prompt |
| `zellij` | `~/.config/zellij/config.kdl` | Terminal workspace: custom keybindings, Gruvbox Dark theme matching the prompt, rounded pane frames |
| `ghostty` | `~/Library/Application Support/com.mitchellh.ghostty/config` | Terminal: IosevkaTerm Nerd Font, Gruvbox Dark, window padding, Option sends Alt for zellij bindings |

`Brewfile` lists the small set of tools, apps, and fonts these files use. It is
not an inventory of every application installed on this computer.

## Install

```sh
mkdir -p ~/src
git clone git@github.com:raphael/dots.git ~/src/dots
cd ~/src/dots

./install.sh --dry-run agents
./install.sh agents
```

With no component arguments, the installer selects only `agents`. It links both
instruction paths to the same repository file. Keep repository-specific rules
in each project's own `AGENTS.md`.

Other components are explicit choices:

```sh
./install.sh --dry-run starship zellij ghostty
./install.sh starship zellij ghostty
```

The installer reports each link. Existing files and symlinks are moved into a
private `~/.dots-backup.XXXXXX/` directory, preserving their relative paths.
Correct links are left alone, so rerunning creates no extra backups. A directory
at a file destination, or a file where a folder must go, is an error reported
before anything changes; move it yourself before installing.
`--dry-run` changes nothing. `--target /absolute/directory` installs into another
home directory and is also used by the tests.

Rerun `./install.sh agents` to update the skill links for Codex.
Each link points to the whole skill folder, whose `SKILL.md` is a regular file.
The installer backs up empty skill folders and folders whose only entries are
its previous `SKILL.md` symlink from this checkout or Finder’s `.DS_Store` file.
It skips other existing skill folders and reports where it kept them,
including folders with custom files and symlinks to another skill folder.

These are the standard home-relative paths. If you use a custom `CODEX_HOME` or
`XDG_CONFIG_HOME`, link the appropriate file into that location explicitly.
Keep the checkout in place: installed links depend on it.

### Tools and activation

With [Homebrew](https://brew.sh/) already installed:

```sh
brew bundle --file=~/src/dots/Brewfile
```

Package installation is separate from linking files. The installer does not
change shell startup files or reload running applications.

- **Codex:** start a new session to load changed instructions.
- **tmux:** new servers load the file automatically. In an existing server,
  run `tmux source-file ~/.tmux.conf` after installation.
- **Starship:** use a Nerd Font in your terminal and add
  `eval "$(starship init zsh)"` to `~/.zshrc` if it is not already present.
  Start a new shell to activate it.
- **zellij:** running sessions reload `~/.config/zellij/config.kdl` when it
  changes; new sessions load it at start.
- **Ghostty:** press Cmd+Shift+comma to reload the configuration, or open a new
  window. Its font comes from the `font-iosevka-term-nerd-font` cask.

The tmux clipboard bindings use macOS `pbcopy`.

## Clean up finished workspaces

Run the [workspace cleanup command](config/workspace_cleanup.py) to preview which
finished checkouts and idle scratch folders you can reclaim. It reports
the available disk space and the reason it kept each folder. Use Python 3.11
or later, Git, and a signed-in GitHub CLI.

Keep a private configuration in `~/.config/workspace-cleanup/` (recommended, so
scratch sweeps cannot remove it) or in its own `~/scratch/<agent>/<task>`
folder. Set the directory mode to `0700` and the configuration file mode to
`0600`.

| Configuration field | Paths to list |
| --- | --- |
| `primary_checkouts` | The exact main checkout for each repository this tool may clean up. |
| `protected_paths` | Any other paths to keep, including folders on hold. |
| `active_indexes` | At least one current work index that lists active workspaces. Missing or empty indexes stop cleanup. |
| `dependency_roots` | Other folders where local Git clones, symlinks, or worktrees may depend on these workspaces. The tool already scans `~/src` and `~/scratch`. |

Each field holds a JSON list of absolute or home-relative paths. Once the
configuration is ready, preview the full sweep or inspect one checkout at
the commit submitted to a specific pull request.

```sh
# Preview all checkout and scratch candidates with your local configuration.
python3 -B config/workspace_cleanup.py --config "$cleanup_config"

# Preview one checkout using the exact path and its pull request number.
python3 -B config/workspace_cleanup.py --config "$cleanup_config" \
  --checkout "$finished_checkout" --pr "$pull_request_number"
```

Add `--apply` to the corresponding command when you are ready to remove eligible
folders. The tool keeps primary, active, dependent (including symlinks, Git
alternates/worktrees/local remotes, and `go.mod`/`go.work` local references),
and recently modified folders. It also keeps checkouts with local work,
unverified Git objects, or a feature branch without a closed or merged pull
request at its checked-out commit (clean detached or default-branch review
checkouts with all objects verified on GitHub are eligible after three idle
days). Reproducible ignored output can remain in the checkout, including
build and test cache directories and `node_modules` installed from a tracked
lockfile. The report lists ignored paths that prevented cleanup.

A scratch task folder must be idle for seven days and clear of active work
references. Local test repositories can stay with the scratch task. A nested
GitHub checkout also needs verified hosted Git objects and a clean working tree.
After removing an eligible checkout you can clone its GitHub repository again
and check out the pull request commit.

After reviewing a full preview, use `--launch-agent` to generate a macOS
LaunchAgent for the same command. Install the generated plist in your user
LaunchAgents directory and load it with `launchctl bootstrap`. The job runs at
02:35 local time and writes the count, elapsed time, estimated eligible size,
and per-path decisions to `latest.jsonl` (and errors to `stderr.log`) beside the
configuration. The job only
reports for its first seven successful nights and enables deletion the next
night. It retains the previous seven reports. Unload the job with `launchctl
bootout` to stop it.

## Maintain

Edit files here or through their installed symlinks, then review and commit:

```sh
git -C ~/src/dots diff
git -C ~/src/dots status --short
```

Pulling changes updates linked files immediately; reload the relevant application
when ready. Keep credentials, private keys, downloaded plugins, caches, and
application-generated state outside the repository.

To undo an installation, remove that symlink and move the corresponding entry
from the backup directory back to its original path. For example, replacing
`~/.tmux.conf` uses the backup's `.tmux.conf`. Without a previous entry, removing
the symlink is sufficient.

Run the checks without touching your home configuration:

```sh
for script in install.sh tests/install.sh tests/rules.sh; do bash -n "$script"; done
./tests/install.sh
./tests/rules.sh
python3 -B -m unittest tests/test_herdr_agents.py
```

`tests/rules.sh` keeps `AGENTS.md` small enough for every client to load whole:
one client silently drops everything past 24,000 bytes. It also checks that
every skill the rules name exists and is installed. When the size check fails,
move rules for one stack or task into a skill; do not raise the limit.

## Previous setup

The old Linux desktop setup remains in earlier Git history (prior to the macOS
refresh). It included i3, systemd units, Fish / Oh My Fish, GIMP state,
Spacemacs, hardware scripts, and a broken Neovim link. Those files are no longer
installed or maintained. Inspect an individual file with
`git show <commit>:<path>` rather than copying the old tree into your home.

The former bare-Git checkout and whole-home `rsync` instructions are obsolete.
Shell startup files, Git identity/signing, and current editor settings remain
machine-local until deliberately brought into this repo.
