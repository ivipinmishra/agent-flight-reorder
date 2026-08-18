# ADR-008: Step types are a vocabulary, not a pipeline

## Status

Accepted (V1)

## Decision

The eight canonical types (plus `LLM_CALL`) may repeat, skip, nest, or appear in any order. The dashboard prefers the linear story when data looks like it.

## Consequences

No state machine validation on ingest beyond known type names.
