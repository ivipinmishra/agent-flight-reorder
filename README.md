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

This repository is a **production-inspired reference implementation** for agent decision observability and execution reconstruction. It is **not** claimed to be production-ready.

The GitHub repository name may read `agent-flight-reorder`; the product name is **Agent Flight Recorder**.

## Why this exists

APM and distributed tracing answer *what happened in infrastructure*. Agentic systems also need:

- Why this tool, not the alternatives?
- Was the action authorized?
- What recorded decision led here?
- What happened after, and at what **estimated** cost?

If you can reconstruct **why** from evidence, the Flight Recorder is working. If you only know latency, you have ordinary observability.

## Architecture

The recorder is **not** the agent. It does not decide, execute tools, or authorize.

```mermaid
flowchart LR
  A[Agent] --> S[Python SDK]
  S --> I[Ingest API]
  I --> P[(PostgreSQL events)]
  P --> T[Timeline]
  P --> E[Deterministic explanations]
  T --> U[Dashboard]
  E --> U
```

Events are the source of truth. Runs and steps are projections. Step types are a vocabulary (they may repeat, skip, or nest), not a required pipeline.

## Quick start

```bash
docker compose up --build
```

In another shell:

```bash
python -m pip install -e ./sdk/python
python demo/travel_agent/run_demo.py
```

Open the dashboard at [http://localhost:8080](http://localhost:8080) and the API at [http://localhost:8000/docs](http://localhost:8000/docs).

Without Docker, run PostgreSQL 16, set `DATABASE_URL=postgresql+psycopg://flight:flight@localhost:5432/flight_recorder`, then `pip install -e "./backend[dev]" -e ./sdk/python` and `uvicorn app.main:app` from `backend/`.

## Demo

`python demo/travel_agent/run_demo.py` seeds ten scenarios, including **Execution #A2938**:

- Goal: Change reservation
- Decision: Need current reservation details
- Tools considered: Search, Reservation API, User Profile
- Selected: Reservation API
- Permission: `reservation.read` → allowed
- Action: GET reservation
- Result: success (mock latency ~824ms, **estimated** cost $0.0041)
- Evaluation: Reservation retrieved successfully

`--scenario 10` proves the agent continues when the backend is down.

Mock data only. No paid APIs.

## Dashboard

Run list: id, agent, goal, status, duration, steps, tool calls, **estimated** cost, started at.

Filters: agent, status, date range, tool, session, run ID.

Run detail: vertical timeline (not a DAG). Click a step for the inspector. On actions, selections, and permission checks, **Why did the agent do this?** shows recorded facts vs derived explanation vs gaps.

## Python SDK

See [docs/sdk.md](docs/sdk.md). Fail-open, bounded memory queue, no decorators, no tool execution.

## Event model

See [docs/event-model.md](docs/event-model.md). Required envelope fields: `event_id`, `run_id`, `timestamp`, `event_type`.

## Why explanations

Deterministic templates grounded only in recorded evidence. Missing reasons → *Insufficient recorded evidence to explain this action.* Details: [docs/explanation.md](docs/explanation.md).

## Security and privacy

Metadata-only tool IO by default. Secret-key redaction, header dropping, payload limits. `tenant_id` is stored but **not isolated**. See [docs/security.md](docs/security.md).

## OpenTelemetry integration

Complementary, not equivalent. V1 keeps `trace_id` / `span_id` fields and does not run a collector. [ADR-006](docs/adr/006-opentelemetry.md).

## Framework integrations

V1: framework-independent SDK + synthetic demo. LangChain, LangGraph, CrewAI, AutoGen, and OpenAI Agents adapters are roadmap items, not V1 code.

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

No authentication in V1.

## Architecture decisions

ADRs live in [docs/adr](docs/adr). Start with [docs/architecture.md](docs/architecture.md) and [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

## Limitations

- Single-trust, no RBAC, no multi-tenant isolation
- At-least-once ingest with idempotent `event_id`; queue overflow drops events
- Cost fields are estimates
- Redaction cannot classify free-text PII
- No DAG visualization, no live tail, no OTel exporter

## Roadmap (V2+)

Kafka ingest, ClickHouse, DAG UI, framework adapters, OTel bridge, authn/z, LLM-assisted explanations still grounded in the evidence object, replay, anomaly detection.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · MIT [LICENSE](LICENSE)
