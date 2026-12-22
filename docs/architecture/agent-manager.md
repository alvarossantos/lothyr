# F0-T06-C — Agent Manager

## Responsibility

The Agent Manager registers configured agents, discovers executable paths,
reports availability, and owns child-process lifecycle. It does not parse ACP,
Codex JSON-RPC, or Hermes-native messages.

## Safety

- Commands use create_subprocess_exec; no shell interpolation.
- Agent-specific arguments are explicit in AgentDefinition.
- Discovery does not launch processes.
- Child stdio is piped for the native adapter transport.
- Stop sends SIGTERM to the process group, then SIGKILL after a bounded timeout.
- Credentials are never included in status or diagnostic output.

## Current definitions

- Codex: codex app-server --stdio.
- OpenCode: opencode acp.
- Antigravity: agy acp.
- Hermes: deliberately not registered with a guessed command. Its installed
  gateway/plugin lifecycle must be inspected first.

## Deferred work

Protocol negotiation, event normalization, adapter attachment, automatic
restarts, continuous stdout/stderr draining, structured logging, and UI
integration are subsequent tasks. Native adapters will own protocol I/O.
