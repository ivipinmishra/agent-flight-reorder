# ADR-009: No framework adapters in V1

## Status

Accepted (V1)

## Decision

Ship a framework-independent Python SDK and a synthetic travel-agent demo. Do not vendor LangChain, LangGraph, CrewAI, AutoGen, or the OpenAI Agents SDK.

## Consequences

Integrators copy the SDK calls. Adapters are a V2 concern listed in the README roadmap.
