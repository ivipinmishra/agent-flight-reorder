# Agent Flight Recorder

> A black box recorder for AI agents.

Traditional observability can tell you that an API call took 824ms.

Agent Flight Recorder helps explain why the agent made that API call in the first place.

```text
USER GOAL
      ↓
DECISION
      ↓
TOOLS CONSIDERED
      ↓
TOOL SELECTED
      ↓
PERMISSION CHECK
      ↓
ACTION
      ↓
RESULT
      ↓
EVALUATION
```

This repository is a **production-inspired reference implementation** for agent decision observability and execution reconstruction. It is **not** production-ready.

The GitHub repository may be named `agent-flight-reorder`. The product name is **Agent Flight Recorder**.

---

## Why this exists

APM and distributed tracing answer *what happened in infrastructure*:

- API latency
- errors
- traces
- CPU / memory
- service dependencies

Agentic systems need another layer. For an execution you should be able to reconstruct:

| Question | Ordinary observability | Flight Recorder |
|---|---|---|
| What was called? | Yes | Yes |
| How long did it take? | Yes | Yes |
| Why this tool? | No | Recorded alternatives + reasons |
| Why not the others? | No | Rejected candidates with reasons |
| Was it authorized? | Maybe an auth log | First-class permission event |
| What decision preceded it? | No | Structured decision metadata |
| What happened after? | Spans, if instrumented | Result + evaluation |

If you can reconstruct **why** from stored evidence, the Flight Recorder is working.

If you only know `GET /reservations/ABC123` took 824ms, you have ordinary observability.

---

## Architecture

The Flight Recorder is **not** the agent. It does not decide, execute tools, authorize, or mutate behavior.

Agent execution continues if the recorder is unavailable.

```mermaid
flowchart TD
  agent[Agent / agent framework]
  sdk[Python SDK - observe only]
  ingest[Event ingestion]
  redact[Redaction and payload limits]
  events[(PostgreSQL events - source of truth)]
  proj[Run and step projections]
  timeline[Timeline reconstruction]
  explain[Deterministic explanation engine]
  api[HTTP APIs]
  ui[Dashboard]

  agent --> sdk
  sdk --> ingest
  ingest --> redact
  redact --> events
  events --> proj
  proj --> timeline
  proj --> explain
  timeline --> api
  explain --> api
  api --> ui
```

Events are the source of truth. Runs and steps are projections.

Step types are a **vocabulary**, not a required pipeline. They may repeat, skip, nest, or run concurrently. The travel demo follows the eight-stage story so the narrative above is true; the engine does not require that order.

---

## Quick start

```bash
docker compose up --build
```

In another shell:

```bash
python -m pip install -e ./sdk/python
python demo/travel_agent/run_demo.py
```

Then open:

