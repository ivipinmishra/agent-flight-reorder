# ADR-010: Fail-open SDK with a bounded memory queue

## Status

Accepted (V1)

## Decision

Publish asynchronously. If the queue is full or the backend is down, drop events and log. Do not write a local disk spool (secrets at rest risk).

## Consequences

Why-data can be lost under backpressure. That is preferable to blocking or failing the agent, and to spooling secrets on disk.
