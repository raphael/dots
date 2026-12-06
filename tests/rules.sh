#!/usr/bin/env bash
# Check that the personal agent rules reach every client whole, and that every
# skill they tell an agent to load exists and is installed.
#
# Antigravity loads config/GEMINI.md with AGENTS.md included and silently drops
# everything past 24,000 bytes. When the two files were 35,923 bytes together,
# that client lost the last third of the rules, including every Git and
# publication rule.
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
rules=${1:-$repo_dir/AGENTS.md}
limit=23900

size=$(( $(wc -c < "$rules") + $(wc -c < "$repo_dir/config/GEMINI.md") ))
if [ "$size" -gt "$limit" ]; then
    printf 'The rules and config/GEMINI.md are %d bytes together; the limit is %d.\n' "$size" "$limit" >&2
    printf 'Move rules for one stack or task into a skill instead of raising the limit.\n' >&2
    exit 1
fi

# The rules end with a fixed line and tell agents to look for it, so that an
# agent whose client cut the file can tell. Both must be present and agree.
last_line='End of rules.'
if [ "$(tail -n 1 "$rules")" != "$last_line" ]; then
    printf 'The rules must end with the line "%s".\n' "$last_line" >&2
    exit 1
fi
if ! head -n 6 "$rules" | grep -qF "\"$last_line\""; then
    printf 'The opening of the rules must tell agents to look for the line "%s".\n' "$last_line" >&2
    exit 1
fi

# Section 2 holds only a table whose last column names one skill per row. Every
# line of the section is read: one that is not a table row is an error, never
# skipped, so an indented row or a row without its outer pipes cannot hide a
# skill from this check.
section=$(sed -n '/^## 2\. /,/^## 3\. /p' "$rules" | sed '1d;$d')
stray=$(printf '%s\n' "$section" | grep -v '^[[:space:]]*$' | grep -v '^|.*|[[:space:]]*$' || true)
if [ -n "$stray" ]; then
    printf 'Section 2 of the rules must hold only the table of skills. Not a table row: %s\n' "$(printf '%s\n' "$stray" | head -n 1)" >&2
    exit 1
fi
table=$(printf '%s\n' "$section" | grep '^|' || true)
if [ "$(printf '%s\n' "$table" | sed -n '2p' | tr -d ' |-')" != "" ] || [ -z "$table" ]; then
    printf 'Section 2 of the rules must hold a table with a header row and a separator row.\n' >&2
    exit 1
fi
skills=$(printf '%s\n' "$table" | sed '1,2d' | awk -F'|' '
    {
        cell = $(NF - 1)
        gsub(/^[ \t]+|[ \t]+$/, "", cell)
        if ($NF !~ /^[ \t]*$/ || cell !~ /^`[a-z0-9-]+`$/) { print "unreadable"; next }
        gsub(/`/, "", cell)
        print cell
    }')
if [ -z "$skills" ]; then
    printf 'Section 2 of the rules names no skill.\n' >&2
    exit 1
fi
for skill in $skills; do
    if [ "$skill" = unreadable ]; then
        printf 'A row of the table in section 2 does not end with one skill name in backticks.\n' >&2
        exit 1
    fi
    if [ ! -f "$repo_dir/config/skills/$skill/SKILL.md" ]; then
        printf 'The rules name the skill %s, which is not in config/skills.\n' "$skill" >&2
        exit 1
    fi
    if ! grep -qx "    $skill" "$repo_dir/install.sh"; then
        printf 'The rules name the skill %s, which install.sh does not install.\n' "$skill" >&2
        exit 1
    fi
done

printf 'Rules checks passed: %d of %d bytes, %d skills.\n' "$size" "$limit" "$(printf '%s\n' "$skills" | wc -l | tr -d ' ')"
