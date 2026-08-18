# Contributing

Thanks for considering a contribution to Agent Flight Recorder.

This is a production-*inspired* reference implementation. Prefer small, evidence-preserving changes over platform expansion.

## Ground rules

1. Do not capture hidden chain-of-thought or raw prompts.
2. Do not make the SDK execute tools or authorize actions.
3. Telemetry failures must not fail the agent (`fail_open=True`).
4. Explanations must stay deterministic and refuse when evidence is missing.
5. Do not add Kafka, ClickHouse, framework adapters, or an OpenTelemetry collector unless a new ADR supersedes V1.

## Dev setup

```bash
docker compose up --build
python -m pip install -e "./backend[dev]" -e ./sdk/python
cd frontend && npm install
```

Run tests:

```bash
pytest backend/tests sdk/python/tests demo/travel_agent
ruff check backend sdk/python/src sdk/python/tests demo
mypy backend/app sdk/python/src/agent_flight_recorder
cd frontend && npm test && npm run build
```

## Pull requests

- Include tests for ingest, explanation, or privacy changes.
- Update ADRs if you change an architectural decision.
- Keep the increment log in `docs/IMPLEMENTATION_PLAN.md` current.
