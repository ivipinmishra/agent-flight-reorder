# ADR-006: Flight Recorder vs OpenTelemetry

## Status

Accepted (V1)

## Decision

They complement each other. OpenTelemetry describes distributed execution (spans, resources, latency). Flight Recorder describes semantic agent behavior (why a tool was selected, what was rejected, whether policy allowed it).

V1 stores optional `trace_id` / `span_id` for correlation and does **not** ship an OpenTelemetry SDK, exporter, or collector.

## Consequences

Users who already have traces can join on `trace_id`. Users who only have traces still cannot reconstruct alternatives and authorization without Flight Recorder events.
