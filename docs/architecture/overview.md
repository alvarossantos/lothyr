# Nexus AI — Architecture Overview

## Product boundary

The MVP is a Linux desktop application. Android and remote-control features are
deferred until the desktop application is complete and homologated.

## Architectural layers

1. Desktop UI (PySide6): presentation, navigation, settings, approvals.
2. Application Core: use cases, lifecycle coordination, policy enforcement.
3. Agent Manager: native protocol adapters and process lifecycle.
4. Provider Manager: model catalog, provider configuration, API compatibility.
5. Session Manager: Nexus conversation identity and agent-native session mapping.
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

## Model providers

OpenRouter, NVIDIA NIM, and MiniMax are independent provider integrations.
OpenAI-compatible HTTP support may be shared only where endpoint, authentication,
request/response, streaming, tool-call, and multimodal semantics are compatible.
Provider support does not imply that every native agent can use every provider.
Codex ChatGPT authentication and native model selection remain separate from
third-party API credentials.

## Session and history model

The Nexus Session Registry stores stable Nexus IDs and mappings to native agent
session/thread IDs. The agent remains authoritative for its native transcript.
The Nexus may cache normalized metadata and event summaries, but must not claim
that a transcript is recoverable unless the adapter confirms it.

Codex paginated history must use the supported turns/items pagination APIs rather
than relying on deprecated full-history hydration.

## Security

- Credentials are stored separately per agent/provider using an OS credential
  store integration selected during implementation.
- Secret values must never appear in logs, reports, crash traces, or UI diagnostics.
- Sandbox and approval settings are explicit, visible, and fail closed.
- Process arguments and environment diagnostics must redact secrets.
