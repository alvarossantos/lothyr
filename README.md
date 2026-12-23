# LOTHYR

Desktop application for orchestrating local AI coding agents and model providers.

## Project status

F0-T09 Agent Contracts has been accepted locally. The shared contract
and fake-only reusable test suite are documented in
[`docs/architecture/agent-contracts.md`](docs/architecture/agent-contracts.md).
No native agent adapter is currently certified by that suite. Historical agent
protocol homologation artifacts remain under `homologation/`.

## Planned scope

- Linux desktop application.
- Native adapter integrations for Codex App Server, OpenCode ACP, Antigravity ACP,
  and Hermes; none is implemented or certified yet.
- Independent model-provider integrations for OpenRouter, NVIDIA NIM, and MiniMax.
- Unified session metadata and conversation navigation without replacing
  agent-native session/history mechanisms.
- Android and remote access are explicitly out of scope for the desktop MVP.

## Development

Python package source is under `src/lothyr_ai/`.
The package does not start agents as part of test or documentation workflows.

## Safety principles

- Never print API keys, OAuth tokens, or credential file contents.
- Keep each agent's authentication mechanism isolated.
- Do not silently elevate sandbox or approval permissions.
- Preserve native agent capabilities and protocol semantics.
