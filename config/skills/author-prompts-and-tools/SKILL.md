---
name: author-prompts-and-tools
description: Rules for everything a model reads or calls - prompts, tool definitions and descriptions, model-facing schemas, routing, bounded tool results, and evals. Load before designing, changing, debugging, or reviewing a prompt, a tool, a tool result, a model-facing schema, an agent runtime or workflow, or an eval assertion, and before diagnosing wrong model behavior or choosing a fix for it.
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
- Before you propose or approve a prompt sentence that tells a model to keep, preserve, remember, re-derive, or not delete something, name the code that holds that fact. Example: "never remove a decision an earlier change settled", when the earlier change's answers are already stored. If code holds or can derive the fact, apply the next section instead. A prose stopgap needs a named removal condition.
- Keep repeated execution context, and opaque proofs, cursors, and handles, out of the model's choices when the runtime can correlate them. Keep stable IDs where the model genuinely selects one thing among several.
- Define across tools: which tool produces each value and which consumes it, and the ordering, replay, and parallel semantics. Never pick "the latest result" by a heuristic.
- Keep the model's original arguments separate from context that code injects.
- Reject an invalid field written by the model at entry. Never rewrite it, infer it, or drop it by heuristic.

## Design what the agent sees at each step

- Test each step from the agent's seat. Given only the result it just read and the tools it holds, can it take the correct next action without remembering earlier turns, searching, or guessing? If not, change what code puts in the result, or in the first message code renders for that agent, not guidance prose.
- Put the facts code owns into the results the agent already reads at that step: its assignment, the check or evaluation result, the wait result. Examples: exact IDs and revisions, settled answers, the branch and its changed files, who acts next. Never make a fact the agent must respect reachable only through a tool it has to remember to call, and never make it rebuild state from several reads.
- Give every result one meaning. Example: a wait for a report says whether that report was accepted, refused, dropped, or replaced. An empty list that can mean either accepted or dropped breaks this rule.
- When code needs to know the model's intent, take it as an explicit typed field at the boundary, never infer it from wording or formatting. Example: a message field saying "this asks the person for a decision".
- Let the runtime carry out the transitions and mechanics it owns: waking an agent, scheduling a check after a repair, recording a milestone it already knows. Never ask the model to trigger, poll for, or report them.
- When model output changes something a person decided or the system recorded, code compares the exact old and new values. It either refuses the output with a correction that names the valid next actions, or turns it into a visible decision for the owner, with its effect. Never let it pass silently. Example: a later change that drops a decision the person settled becomes the person's question "this removes your earlier choice", not a deleted line.
- Leave to the model only what code cannot decide. Examples: whether different words change the meaning, whether a request needs the person's input, how to explain a tradeoff. Never fake that judgment with label or keyword matching.
- Never let a flag the model maintains drive what a person sees when code can derive it. Example: mark the option a draft implements from the person's applied answer, not from a flag the model sets.
- Before a model takes a destructive step on a person's work, give it the exact evidence: the branch, its base, the changed files, commits by others. Keep the work on any conflict, and let the person decide when ownership is unclear. Never instruct open-ended destructive commands.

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
- Judge a guidance change over repeated runs against the spread between two baseline runs, never by a single run.
- Prove a runtime mechanism the model depends on (delivery, wake, read receipt) with each real client it supports. A mocked client is not proof.
