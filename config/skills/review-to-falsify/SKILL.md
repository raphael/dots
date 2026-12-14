---
name: review-to-falsify
description: How to review or approve another author's change - try to break it before approving. Load whenever you are asked to review, approve, or sign off a change, a design, or a pull request.
---

# Review to falsify

Approve only after trying and failing to break the change. That the change matches the author's description, the rules, or the author's tests is not evidence that it works. A test is evidence only for what it exercises, and only if it can fail.

## Who approves, and when

- A non-trivial change needs one non-author's explicit approval of its final head before it is published or merged. That one approval satisfies both independent and adversarial review.
- Approval does not carry over to changed code. Never ask for a second approval of an unchanged head.
- A design-touching change starts with a fresh read-only reviewer who is given the original outcome, the owning contracts and callers, and the design or diff, without the author's defense.
- The same reviewer may inspect corrections and approve the resulting head. Use a fresh reviewer after a fundamental redesign, or when the first reviewer is unavailable.

## How to review

1. Run the actor's real scenarios first: realistic existing state and content, first use, retry and replay, restart, and the original complaint.
2. Challenge the design. Would a simpler design, or a net deletion, serve the outcome?
3. Read the whole diff against the base, hunk by hunk. Check each helper against existing mechanisms, flag unrelated moves, and search the repository for other producers of any changed instruction or contract.
4. For each place where the change reads something and acts on it later, ask what another actor or elapsed time changes in between.
5. Do not run tests; the author already ran them. Read the cited tests to confirm their assertions exercise the changed contract and would fail against the old behavior.
6. For a change to a prompt, guidance text, a tool, or a tool result, apply `author-prompts-and-tools`. A prose instruction that protects a fact code already holds or can derive is a blocking finding. Ask for the contract: the fact in a result the model already reads, and code that detects and refuses or routes any change to it.
7. State how deep your review went and what it did not cover, naming any file you did not read. If you cannot review fully, say so or hand off. Never approve unread code.

## Findings

- Block only on a concrete defect in correctness, security, compatibility, or the requested outcome. Name the requirement, the failing case, and the gap in existing coverage.
- Rate severity by the consequence for the user, not by the layer where the defect surfaces.
- Preferences and unrelated improvements do not block.
- Judge whether scaffolding is necessary, and what it is for, before judging its internals.
- Every comment on the final diff gets resolved or answered.
