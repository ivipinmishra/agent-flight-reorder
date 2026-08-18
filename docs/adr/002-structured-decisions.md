# ADR-002: Structured decision metadata, not chain-of-thought

## Status

Accepted (V1)

## Decision

Store application-authored summaries, reasons, alternatives, policy results, and outcomes. Do not store hidden model scratchpads, prompts, or completions.

## Consequences

If an application does not emit `reason`, explanations refuse rather than infer.
