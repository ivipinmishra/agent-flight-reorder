# Agent Flight Recorder — Implementation Plan

**Status:** Approved. V1 implementation in progress.

**Product one-liner:** A black box recorder for AI agents — reconstruct *why* an agent acted, from structured evidence the application chose to emit.

**Positioning (required language):** A production-*inspired* reference implementation for agent decision observability and execution reconstruction. It is not claimed to be production-ready.

**Repository note:** The GitHub repo is currently named `agent-flight-reorder`. Treat that as a typo of *recorder*. Rename when convenient; code and docs will use **Agent Flight Recorder**.

---

## 0. Review verdict

The specification is directionally right and operationally too large for a first public milestone.

The differentiator is **not** a dashboard, OpenTelemetry, framework adapters, cost BI, or a rigid eight-stage pipeline. The differentiator is a **semantic execution record**:

```
Goal → Decision → Alternatives → Selection → Authorization → Action → Outcome → Evaluation
```

If we cannot answer *“why this action?”* from stored evidence, we have built ordinary telemetry with extra labels.

**Recommendation:** Ship a lean V1 around that record (ingest → persist → reconstruct → explain → inspect). Cut or defer everything that does not improve that loop.

**Do not silently expand architecture.** After approval, implement only the increments in §16.

---

## 1. Challenges to the specification

### 1.1 Is USER GOAL → … → EVALUATION general enough?

**No, not as a required sequence.** It is a useful *canonical story* for a single tool-using turn. Real agent architectures routinely include:

| Pattern | Why the linear template fails |
|---|---|
| ReAct / loops | Decision and action repeat; evaluation is often implicit |
| Parallel tool calls | Multiple ACTION/RESULT pairs share a parent decision |
| Nested / sub-agents | A “step” is another run |
| Planner–executor | PLAN is not DECISION; handoff is not TOOL_SELECTED |
| Retries | Same logical action, new attempt, different outcome |
| Human-in-the-loop | WAIT is neither ACTION nor EVALUATION |
| Guardrails / output validation | Not the same as permission checks |
| RAG / memory | Retrieval is an action, but often not modeled as a “tool” |
| Streaming LLM tokens | There is no clean ACTION boundary |
| Multi-agent debate | Several agents, one goal, no single selected tool |

**Incorrect assumption in the spec:** that an execution is one pass through eight step types.

**V1 decision:** Treat the eight types as a **vocabulary of step kinds that may repeat, skip, nest, and run concurrently** — not as a schema-enforced pipeline. Timeline APIs order by time (and optional sequence), not by a state machine. The dashboard *prefers* that story when the data looks like it, but must render loops, gaps, and failures.

**Missing V1 kinds (minimal add):**

- `LLM_CALL` — model invocation as a first-class timed/costed span, without storing chain-of-thought
- `ERROR` / failure classification on any step (status + `failure_kind`)
- `NOTE` — explicit application annotation when nothing else fits

**Defer:** `PLAN`, `HANDOFF`, `WAIT_HUMAN`, `RETRY` as distinct types. Represent retries as a new step with `parent_step_id` + `attempt`. Represent handoffs as a child run (`parent_run_id`) plus a decision/action on the parent.

**Demo vs product:** The travel demo *should* follow the eight-stage story so the LinkedIn/README narrative is true. The engine must not require it.

### 1.2 Parallel execution, nesting, retries, loops, handoffs, parent/child runs

The proposed model (`run → steps → events` with `sequence`) is enough for **serial demos** and insufficient if we pretend `sequence` is a total order of causality.

**Missing failure modes / topology:**

- Two tools start at the same timestamp; `sequence` is assigned by the SDK, not by reality
- Out-of-order ingestion (async publisher, retries, batch)
- Duplicate `event_id` (at-least-once delivery)
- Child run finishes after parent run is marked complete
- Partial runs (process crash; no `completed` event)
- Clock skew across hosts
- “Tools considered” emitted *after* the tool call (instrumentation bug)

**V1 schema additions (small, DAG-compatible, not a graph database):**

| Field | Purpose |
|---|---|
| `parent_run_id` | Nested agents / handoffs |
| `parent_step_id` | Nested steps; retry/attempt linkage |
| `attempt` | Retry index (0-based); default 0 |
| `trace_id` / `span_id` | Correlation with OTel; optional |
| `ingested_at` | Server receive time, distinct from event `timestamp` |
| Stable `event_id` | Idempotent upsert |

**V1 will not:** compute critical path, render DAGs, or wait for child runs to close the parent. Timeline is a sorted list plus parent pointers. Future DAG views can group by `parent_step_id` without a migration that invents edges from sequence numbers.

