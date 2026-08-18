# ADR-001: Flight Recorder is separate from the agent runtime

## Status

Accepted (V1)

## Decision

The recorder observes events. It does not execute tools, authorize actions, or choose tools.

## Consequences

The SDK is fail-open. Decorators that wrap tools are out of V1. Framework adapters are deferred.
