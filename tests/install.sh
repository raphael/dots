#!/usr/bin/env bash
# Exercise installation and recovery in temporary directories, so the tests
# never replace the user's live configuration.
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/dots-test.XXXXXX")
trap 'rm -rf -- "$test_dir"' EXIT
test_home="$test_dir/home with spaces"

"$repo_dir/install.sh" --target "$test_home" --dry-run agents tmux starship zellij ghostty
[ ! -e "$test_home" ]

if "$repo_dir/install.sh" --target "$test_home" agents nonexistent; then
    printf 'An invalid component unexpectedly succeeded.\n' >&2
    exit 1
fi
[ ! -e "$test_home" ]

mkdir -p "$test_home/.codex" "$test_home/.config"
printf 'original instructions\n' > "$test_home/AGENTS.md"
ln -s "$test_dir/missing-instructions" "$test_home/.codex/AGENTS.md"
printf 'original tmux settings\n' > "$test_home/.tmux.conf"
printf 'original prompt\n' > "$test_home/.config/starship.toml"
mkdir -p "$test_home/.config/zellij" "$test_home/Library/Application Support/com.mitchellh.ghostty"
printf 'original zellij settings\n' > "$test_home/.config/zellij/config.kdl"
printf 'original ghostty settings\n' > "$test_home/Library/Application Support/com.mitchellh.ghostty/config"
"$repo_dir/install.sh" --target "$test_home" --dry-run agents tmux starship zellij ghostty
[ ! -L "$test_home/AGENTS.md" ]
[ "$(cat "$test_home/AGENTS.md")" = 'original instructions' ]
[ "$(readlink "$test_home/.codex/AGENTS.md")" = "$test_dir/missing-instructions" ]

"$repo_dir/install.sh" --target "$test_home" agents tmux starship zellij ghostty
for destination in \
    AGENTS.md \
    .codex/AGENTS.md \
    .gemini/GEMINI.md \
    .gemini/config/skills/author-pull-request/SKILL.md \
    .codex/skills/author-pull-request/SKILL.md \
    .agents/skills/rethink-ux/SKILL.md \
    .claude/skills/rethink-ux/SKILL.md \
    .codex/skills/rethink-ux/SKILL.md \
    .cursor/skills/rethink-ux/SKILL.md \
    .gemini/config/skills/rethink-ux/SKILL.md \
    .gemini/skills/rethink-ux/SKILL.md \
    .tmux.conf \
    .config/starship.toml \
    .config/zellij/config.kdl \
    "Library/Application Support/com.mitchellh.ghostty/config"; do
    [ -L "$test_home/$destination" ]
done
cmp "$repo_dir/AGENTS.md" "$test_home/AGENTS.md"
cmp "$repo_dir/AGENTS.md" "$test_home/.codex/AGENTS.md"
cmp "$repo_dir/config/GEMINI.md" "$test_home/.gemini/GEMINI.md"
cmp "$repo_dir/config/skills/author-pull-request/SKILL.md" "$test_home/.gemini/config/skills/author-pull-request/SKILL.md"
cmp "$repo_dir/config/skills/author-pull-request/SKILL.md" "$test_home/.codex/skills/author-pull-request/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.agents/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.claude/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.codex/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.cursor/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.gemini/config/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/skills/rethink-ux/SKILL.md" "$test_home/.gemini/skills/rethink-ux/SKILL.md"
cmp "$repo_dir/config/tmux.conf" "$test_home/.tmux.conf"
cmp "$repo_dir/config/starship.toml" "$test_home/.config/starship.toml"
cmp "$repo_dir/config/zellij.kdl" "$test_home/.config/zellij/config.kdl"
cmp "$repo_dir/config/ghostty" "$test_home/Library/Application Support/com.mitchellh.ghostty/config"

backups=("$test_home"/.dots-backup.*)
[ "${#backups[@]}" -eq 1 ]
backup_dir=${backups[0]}
[ "$(cat "$backup_dir/AGENTS.md")" = 'original instructions' ]
[ "$(readlink "$backup_dir/.codex/AGENTS.md")" = "$test_dir/missing-instructions" ]
[ "$(cat "$backup_dir/.tmux.conf")" = 'original tmux settings' ]
[ "$(cat "$backup_dir/.config/starship.toml")" = 'original prompt' ]
[ "$(cat "$backup_dir/.config/zellij/config.kdl")" = 'original zellij settings' ]
[ "$(cat "$backup_dir/Library/Application Support/com.mitchellh.ghostty/config")" = 'original ghostty settings' ]

"$repo_dir/install.sh" --target "$test_home" agents tmux starship zellij ghostty
backups=("$test_home"/.dots-backup.*)
[ "${#backups[@]}" -eq 1 ]

# A later conflicting directory must prevent the earlier component from being
# installed too, leaving the whole selection unchanged.
blocked_home="$test_dir/blocked"
mkdir -p "$blocked_home/.tmux.conf"
if "$repo_dir/install.sh" --target "$blocked_home" agents tmux; then
    printf 'A directory conflict unexpectedly succeeded.\n' >&2
    exit 1
fi
[ ! -e "$blocked_home/AGENTS.md" ]
[ ! -e "$blocked_home/.codex" ]
[ -d "$blocked_home/.tmux.conf" ]

"$repo_dir/install.sh" --target "$test_dir/default"
[ -L "$test_dir/default/AGENTS.md" ]
[ -L "$test_dir/default/.codex/AGENTS.md" ]
[ -L "$test_dir/default/.gemini/GEMINI.md" ]
[ -L "$test_dir/default/.gemini/config/skills/author-pull-request/SKILL.md" ]
[ -L "$test_dir/default/.codex/skills/author-pull-request/SKILL.md" ]
[ -L "$test_dir/default/.agents/skills/rethink-ux/SKILL.md" ]
[ -L "$test_dir/default/.claude/skills/rethink-ux/SKILL.md" ]
[ -L "$test_dir/default/.codex/skills/rethink-ux/SKILL.md" ]
[ -L "$test_dir/default/.cursor/skills/rethink-ux/SKILL.md" ]
[ -L "$test_dir/default/.gemini/config/skills/rethink-ux/SKILL.md" ]
[ -L "$test_dir/default/.gemini/skills/rethink-ux/SKILL.md" ]
[ ! -e "$test_dir/default/.tmux.conf" ]
[ ! -e "$test_dir/default/.config" ]
[ ! -e "$test_dir/default/Library" ]

printf 'Installer checks passed.\n'
