---
name: rethink-ux
description: Rethink a product's user experience, workflows, and UI surfaces from first principles for a streamlined, high signal-to-noise, Google-caliber experience. Use when the user invokes /rethink-ux or $rethink-ux, asks to rethink, streamline, or redesign a UI/UX from scratch or first principles, reports that an interface feels disjointed, cluttered, unintuitive, or leaks internal plumbing, or wants multi-persona UX critique (first-time user, power user, Google UX principal, UX researcher) backed by live browser captures.
---

# Rethink UX from First Principles

Do not tweak existing tabs, banners, or layouts. Step back to what the user is actually trying to accomplish, question whether every current surface deserves to exist, delete low-signal chrome and leaked implementation plumbing, and design the fewest self-explanatory concepts and surfaces that deliver the full underlying power.

## 1. Understand, represent, and ask before designing

Before proposing screens or editing code:

1. **Read the product's true purpose and boundaries.** Establish who the user is, what problem the product solves, which decisions require human judgment versus automation, and which companion layers you own across the stack. If an upstream daemon, CLI, or protocol causes a UX wart—such as an overly strict folder allowlist rejecting a user's `prompt.txt`, or a background watcher keeping an idle agent badge stuck on `Working`—fix the owning layer rather than papering over it in the UI.
2. **Capture the real rendered experience—never judge UX from source code alone.** Code-level state-machine tests and DOM-selector checks routinely pass while the actual UI buries decisions 5,000 px below the fold, crushes a chat log into a 140 px peephole, pins a terminal at row 0, or swallows mouse-wheel scrolling. Start the real app with realistic content (long prompts, multiple open questions, multi-message history, live full-screen TUIs) and capture screenshots across desktop (`1440×900`, `1280×820`) and compact (`960×800`, mobile) viewports.
3. **Represent the request faithfully and resolve product tradeoffs upfront.** State the user's goal, concrete pain points, and target outcomes in plain language first so the user can verify you understood the problem rather than reducing it to local patches. Ask focused questions for genuine product choices—each with a concrete example, explicit Pros and Cons, and a clear recommendation—before locking the surface architecture or writing code.

## 2. Core first-principles UX tenets

### Question the surfaces themselves (break Conway's Law)
- Count every view, tab, drawer, banner, and menu in the current UI. Assume an N-screen interface where each screen mirrors one backend RPC, database record, or historical PR is wrong.
- Ask: *"What are the few moments where the user must orient, decide, unblock, or accept?"* Collapse fragmented stages into **one cohesive workspace per unit of work** (for example, merging separate "Verify" and "Approve" screens that inspect the same evidence, folding "Story" and "Architecture" into the specification they explain, and replacing a standalone "Team" page with inline agent status and controls where the work happens).
- **Trace who owns each job across the real workflow (what the user needs vs. what we could build):** For every view, editor, export, filter, or action button, ask *who actually performs this job end-to-end*—the human in this UI, a coding agent, or an external tool (`git`, `gh`, IDE, CLI). If another actor already owns the job (for example, agents author PRs from `git diff` rather than a human clicking `Copy PR Summary` in a chat viewer, or a lead agent maintains the task plan rather than a human hand-editing wire syntax in a form), or if a feature exists only because the state happens to sit in memory (`Export SVG`, raw wire-text toggles, duplicate filters, interleaved firehoses), **delete it outright—never preserve it out of sunk cost from existing code/tests/docs and never hide an unneeded feature inside an overflow menu**.
- Eliminate split-brain journeys that force the user to bounce between terminal escape hatches and browser views for a single task. Keep managed sessions and external IDE/CLI sessions coherent on one shared boundary.

### Maximize signal-to-noise ratio (every visual costs cognitive load)
- Every badge, button, sub-header, metadata row, border, and disclosure competes for the user's attention. Ask of each element: *"Who cares about this right now, and what breaks for the user if we delete it?"*
- Delete meta-navigation and diagnostic clutter that exists only to explain a confusing screen below: cryptic `Inspect` menus, `Current view details` strips, redundant `Status / Next` translation bars that contradict adjacent banners, `Diagnostics` buttons in primary chrome, disabled `(After Step X)` parentheticals, and buttons to view empty lists.
- **An absence is silent at rest:** Never spend cognitive load reporting that a background check or optional category found nothing (`"No issues in independent review"`, `"0 assumptions"`, `"Owned state: none"`) when the resting state or primary action already implies it. Say nothing was found only when the user opened that record directly or was earlier told to expect a follow-up result.
- **5-second first-viewport rule:** At `1280×820`, a user landing on any screen must grasp *where they are, what is happening, and their single primary next action* within 5 seconds—with the summary and first unresolved decision visible above the fold without scrolling past echoed prompts or giant expanded sub-forms.
- **One primary action:** At most one control per viewport carries primary visual emphasis, positioned directly beside the context that justifies it.

### Compose Day-0 creation with Day-2 iteration
- Design the cold-start experience from scratch (`Moment 0`: empty or notes-containing folder → first goal → live progress → first decision) so there is zero setup ceremony or jargon.
- Design ongoing edits, revisions, replays, and multi-item switching using the **exact same gestures, mental model, and workspace layout** so learning Moment 0 teaches the whole product.
- Respect real workspaces and recover cleanly: tolerate ordinary user files (`prompt.txt`, `SPEC.md`, `.env`, editor folders), refuse only true file collisions with a concrete recovery action, preserve unsaved drafts across refreshes/conflicts, and clear resolved setup blockers from active prominence once setup succeeds.