**Ordering rule:** Reconstruct with `(timestamp, sequence, ingested_at, event_id)` as a total order. Never assume arrival order.

### 1.3 Is PostgreSQL sufficient for V1?

**Yes.** For a reference implementation and local Docker demo, PostgreSQL with JSONB is the correct default.

Kafka, ClickHouse, and OpenSearch are **premature**. They optimize for volume, fan-in, and analytical scan — none of which we have until someone actually runs this in anger.

**Honest limits (document, do not “fix” in V1):**

- High-cardinality JSONB filters (tool, session) need explicit indexes or will be slow
- Retention deletes can bloat WAL; a nightly `DELETE` is enough for demo scale
- List/search of runs is a projection problem, not a streaming problem

**V1 justification:** one process, one database, ACID upserts, easy tests, easy `docker compose`. Revisit when ingest exceeds what a single Postgres can hold for the retention window.

### 1.4 Can the SDK accidentally become the agent runtime?

**Yes, and the spec’s decorators/context managers invite that.**

Risks:

- `@recorder.tool` wrapping the actual tool function makes the recorder look like a tool proxy
- `with run.action(...)` that people put *around* HTTP calls is fine; an SDK that *performs* the HTTP call is not
- ContextVars that “helpfully” mutate agent state
- Required await of telemetry before returning tool results
- Exceptions from the publisher failing the agent (the spec forbids this; implementations will still get it wrong)
- “Example integration” that monkey-patches LangChain

**V1 SDK contract:**

1. **Observe only.** No tool execution, no policy decisions, no prompt mutation.
2. **Never raise to the caller** from publish/flush/close (except programming errors like using a closed context incorrectly — and even then, prefer log + no-op).
3. **Fire-and-forget with bounds:** in-memory queue, drop oldest or drop new on overflow, bounded payload.
4. **Explicit API first.** Context managers for timing only. **No decorators in V1.**
5. **No framework adapters in V1.** The demo travel agent *is* the integration. A `contrib/` folder with a README listing future adapters is enough.

The spec’s “ONE optional example integration” is extra surface area that will bit-rot. A synthetic agent that calls the SDK is simpler and more honest.

### 1.5 Can proposed telemetry expose sensitive information?

**Yes. “Metadata-only” is not privacy.**

High-risk fields the spec still captures by default:

- `goal` — often contains names, PNR, medical, HR, customer messages
- `reason` / `summary` / `rejected_reason` — developers will paste user text and model summaries
- `operation` + resource IDs (`GET /reservations/ABC123`)
- `session_id`, `tenant_id`, `agent_id` as correlators
- Tool input/output “metadata” that is just a thinner payload
- Errors (`PermissionDenied: user 12 ssn …`)
- Cost/token fields that imply prompt size and vendor

**Incorrect assumption:** redacting `password`/`token`/`ssn` is sufficient. Agent observability is mostly **unstructured English**, not password fields.

**V1 privacy model (strict):**

- Default capture policy: `METADATA_ONLY` for tool IO
- **Never persist** `Authorization` headers or known secret key names
- Apply redaction to **all string fields** in event `data` and `metadata`, including goal, reasons, summaries, errors — not only “payloads”
- Default max string size and max JSON depth/bytes; truncate with a marker
- **Do not offer `FULL` in V1** except behind an env flag that is off in Docker Compose and documented as unsafe (`FLIGHT_RECORDER_ALLOW_FULL_CAPTURE=false`)
- Demo data is synthetic; still run redaction on scenario 9
- Document: **if you put PII in a `reason`, we will store a redacted `reason`.** The product cannot infer sensitivity of free text.

`tenant_id` without isolation is a **security weakness**. V1 stores it as an opaque attribute for future partitioning. APIs do **not** filter by tenant auth. Docs must say: single-trust deployment only.

### 1.6 Can “why” explanations invent reasoning?

**Yes, the moment we concatenate English templates too aggressively.**

Example of invention:

- Evidence: tool selected `reservation_api`, reason empty
- Bad explanation: “The agent called Reservation API because the current reservation was required before modification.”
- That “because” was **not recorded**.

**V1 explanation engine rules:**

1. Deterministic, no LLM, no embeddings.
2. Output has three layers, labeled in API and UI:
   - **Recorded fact** — copied fields
   - **Derived explanation** — templates filled **only** with recorded fields
   - **Gap** — explicit list of missing evidence
3. If a required field for the template is missing, **do not use that template**. Fall back to “Insufficient recorded evidence to explain this action.”
4. Alternatives appear only if a `TOOLS_CONSIDERED` (or equivalent) step exists.
5. Causal window: evidence from the same run, plus ancestor steps via `parent_step_id`, plus immediately preceding steps of allowed types. **Do not** pull later evaluations backward as causes.
6. Never paraphrase beyond a small closed set of templates (see §9).

