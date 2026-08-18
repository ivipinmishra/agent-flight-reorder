# ADR-005: PostgreSQL is sufficient for V1

## Status

Accepted (V1)

## Decision

Use PostgreSQL 16 with JSONB for event payloads and projected `runs` / `steps` tables.

## Consequences

No Kafka/ClickHouse in V1. High-volume production ingest would need a later ADR.
