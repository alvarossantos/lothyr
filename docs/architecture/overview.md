# LOTHYR — Architecture Overview

## Product boundary

The MVP is a Linux desktop application. Android and remote-control features are
deferred until the desktop application is complete and homologated.

## Architectural layers

1. Desktop UI (PySide6): presentation, navigation, settings, approvals.
2. Application Core: use cases, lifecycle coordination, policy enforcement.
3. Agent Manager: executable discovery and process lifecycle; it is not wired to `AgentAdapter` yet.
4. Provider Manager: model catalog, provider configuration, API compatibility.
5. Session Manager: LOTHYR conversation identity and agent-native session mapping.
6. Persistence: SQLite metadata and application-owned records.
7. Event System: normalized UI events while retaining native event payloads.

## Agent adapters

Each agent adapter owns its native protocol and authentication integration:
- Codex: App Server JSON-RPC.
- OpenCode: ACP.
- Antigravity: ACP.
- Hermes: native supported interface, to be established during homologation.

The common adapter contract must not erase agent-specific capabilities. Capability
discovery is explicit and feature availability is determined per adapter.

Shared agent-domain models live in `lothyr_ai.core.agent`: capabilities, LOTHYR
session identity mapped to native IDs, messages, and approval requests/responses.
The shared event contract lives in `lothyr_ai.core.events`; it provides stable event
categories, UTC timestamps, correlation IDs, and immutable snapshots that retain
native event types, payloads, and native session IDs. `lothyr_ai.core.agent` re-exports
`AgentEvent` and `AgentEventCategory` for import compatibility. Capability flags
default to unsupported, and agent-specific flags remain in `extra`.

Typed contract errors live in `lothyr_ai.core.errors`. They carry stable codes,
retryability, immutable structured context, and protocol-neutral native error codes.
Messages and context redact credential-like values. `lothyr_ai.agents.base` re-exports
its existing error names from the centralized hierarchy for compatibility.
Adapter failures use Python exception chaining with a sanitized
`AgentNativeCause`. Original native exception objects and raw messages are not
retained.

`lothyr_ai.agents.base.AgentAdapter` is the async boundary around those models. Its
base class synchronizes lifecycle state and operation leases with a condition;
native hooks run outside that lock. Disconnect blocks new operations, closes active
streams, waits for finite operations, then closes transport. Session ownership is
keyed by the LOTHYR UUID, so native IDs need not be globally unique; a persisted
same-agent session can be registered by resuming it. Concrete stream hooks must
close native producers on cancellation or iterator close and leave no detached
tasks. The contract does not launch executables.
Codex uses App Server JSON-RPC; OpenCode and Antigravity use ACP; Hermes remains
subject to homologation.

## Model providers

OpenRouter, NVIDIA NIM, and MiniMax are independent provider integrations.
OpenAI-compatible HTTP support may be shared only where endpoint, authentication,
request/response, streaming, tool-call, and multimodal semantics are compatible.
Provider support does not imply that every native agent can use every provider.
Codex ChatGPT authentication and native model selection remain separate from
third-party API credentials.

## Session and history model

The LOTHYR Session Registry stores stable LOTHYR IDs and mappings to native agent
session/thread IDs. The agent remains authoritative for its native transcript.
LOTHYR may cache normalized metadata and event summaries, but must not claim
that a transcript is recoverable unless the adapter confirms it.

See [Agent Contracts](agent-contracts.md) for the public interface, synchronization,
central error/event models, security limits, and the distinction between documented
native protocols and adapters certified by tests.

Codex paginated history must use the supported turns/items pagination APIs rather
than relying on deprecated full-history hydration.

## Security

- Credentials must be stored separately per agent and provider using an OS
  credential store. The credential-store integration has not yet been implemented.
- Secret values must never appear in logs, reports, crash traces, or UI diagnostics.
- Sandbox and approval settings are explicit, visible, and fail closed.
- Process arguments and environment diagnostics must redact secrets.
