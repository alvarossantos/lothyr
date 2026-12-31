# LOTHYR — Agent Contracts

## Status and scope

This document describes the implemented shared contract and its current test
harness. It is not evidence that a native agent adapter is implemented or
certified. The Codex, OpenCode, Antigravity and Hermes adapter packages currently
contain no production protocol implementation. The reusable contract suite runs
against `tests/fakes/agent_adapter.py` only.

The contract is an orchestration boundary. It does not replace a native protocol,
launch processes, own authentication, call the Provider Manager, or rewrite native
history. `AgentManager` remains a separate executable/process lifecycle component
and is not attached to `AgentAdapter` in this increment.

## Architecture

```mermaid
flowchart LR
    App[LOTHYR application] --> Contract[AgentAdapter contract]
    Contract --> Models[core.agent shared models]
    Contract --> Events[core.events normalized event model]
    Contract --> Errors[core.errors typed errors]
    Contract -. future implementation .-> Codex[Codex App Server JSON-RPC]
    Contract -. future implementation .-> ACP[OpenCode ACP]
    Contract -. future implementation .-> ACP2[Antigravity ACP]
    Contract -. homologation pending .-> Hermes[Hermes native interface]
    App --> Providers[Independent model-provider subsystem]
    Manager[AgentManager process lifecycle] -. not coupled .-> Contract
```

`lothyr_ai.core.events` owns the normalized event schema. There is no central event
dispatcher or application event bus implemented here. Event values can be passed
to callers and serialized through `AgentEvent.to_dict()`; consumers decide how to
route them.

## Public interface

`lothyr_ai.agents.base.AgentAdapter` is an abstract class. Its public methods are:

| Method | Contract |
| --- | --- |
| `connect() -> None` | Opens adapter-owned native resources. Concurrent calls wait for the active transition; calls while connected are idempotent. |
| `disconnect() -> None` | Rejects new operation leases, closes active streams, waits for in-flight operations, then calls the native shutdown hook. |
| `discover_capabilities() -> AgentCapabilities` | Queries and caches the current connection's explicit capability profile. |
| `create_session(*, metadata=None) -> AgentSession` | Creates a native session, then registers its LOTHYR/native ID mapping. |
| `resume_session(session) -> AgentSession` | Resumes a same-agent session, including one restored from persistence, preserving both IDs. |
| `list_sessions() -> tuple[AgentSession, ...]` | Lists native sessions and registers each returned mapping. |
| `send_message(message) -> AgentMessage` | Requires an owned LOTHYR session ID and returns a message associated with that same session. |
| `stream_events(session_id) -> AsyncIterator[AgentEvent]` | Returns an async iterator retaining normalized and native event data. |
| `cancel(session_id) -> None` | Requires an owned session, closes its active stream(s), then invokes native cancellation. |
| `respond_approval(response) -> None` | Sends the typed decision while preserving `request_id`. |

The class leaves protocol-specific behavior to these abstract hooks:
`_connect`, `_disconnect`, `_discover_capabilities`, `_create_session`,
`_resume_session`, `_list_sessions`, `_send_message`, `_stream_events`, `_cancel`,
and `_respond_approval`. An incomplete subclass cannot be instantiated. Hooks do
not launch executables; stream hooks must close their native producer when their
async generator is closed or cancelled and must not leave detached tasks.

`ApprovalRequest` is a shared model, not an adapter method. The adapter receives an
`ApprovalResponse`; its request UUID and decision are not replaced by native IDs.

### Shared model inventory

| Model | Implemented fields and finite values |
| --- | --- |
| `AgentCapabilities` | Explicit flags for session creation/resume/list, message submission, streaming, cancellation, approval handling, image/audio input, native tools, MCP, steering and native model selection; `extra` retains agent-specific boolean flags. Defaults are false. |
| `AgentSession` | LOTHYR UUID, `AgentId`, opaque native session ID, `ACTIVE`/`COMPLETED`/`FAILED`/`CANCELLED` status, UTC creation/update times and optional immutable metadata. No credential fields. |
| `AgentMessage` | Message/session UUIDs, `USER`/`ASSISTANT`/`SYSTEM`/`TOOL` role, content, UTC timestamp and optional native message ID/metadata. |
| `AgentEvent` | Event UUID, normalized category, native type/payload, UTC timestamp and optional agent/session/native-session/correlation IDs. Categories include execution start/update/complete/failure/cancel, message, approval and state change, plus shared lifecycle/stream categories. |
| `ApprovalRequest` | Request/session UUIDs, action description, details, UTC creation/optional expiration and optional native request ID. |
| `ApprovalResponse` | Request UUID, `APPROVED`/`REJECTED`/`CANCELLED`, UTC response time and optional reason. |