The spec’s sample explanation is acceptable **only because the demo emits those exact strings**. Tests must include a scenario where similar-looking data does **not** produce that paragraph.

### 1.7 Can cost tracking be honest?

**Only as caller-supplied estimates.**

We will not:

- Scrape vendor invoices
- Infer tokens from prompts we refuse to store
- Multiply unpublished list prices in the SDK
- Display `$` without **Estimated**

**V1:** `estimated_cost_usd` is an optional number on events/steps/runs. Aggregation is `SUM` of what was emitted. If the app never sends cost, dashboards show `—` not `$0.00`.

Document that token accounting is the **agent’s** job (or a future OTel gen-AI span). Flight Recorder stores the number; it does not compute economic truth.

### 1.8 OpenTelemetry in V1 or defer?

**Defer the integration. Keep the correlation fields.**

OTel solves distributed *how/where*. Flight Recorder solves semantic *why*. Forcing steps into spans in V1 will:

- Add exporter config, collector, and CI complexity
- Tempt people to dump prompts into span events
- Blur the product boundary the spec itself insists on

**V1:** optional `trace_id` / `span_id` on envelope; document the dual-system model; no required `opentelemetry` SDK.

**Increment 10 in the spec is cut from V1** and moved to V2 (or a post-V1 increment after the demo loop works).

### 1.9 Is a React dashboard too much for the first milestone?