- Dashboard: [http://localhost:8080](http://localhost:8080)
- OpenAPI: [http://localhost:8000/docs](http://localhost:8000/docs)

Look for **Execution #A2938**, click the Reservation API action, then **Why did the agent do this?**

Without Docker: PostgreSQL 16, `DATABASE_URL=postgresql+psycopg://flight:flight@localhost:5432/flight_recorder`, then from `backend/`:

```bash
python -m pip install -e "./backend[dev]" -e ./sdk/python
uvicorn app.main:app --reload --port 8000
```

Frontend (optional, Vite): `cd frontend && npm install && npm run dev` — proxied to the API on port 8000. Compose serves the built UI on **8080**.

---

## Demo

`python demo/travel_agent/run_demo.py` uses **mock reservation data only**. No paid APIs.

### Execution #A2938

Goal: Change reservation

| Step | Recorded |
|---|---|
| USER GOAL | Change reservation |
| DECISION | Need current reservation details |
| TOOLS CONSIDERED | Search (rejected), Reservation API (selected), User Profile (rejected) |
| TOOL SELECTED | Reservation API — authoritative reservation data |
| PERMISSION CHECK | `reservation.read` → allowed |
| ACTION | GET reservation |
| RESULT | Success · ~824ms mock latency · **estimated** cost $0.0041 |
| EVALUATION | Reservation retrieved successfully. Next: modify reservation. |

### Scenarios

| # | What it shows |
|---|---|
| 1 | Successful multi-step change |
| 2 | A2938 — alternatives recorded, one selected |
| 3 | Tool rejected for missing permission |
| 4 | Permission denied → run `blocked` |
| 5 | Tool timeout |
| 6 | Strategy change after tool failure |
| 7 | Long run with multiple decisions |
| 8 | Insufficient evidence for explanation |
| 9 | Sensitive-field redaction |
| 10 | Recorder down; agent still returns |

```bash
python demo/travel_agent/run_demo.py --scenario 10
```

---

## Dashboard

**Run list:** run ID, agent, goal, status, duration, steps, tool calls, **estimated** cost, started at.

**Filters:** agent, status, date range, tool, session, run ID.

**Run detail:** vertical timeline (not a DAG). Click a step for the inspector: type, timestamps, duration, tool, operation, decision summary, reason, authorization, metadata, cost, errors, related steps.

On ACTION, TOOL SELECTED, and PERMISSION CHECK steps: **Why did the agent do this?**

The UI labels:

- **RECORDED FACT** — copied from storage
- **DERIVED EXPLANATION** — template filled only with recorded fields
- **INSUFFICIENT EVIDENCE** — when a required field was never emitted

It does not speculate.

---

## Python SDK

The SDK observes. It does not wrap or execute your tools.

```python
from agent_flight_recorder import FlightRecorder

recorder = FlightRecorder(endpoint="http://localhost:8000", fail_open=True)

with recorder.run(agent="travel-agent", goal="Change reservation") as run:
    run.decision(
        summary="Need current reservation details",
        reason="Current reservation details are required before modification",
    )
    run.tools_considered([
        {"tool": "search", "status": "rejected", "reason": "Cannot retrieve authenticated reservation"},
        {"tool": "reservation_api", "status": "selected", "reason": "Provides authoritative reservation data"},
        {"tool": "user_profile", "status": "rejected", "reason": "Does not contain reservation details"},
    ])
    run.tool_selected(
        tool="reservation_api",
        reason="Provides authoritative reservation data",
    )
    run.permission_check(
        permission="reservation.read",
        result="allowed",
        resource="reservation",
        policy="travel-agent-policy",
        policy_version="3",
    )
    with run.action(tool="reservation_api", operation="GET reservation") as action:
        result = reservation_api.get("ABC123")  # your code, not the SDK
        action.result(status="success", http_status=200, estimated_cost_usd=0.0041)
    run.evaluate(outcome="Reservation retrieved successfully.", success=True)
```

- IDs, timestamps, and action durations are generated automatically
- `ContextVar` propagation; nested `run()` sets `parent_run_id`
- Sync and `async with recorder.run(...)`
- Bounded in-memory queue; publish failures are logged, not raised
- **No decorators** in V1 (they make the SDK look like a tool proxy)

Full notes: [docs/sdk.md](docs/sdk.md).

---

## Event model

Required on every event: `event_id`, `run_id`, `timestamp`, `event_type`.

```json
{
  "event_id": "evt_123",
  "run_id": "run_A2938",
  "timestamp": "2026-08-18T10:15:05.000Z",
  "event_type": "tool_selected",
  "agent": { "id": "travel-agent", "version": "1.0" },
  "step": { "id": "step_004", "sequence": 4, "parent_step_id": null, "attempt": 0 },
  "data": {
    "tool": "reservation_api",
    "reason": "Provides authoritative reservation data"
  }
}
```

Canonical types: `run_started`, `run_completed`, `user_goal`, `decision`, `tools_considered`, `tool_selected`, `permission_check`, `action`, `result`, `evaluation`, `llm_call`.

Unknown types are rejected (`422`). Timeline order is `(timestamp, sequence, ingested_at, event_id)`.

Do **not** emit hidden chain-of-thought, prompts, or completions. Emit short, application-authored reasons.

Details: [docs/event-model.md](docs/event-model.md).

---

## Why explanations

`GET /api/v1/runs/{run_id}/steps/{step_id}/explanation`

V1 is **deterministic**. No LLM. Templates use recorded fields only. If `decision.reason` and `tool_selected.reason` are missing:

> Insufficient recorded evidence to explain this action.

Example when evidence exists:

```json
{
  "question": "Why did the agent call reservation_api?",
  "explanation": {
    "kind": "derived",
    "text": "The agent called reservation_api because Current reservation details are required before modification.",
    "insufficient_evidence": false
  },
  "recorded_facts": [
    {"step_type": "DECISION", "field": "reason", "value": "Current reservation details are required before modification"}
  ],
  "alternatives": {
    "selected": {"tool": "reservation_api", "status": "selected"},
    "rejected": [{"tool": "search", "status": "rejected"}]
  }
}
```

[docs/explanation.md](docs/explanation.md)

---

## Security and privacy

Treat the store as sensitive even in local use.

- Default tool IO policy: `METADATA_ONLY`
- `FULL` capture is not a V1 product mode (`FLIGHT_RECORDER_ALLOW_FULL_CAPTURE` is off)
- `Authorization` headers are dropped
- Keys matching password, token, api_key, secret, cookie, ssn, credit_card (and similar) are redacted
- String and JSON size limits
- `tenant_id` is stored as an opaque field — **V1 does not isolate tenants and has no auth**

Free-text `goal` and `reason` can still contain PII. V1 does not run NER.

[docs/security.md](docs/security.md)

---

## Cost and latency

`estimated_cost_usd` is **caller-supplied**. The recorder sums what it is given. Missing values display as `—`, never as `$0.00` pretending to be a bill.

Latency is measured from timestamps (run, step, action context manager). Mock demo latency for A2938 is a real sleep in the fake reservation client (~824ms), not a hardcoded dashboard lie.

---

## OpenTelemetry

OpenTelemetry describes distributed *how/where* (spans, resources).

Flight Recorder describes semantic *why* (alternatives, authorization, decisions).

V1 stores optional `trace_id` / `span_id` for joins. It does **not** ship an OTel SDK, exporter, or collector.

[ADR-006](docs/adr/006-opentelemetry.md)

---

## Framework integrations

V1 ships:

1. A framework-independent Python SDK
2. A synthetic travel-agent demo that calls that SDK

LangChain, LangGraph, CrewAI, AutoGen, and the OpenAI Agents SDK are **not** vendored. Copy the SDK calls into your agent. Adapters are a V2 item.

---

## API reference

| Method | Path |
|---|---|
| POST | `/api/v1/events` |
| POST | `/api/v1/events/batch` |
| GET | `/api/v1/runs` |
| GET | `/api/v1/runs/{run_id}` |
| GET | `/api/v1/runs/{run_id}/timeline` |
| GET | `/api/v1/runs/{run_id}/steps` |
| GET | `/api/v1/runs/{run_id}/steps/{step_id}` |
| GET | `/api/v1/runs/{run_id}/steps/{step_id}/explanation` |
| GET | `/api/v1/agents` |
| GET | `/api/v1/tools` |
| GET | `/api/v1/metrics/summary` |
| GET | `/health` |

Duplicate `event_id` with the same payload is a no-op. A different payload is `409`.

Query filters on `GET /api/v1/runs`: `agent`, `status`, `session_id`, `run_id`, `tool`, `from`, `to`.

No authentication in V1. Do not expose this on the public internet as-is.

---

## Architecture decisions

| ADR | Decision |
|---|---|
| [001](docs/adr/001-separate-from-runtime.md) | Recorder is not the agent runtime |
| [002](docs/adr/002-structured-decisions.md) | Structured decisions, not chain-of-thought |
| [003](docs/adr/003-metadata-only-default.md) | Metadata-only capture default |
| [004](docs/adr/004-deterministic-explanations.md) | Deterministic explanations |
| [005](docs/adr/005-postgres-v1.md) | PostgreSQL is enough for V1 |
| [006](docs/adr/006-opentelemetry.md) | Complementary to OpenTelemetry; OTel SDK deferred |
| [007](docs/adr/007-events-source-of-truth.md) | Events are canonical |
| [008](docs/adr/008-step-vocabulary.md) | Step types are a vocabulary, not a pipeline |
| [009](docs/adr/009-no-framework-adapters.md) | No framework adapters in V1 |
| [010](docs/adr/010-fail-open-queue.md) | Fail-open SDK, memory queue, no disk spool |

See also [docs/architecture.md](docs/architecture.md) and [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

---

## Repository layout

```text
backend/          FastAPI app, ingest, timeline, explanation, tests
sdk/python/       agent_flight_recorder package
frontend/         Vite + React inspector
demo/travel_agent Synthetic demo + scenarios
docs/             Architecture, event model, ADRs
docker/           API, web, Postgres init
docker-compose.yml
```

---

## Tests and CI

```bash
python -m pip install -e "./backend[dev]" -e ./sdk/python
export DATABASE_URL=postgresql+psycopg://flight:flight@127.0.0.1:5432/flight_recorder_test
pytest backend/tests sdk/python/tests demo/travel_agent
ruff check --config backend/pyproject.toml backend sdk/python/src sdk/python/tests demo
mypy --config-file backend/pyproject.toml backend/app
cd frontend && npm test && npm run build
```

GitHub Actions runs the same checks with a Postgres service. No paid API credentials are required.

---

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://flight:flight@localhost:5432/flight_recorder` | SQLAlchemy URL |
| `FLIGHT_RECORDER_RETENTION_DAYS` | `30` | Cleanup window; `0` disables |
| `FLIGHT_RECORDER_ALLOW_FULL_CAPTURE` | `false` | Unsafe; leave off |
| `FLIGHT_RECORDER_MAX_EVENT_BYTES` | `32768` | Envelope cap |
| `FLIGHT_RECORDER_MAX_STRING_LENGTH` | `2048` | String cap |
| `FLIGHT_RECORDER_REDACT_PATTERNS` | empty | `;;`-separated regexes |
| `FLIGHT_RECORDER_URL` | `http://127.0.0.1:8000` | Demo SDK endpoint |

Retention CLI after install: `flight-recorder-retain`.

---

## Limitations

- Single-trust local/dev deployment; no RBAC; `tenant_id` is not isolation
- At-least-once ingest; full queues drop events (prefer that over failing the agent)
- Costs are estimates
- Redaction cannot classify arbitrary English as PII
- No DAG UI, live tail, Kafka, ClickHouse, or OTel exporter

---

## Roadmap (V2+)

Kafka ingest, columnar analytics, DAG visualization, framework adapters, OTel bridge, authn/z and tenant partitioning, LLM-assisted explanations **still grounded in the same evidence object**, replay, anomaly detection.

Do not add those until a real agent is emitting structured decisions.

---

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · MIT [LICENSE](LICENSE)
