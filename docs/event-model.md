# Event model

Canonical envelope (required: `event_id`, `run_id`, `timestamp`, `event_type`):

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

## Event types

`run_started`, `run_completed`, `user_goal`, `decision`, `tools_considered`, `tool_selected`, `permission_check`, `action`, `result`, `evaluation`, `llm_call`

Unknown types are rejected (`422`).

## Ordering

Timeline order is `(timestamp, sequence, ingested_at, event_id)`. Arrival order is ignored.

## DAG-compatible pointers

`parent_run_id`, `parent_step_id`, and `attempt` are stored. V1 does not render a graph.

Do not emit hidden chain-of-thought. Put short, application-authored reasons in `data.reason`.
