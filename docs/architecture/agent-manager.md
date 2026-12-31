# Agent Manager — Process Lifecycle

## Responsibility

The Agent Manager registers configured executables, discovers paths, reports
availability and owns child-process lifecycle. It does not parse ACP, Codex
App Server JSON-RPC, or Hermes-native messages. It is not coupled to the shared
`AgentAdapter` contract yet; see [Agent Contracts](agent-contracts.md).

## Safety

- Commands use create_subprocess_exec; no shell interpolation.
- Agent-specific arguments are explicit in AgentDefinition.
- Discovery does not launch processes.
- Child stdio is piped and available for a future adapter transport; no adapter
  is currently attached.
- Stop sends SIGTERM to the process group, then SIGKILL after a bounded timeout.
- Credentials are never included in status or diagnostic output.

## Current definitions

- These definitions record launch commands only; they do not certify adapter
  capability support or native protocol behavior.
- Codex: codex app-server --stdio.
- OpenCode: opencode acp.
- Antigravity: agy acp.
- Hermes: deliberately not registered with a guessed command. Its installed
  gateway/plugin lifecycle must be inspected first.

## Deferred work

Native protocol negotiation and I/O, attaching adapters to application
orchestration, continuous stdout/stderr draining, automatic restarts, operation
timeouts, structured process diagnostics, and UI integration remain future work.
Normalized event and error data models now exist separately in the shared agent
contract; this manager does not dispatch them.
