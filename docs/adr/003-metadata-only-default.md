# ADR-003: Metadata-only capture is the default

## Status

Accepted (V1)

## Decision

Tool input/output bodies are not stored by default (`METADATA_ONLY`). `FULL` is not a supported product mode; it requires an explicit unsafe environment flag.

## Consequences

Debugging payload bugs may require the application to emit additional non-sensitive metadata.
