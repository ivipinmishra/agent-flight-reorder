# Deterministic explanations

`GET /api/v1/runs/{run_id}/steps/{step_id}/explanation`

The engine never calls an LLM. It fills a closed set of templates with recorded fields.

If `decision.reason` and `tool_selected.reason` are both missing for an action, the API returns:

> Insufficient recorded evidence to explain this action.

## Response layers

- **Recorded fact** — copied fields
- **Derived explanation** — template using only those fields
- **Gaps** — missing evidence

The UI labels these explicitly. Later evaluations are not treated as causes of earlier actions.
