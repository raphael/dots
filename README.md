# dots

Personal configuration for my current macOS development setup. Keep this as a
normal Git checkout at `~/src/dots`; install selected files as symlinks.
There are no submodules, plugin downloads, or system-level setup scripts.

## What's here

| Component | Files installed | Purpose |
| --- | --- | --- |
| `agents` | `~/AGENTS.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `author-pull-request` (`~/.gemini/config/skills`, `~/.codex/skills`), `rethink-ux` (`~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills`, `~/.cursor/skills`, `~/.gemini/config/skills`, `~/.gemini/skills`) | Shared personal instructions, PR authoring skill, and first-principles UX rethink skill across installed coding agents |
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
at a file destination is an error; move it yourself before installing.
`--dry-run` changes nothing. `--target /absolute/directory` installs into another
home directory and is also used by the tests.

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

## Maintain

Edit files here or through their installed symlinks, then review and commit:

```sh
git -C ~/src/dots diff
git -C ~/src/dots status --short
```

Pulling changes updates linked files immediately; reload the relevant application
when ready. Keep credentials, private keys, downloaded plugins, caches, and
application-generated state outside the repository.

To undo an installation, remove that symlink and move the corresponding file
from the backup directory back to its original path. For example, replacing
`~/.tmux.conf` uses the backup's `.tmux.conf`. Without a previous file, removing
the symlink is sufficient.

Run the installer checks without touching your home configuration:

```sh
bash -n install.sh tests/install.sh
./tests/install.sh
```

## Previous setup

The old Linux desktop setup remains in Git history at commit
`aa99f6f7f8272b70e7d707d9935da0e35cb06330`. It included i3, systemd units, Fish /
Oh My Fish, GIMP state, Spacemacs, hardware scripts, and a broken Neovim link.
Those files are no longer installed or maintained. Inspect an individual file
with `git show <commit>:<path>` rather than copying the old tree into your home.

The former bare-Git checkout and whole-home `rsync` instructions are obsolete.
Shell startup files, Git identity/signing, and current editor settings remain
machine-local until deliberately brought into this repo.
