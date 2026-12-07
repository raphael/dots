---
name: design-services
description: Rules for designing or changing a service - who owns stored data, validation, authentication, work that completes later (retries, replay, background loops), limits, telemetry, and deployment settings. Load before proposing, editing, or reviewing a service contract, schema, storage, auth, lifecycle, limit, alert, or deployment setting.
---

# Design services

These rules continue "Design before you change" in `~/AGENTS.md` for work on services. State the four decisions listed there first; the rules below say what a good answer looks like. The rules for changing behavior that callers rely on are in `write-code-and-tests`, because they apply to every change, not only to services.

## Who owns stored data and contracts

- One logical service owns each persistence contract. Replicas of one service may share storage. Distinct services never share tables, collections, keys, schemas, or a package that grants access to storage. Shared packages hold only values, codecs, and pure algorithms.
- To use a fact that another service owns, prefer, in this order: derive it from authorized IDs; call the owner's generated API; let the owner keep private storage behind that API; consume an event the owner publishes.
- Before adding a registry or a store, name its owner, its consumers, whether the data can be derived instead, and its API.
- Ask a running service for a fact; do not copy the fact into configuration.
- Use generated typed gRPC and Protobuf between services. JSON belongs at external, browser, and model interfaces, in files a package owns, and in the established Temporal and session converters.
- When you delete an external hop, delete with it the serialization, the repeated size and auth checks, and the ceremony that existed only for that hop.
- APIs expose resources, capabilities, operations, and stable IDs. The UI owns layout.
- Name schema and domain types for what a value is (`AgreementPlacement`, `DesignUpdate`), never for the operation, field, direction, or list that uses it (`SetAsideChangeFrom`, `AddToBuildBase`, `SkepticFindingInput`, `DesignUpdateItem`), and give every `OneOf` union an explicit domain type name so generators never emit field-named types (`From`, `Input`, `Context`).
- Composition roots read flags and environment variables and inject instantiated clients. Runtime libraries never build a client from a deployment address or setting.

## Validation and trust

- Validate at the owning boundary: ingress, events, results from storage and third parties, context values, assertions, and required lookups.
- Put structural validation in the schema or design: typed decoding, enums, formats, lengths, and rejection of unknown fields. Handwritten validation covers only cross-field rules, authorization and membership, storage loads, model semantics, security, and gaps in the generator.
- Inside the boundary, trust the invariants that construction guarantees, and fail fast. No default or guard that hides a missing guarantee.
- Normalize strings only at an external boundary where whitespace is insignificant.
- Expected absence is a value. `not_found` means a required resource failed to load.
- Authenticate and authorize at the entry of the system or workflow, including start and resume, never once per internal loop or page. Do not infer authorization from the name of a role or privilege.

## Work that completes later

- Once accepted, an effect that spans services or transactions completes durably on the server, under the owner that started it. Correctness never depends on a client retrying, except to present fresh credentials that only the client holds.
- If a design needs a special authorization for retries or for old records, or a replay mode, the wrong component owns completion. Move completion to the owner that accepted the request.
- A decision applied later (an automation, a retry, a multistep write) revalidates its inputs under the lock, ref, or conditional write that commits it, and the user's latest action wins. Example: an automatic merge rechecks the branch head inside the same conditional update that moves it.
- A draft affects only that draft. After submission, later edits belong to a new draft or revision of the same request, and the submitted record keeps the inputs it was submitted with. To verify: edit the draft, then reopen the submitted record and check that it is unchanged.
- Report the state of the committed target itself, not a stand-in for it. Never attribute work from stale derived state. A rollback never discards another actor's work: when ownership is uncertain, stop and report.
- In a shared worker, put each tenant's or job's errors on span telemetry. One job's failure never panics the worker or stops its siblings.
- A background loop that lives as long as the service (a change-stream collector, a queue or subscription consumer) retries transient downstream failures for the life of the process. It never stops after a fixed number of attempts while `/healthz` reports Ready, and startup never crash-loops on recoverable cursor or downstream state.
- When the emit and the checkpoint are separate writes, delivery is at least once. Keep two identities apart: the domain episode (one downstream run per occurrence) and the request's `IdempotencyKey` (derived from exactly the fields that replay validates, preferably by the runtime so that callers cannot hand-write conflicting keys).
- Test a replay after an interrupted checkpoint, with upstream inputs that changed in between.
- Pair every workflow `HeartbeatTimeout` with activity heartbeats, and test past the timeout.
- Pair every durable start command with a durable stop or cancel command.
- When a test shortens a base interval, adjust the staleness thresholds that depend on it.

## Limits

- Put a limit at the resource or decision it protects, for the narrowest scope in which the protection must hold, and test a valid case at the next wider scope. Example: a limit on the size of one page of results protects one response. It must not cap the run: a run that reads forty pages is valid, and a test proves it.
- Do not turn a limit on one item, one request, or one model transcript into a rule for a whole run or for an internal service.
- Prove that a limit is needed before writing docs or tests for it.
- Apply a limit before the expensive read, not after fetching everything.

## Telemetry

- Emit one OpenTelemetry span per meaningful application operation, with parent and child links, bounded attributes, and events for state and results.
- A real failure records the error and an error status. An expected negative result (a refusal, an empty wait) does not. A failure the team considers harmless is still a failure and keeps its error status.
- Do not add application logs or custom metrics where spans or span events can carry the evidence. Application alerts query spans. CPU, memory, and restarts use infrastructure metrics.
- Keep telemetry truthful. When an alert misfires on a truthful span, fix the alert's condition or the resource's lifecycle; never suppress the span.
- Missing telemetry means unknown, not healthy. Periodic spans that report observed state can show continuity.

## Deployed behavior and deployment settings

- For behavior that is already deployed, compare the public or generated contract, the live configuration, and observed execution. A default, a comment, a test, or one setting does not prove a live capability, retention, or timeout. Stop the affected change when they disagree, and say what evidence you could not reach.
- For behavior that does not exist yet, say that there is no live evidence and prove the design against the proposed contract and configuration.
- Kubernetes requests and limits belong to the service and its environment overlays.
- the deployment-state repository selects versions and overlays. Overriding another service's settings needs an explanation and authorization.
- Terraform owns machines and node-group capacity.
