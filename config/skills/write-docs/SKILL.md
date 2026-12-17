---
name: write-docs
description: Rules for documentation that other people read - READMEs, architecture and reference documents, guides, and customer documentation. Load before writing, restructuring, or reviewing a shared document, and before a change that only touches documentation or instructions.
---

# Write documents that others read

The writing rules in `~/AGENTS.md` apply first: state the input, who acts, and the visible result before any abstraction, in common words. These rules add what a shared document needs. If your client has `write-readme` or `write-design-doc`, load it too for that kind of document.

## What goes in

- Link the authoritative contract; do not copy it.
- No machine-local paths.
- No diary of a pull request, an incident, or a migration. Say how the system works now.
- Keep customer documentation free of internal administration, deployment, debugging, service ownership, APIs, persistence, model protocols, and internal IDs.

## Changing a document

- Before editing an existing rich document (such as a Google Doc or Slides deck), re-read its live revision, named styles, and template palette, and preserve them instead of applying generic default fonts or colors.
- Replace stale text in place; do not append a correction that leaves the old text standing.
- Preserve anchors that other pages link to.
- Update architecture documents and diagrams when a boundary, an owner, stored data, or a major flow changes.
- Reread every changed page end to end.

## Checking a text-only change

- Check accuracy, references, links, and the repository's documentation checks.
- Do not run runtime or browser suites, or unrelated generation, for a change that only touches text.
- Required CI still applies at the final pull-request gate.
