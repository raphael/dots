#!/usr/bin/env bash
# Exercise installation and recovery in temporary directories, so the tests
# never replace the user's live configuration.
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/dots-test.XXXXXX")
trap 'rm -rf -- "$test_dir"' EXIT
test_home="$test_dir/home with spaces"

# The expected skills and client folders are listed here, apart from the
# installer's own list, so that an omission there fails this test.
skills=(
    author-prompts-and-tools
    author-pull-request
    design-services
    rethink-ux
    review-to-falsify
    write-code-and-tests
    write-docs
)
skill_dirs=(
    .agents/skills
    .claude/skills
    .codex/skills
    .cursor/skills
    .gemini/config/skills
    .gemini/skills
)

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
    .tmux.conf \
    .config/starship.toml \
    .config/zellij/config.kdl \
    "Library/Application Support/com.mitchellh.ghostty/config"; do
    [ -L "$test_home/$destination" ]
done
cmp "$repo_dir/AGENTS.md" "$test_home/AGENTS.md"
cmp "$repo_dir/AGENTS.md" "$test_home/.codex/AGENTS.md"
cmp "$repo_dir/config/GEMINI.md" "$test_home/.gemini/GEMINI.md"
for skill in "${skills[@]}"; do
    for skill_dir in "${skill_dirs[@]}"; do
        [ -L "$test_home/$skill_dir/$skill/SKILL.md" ]
        cmp "$repo_dir/config/skills/$skill/SKILL.md" "$test_home/$skill_dir/$skill/SKILL.md"
    done
done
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

# A file where a skill's folder must go must stop the installation before it
# changes anything: the rules name skills, so rules without them are broken.
file_home="$test_dir/file in the way"
mkdir -p "$file_home/.claude/skills"
printf 'original instructions\n' > "$file_home/AGENTS.md"
printf 'not a folder\n' > "$file_home/.claude/skills/design-services"
if "$repo_dir/install.sh" --target "$file_home" agents; then
    printf 'A file in place of a skill folder unexpectedly succeeded.\n' >&2
    exit 1
fi
[ ! -L "$file_home/AGENTS.md" ]
[ "$(cat "$file_home/AGENTS.md")" = 'original instructions' ]
[ "$(cat "$file_home/.claude/skills/design-services")" = 'not a folder' ]
[ ! -e "$file_home/.codex" ]
[ ! -e "$file_home/.gemini" ]
[ ! -e "$file_home/.agents" ]
backups=("$file_home"/.dots-backup.*)
[ ! -e "${backups[0]}" ]

"$repo_dir/install.sh" --target "$test_dir/default"
[ -L "$test_dir/default/AGENTS.md" ]
[ -L "$test_dir/default/.codex/AGENTS.md" ]
[ -L "$test_dir/default/.gemini/GEMINI.md" ]
for skill in "${skills[@]}"; do
    for skill_dir in "${skill_dirs[@]}"; do
        [ -L "$test_dir/default/$skill_dir/$skill/SKILL.md" ]
    done
done
[ ! -e "$test_dir/default/.tmux.conf" ]
[ ! -e "$test_dir/default/.config" ]
[ ! -e "$test_dir/default/Library" ]

printf 'Installer checks passed.\n'
