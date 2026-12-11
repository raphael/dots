---
name: ux-fix-protocol
description: The UX fix protocol. Act on a person's feedback about a product's experience. Log the report. Step back to what they needed. Trace why the product behaves this way, including the reasoning and instructions that produced it. Find everything else the same reasoning affected. Brainstorm several concepts against best-in-class and agentic UI patterns, and fix systematically at the owner, with purposeful motion and a high signal-to-noise UI. Then lock it in CI and correct the instructions. Loads the other UX skills. Use when someone reports that a screen is unclear, duplicated, silent, slow, cramped, clunky or undelightful, or says "ux fix protocol", /ux-fix-protocol or $ux-fix-protocol.
---

# UX fix protocol

Raphael set this protocol on 2026-12-10, while dogfooding Highbay:

> Step back, understand why that happened, understand the reasoning, what else could be affected, then brainstorm and address the issues systematically in a delightful way that produces a streamlined high SNR UI and delightful UX using motion and other modern and cutting edge capabilities embracing Google PAIR and other cutting-edge agentic UI standards.

> Make sure you are keeping track of all my feedback and thinking at the proper altitude. Always reflect, don't "just fix".

## 0. Load the other UX skills

Before step 1, load:

| Skill | What it supplies |
| --- | --- |
| `rethink-ux` | The design standards: spatial lanes, honest agency, motion, Day-2 states, persona review |
| `design-driven-development` | Mockups on a board, for the person's approval before code |
| `author-prompts-and-tools` | Only when an agent's words or behaviour are part of the experience, for example an agent asking a question in chat |
| `write-code-and-tests` | Only at build time |

If a skill is unavailable, say so and continue with the rest.

## 1. Log the report, verbatim

- Before investigating, add the report to the project's work index:
  - the person's words, the date, the screen and state;
  - the cause (step 3), the work item that owns it, and its status.
- Reread the whole log at every milestone and before each reply about the experience. A report that is not in the log will be dropped.

## 2. Step back to the person's moment

- Write what the person was trying to do, what they needed to know or decide at that moment, and what the screen gave them instead.
- Example: "Raphael answered three design questions. He needed to know that his answers were received, what they will change, and what happens next. The page showed '3 answers' in small text under the request."

## 3. Understand why, and the reasoning behind it

- Trace the behaviour to its owner: the component, the server rule, the contract.
- Trace the decision that produced it: the pull request, the commit message, the code comment, the instruction file or skill rule the author followed. Read `git log -S` for the deciding line.
- Name the reasoning in one sentence, and the cause it is a sample of. A rule that was followed correctly but produced a bad experience is a defect in the rule. Fix the rule in step 7.
- Causes found in Highbay so far:

| Cause | Example report |
| --- | --- |
| The screen does not say what the system knows | A reply stays "Sent" although no agent is running |
| The product hands the person work it could do | A notice says to run `go get` or to move a folder |
| A journey was never designed end to end | An existing repository opens to an empty design and a list of notes |
| Layout or input breaks on a real state | Opening an empty tab changes the panel's height |
| One item is shown in two places at once | A question appears on the page and in the attention tray |
| Activity has no consistent signal from start to finish | The Architect is still working but the design view looks finished |
| The person reads internal plumbing, or an agent can ask one question two ways | A question names a change by its ID |
| Reading material opens as an interruption | A review record opens in a modal dialog that freezes the page |
| A design was derived from rules alone and stopped at the compliant minimum | Agent progress shown as a plain text line instead of a panel the person controls |
| A capability the person depends on is shown as metadata | Design history behind a ghost text button, rendered as raw text |
| The product asks again for a choice the person already made | Pick an option, then click Answer |
| An action completes without acknowledgement | Answers sent, and the only sign is a small count |

When a report fits no listed cause, name a new one and add it to the log and to this table.

## 4. Find everything else the same reasoning affected

- Search the whole product for the cause and for the same reasoning: every screen, state and transition, not only the one reported. For example, after one silent submission, check every action that sends something: answers, messages, design edits, agreement, merges.
- Judge rendered screens, not source code. Capture them at desktop and phone widths, through live transitions: before, during, and after the action.
- When a QA peer is available, give them the audit, with a table, captures and a severity per finding as the result.

## 5. Brainstorm, then design at the cause

- Write the person's goal at that moment, then the one rule that removes the cause everywhere. For example: "every action the person takes is acknowledged where they took it, with what happens next."
- Rules constrain a design; they do not produce one. Sketch at least three distinct concepts, and include:
  - the pattern that widely used products apply to the same job. For example, Google Drive's floating upload panel for background work, Material 3's side sheet for details read beside the work, and Gmail's "Message sent · Undo" for a completed action;
  - the product's own best existing interaction. For example, in Highbay the diagram's floating card, which collapses to a one-row shelf on phones;
  - an agentic UI pattern, where agents act for the person.
- Follow Google PAIR and current agentic UI practice:
  - show what the agent understood and what it will do next;
  - show progress while it works, and the result when it finishes;
  - keep the person in control: change, undo, stop;
  - explain why, where it helps, and never claim more certainty than the system has;
  - hand off visibly between the person and the agent: "Sent to the Architect · applying your answers".
- Use motion to carry meaning, never decoration. Motion shows where something went, for example an answered question collapsing into the item that records it, or a chip flying into the activity panel. It confirms that something happened, and it connects cause and effect. Use only `transform` and `opacity`, with Material 3 easing, and respect reduced motion.
- Keep the signal-to-noise ratio high:
  - one primary action per view;
  - each fact stated once;
  - absences silent at rest;
  - no layout shift under the reader;
  - contrast to WCAG AA in both themes.
- Compare the concepts by what the person can see and control: at a glance, on demand, and out of the way. Prefer a surface the person controls over a fixed line of text. Check the chosen concept against `rethink-ux` afterwards.
- When rules collide, resolve the collision in the design instead of letting one rule silently win.
- Hold at least two rounds with peer agents.
  - Round 1: ask each peer for alternative concepts, each with a reference product or screen, plus the facts in the code that constrain them.
  - Round 2: try to break the merged proposal.
- For a new or changed journey, draw mockups with `design-driven-development` and get the person's approval before writing code.
- Ask the person only real product decisions, one at a time, each with a concrete example and a recommendation.

## 6. Fix at the owner, then lock it

- Fix the contract that owns the behaviour, often one server-owned state or one shared component, rather than each screen's copy of it.
- Do not patch a screen that a pending redesign will replace. Fold the fix into that redesign.
- Add a check to regular CI that fails if the cause returns on any screen. For example: every action that sends something shows an acknowledgement in the place where it was taken.
- Verify on rendered screens through the whole journey: start, waiting, working, finished, failure, recovery, and reopening the next day.

## 7. Correct the instructions that led there

- When step 3 found a rule, skill or instruction that produced the experience, change it in the same piece of work:
  - the repository's agent guide, or the UI guide;
  - the skill;
  - an automated check.
- Follow the owner's rules for editing their instruction files.
- Record in memory any lesson about how you should work.

## 8. Report back

- Lead with what the person will see differently.
- Then give the cause, the reasoning that produced it, the other places it appeared, the instruction changes, and what is still open.
- When an earlier answer of yours was too narrow, say so plainly, and say what changed.