**It is the largest non-differentiating cost**, but a *thin* inspector is justified for the definition of done (`docker compose up` → see execution #A2938 → click “why”).

**Cut from dashboard V1:**

- Real-time streaming
- Graph / DAG layout
- Heavy design systems, auth, org switchers
- Fancy filters that the API cannot serve cheaply

**Keep:** run list + filters that map to indexed columns (`agent_id`, `status`, time range, `run_id`, `session_id`) and a **contains-tool** filter only if we maintain a cheap projection (array column or join). Step inspector + explanation panel.

**Alternative considered and rejected for DoD:** API-only + static HTML. React is acceptable if it stays a viewer of reconstruction APIs.

### 1.10 What should be removed entirely from V1?

| Item | Action |
|---|---|
| Kafka / ClickHouse / OpenSearch | Remove |
| LangChain/LangGraph/CrewAI/AutoGen adapters | Remove (docs list only) |
| SDK decorators | Remove |
| Required OTel SDK / collector | Remove |
| `FULL` capture as a supported default mode | Remove (unsafe flag only) |
| Critical-path algorithm | Remove |
| Per-day cost productization beyond SQL aggregates | Keep one summary endpoint, no warehouse |
| Real multi-tenancy / RBAC | Remove |
| LLM-assisted explanations | Remove |
| Graph database / DAG UI | Remove |
| “Production ready” claims | Remove |
| Screenshots of a UI that does not exist yet | Add in polish increment, not day one |
| Separate agents/tools tables as source of truth | Derive from events |

**Keep but shrink:** retention (SQL delete job + env var), redaction, batch ingest, demo scenarios, GitHub Actions.

---

## 2. Architectural principles

1. **Flight Recorder is not the agent.** It does not decide, execute, authorize, or mutate behavior.
2. **Evidence over inference.** Explanations cite stored fields or they refuse.
3. **Structured decisions, never hidden chain-of-thought.** No prompt dumps, no “scratchpad,” no token stream of reasoning.
4. **Failure isolation.** Agent success is independent of recorder availability.
5. **Privacy by default.** Redact broadly; bound payloads; do not store secrets.
6. **Events are the source of truth.** Runs and steps are projections for query UX.
7. **Serial timeline now, pointers for DAG later.** No fake graph product in V1.
8. **Estimates are estimates.** Label them.
9. **Vocabulary, not a state machine.** Step types may appear in any order, including repeats and gaps.
10. **Reference quality, not platform completeness.** Prefer tests and docs over feature count.

### 2.1 Lean component architecture

```text
Agent process
  └── Python SDK (context, timers, redaction-lite, bounded async HTTP)
          │  POST /api/v1/events  (and /batch)
          ▼
FastAPI ingestion
  ├── envelope validation (Pydantic)
  ├── server-side redaction + size limits
  ├── idempotent persist (PostgreSQL)
  └── projection: upsert run + steps
          │
          ├── Timeline reconstruction (read model)
          ├── Deterministic explanation (read model)
          └── Metrics summary (SQL aggregates)
          │
          ▼
React dashboard (read-only inspector)
```

**Out of process in V1:** message bus, collector, workers beyond a optional retention CLI, OTel pipeline, authn.

**Availability:** If ingestion is down, the SDK drops/queues locally (bounded) and the agent continues. There is no local disk spool in V1 (extra failure modes: secrets on disk). Memory queue only.

---

## 3. V1 scope vs V2 scope

### 3.1 V1 (in)

- Canonical event envelope + eight canonical step types + `LLM_CALL` + failure fields
- PostgreSQL persistence, JSONB metadata
- Ingest: `POST /events`, `POST /events/batch`, idempotent `event_id`
- Python SDK: run context (sync + async), explicit step helpers, action context manager for duration, fail-open publisher
- Timeline + step + explanation APIs
- Tool consideration / selection / permission / action–result correlation
- Deterministic explanations with fact/derived/gap
- Redaction + payload limits + metadata-only default
- Cost/latency **aggregation of supplied fields**
- Thin React dashboard (list, detail timeline, inspector, why panel)
- Synthetic travel-agent demo + 10 scenarios
- Docker Compose: API + Postgres + dashboard
- pytest, ruff, mypy, frontend unit tests where cheap
- GitHub Actions
- Docs: architecture, event model, security, SDK, explanation, ADRs, this plan
- MIT, CONTRIBUTING, CODE_OF_CONDUCT
- `tenant_id` as opaque field; `GET /health`

### 3.2 V1 (explicitly out)

- OTel SDK, exporters, collectors
- Framework adapters
- Decorators
- DAG visualization / critical path
- Kafka, ClickHouse, OpenSearch
- Multi-tenant isolation, SSO, RBAC
- LLM explanations, anomaly detection, replay
- Durable local spool, exactly-once delivery
- `FULL` payload capture as a supported product mode
- Billing-grade cost

### 3.3 V2 (later)

- OTel bridge (map run/step to trace/span **without** collapsing semantics)
- LangGraph / CrewAI / OpenAI Agents adapters
- Streaming UI, DAG view
- Kafka ingest, columnar analytics
- Authn/z, tenant partitioning
- LLM-assisted explanations **grounded in the same evidence object** (still no CoT capture)
- Policy-violation detection, agent comparison, replay
- Durable buffers, backpressure signaling (still fail-open)

---

## 4. Domain model

Core abstraction remains **Run → Steps → Events**, with events canonical.

### 4.1 AgentRun (projection)

| Field | Notes |
|---|---|
| `run_id` | Client- or server-generated; unique |
| `tenant_id` | Opaque; **no isolation in V1** |
| `agent_id` | |
| `agent_version` | optional |
| `session_id` | optional |
| `parent_run_id` | nested/handoff |
| `trace_id` | optional correlation |
| `goal` | redacted string |
| `status` | `running` \| `success` \| `failed` \| `blocked` \| `unknown` |
| `started_at` / `completed_at` | from events |
| `total_latency_ms` | completed_at - started_at, or sum if incomplete |
| `estimated_cost_usd` | sum of child estimates |
| `step_count` / `tool_call_count` | denormalized for list view |
| `metadata` | JSONB, redacted |

**Status mapping (honest):**

- `blocked` — authorization denied or policy rejection prevented action
- `failed` — error/timeout/invalid output after an attempt to act
- `success` — run completion event with success, or inferred only if we have an explicit run-end (prefer explicit)
- `running` — no terminal event
- `unknown` — contradictory or missing terminal evidence (do not guess success)

Do not mark success merely because the last tool returned 200 if no evaluation/run-end exists.

### 4.2 AgentStep (projection)

| Field | Notes |
|---|---|
| `step_id` / `run_id` | |
| `parent_step_id` | optional |
| `sequence` | client hint; not sole order |
| `attempt` | default 0 |
| `step_type` | enum, see below |
| `started_at` / `completed_at` | |
| `status` | |
| `summary` | short recorded text |
| `failure_kind` | optional enum |
| `estimated_cost_usd` / `duration_ms` | |
| `metadata` | JSONB |

**Step types (V1):**

`USER_GOAL`, `DECISION`, `TOOLS_CONSIDERED`, `TOOL_SELECTED`, `PERMISSION_CHECK`, `ACTION`, `RESULT`, `EVALUATION`, `LLM_CALL`

Unknown `step_type` from older clients: store as-is in events; projection may map to `NOTE` equivalent via metadata `raw_type` rather than failing ingest. **Prefer reject unknown types in V1** for schema discipline (breaking change later is OK for a reference project). Decision: **reject unknown event/step types at ingest** with 422; SDK only emits known types.

### 4.3 AgentEvent (source of truth)

Envelope fields required: `event_id`, `run_id`, `timestamp`, `event_type`.

Optional: `step_id`, `parent_step_id`, `trace_id`, `span_id`, `agent_id`, `session_id`, `tenant_id`, `duration_ms`, `estimated_cost_usd`, `status`, `failure_kind`, `metadata`, `data`.

`event_type` aligns with step types plus lifecycle: `run_started`, `run_completed`, `step_started`, `step_completed`, and the semantic types above. **Simplification for V1:** the SDK emits **semantic events** that *are* the steps (one event can create/update a step). Separate `step_started`/`step_completed` only for long actions (action context manager).

This avoids triple-writing started/data/completed for a decision that is instantaneous.

---

## 5. Event model

### 5.1 Envelope (canonical)

```json
{
  "event_id": "evt_...",
  "run_id": "run_A2938",
  "timestamp": "2026-08-18T10:15:05.000Z",
  "event_type": "tool_selected",
  "tenant_id": "local",
  "trace_id": null,
  "span_id": null,
  "agent": { "id": "travel-agent", "version": "1.0" },
  "session_id": "sess_...",
  "step": { "id": "step_004", "sequence": 4, "parent_step_id": "step_002", "attempt": 0 },
  "status": "ok",
  "duration_ms": null,
  "estimated_cost_usd": null,
  "data": {},
  "metadata": {}
}
```

### 5.2 `data` shapes by type (normative)

Keep these small and explicit so explanations have fields to cite.

| event_type | `data` (primary) |
|---|---|
| `user_goal` | `goal` |
| `decision` | `summary`, `reason`, `confidence` (optional, 0–1), `decision_type` (optional app string) |
| `tools_considered` | `tools`: `[{tool, status, reason, version?}]` |
| `tool_selected` | `tool`, `reason`, `version?` |
| `permission_check` | `permission`, `resource`, `decision`, `reason`, `policy`, `policy_version` |
| `action` | `tool`, `operation`, `tool_version?`, capture_policy, input_metadata (redacted) |
| `result` | `tool`, `status`, `error_type?`, output_metadata, `http_status?` |
| `evaluation` | `outcome`, `success`, `next_capability?` |
| `llm_call` | `model?`, `provider?`, `duration_ms?`, `estimated_cost_usd?` — **no prompt, no completion, no CoT** |
| `run_started` / `run_completed` | status, optional error |

### 5.3 Action/result correlation

- `action` and `result` share `step_id` (same ACTION step) **or** result sets `parent_step_id` to the action step.
- V1 SDK: `with run.action(...)` creates one step; `.result()` emits a `result` event on that step.
- If result arrives without action: still store; explanation may be insufficient.

### 5.4 Tools considered vs selected

Allow inconsistency (selected tool not in considered list). Explanation must **not** invent a rejection reason. It should state the gap.

### 5.5 Capture policies (tool IO only)

| Policy | V1 |
|---|---|
| `NONE` | no input/output metadata keys |
| `METADATA_ONLY` | **default** — names, counts, sizes, status codes; no raw args |
| `REDACTED` | allow a redacted subset of declared keys |
| `FULL` | **not a V1 product mode**; only if unsafe env flag enabled |

The policy applies to tool IO. Goals/reasons still go through redaction.

---

## 6. Database design

**Engine:** PostgreSQL 16.

### 6.1 Tables

**`events`**

- `event_id` TEXT PRIMARY KEY
- `run_id` TEXT NOT NULL
- `step_id` TEXT NULL
- `event_type` TEXT NOT NULL
- `timestamp` TIMESTAMPTZ NOT NULL
- `ingested_at` TIMESTAMPTZ NOT NULL DEFAULT now()
- `payload` JSONB NOT NULL  — full envelope after redaction
- Indexes: `(run_id, timestamp, event_id)`, `(event_id)` PK, GIN on `payload` only if needed later

**`runs`**

- PK `run_id`
- Columns listed in §4.1 for list/filter
- `tools_used` TEXT[] — projection for filter-by-tool
- Indexes: `(started_at DESC)`, `(agent_id, started_at DESC)`, `(status, started_at DESC)`, `(session_id)`, `(tenant_id)` (not used for auth)

**`steps`**

- PK `(run_id, step_id)`
- Columns in §4.2
- Index `(run_id, timestamp/sequence)`

No extra catalog tables. `GET /agents` and `GET /tools` are `SELECT DISTINCT` with limits.

### 6.2 Ingest transaction

1. Upsert `events` by `event_id` (identical payload: no-op; different payload: **reject 409** — do not silently clobber)
2. Upsert `runs` / `steps` from envelope
3. Recompute run aggregates incrementally (cost sum, counters, status if terminal)

**Partial failure:** one transaction so projections cannot diverge from the event.

### 6.3 Retention

- Env: `FLIGHT_RECORDER_RETENTION_DAYS` (default 30; `0` means disable cleanup)
- CLI/cron: `DELETE FROM events WHERE ingested_at < now() - interval`; then delete steps/runs with no remaining events (or delete runs by `started_at` and cascade)
- Document: JSONB growth, index bloat, demo-scale only

---

## 7. SDK design

Package: `agent_flight_recorder` under `sdk/python`.

### 7.1 Public API (V1)

```python
from agent_flight_recorder import FlightRecorder

recorder = FlightRecorder(endpoint="http://localhost:8000", fail_open=True)

with recorder.run(agent="travel-agent", goal="Change reservation") as run:
    run.decision(summary="...", reason="...")
    run.tools_considered([...])
    run.tool_selected(tool="reservation_api", reason="...")
    run.permission_check(permission="reservation.read", result="allowed", ...)
    with run.action(tool="reservation_api", operation="GET reservation") as action:
        action.result(status="success")
    run.evaluate(outcome="...", success=True)
    run.llm_call(model="mock-llm", estimated_cost_usd=0.001, duration_ms=12)
```

Async: `async with recorder.run(...)` and the same methods (sync emit to queue).

### 7.2 Behavior

- Generate `run_id` / `step_id` / `event_id` (ulid or `run_`/`step_`/`evt_` + uuid)
- Timestamps in UTC
- Action context manager measures duration
- `ContextVar` for current run; nested `run()` = child run with `parent_run_id`
- HTTP client: batch flush every N ms or N events; timeout short
- On error: log; increment drop counter; **do not raise**
- Queue max (e.g. 1000 events); drop policy documented
- Optional `capture_policy` on action
- **No decorators**

### 7.3 What the SDK must not do

- Import LangChain / OpenAI
- Execute tools
- Retry forever (bounded retries then drop)
- Write secrets to disk
- Compute vendor cost from tokens unless the caller passed `estimated_cost_usd`

### 7.4 Failure isolation tests

Scenario 10: wrong port / connection refused → agent function still returns its business result.

---

## 8. Privacy model

### 8.1 Layers

1. **SDK (optional local redaction):** same rules, so dropped-from-queue dumps in logs are safer (logs must not print raw events in debug by default)
2. **Server (authoritative):** never trust the client to have redacted

### 8.2 Default secret key names / patterns

`password`, `token`, `authorization`, `api_key`, `secret`, `cookie`, `ssn`, `credit_card`, `creditcard`, plus `bearer` values, PEM headers, JWT-shaped strings.

Custom patterns via env: regex list.

Authorization headers: drop always.

### 8.3 Truncation

- Max JSON bytes per event (e.g. 32 KiB)
- Max string length (e.g. 2 KiB)
- Over-limit: store `{ "_truncated": true, "_omitted_bytes": N }`

### 8.4 Residual risk (document)

Free-text `goal` and `reason` can still contain PII after key-based redaction. V1 does not run NER. Operators must treat the store as sensitive.

---

## 9. Explanation engine

Endpoint: `GET /api/v1/runs/{run_id}/steps/{step_id}/explanation`

### 9.1 Output schema

```json
{
  "question": "Why did the agent call reservation_api?",
  "explanation": {
    "kind": "derived",
    "text": "...",
    "insufficient_evidence": false
  },
  "recorded_facts": [ { "source_step_id": "...", "field": "...", "value": "..." } ],
  "alternatives": { "selected": {}, "rejected": [] },
  "permission": {},
  "gaps": [],
  "evidence": []
}
```

`kind` is `derived` or `insufficient`. UI labels **RECORDED FACT** vs **DERIVED EXPLANATION**.

### 9.2 Template policy (closed set)

Examples:

- If `tool_selected.reason` present: `"The agent selected {tool} because {reason}."` (`reason` is recorded)
- If `permission.decision == denied`: `"The action was not executed because permission {permission} was denied."` (+ recorded `reason` if present)
- If action without selected tool and without decision reason: insufficient

**No** template that asserts “required before modification” unless that string is in `decision.reason` or equivalent recorded field.

### 9.3 Evidence selection

Walk backward from target step:

1. Same `step_id` events
2. `parent_step_id` chain
3. Previous steps in time order until `USER_GOAL` / `run_started`, capped (e.g. 50 steps)

Include tools_considered, tool_selected, permission_check, decision, correlated result.

Scenario 8: a run with only an ACTION event → insufficient.

---

## 10. API design

Base: `/api/v1`

| Method | Path | Notes |
|---|---|---|
| POST | `/events` | single envelope |
| POST | `/events/batch` | `{ "events": [ ... ] }` max batch size |
| GET | `/runs` | filters: agent, status, from, to, session, run_id, tool |
| GET | `/runs/{run_id}` | |
| GET | `/runs/{run_id}/timeline` | ordered steps + display summaries |
| GET | `/runs/{run_id}/steps` | |
| GET | `/runs/{run_id}/steps/{step_id}` | inspector payload |
| GET | `/runs/{run_id}/steps/{step_id}/explanation` | |
| GET | `/agents` | distinct agent_id |
| GET | `/tools` | distinct tools from projection |
| GET | `/metrics/summary` | counts, **estimated** cost sums, latency percentiles if cheap |
| GET | `/health` | db ping |

No auth in V1 (localhost / compose network). Document as unsafe for the internet.

Idempotency: `event_id`. Batch: per-item success/failure list so one bad event does not hide others (or all-or-nothing — **prefer per-item** for demo robustness).

---

## 11. Frontend plan

- Vite + React + TypeScript
- No auth
- Pages: **Run list**, **Run detail**
- Run detail: header (id, status, agent, duration, **estimated** cost) + vertical timeline (not a graph)
- Click step → inspector drawer (fields in §spec 16, including related `parent_step_id`)
- “Why did the agent do this?” on ACTION, TOOL_SELECTED, PERMISSION_CHECK (and DENIED)
- Visual distinction: facts vs derived vs gaps
- Filters matching API
- Empty/error/backend-down states

Skip: routing auth, virtualized infinite graphs, live tail.

---

## 12. Demo

`demo/travel_agent/` — mock reservation data only.

**Pinned demo run:** `run_A2938` (deterministic IDs for screenshot/README).

Flow matches the spec story (reservation retrieve then optional change), using **mock sleeps** to approximate 824 ms if we want the README number — **do not lie**: either sleep ~824 ms in the mock tool or record `duration_ms=824` as **synthetic demo timing** and document it. Prefer measuring real mock delay so latency is not a magic constant.

**Scenarios 1–10** as enumerated in the spec, including:

- Permission denied → run `blocked`, explanation from policy fields
- Timeout → `failure_kind=TIMEOUT`
- Strategy change after failure → second decision + different tool, `parent_step_id` or later sequence
- Insufficient evidence run
- Redaction (password/token in metadata)
- Backend down (SDK fail-open)

`python demo/travel_agent/run_demo.py` seeds all scenarios (or flags `--scenario`).

**No paid APIs.**

---

## 13. Testing strategy

No paid APIs. Postgres via Docker or testcontainers / compose in CI; SQLite is **not** used (JSONB/index fidelity). Prefer compose service `postgres` in CI.

**Must cover:**

- Ingest, idempotency, 409 on payload conflict
- Out-of-order events still produce a sorted timeline
- Decision / tools considered / permission / action-result correlation
- Explanation happy path (A2938) **and** insufficient evidence
- Explanation does not invent missing reasons (negative tests)
- Cost sum, latency from timestamps
- Redaction of nested keys and headers
- Payload oversize truncation
- Retention delete
- SDK ContextVar + async
- SDK fail-open
- Unknown types 422
- Duplicate considered/selected inconsistency does not crash explain
- Child `parent_run_id` stored (even if UI is flat)

Frontend: render timeline from fixture JSON; explanation badge kinds.

Lint: ruff + mypy (backend/SDK); `tsc` for frontend.

---

## 14. Observability of the recorder itself

- Structured logs: ingest counts, drop reasons, redaction truncations
- `/health`
- **Do not** require OTel for the recorder in V1

---

## 15. Risks, assumptions, missing failure modes

### 15.1 Risks

| Risk | Mitigation |
|---|---|
| SDK becomes a wrapper runtime | No decorators; code review; tests that tools are user-called |
| PII in reasons | Broad redaction + docs; no FULL mode |
| Explanations over-claim | Insufficient fallback; negative tests |
| Scope explosion (dashboard/OTel/adapters) | This plan’s V1 cut list |
| At-least-once duplicates | `event_id` PK |
| Clock skew | `ingested_at` + documented order tuple |
| Projection drift | Single transaction |
| `tenant_id` false security | Docs + no authz |
| Demo latency/cost look “real” | Label estimated; document synthetic agent |

### 15.2 Assumptions

- Single-trust local/dev deployment
- Callers emit structured decisions (we cannot recover why from HTTP spans alone)
- Python is the only SDK language in V1
- Demo agent is scripted, not an LLM
- Users will run Docker Compose

### 15.3 Failure modes the spec underplayed

- Duplicate/conflicting `event_id`
- Out-of-order and delayed batches
- Result without action; action without result
- Run never completed
- Child run orphaned
- Queue overflow (silent loss of *why*)
- Partial redaction that still leaves PNR in `goal`
- Operator enables debug logging and prints events
- Timezones / naive datetime
- Cost fields as strings
- Unicode / huge graphs in metadata
- Ingest 422 causing SDK retry storms — SDK must not hammer 4xx

---

## 16. Implementation increments (after approval)

Do not start these until approved. After **each** increment: tests, lint, typecheck, security note, update this plan’s “Increment log”, no silent architecture change.

| # | Scope | Exit criteria |
|---|---|---|
| 1 | Domain models, envelope, Postgres, ingest APIs, idempotency tests | Events persist; duplicate IDs handled |
| 2 | Python SDK: context, steps, async queue, fail-open | Unit tests w/o live agent frameworks |
| 3 | Timeline reconstruction API | Order tuple tests; loops/repeats allowed |
| 4 | Correlation: tools considered/selected, permission, action/result | Inspector fields populated |
| 5 | Deterministic explanation + insufficient + no-invention tests | A2938 + scenario 8 |
| 6 | Redaction, limits, capture policy | Nested secrets; header drop |
| 7 | Cost/latency aggregates + metrics summary | NULLs ≠ $0 |
| 8 | React dashboard (list, timeline, inspector, why) | Compose-served UI |
| 9 | Demo travel agent + scenarios 1–10 | `run_demo.py` |
| 10 | **Cut:** OTel SDK. **Replace with:** `trace_id`/`span_id` fields + docs ADR-006 only | No collector |
| 11 | Docker Compose, GitHub Actions, ruff/mypy/pytest/tsc | CI green |
| 12 | README, ADRs, remaining docs, LICENSE, COC, sample data | Public-quality narrative |

**Increment 10 change vs spec:** documentation + correlation IDs, not an OTel integration. If a later approval wants a *optional* `opentelemetry` extra, it becomes V1.1 / V2.

### Increment log

| Increment | Date | Notes |
|---|---|---|
| Plan | 2026-08-18 | Spec review; V1 cut; approved |
| 1–12 | 2026-08-18 | Implemented V1 per this plan: ingest, SDK, timeline, explain, redaction, metrics, dashboard, demo, correlation IDs, Compose/CI, docs |

---

## 17. ADRs to write in increment 12 (titles locked now)

- **ADR-001** Flight Recorder is separate from agent runtime
- **ADR-002** Structured decision metadata, not chain-of-thought
- **ADR-003** Metadata-only capture default; no FULL product mode in V1
- **ADR-004** Deterministic explanations only
- **ADR-005** PostgreSQL is sufficient for V1
- **ADR-006** Flight Recorder vs OpenTelemetry (complementary; OTel deferred)
- **ADR-007** Events are source of truth; runs/steps are projections
- **ADR-008** Step types are a vocabulary, not a required pipeline
- **ADR-009** No framework adapters in V1; demo agent is the integration
- **ADR-010** Fail-open SDK with bounded memory queue, no disk spool

---

## 18. Proposed repository layout (V1)

```text
.
├── backend/                 # FastAPI app + tests
├── sdk/python/              # agent_flight_recorder
├── frontend/                # Vite React app
├── demo/travel_agent/
├── docs/                    # this plan, then architecture, ADRs, ...
├── docker/
├── .github/workflows/
├── docker-compose.yml
├── LICENSE
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
└── README.md
```

No extra services in Compose except `db`, `api`, `web`.

---

## 19. Definition of done (revised, still meets the demo story)

1. `docker compose up` starts Postgres, API, dashboard
2. `python demo/travel_agent/run_demo.py` emits scenarios including **Execution #A2938**
3. Dashboard shows A2938: goal, decision, tools considered (Search, Reservation API, User Profile), selection, permission allowed, GET reservation, success, latency on the order of the mock, **estimated** cost, evaluation
4. “Why did the agent do this?” returns evidence-grounded derived text **or** insufficient — never speculation
5. Scenario 10: agent continues if API is down
6. Tests pass in CI without paid credentials
7. README states reference-implementation positioning and privacy limits

---

## 20. Approval checkpoint

Please approve or amend:

1. **Vocabulary vs pipeline** for step types  
2. **No OTel SDK / no framework adapters / no decorators in V1**  
3. **Events as source of truth + Postgres projections**  
4. **No FULL capture product mode**  
5. **Thin React inspector kept for DoD**  
6. **`LLM_CALL` added; PLAN/HANDOFF/WAIT deferred**  
7. **Explanation refuse-over-invent** including negative tests  

After written approval, implementation starts at increment 1.
