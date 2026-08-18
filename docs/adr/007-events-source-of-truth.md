# ADR-007: Events are the source of truth

## Status

Accepted (V1)

## Decision

Persist the redacted envelope in `events`. Upsert `runs` and `steps` in the same transaction as projections.

Duplicate `event_id` with the same payload is a no-op. A different payload is HTTP 409.
