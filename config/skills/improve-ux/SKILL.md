---
name: improve-ux
description: Act on a person's feedback about a product's user experience. Log every report, find the cause it is a sample of, audit the whole product for that cause, work out a fix with peer agents against Google UX standards, and fix it once at its owner so the experience stays consistent from start to finish. Use when someone reports that a screen is unclear, duplicated, silent, slow, cramped or clunky, or invokes /improve-ux or $improve-ux.
---

# Improve UX from feedback

Raphael set this loop on 2026-12-10, while dogfooding Highbay:

> Review Google UX standards, brainstorm, think it through, identify other similar issues, fix systematically, delightfully, with innovative high signal-to-noise UX delivering a streamlined UI.

> Make sure you are keeping track of all my feedback and thinking at the proper altitude. Always reflect, don't "just fix".

This skill owns the path from one report to a verified fix. Load `rethink-ux` for the design standards it applies: spatial lanes, honest agency, motion, Day-2 states, persona review.

## 1. Log the report first

- Before investigating, add the report to the project's work index: the person's words, the date, the screen and state, the cause (section 2), the work item that owns it, and its status.
- Reread the whole log at every milestone and before each reply about the experience. A report that is not in the log will be dropped.

## 2. Name the cause, not the symptom

Ask what the person needed to know or do at that moment, and why the screen did not give it. Then name the cause the report is a sample of. Causes found in Highbay so far:

| Cause | Example report |
| --- | --- |
| The screen does not say what the system knows | A reply stays "Sent" although no agent is running |
| The product hands the person work it could do | A notice says to run `go get` or to move a folder |
| A journey was never designed end to end | An existing repository opens to an empty design and a list of notes |
| Layout or input breaks on a real state | Opening an empty tab changes the panel's height |
| One item is shown in two places at once | A question appears on the page and in the attention tray |
| Activity has no consistent signal from start to finish | The Architect is still working but the design view looks finished |
| A design was derived from rules alone and stopped at the compliant minimum | Agent progress shown as a plain text line, when a panel the person can expand and collapse serves them better |

When a report fits no listed cause, name a new one and add it to the log.

## 3. Find every other instance

- Search the whole product for the cause: every screen, state and transition, not only the one reported. For example, after one duplicated question, check every kind of waiting item, every status line and every card.
- Judge rendered screens, not source code. Capture them at desktop and phone widths, through live transitions.
- When a QA peer is available, give them the audit, with a table and captures as the result.

## 4. Design at the cause, with peers

- Write the person's goal at that moment, then the one rule that removes the cause everywhere. For example: "every item has one home; summary surfaces list only items waiting elsewhere."
- Rules constrain a design; they do not produce one. Before choosing, sketch at least three distinct concepts for the moment, and include:
  - the pattern that widely used products apply to the same job. For example, Google Drive shows background work in a floating panel that collapses to one row and expands to the full list; Material 3 shows details read beside the work in a standard side sheet;
  - the product's own best existing interaction. For example, in Highbay the diagram's floating card, which collapses to a one-row shelf on phones.
- Compare the concepts by what the person can see and control: at a glance, on demand, and out of the way. Prefer a surface the person controls, such as a summary that expands into the detail and collapses out of the way, remembered across screens, over a fixed line of text. Check the chosen concept against the rules afterwards.
- Hold at least two rounds with peer agents. In round 1, ask each peer for alternative concepts, each with a reference product or screen, as well as the facts in the code that constrain them. Round 2 tries to break the merged proposal.
- Check the proposal against Google standards:
  - the status of the system is visible at all times, in the same place, in plain words;
  - each view has one primary action;
  - each fact is stated once;
  - layout never shifts under the reader;
  - contrast meets WCAG AA in both themes.
- When rules collide, resolve the collision in the design instead of letting one rule silently win. Example: "never push a reading view around" against "always show that work is happening" calls for a fixed place for activity on every view.
- For a new or changed journey, draw mockups and get the person's approval before writing code.
- Ask the person only real product decisions, one at a time, each with a concrete example and a recommendation.

## 5. Fix at the owner, then lock it

- Fix the contract that owns the behaviour, often one server-owned state or one shared component, rather than each screen's copy of it.
- Do not patch a screen that a pending redesign will replace. Fold the fix into that redesign.
- Add a check to regular CI that fails if the cause returns on any screen. For example: opening a waiting item's home removes it from the tray.
- Verify on rendered screens through the whole journey: start, waiting, working, finished, failure, recovery, and reopening the next day.

## 6. Report back

- Lead with what the person will see differently. Then give the cause, the other places it appeared, and what is still open.
- When an earlier answer of yours was too narrow, say so plainly, and say what changed.