### Speak the product's language—zero leaked plumbing
- Never assume the user knows internal transport names, background daemons, state-machine codes, or wire identifiers.
- Ban raw handles (`@guide-8f51148f08fd`, `#proj-8f51148f08fd`), revision hashes (`84a88eafeb2d`), terminal grid dimensions (`200×120`), internal role/schema tokens (`deterministic`, `model_judged`, `herdr-core`, `Chorus`), and preachy implementation caveats (*"without resizing the agent's session"*) from user-facing chrome and messages. Rewrite internal mentions to clear product roles (`Coding agent`, `Builder`, `Test writer`) and tuck support identifiers behind a subtle `Copy diagnostics` overflow action if needed.

### Make live interactive surfaces obey physical expectations
- **Viewport-locked shell geometry:** Use an explicit viewport-bounded studio layout (`100dvh` on desktop with independent pane scrolling and `min-block-size: 0` / `min-inline-size: 0` discipline; single-surface switching on narrow viewports that preserves scroll and drafts) rather than appending drawers 5,000 px down a scrolling document. Watch out for shared flex shorthand (`flex: 1 1 12rem`) inside column containers where `flex-basis` inflates block height and crushes sibling scroll regions.
- **Conversation:** Dedicate the majority of the pane (`>= 70%`) to messages, anchor scroll reliably to the newest message across mounts and layout resizes while offering `Jump to latest` when scrolled up, hide recipient pickers when only one recipient exists, and auto-size the composer compactly.
- **Live agent & background work visibility:** When autonomous agents or long-running jobs work on the user's behalf, never leave the user staring at a dead screen or generic spinner. Make live progress and active agent work immediately visible—with truthful working/idle/blocked state (fixing upstream watcher/status bugs first) and 1-click switching or overview across active agents—so the user knows something real is happening and can catch wrong turns early.
- **Embedded terminals & live logs:** Fit the PTY grid to the visible container (`fitAddon.fit()` + `ResizeObserver`) with a sensible initial daemon grid (`~100×32`), open anchored at the **live bottom** output, preserve natural trackpad/wheel scrollback even when a TUI enables mouse reporting, accept keystrokes directly on focus without a separate "read-only vs. interactive" mode ceremony, ensure keyboard focus escape (`Ctrl+Shift+Esc`), and expose clear product-level controls (`Interrupt (Ctrl+C)`, `Restart`, `Stop`, `Expand`, `Close`).

### Google UX & visual craft
- Apply Google Material / Cloud Studio layout discipline: canonical list-detail and supporting-pane layouts, WCAG 2.2 AA contrast in both light and dark themes, restrained color (semantic accent, success, warning, destructive), clean typography scale, `shadcn/ui` primitives with 1 px border elevation, and zero horizontal text or card clipping across `320px`–`1440px`.

## 3. Multi-persona brainstorm & adversarial UX review workflow

Never design or sign off from a single engineering perspective. Run a zero-sunk-cost critique across **four explicit personas**—collaborating with peer agents over Chorus when active in the repo, and/or spawning independent code-blind subagents that inspect only the rendered screenshots and live browser UI:

1. **First-Time User:** Just installed the tool in a folder with a rough idea or `prompt.txt`. Knows nothing about internal architecture. Checks: *Is the very first screen self-explanatory? Do I hit artificial blockers? When work finishes, are my decisions immediately visible above the fold in plain English?*
2. **Experienced Power User:** Runs multiple changes, scans diffs and evidence fast, Keyboard-navigates (`Cmd/Ctrl+Enter`, `Esc`), and jumps into live agent terminals to `Ctrl+C`, steer, or restart. Checks: *How many clicks/scrolls to act? Can I switch items, inspect older runs, or intervene in a stuck session instantaneously without losing context or unsaved input?*
3. **Google UX Principal Designer:** Evaluates information architecture, surface count, spatial hierarchy, signal-to-noise ratio, progressive disclosure, responsive adaptation, typography, and theme craft. Challenges every surface, bar, and control against the user's real end-to-end workflow to justify its existence or be deleted outright (never demoting unneeded features into overflow menus).
4. **UX Researcher:** Designs realistic uncoached tasks (cold start with a long prompt, setup conflict + recovery, answering decisions, interrupting/unblocking a live agent, verifying and shipping), audits why automated tests missed any human-visible failure, and rates findings by severity:
   - **Sev 4 (Task Failure / Blocker)** · **Sev 3 (Major Friction / Confusion)** · **Sev 2 (Minor Annoyance / Visual Noise)** · **Sev 1 (Polish)**.

## 4. Execution & sign-off loop

1. **Synthesize & align:** Present the surface-reduction table (`Current surfaces -> Proposed surfaces & what is deleted`), key persona insights, and any open product questions to the user. Wait for alignment when material surface or workflow choices are open.
2. **Prototype / implement cleanly:** Carry zero legacy chrome forward. Update or replace obsolete trajectory tests that pin deleted menus or chrome IDs with tests of true product contracts.
3. **Verify in a real browser with the personas:** Capture fresh screenshots across `1440×900`, `1280×820`, and `960×800` (plus mobile width) exercising real long content and live interactive states (chat scroll, terminal bottom-pinning, wheel scroll, `Ctrl+C` / `Restart` / `Stop`). Re-run the **User-Role Participant** and **UX Researcher / Google UX Principal** agents on those captures and iterate until **zero Sev 3 or Sev 4 findings** remain.
4. **Harden regression gates:** Pair structural state invariants with rendered-geometry assertions (first decision visible in initial viewport without scrolling, readable message feed height beside composer, zero horizontal clipping, docked terminal visible in viewport and anchored at live bottom).
