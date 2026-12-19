#!/usr/bin/env bash
# Link selected configuration files and skill folders into a home directory.
# Keep replaced entries in a private backup, and leave correct links alone.
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
target_home=$HOME
dry_run=false
components=()

usage() {
    printf 'Usage: %s [--dry-run] [--target /absolute/home] [agents|tmux|starship|zellij|ghostty ...]\n' "$0"
}

# A real folder can be backed up and linked when it holds only our prior link
# or Finder metadata. Any other entry, including a hidden one, preserves it.
replaceable_skill_folder() (
    local destination=$1 source=$2
    [ ! -L "$destination" ] || return 1

    shopt -s dotglob nullglob
    local entry
    for entry in "$destination"/*; do
        case "${entry##*/}" in
            SKILL.md)
                [ -L "$entry" ] && [ "$(readlink "$entry")" = "$source/SKILL.md" ] || return 1
                ;;
            .DS_Store)
                [ -f "$entry" ] && [ ! -L "$entry" ] || return 1
                ;;
            *) return 1 ;;
        esac
    done
)

while [ "$#" -gt 0 ]; do
    case "$1" in
        --dry-run) dry_run=true ;;
        --target)
            if [ "$#" -lt 2 ]; then
                usage >&2
                exit 1
            fi
            target_home=$2
            shift
            ;;
        --help|-h) usage; exit 0 ;;
        agents|tmux|starship|zellij|ghostty) components+=("$1") ;;
        *) printf 'Unknown option or component: %s\n' "$1" >&2; usage >&2; exit 1 ;;
    esac
    shift
done

target_home=${target_home%/}
case "$target_home" in
    /*) ;;
    *) printf 'The target must be an absolute home directory, not /.\n' >&2; exit 1 ;;
esac

if [ "${#components[@]}" -eq 0 ]; then
    components=(agents)
fi

# The skills installed for every agent client, and the folder in which each
# client looks for skills.
agent_skills=(
    author-prompts-and-tools
    author-pull-request
    design-services
    restore-herdr-agents
    rethink-ux
    review-to-falsify
    ux-fix-protocol
    write-code-and-tests
    write-docs
)
agent_skill_dirs=(
    .agents/skills
    .claude/skills
    .codex/skills
    .cursor/skills
    .gemini/config/skills
    .gemini/skills
)

sources=()
destinations=()
for component in "${components[@]}"; do
    case "$component" in
        agents)
            sources+=("AGENTS.md" "AGENTS.md" "config/GEMINI.md")
            destinations+=("AGENTS.md" ".codex/AGENTS.md" ".gemini/GEMINI.md")
            # Codex discovers skills through folder links with real SKILL.md files.
            for skill in "${agent_skills[@]}"; do
                for skills_dir in "${agent_skill_dirs[@]}"; do
                    sources+=("config/skills/$skill")
                    destinations+=("$skills_dir/$skill")
                done
            done
            ;;
        tmux)
            sources+=("config/tmux.conf")
            destinations+=(".tmux.conf")
            ;;
        starship)
            sources+=("config/starship.toml")
            destinations+=(".config/starship.toml")
            ;;
        zellij)
            sources+=("config/zellij.kdl")
            destinations+=(".config/zellij/config.kdl")
            ;;
        ghostty)
            # Ghostty on macOS also reads ~/.config/ghostty/config; using only
            # this path keeps one file in charge of its settings.
            sources+=("config/ghostty")
            destinations+=("Library/Application Support/com.mitchellh.ghostty/config")
            ;;
    esac
done

# Check every selected source and destination before changing anything.
for i in "${!sources[@]}"; do
    source="$repo_dir/${sources[$i]}"
    destination="$target_home/${destinations[$i]}"
    case "${sources[$i]}" in
        config/skills/*)
            if [ ! -f "$source/SKILL.md" ]; then
                printf 'Missing source file: %s\n' "$source/SKILL.md" >&2
                exit 1
            fi
            if { [ -e "$destination" ] || [ -L "$destination" ]; } && [ ! -d "$destination" ]; then
                printf 'Refusing to replace a file with a skill folder: %s\n' "$destination" >&2
                exit 1
            fi
            ;;
        *)
            if [ ! -f "$source" ]; then
                printf 'Missing source file: %s\n' "$source" >&2
                exit 1
            fi
            if [ -d "$destination" ] && [ ! -L "$destination" ]; then
                printf 'Refusing to replace a directory: %s\n' "$destination" >&2
                exit 1
            fi
            ;;
    esac
    # A file where a parent directory must go would stop the installation
    # halfway, after earlier files were already replaced.
    parent=$(dirname -- "$destination")
    while [ "$parent" != "$target_home" ] && [ "$parent" != "/" ]; do
        if { [ -e "$parent" ] || [ -L "$parent" ]; } && [ ! -d "$parent" ]; then
            printf 'Refusing to install under a file: %s\n' "$parent" >&2
            exit 1
        fi
        parent=$(dirname -- "$parent")
    done
done

backup_dir=
for i in "${!sources[@]}"; do
    source="$repo_dir/${sources[$i]}"
    relative_path=${destinations[$i]}
    destination="$target_home/$relative_path"
    if [ -L "$destination" ] && [ "$destination" -ef "$source" ]; then
        printf 'Already linked: %s\n' "$destination"
        continue
    fi
    if [ -d "$source" ] && [ -d "$destination" ] && ! replaceable_skill_folder "$destination" "$source"; then
        printf 'Skipped skill install at %s (kept existing folder).\n' "$destination"
        continue
    fi
    if "$dry_run"; then
        if [ -e "$destination" ] || [ -L "$destination" ]; then
            printf 'Would back up: %s\n' "$destination"
        fi
        printf 'Would link: %s -> %s\n' "$destination" "$source"
        continue
    fi
    mkdir -p -- "$(dirname -- "$destination")"
    if [ -e "$destination" ] || [ -L "$destination" ]; then
        if [ -z "$backup_dir" ]; then
            backup_dir=$(mktemp -d "$target_home/.dots-backup.XXXXXX")
            printf 'Backup directory: %s\n' "$backup_dir"
        fi
        mkdir -p -- "$(dirname -- "$backup_dir/$relative_path")"
        mv -- "$destination" "$backup_dir/$relative_path"
    fi
    ln -s -- "$source" "$destination"
    printf 'Linked: %s -> %s\n' "$destination" "$source"
done