The transport models contain no credentials or authentication tokens. The event
payload is deliberately raw and can therefore carry sensitive protocol data.

## Lifecycle and synchronization

```mermaid
stateDiagram-v2
    [*] --> Disconnected
    Disconnected --> Connecting: connect()
    Failed --> Connecting: reconnect
    Connecting --> Connected: native connect succeeds
    Connecting --> Failed: failure; cleanup attempted
    Connected --> Disconnecting: disconnect()
    Disconnecting --> Disconnected: streams closed, leases drained, native close succeeds
    Disconnecting --> Failed: shutdown failure
```

An `asyncio.Condition` protects state transitions, the cached capability profile,
operation lease counts, session mappings, and active stream registration. The lock
is held only for these state changes; native hooks and iterator consumption happen
outside it. A finite operation obtains a lease while connected and releases it in
`finally`. Disconnect changes state first, so new operations fail with a typed
connection error. It closes streams, waits for finite leases to drain, and only
then enters `_disconnect`.

Capability discovery has a lease but does not require a previously known
capability. If disconnect begins during discovery, the result is not restored to
the cache. All other operations require both a connected lifecycle and a
discovered `True` capability. False or unknown capability state raises
`AgentCapabilityError`; unsupported methods never return simulated success or
empty results.

```mermaid
sequenceDiagram
    participant Caller
    participant Adapter
    participant Native as Native hook
    Caller->>Adapter: operation()
    Adapter->>Adapter: acquire lease / validate state and capability
    Adapter->>Native: invoke hook (condition unlocked)
    Caller->>Adapter: disconnect() in parallel
    Adapter->>Adapter: enter Disconnecting; reject new leases
    Adapter->>Adapter: close streams; wait for operation lease
    Native-->>Adapter: operation completes
    Adapter->>Native: _disconnect()
    Native-->>Adapter: shutdown complete
    Adapter-->>Caller: Disconnected
```

## Session and message identity

`AgentSession.session_id` is a LOTHYR UUID. `native_session_id` is an opaque
agent-owned identifier and is not assumed globally unique. The adapter's ownership
map is keyed by the LOTHYR UUID, with the native ID as its mapped value. This
allows two adapters or two native sessions to use the same native ID without
confusing ownership.

Create, list and resume results register sessions. Resume accepts a same-agent
`AgentSession` from persistence even if the in-memory map is empty; the returned
internal UUID and native ID must match the restored mapping. `send_message`,
`stream_events` and `cancel` reject unknown or foreign internal session IDs before
calling native hooks. Event session IDs, when present, are checked against the
stream's requested internal UUID. Raw native IDs remain on the session and event
models.

Messages use `AgentMessage` with a typed role and arbitrary supported content
shape. The contract does not flatten vendor-specific message content. Native
message IDs and metadata remain optional fields.

## Streaming and cancellation

Each active stream has a tracked lease and source iterator. The adapter creates and
awaits one task for each `anext()` call so disconnect/cancel can interrupt a
blocked native read. It does not run a detached pump task. When a consumer closes
the outer iterator, raises an exception, or is cancelled, `finally` closes the
native iterator and releases the lease. Disconnect closes all active streams;
session cancellation closes only streams for that UUID. Both paths await producer
cleanup before native shutdown/cancel proceeds.

This cleanup guarantee depends on concrete hooks returning a closable async
iterator and placing native producer cleanup in its `finally` path. No production
native adapter currently exists to certify that boundary.

## Events, payload immutability and serialization

