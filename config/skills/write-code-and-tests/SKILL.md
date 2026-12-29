---
name: write-code-and-tests
description: Rules for writing, changing, or reviewing code and tests in any language - helpers and exports, generated code, comments, changes to behavior that callers rely on, test ownership, and the cost of the test suite - plus Go and TypeScript style. Load before writing, changing, or reviewing code, tests, fixtures, test suites, or CI test jobs.
---

# Write code and tests

Use the module's own toolchain. The first part applies in every language; the Go and TypeScript parts add to it. A repository's guide may add to both.

## Every language

### Types, helpers, and exports

- Name a type for what a value is (`AgreementPlacement`, `DesignUpdate`, `SkepticFinding`), never for the method, field, preposition, direction, or container where it is used (`SetAsideChangeFrom`, `AddToBuildBase`, `From`, `SkepticFindingInput`, `DesignUpdateItem`). Field and parameter names state the role at one use site (`from`, `base`, `items`). Only a top-level RPC request or response envelope may carry its method's name (`ProposeChangePayload`).
- A helper must enforce an invariant, own an external contract, remove meaningful duplication, or add domain language. A helper that only wraps a lookup, a field access, a literal, or a pass-through call does not qualify.
- Unify duplicated preprocessing under one owner, and delete the old copies in the same change.
- Give each domain predicate one owner across summary and detail views: list, badge, or overview endpoints and detail or mutation endpoints call the same eligibility function rather than maintaining parallel partial checks.
- Enforce structural boundaries mechanically: lock shared control and page-frame ownership, single-stylesheet CSS class ownership, schema domain-noun naming, generated-import aliases, and file-size ceilings in fast AST or build checks so later changes cannot silently drift.
- Before exporting a type, interface, callback, or wire shape, trace it from producer to consumer and compare its private, generated, and public forms. Do not export to break an import cycle or to simplify one caller.

### Generated code and schemas

- Regenerate generated code; never hand-edit it.
- Give every schema union (`OneOf`) an explicit domain type name so generators never emit field-named types (`From`, `Input`, `Context`, `Status`).
- A schema's descriptions of services and methods explain the domain purpose, ownership, calling flow, and results.
- Use generated codecs and metadata. Keep a raw schema or payload until its owner decodes it: no walking of schemas and no duplicate maps.
- No operation mode signalled by a nil or empty value, and never weaken a required field for one caller.

### Comments

- Comment every non-trivial declaration: files and packages, private functions and fields, constants, and variables.
- A comment on a public declaration explains purpose, callers, invariants, ownership and lifetime, and errors. A comment on a private one states the contract, not the name.
- Comment the entry and each phase change of a multistep flow.

### Changing behavior that callers rely on

- Record each affected caller's outcome before and after: across configured and observed profiles, interactive and background flows, seeded consumers, and valid cases outside the failure you are fixing.
- Where the code is deployed, check code, configuration, and live evidence, and say what you could not reach.
- Add tests in the owning layer that prove what must keep working.
- Check thresholds below, at, and above the boundary, with their units, alignment, and inclusivity.
- Keep unrelated routing, error, and limit changes out of the change.
- One forbidden eval case does not authorize removing a capability everywhere.
- After a canary or test rollout, verify outcomes. Stop promotion on new rejections, missing data, routing changes, or material latency regressions.
- After replacing or removing a producer or a mechanism that enforced an invariant, replace tests of the old trajectory with tests of the contract.
- Before cleaning up an unreleased path as ordinary dead code, prove that no caller and no stored data depends on it.

### Tests

- **One owner per contract.** Each contract has one owning test, at the cheapest layer that can observe it. Before adding a test, find that owner and extend it. When a review asks for proof, answer with the owning test if one exists.
- **Real machinery only where it is the contract.** Run real compilers, generators, browsers, containers, and networks only where they are the contract, and in a few named journey tests. Elsewhere, start from recorded fixtures, saved snapshots, or the boundary's seam.
- **Forwarding layers.** A layer that forwards tests one passing case and one refused case, not its owner's whole table.
- **Every refusal.** Every declared error or refusal has a test that triggers it.
- **Exercise the live boundary.** Test interactive flows through the rendered component's live callback and real state reader rather than calling controller methods directly or swapping snapshots past the state owner. Clear transient action errors when the observed subject leaves, and test roundtrips (`A -> B -> A`), not only one-way switches (`A -> B`).
- **Cross-version semantic equality.** Never compare serialized domain structs across saved versions with bare deep equality (`reflect.DeepEqual`) when derived or provenance fields exist; strip or ignore derived fields explicitly and test decoding older saved payloads with the newer struct.
- **Shape.** Write fast, deterministic, table-driven tests. Write only inside the test's own temporary directory, isolate mutable state, and bound concurrency. No GC, memory, or timing sweeps in functional tests.
- **Code and model judgment.** Test code invariants deterministically. Model judgment gets focused evals and counterexamples (see `author-prompts-and-tools`).
- **Contract changes.** Update every affected caller's tests and fixtures. Never patch an assertion to match output you cannot explain, and never add a dummy value just to compile.
- **Limits of proof.** A mocked or credential-blocked path is not end-to-end proof. That limits what you may claim; it is not a reason to move a fixture-level contract into an end-to-end test.
- **CI claims.** Before saying CI will run a check, name the workflow job that runs it. A repository can have no test workflow at all.

### The cost of the test suite

- Share expensive immutable inputs (compiler and module caches, built fixtures) per package or CI job, and isolate only mutable state. A test's temporary directory holds scratch files and outputs, not a fresh cache, except in a test about the cache.
- Each CI job runs an explicit set of tests that no other job runs. A build tag adds files; it does not select tests.
- Every opt-in suite has a scheduled run.
- Apply race detection where production concurrency lives, and enforce that with a check.
- A new test that compiles, starts processes, or waits states its cost and why a cheaper layer cannot prove the same thing. Check the total time of the package and of the job, not only of the new test.
- When a package or job nears its time limit, fix the slow tests at their owner. A raised timeout or an extra shard is a disclosed stopgap with a follow-up, never the fix.

## Go

- Format with `go fmt ./...`. Group stdlib imports apart from external ones. Prefix every alias of a generated package with `gen`.
- Short lowercase package names, `lower_snake_case.go` file names, and new files under 1,000 lines. In a bug fix, do not move unchanged code or tests just to reduce a file's size.
- Use `any`, `%w` with `errors.Is` and `errors.As`, `len(x) == 0` without a nil check, and `min`, `max`, and `clear`.
- Never discard an error with `_ =`.
- Order declarations: types, consts, vars, public functions and methods, private functions and methods. Main logic comes before its helpers.
- Prefer named helpers for concurrency, grouped types with comments inside the group, combined adjacent parameters of the same type, multiline blocks, trailing commas in literals, and signatures within 100 columns. No unused parameter, except to satisfy an interface.
- Exported declarations carry GoDoc.
- Tests use `testify/assert`; use `require` only when the test cannot continue. Scratch files go in `t.TempDir()`.

## TypeScript

- Match the explicit generated contracts: no `any`, casts, module augmentation, duplicate enums, or parallel handwritten transports.
- Narrow an untyped external `unknown` immediately.
- Keep components small, accessible, and composable, with clear ownership of state and hooks. In a scoped fix, stay consistent with the existing visual language.
