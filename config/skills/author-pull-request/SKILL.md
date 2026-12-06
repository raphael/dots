---
name: author-pull-request
description: >-
  Write or update a pull request title and description or release notes following
  the user's personal published-change rules. MANDATORY whenever creating or
  editing a pull request (e.g., gh pr create, gh pr edit) or drafting release
  notes.
---

# Author Pull Request & Release Notes

Always follow these rules when creating or updating a pull request or drafting release notes. They are the owner's rules for published changes; `~/AGENTS.md` points here and does not repeat them.

## Published Changes

Write for a capable engineer unfamiliar with the subsystem. Use short, plain
language; define domain terms; lead with the user or system outcome; and avoid
hype, boilerplate, patch diaries, redundant summaries, and detail that does not
help assess behavior or risk.

### Pull Requests

Write a short, standalone explanation for a team member who does not know the
subsystem or the authoring conversation. Lead with the concrete failure, why
it matters, and the result this change provides.

- Use common words and names already used in the repository. Describe the
  actual action instead of naming an abstraction: write "how often the client
  checks whether the query has finished," not "the polling cadence."
- Explain the old and new behavior with a short example when useful. Name
  the input, the failed result or timing, and the changed result. State when
  an example comes from a test rather than a Production observation.
- Explain why the chosen change solves the problem before implementation
  details. Include only the ownership, caller behavior, contracts, tradeoffs,
  and risks needed to assess it; do not narrate the code or list every file.
- Keep the body to a few short paragraphs when that is enough. Use headings
  and bullets only when they make it easier to read. Do not fill a template,
  repeat the conclusion, or recount the work performed during the chat.
- Include test evidence when it explains what the change proves. Report only
  checks actually performed, distinguish a tested proposal from a verified
  Production fix, and state meaningful verification gaps. Omit routine test
  command lists and passing-check counts.
- Explain compatibility, data migration, deployment order, mixed versions,
  rollback, and manual actions when they affect this change. Do not add
  routine rollout sections or boilerplate about requirements that do not apply.
- Draft from the reader's starting point, not the investigation notes. First
  explain the affected feature, the observed failure and its consequence, then
  the cause and changed behavior. Give a service's role before relying on its
  name or acronym. The reader must not need the chat, a parent PR or the diff
  to understand the problem and result.
- Preserve precision with concrete facts: who sends what, which check fails,
  what is saved or returned, and what changes. Internal names, code symbols and
  protocol terms belong only where they help assess the fix; explain each in
  ordinary language before using it. For example, replace "record the terminal
  outcome" with "save the request's final success or failure."
- Omit debugging history, repaired test fixtures and internal procedure details
  unless they explain a remaining risk or a required deployment action. State
  what verification proves and what is still unverified; do not substitute a
  list of testing mechanisms for that explanation.
- Before publishing, read the title and body without the diff or chat. Check
  that a teammate unfamiliar with the subsystem can answer: What failed and
  why does it matter? Why did it fail? What changes? What evidence and limits
  support the claim? Explain or remove every internal term that prevents those
  answers. If revising a rejected description, change its explanatory structure
  before polishing individual words.

A follow-up pull request must explain its own problem and before/after behavior;
a link to an earlier PR is supporting context, not the explanation.

### Release Notes

- Derive notes from commits and the diff since the prior release; describe only
  shipped behavior. First name and explain the affected subsystem.
- Organize by user capability or required upgrade task. For each material
  change, state the old problem, new behavior, and why it matters; use a small
  before/after example when it clarifies the contract.
- Include an action section covering compatibility, migration or regeneration,
  deployment order, mixed versions, and rollback constraints; explicitly say
  when no action is required. Link the most useful docs and PRs.

### Public Attribution (`goa-ai`)

- `goa-ai` is public open source; private app and its operational data are private.
  Never mention or expose private app names, constructs, customers,
  identifiers, private links, scenarios, configuration, deployment details,
  traces, logs, or telemetry in public branches, commits, PRs, issues, reviews,
  code, comments, tests, fixtures, documentation, or release notes.
