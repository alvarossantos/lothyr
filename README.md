# Nexus AI

Desktop application for orchestrating local AI coding agents and model providers.

## Project status

The project is in the F0-T06 architecture/bootstrap phase. Agent protocol
homologation artifacts are retained under `homologation/`.

## Initial scope

- Linux desktop application.
- Native adapters for Codex App Server, OpenCode ACP, Antigravity ACP, and Hermes.
- Independent model-provider integrations for OpenRouter, NVIDIA NIM, and MiniMax.
- Unified session metadata and conversation navigation without replacing
  agent-native session/history mechanisms.
- Android and remote access are explicitly out of scope for the desktop MVP.

## Development

Python package source is under `src/nexus_ai/`.
The initial skeleton does not install dependencies or start agents.

## Safety principles

- Never print API keys, OAuth tokens, or credential file contents.
- Keep each agent's authentication mechanism isolated.
- Do not silently elevate sandbox or approval permissions.
- Preserve native agent capabilities and protocol semantics.
