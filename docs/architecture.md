# Architecture

Agent Flight Recorder observes structured events emitted by agents and reconstructs execution history. It is **not** the agent.

```mermaid
flowchart TD
  agent[Agent / framework] --> sdk[Flight Recorder SDK]
  sdk --> ingest[Event ingestion]
  ingest --> redact[Redaction and payload limits]
  redact --> events[(PostgreSQL events)]
  events --> runs[Run and step projections]
  runs --> timeline[Timeline reconstruction]
  runs --> explain[Deterministic explanation engine]
  timeline --> api[HTTP APIs]
  explain --> api
  api --> ui[Dashboard]
```

## Principles

- Observe only: no tool execution, no policy decisions, no prompt mutation.
- Events are the source of truth; runs/steps are projections.
- Step types are a vocabulary, not a required pipeline.
- Agent execution continues if the recorder is down.
- Explanations cite recorded fields or refuse.

## Process layout (V1)

Compose services: PostgreSQL, FastAPI, nginx-served React UI.

There is no Kafka, collector, or worker besides an optional retention CLI (`flight-recorder-retain`).

## OpenTelemetry

V1 stores optional `trace_id` and `span_id` on the event envelope. It does not export spans. See [ADR-006](adr/006-opentelemetry.md).

## Multi-tenancy

`tenant_id` is an opaque attribute. V1 APIs do not authenticate or isolate tenants. Single-trust development deployments only.

## Storage growth

JSONB events grow with reason text and metadata. Use `FLIGHT_RECORDER_RETENTION_DAYS` (default 30) and `flight-recorder-retain`. This is demo-scale, not a warehouse.
