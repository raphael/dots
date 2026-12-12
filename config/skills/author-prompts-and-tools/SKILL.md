---
name: author-prompts-and-tools
description: Rules for everything a model reads or calls - prompts, tool definitions and descriptions, model-facing schemas, routing, bounded tool results, and evals. Load before designing, changing, debugging, or reviewing a prompt, a tool, a model-facing schema, an agent runtime, or an eval assertion, and before diagnosing wrong model behavior.
---

# Author prompts and tools

## Diagnose before you change anything

- When a model behaves wrongly, first reconstruct what it saw: the messages, tools, arguments, and results, up to the first wrong decision. Only then change a prompt, a schema, routing, or an eval assertion.
- Trace any claim that output was incomplete, truncated, failed, or timed out to its producer, the raw inputs, the stop conditions, and the child calls.
- Order and count are correctness requirements only when the contract documents them.

## What code decides and what the model decides

- Code, schemas, and the runtime own everything that can be derived: identity, membership, correlation, pagination, continuation, transforms, and legal transitions.
- The model interprets language, relevance, priorities, and tradeoffs that code cannot derive.
- Do not replace open intent with keywords, an exhaustive list of modes, or planner branches.
- Do not use a prompt to make up for a missing contract, missing state, or a missing owner. Fix the contract.
- Before you propose or approve a prompt sentence that tells a model to keep, preserve, remember, re-derive, or not delete something, name the code that holds that fact. Example: "never remove a decision an earlier change settled", when the earlier change's answers are already stored. If code holds or can derive the fact, change the contract instead:
  - put the fact in a result the model already reads, not behind a tool it must remember to call;
  - have code detect any output that changes the fact, and refuse it or route it to whoever owns the decision, naming the valid next actions.

  A prose stopgap needs a named removal condition.
- Keep repeated execution context, and opaque proofs, cursors, and handles, out of the model's choices when the runtime can correlate them. Keep stable IDs where the model genuinely selects one thing among several.
- Define across tools: which tool produces each value and which consumes it, and the ordering, replay, and parallel semantics. Never pick "the latest result" by a heuristic.
- Keep the model's original arguments separate from context that code injects.
- Reject an invalid field written by the model at entry. Never rewrite it, infer it, or drop it by heuristic.

## Prompts and tool descriptions

- Trace a new model control through schema, codec, executor, correction path, prompt, UI, persistence, and tests. Prefer generated metadata to another protocol.
- Write against the task as rendered and the schemas and results the model actually sees: the goal, the known inputs, the valid next calls, and the stop conditions.
- Never refer to a tool or to context the model cannot see, and never use internal orchestration jargon.
- A tool's description covers that tool. The caller's prompt owns routing between tools. A tool-only prompt produces calls. A returned ID names the field that needs it next.
- Decide at generation or render time everything known at that time, and emit only the selected text or code. Branch at run time only on facts known at run time. Example: the prompt for an agent that has no tools leaves out the paragraph on tool use; it does not include the paragraph under "if you have tools".
- Include an instruction only when it changes a valid action, an argument, or when to stop.

## Bounded work and evals

- Bound work at the resource it consumes. Report what was covered and whether more remains. Each continuation must make progress or name its blocker.
- A partial or empty result proves neither zero matches nor full coverage.
- Do not fit a prompt to one eval case. Test counterexamples.
- Test code invariants deterministically. Test model judgment with focused evals and counterexamples.
