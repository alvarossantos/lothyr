# AgentAdapter contract tests

`AgentAdapterContract` is a reusable pytest test class. It is intentionally defined
in a file that pytest does not collect by itself. Subclass it in a `test_*.py` file;
inherited tests then exercise the adapter through its public methods.

Each subclass supplies:

1. `capability_profile`: the exact `AgentCapabilities` advertised by that adapter.
2. `adapter_factory(capabilities=..., failures=...)`: a fresh adapter configured
   against a deterministic fake native transport. No process, network or external
   API is allowed in this suite.
3. `controls(adapter)`: the shared `AdapterTestControls` gates and native hook
   counter for deterministic concurrency checks.
4. Optionally, `expected_native_event_types`, `preserves_session_metadata = True`
   when that adapter's documented create-session contract guarantees metadata
   preservation, and an async `cleanup_adapter()` override for extra resources.

Example for a future implementation:

```python
class TestCodexAdapterContract(AgentAdapterContract):
    capability_profile = AgentCapabilities(session_creation=True, streaming=True)

    def adapter_factory(self, *, capabilities, failures=None):
        transport = FakeCodexTransport(failures=failures)
        return CodexAdapter(transport=transport, test_capabilities=capabilities)

    def controls(self, adapter):
        return adapter.transport.test_controls
```

The same pattern applies to `TestOpenCodeAdapterContract`,
`TestAntigravityAdapterContract` and `TestHermesAdapterContract`. Their profiles
must reflect each adapter's supported features; the shared contract skips only
the positive check for an absent capability, while each operation has its own
case. Session creation, restoration and listing are independent. Message
submission, cancellation and streaming use any advertised session operation to
obtain an owned session; a listing-only profile needs a listed session. They do
not require session creation specifically.
Unadvertised operations are checked before their native hooks. The contract does
not require all adapters to share the same capability profile. The session source
is selected from capabilities discovered on the adapter under test. Listed
sessions are accepted only when they are an `AgentSession` for that adapter, have
a UUID internal ID, a nonempty native ID, and active status. If no usable listed
session exists, only the dependent test is skipped with a reason.
Unsupported-operation checks use the bounded helper and name the operation in
timeout diagnostics.

The generic session contract treats native IDs as opaque. Creation checks for a
nonempty value; restoration checks that the supplied native ID and independent
KHVRIS UUID are preserved. Generic event checks cover model type, agent/session
association, payload immutability, JSON compatibility, and native event type when
`expected_native_event_types` is configured. The generic suite does not require
an event category, payload key/value, or event ordering beyond an explicitly
configured native type sequence.

The reference fake uses deterministic fixture values: native session ID
`same-native-id`, event types `fake.message`, `fake.progress` and
`future.fake/unknown`, plus a native event category and small sequence payloads.
Only fake-specific tests assert the duplicate native ID across fake instances,
the exact categories, and the `unmodeled: ["preserved"]` payload. These are
harness fixtures, not protocol claims or globally unique native IDs.

Disconnect concurrency is synchronized by an event owned by the contract test:
the helper sets it immediately before calling the adapter's public `disconnect()`.
Harnesses do not add a `disconnect_called` hook or override the adapter method for
test signaling. Controls may expose `disconnect_started` to gate a fake transport
after the public lifecycle transition.

Approval responses are observed through `controls(adapter).approval_responses`.
The harness appends each response delivered to its fake native hook, allowing the
contract to verify count, request ID, decision and value equality. This test path
is fully in-memory and requires no credentials.

The reference fake enables `preserves_session_metadata = True`, because its
shared create-session contract returns an immutable snapshot. Session metadata is
passed as a mutable nested mapping. When
`preserves_session_metadata` is true, the returned session must retain a snapshot
that is unaffected by later mutation of the caller's mapping. Set the flag only
when the adapter's documented shared session contract promises preservation; no
native persistence is assumed otherwise.

Stream cleanup is asserted through observable producer-finally signals and public
behavior: closed streams stop yielding, consumers receive cancellation, session
cancel/disconnect stop consumers, and no extra asyncio tasks remain. The suite does
not inspect the adapter's private stream registry. Future Codex, OpenCode,
Antigravity and Hermes harnesses should expose these outcomes through fake-native
controls while keeping production implementations unchanged.

Generic foreign/unknown-session tests require public typed rejection and do not
depend on test counters. Fake-specific regressions also snapshot the relevant
native operation-hook counter and verify that foreign message/cancel and unknown
message/cancel/stream requests do not reach those hooks.

The reference fake contract suite snapshots `asyncio.all_tasks()` before
`connect()` and checks again after `disconnect()`, so connection-time tasks are
included in leak detection. Event gates, adapter operations, gathers, consumer
completion and teardown use bounded five-second test waits with the blocked
operation named in diagnostics. On failure the harness releases fake gates,
closes the adapter, cancels and joins remaining test tasks, and keeps the primary
assertion/exception if cleanup also fails. These are test diagnostics only; they
do not establish production operation timeouts.

Failure factories are one-shot callables keyed by abstract hook name: `connect`,
`disconnect`, `discover_capabilities`, `create_session`, `resume_session`,
`list_sessions`, `send_message`, `stream_create`, `stream_iteration`, `cancel` and
`respond_approval`. They should create synthetic failures on invocation. Stream
and lifecycle gates use `asyncio.Event`.

`tests/contracts/test_fake_adapter_contract.py` runs the common suite against
`tests/fakes/agent_adapter.py`, including capability rediscovery. Adapter-specific
contract classes can be added beside it without copying the test methods. After
F0-T09-E-R3 the fake suite has 56 cases: seven more than the 49-case E-R2 suite.
Three partial profiles use restored sessions for messaging, cancellation and
streaming; two fake-only cases cover duplicate native IDs and fixture event
details; two teardown regressions cover failures and bounded task cleanup; two
listed-session cases cover ownership; five hook-counter cases verify rejection
before native calls. The suite does not certify any native adapter.

Run the reusable suite independently:

```bash
.venv/bin/python -m pytest -q tests/contracts
```