`AgentEvent` and `AgentEventCategory` are defined in `lothyr_ai.core.events` and
re-exported from `lothyr_ai.core.agent` for compatibility. An event has a LOTHYR event
UUID, normalized category, native event type, UTC timestamp, optional agent/session
IDs, optional correlation ID, and original native payload.

The shared `freeze()` helper copies supported values into immutable structures:
string-keyed mappings become read-only mapping proxies, lists/tuples become
tuples, and supported scalar, enum, UUID and aware datetime values are copied or
normalized. Cycles, unsupported custom objects, non-string mapping keys and
non-finite floats are rejected. Native event payloads are preserved, not
credential-redacted; they may contain sensitive content and must not be copied to
public diagnostics or logs without an explicit safe projection.

`AgentEvent.to_dict()` converts supported values to strict JSON primitives,
including ISO-8601 UTC timestamps and string UUIDs. Unsupported values fail
serialization instead of being stringified or silently discarded. Error contexts
use the same immutable-data boundary with additional credential-key and
credential-pattern redaction.

## Central error hierarchy and diagnostics

`lothyr_ai.core.errors` is canonical. `AgentError` carries a stable error code,
retryability, immutable structured context and optional native code. Subclasses
cover general, connection, capability, session, authentication, protocol, timeout,
process and operation-cancelled errors.

Adapter failures use Python exception chaining with a sanitized `AgentNativeCause`.
Original native exception objects and raw messages are not retained. The cause
records native exception type names and numeric `errno` values only; it does not
retain the raw native exception, its message, or its context. Known typed errors
are reconstructed to preserve their class, safe code, retryability, and sanitized
context; unknown typed failures use a safe base/protocol fallback. Public errors use
exception chaining to that sanitized cause and clear ambient raw exception
context. Diagnostic messages are generic; callers must not log raw events or
arbitrary transport objects.

Redaction uses recognizable key names and patterns such as bearer/basic tokens,
authorization headers and common `api_key`/`secret`/`password` assignments. This is
defense in depth, not proof that arbitrary unknown secrets are detected. Pattern
redaction can miss novel formats or redact benign text. Native event payloads are
kept separate from structured error diagnostics.

## Agent and provider boundaries

| Agent | Protocol boundary documented/observed | LOTHYR adapter status |
| --- | --- | --- |
| Codex | App Server over JSON-RPC / stdio (`codex app-server --stdio`) | No production adapter; no capability profile certified. |
| OpenCode | ACP (`opencode acp`) | No production adapter; no capability profile certified. |
| Antigravity | ACP (`agy acp`) | No production adapter; no capability profile certified. |
| Hermes | Native interface is unresolved; launch command intentionally omitted pending homologation. | No production adapter; interface and capabilities unhomologated. |

Protocol names and launch arguments are existing architecture/bootstrap observations,
not proof that a LOTHYR adapter negotiated a feature. Only the fake harness is
certified by the reusable contract tests. The contract tests do not certify native
authentication, history semantics, tool support, streaming, or approval behavior.

The Provider Manager is an independent subsystem for model catalog/configuration
and provider APIs. A supported provider does not imply that an agent can route to
it. Agent-native authentication and model selection remain distinct from provider
credentials.

## Compatibility exports

- Canonical adapter: `lothyr_ai.agents.base.AgentAdapter`.
- Canonical models: `lothyr_ai.core.agent`; event types are aliases to
  `lothyr_ai.core.events`.
- Canonical errors: `lothyr_ai.core.errors`; `lothyr_ai.agents.base` re-exports
  `AgentError`, `AgentConnectionError`, `AgentCapabilityError`,
  `AgentSessionError`, and `AgentProtocolError` for existing imports.
- No package-root facade is defined in `lothyr_ai.__init__`, `lothyr_ai.core.__init__`,
  or `lothyr_ai.events.__init__`.

## Deferred work

Native adapters and native capability certification; Hermes homologation; adapter
attachment to application orchestration; provider compatibility mapping; an event
dispatcher; credential-store integration; bounded native operation timeouts;
process supervision/restart policy; and a broader adapter-specific error policy
remain future work. None is claimed as available by this contract document.
