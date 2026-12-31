# Issue #001 — Agent Contracts Audit

**Status:** human acceptance granted; local Issue #001 is accepted and closed.
**Branch:** `feature/001-agent-contracts`
**HEAD:** `0903103ffe57b98eba218aee21f18cfb6483cc10`
**Audit scope:** F0-T09-A through F0-T09-E-R3. No native adapter implementation.

## Scope and acceptance criteria

This audit consolidates the approved shared models, adapter interface, typed
events/errors, reusable adapter contract suite and final documentation. It does
not certify native agent integration.

| Criterion | Result |
| --- | --- |
| Shared typed models and asynchronous adapter contract | Verified in production source. |
| Capability enforcement, session ownership and native identity preservation | Covered by implementation and fake contract tests. |
| Streaming cleanup and operation/lifecycle synchronization | Covered by fake unit and reusable contract tests. |
| Central events, typed errors, immutable contexts and strict event JSON | Verified in source and unit tests. |
| Complete pytest suite and independent reusable suite | Verified after E-R3: 139 and 56 passed, respectively. |
| Ruff on `src/khvris` and `tests` | Passed. |
| Native adapters certified | No; no native adapter is implemented. |
| Protected directories and production source integrity | Verified unchanged; evidence below. |
| Human acceptance / Issue closure | Human acceptance granted; local project issue record closed. No remote issue action was taken. |

## Increment summary

- **F0-T09-A — Shared Models:** immutable session, message, event, capability
  and approval values. KHVRIS UUIDs are separate from native session/message IDs.
- **F0-T09-B — AgentAdapter:** abstract async public methods and native hooks,
  lifecycle states, operation leases, capability checks, ownership checks and
  tracked async streams.
- **F0-T09-C — Events and Errors:** centralized `core.events` and `core.errors`,
  immutable event payloads and contexts, stable error codes, safe structured
  diagnostics, and sanitized native causes.
- **F0-T09-D — Contract Tests:** reusable `AgentAdapterContract` plus a
  deterministic in-memory fake. It certifies the contract shape only, not any
  native agent.
- **F0-T09-E — Audit and Documentation:** consolidated architecture guide,
  synchronization/session/stream regression review, no production implementation
  change, and final validation.
- **F0-T09-E-R1 — Final hardening:** corrected exception/credential-store
  documentation, separated optional capability checks, exercised partial profiles,
  and bounded test synchronization/teardown without production changes.
- **F0-T09-E-R2 — Generalization and rebrand audit:** removed fake-only event and
  native-ID assumptions from reusable contracts, added restored-session profiles,
  made teardown collect failures before reporting, and inventoried the remaining
  active filesystem/path references to the former project name.
- **F0-T09-E-R3 — Final test verification:** bounded unsupported-operation checks,
  validated listed sessions against the adapter's discovered capabilities, and
  added fake-only hook-counter assertions for rejected foreign/unknown sessions.

## Implemented contract

The canonical adapter is `khvris.agents.base.AgentAdapter`. Public operations:
`connect`, `disconnect`, `discover_capabilities`, `create_session`,
`resume_session`, `list_sessions`, `send_message`, `stream_events`, `cancel`, and
`respond_approval`. Subclasses supply native hooks; incomplete adapters cannot be
instantiated. `asyncio.Condition` guards lifecycle changes and short-lived leases,
not protocol I/O. Disconnect rejects new work, closes tracked event iterators,
drains operations, then calls the native shutdown hook.

Capabilities default to unsupported and are cached only after discovery on the
current connection. Session ownership is keyed by KHVRIS UUID. Restored
same-agent sessions can register through resume, and repeated native IDs do not
collide. Messages, events, approvals and errors preserve their typed identifiers.
Consumers, cancellation, exceptions and disconnection all close stream producers
through async-generator cleanup; no detached stream pump is part of the contract.

`core.events` is the shared event schema, not an event dispatcher. `AgentEvent`
retains native type and payload; `to_dict()` converts only supported values to
strict JSON. Payloads are immutable but not redacted. Error context is immutable
and credential-pattern redacted. `AgentNativeCause` stores native exception type
names and numeric `errno` values, not original exception text or raw exception
objects. Recognized typed errors preserve their safe type/code/retryability.

## Agent and provider boundaries

| Integration | Documented native boundary | KHVRIS status |
| --- | --- | --- |
| Codex | App Server JSON-RPC over stdio (`codex app-server --stdio`) | No production adapter or certified capability profile. |
| OpenCode | ACP (`opencode acp`) | No production adapter or certified capability profile. |
| Antigravity | ACP (`agy acp`) | No production adapter or certified capability profile. |
| Hermes | Native interface and entrypoint remain subject to homologation. | No production adapter; no guessed launch command. |

These protocol references are architecture/bootstrap observations. They are not
results from a current KHVRIS adapter handshake. The reusable suite executes only
the fake adapter. Agent authentication/history semantics and provider compatibility
remain independent; AgentManager is not wired to AgentAdapter, and agent
credentials are not provider credentials.

## Test inventory and test-only audit changes

The F0-T09-E baseline contained **108 tests**: **25 reusable contract cases**
and 83 unit cases. F0-T09-E-R1 refactored combined optional-operation cases into
independent session creation, restoration, listing, message submission,
cancellation, streaming, foreign-session and unknown-session checks, and added a
teardown-failure regression. Seven additional cases exercise minimal capability
profiles. E-R1 ended at 125 tests (42 contract and 83 unit cases). E-R2 added
seven cases. E-R3 added seven test-only cases: two listed-session ownership cases
and five fake hook-counter cases. The final observed collection is 139 tests (56
contract and 83 unit cases).

Contract observations verified:

- Task leak checks cover connection/disconnection as well as streams.
- The in-flight-send test asserts the native disconnect hook has not started
  before the send lease drains.
- The reference fake metadata-preservation flag is enabled.
- Positive session creation, restoration and listing, message submission,
  cancellation and streaming each have independent contract cases. Session-bound
  operations accept any usable advertised session setup; a list-only profile
  requires at least one listed session. Unsupported-operation checks verify
  rejection before native hooks.
- Generic native session IDs are opaque: generated values must be nonempty, and
  restoration preserves the supplied native ID and separate KHVRIS UUID. Generic
  event checks cover association, immutable payloads and JSON serialization.
  Category and specific payload assertions live only in the fake-specific suite.
- Foreign message/cancellation rejection needs only the operation capability plus
  a usable owned session from create, resume or list. It does not require session
  creation or duplicate native IDs across adapter instances.
- `_owned_session()` uses capabilities discovered from the adapter under test.
  Listed candidates must be `AgentSession` values owned by that adapter, with a
  UUID internal ID, nonempty native ID and active status. If no candidate is
  usable, only the dependent test is skipped with a specific diagnostic.
- Every unsupported-operation check uses the bounded helper and includes the
  operation in timeout diagnostics. Generic foreign/unknown-session tests assert
  typed rejection; fake-specific regressions compare hook counters and prove
  rejected foreign message/cancel and unknown message/cancel/stream requests do
  not reach native hooks.
- Explicit partial profiles validate message submission, cancellation and
  streaming using restoration without enabling session creation.
- Approval response delivery checks request UUID, decision and equality using an
  in-memory fake with no credentials.
- Fixed fake session ID/event type/payload values are documented as deterministic
  harness fixtures, not protocol claims or global identifiers.
- Event gates, adapter operations, gathers, stream consumers and teardown have
  bounded five-second test waits with operation-specific diagnostics. Failure
  cleanup releases fake gates and bounds adapter teardown. It collects teardown
  failures before detecting, canceling and joining tasks; cleanup errors surface
  after task handling. A primary assertion remains primary with diagnostic notes.
  A task that suppresses cancellation produces a bounded timeout diagnostic. This
  does not establish production timeouts.
- Capability-specific tests no longer require unrelated optional operations.
  Lifecycle rejection checks use mandatory capability discovery; the only list
  capability checks run under a declared `session_list` profile.
- A root `tests/__init__.py` was added so internal `tests.contracts` imports resolve
  to this repository instead of an unrelated installed `tests` package.

No existing assertions were weakened. No real agent was started.

## Security considerations and limitations

Synthetic credential regression tests exercise redaction of authorization
schemes/headers and recognizable token, secret, password and API-key patterns.
They verify safe contexts, typed-error preservation, sanitized cause chaining and
that raw exception messages are not retained in public diagnostics. Adapter
failures use Python exception chaining with a sanitized `AgentNativeCause`.
Original native exception objects and raw messages are not retained. Error
contexts use immutable snapshots. Native event payloads intentionally retain
protocol data and may contain sensitive content; callers must keep them out of
logs/public diagnostics unless an explicit safe projection is made.

Pattern-based redaction is not absolute protection: novel formats or arbitrary
secret text may not match, and benign text can be redacted. Safe structured
diagnostics use generic adapter messages plus stable code, retryability, filtered
context and protocol-neutral numeric/type summaries. No credentials or
authentication-file contents were inspected or included in this report.

Credential-store integration, native credential lifecycle, per-operation timeout
policy, continuous process supervision and restart policy remain deferred. The
AgentManager has bounded stop waiting; that does not establish timeouts for native
adapter operations.

The architectural requirement is separate credential storage per agent and
provider using an OS credential store. That integration is not implemented. No
credential files or runtime credential contents were inspected.

## Project filesystem rebrand

The active project identity is consistently `KHVRIS`: distribution `khvris`,
import package `khvris`, and CLI executable `khvris`. The active package is
`src/khvris/`; imports and CLI text use the new identity. The pre-edit project
tree had no active file or directory names containing the previous project name,
so E-R2 performed no filesystem `mv` operations. The previously deleted
`src/nexus_ai/` entries remain part of the pre-existing unstaged migration and
were not restored or rewritten. No historical files were renamed.

The pre-edit content scan found no old-name references in active README, package,
source, test or documentation files. This report and the Issue record the
current old root path deliberately; they describe the deferred root migration.

The repository root is still `/home/alvaro/nexus-ai`. It is a real directory;
`/home/alvaro/khvris` does not exist. `git worktree list` shows only this
worktree. The active Codex session and visible `codex`, `bash` and `python`
processes have this repository as their current directory, so root migration is
deferred. `~/.codex/config.toml` also contains a trusted-project entry for the
current path. No exact old-path reference was found in the checked shell configs,
OpenCode config, user launchers, or user symlinks. The filesystem search excluded
`.git`, `.venv`, caches, `homologation/`, `runtime/`, backups and dependencies as
requested. References in excluded historical/protected data were not inventoried.

After closing the Codex/OpenCode sessions and all processes whose working
directory is this checkout, inspect/update workspace, launcher and shell
references (including the Codex trust entry), then run:

```bash
mv -- "$HOME/nexus-ai" "$HOME/khvris"
```

This command was not run. E-R2 documents the old root path in this audit and the
Issue status only to identify the deferred root migration; the active application
and package names remain KHVRIS.

## Validation results

All commands used `.venv` explicitly.

| Validation | Result |
| --- | --- |
| `.venv/bin/pytest -q` | **139 passed**. |
| `.venv/bin/pytest -q tests/contracts` | **56 passed**. |
| `.venv/bin/pytest --collect-only -q` | **139 collected**. |
| `.venv/bin/ruff check src/khvris tests` | **All checks passed**. |
| `.venv/bin/python -m compileall -q src/khvris tests` | Passed on Python **3.14.10**. |
| Import compatibility | `khvris`, `khvris.agents.base` and `khvris.core.agent` imported successfully; event and error compatibility aliases remain covered by the suite. |
| Package build to `/tmp` using existing venv (`--no-isolation`) | Built `khvris-0.1.0` sdist and wheel successfully; no dependency was installed. |
| `git diff --check` and explicit changed/untracked-file whitespace/newline check | Passed; final count recorded after E-R3 validation. |
| Production `.py` hashes against the recorded baseline | **27/27 unchanged**; aggregate below. |
| `homologation/` and `runtime/` E-R3 validation-pass fingerprint | Before/after match; details below. |

The compatibility target remains Python 3.11+, but the available `.venv` runtime
was Python 3.14.10 and no `python3.11` executable was available; Python 3.11
execution remains unverified.

The E-R3 build used the existing environment with `--no-isolation`; sdist and
wheel outputs were directed to `/tmp`. No dependency was installed. Local
`src/khvris.egg-info/` metadata remains covered by `.gitignore`.

## Baseline inventory and production integrity

Pre-edit visible inventory was captured with `rg --files` (45 non-ignored files:
27 production Python files, 10 test files, 6 architecture/decision/issue docs,
README and `pyproject.toml`). Protected directory contents were excluded from the
visible inventory. SHA-256 hashes below were captured for every `src/khvris/**/*.py`
file before documentation edits and compared against final contents. Empty
`__init__.py` source files are included.

| Production source | Baseline SHA-256 |
| --- | --- |
| `src/khvris/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/__main__.py` | `c9a84bfce9dac853cf14339d52774359fa60608963e901933ddbaf261dc0eedc` |
| `src/khvris/agents/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/adapters/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/adapters/antigravity/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/adapters/codex/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/adapters/hermes/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/adapters/opencode/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/agents/base.py` | `f2de620c00d140631e406c771db3e881a09bba1046cf63068d6cddbeff3f8fa8` |
| `src/khvris/agents/defaults.py` | `b8533081e106e83ec29309a3f610583e6561791faf72a30cb99fdee22a7012fd` |
| `src/khvris/agents/manager.py` | `c5bdcf0438f3df40c2b0946291e91b4940bfdc1843884340cc802fba538dc88c` |
| `src/khvris/config/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/context/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/core/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/core/_immutable.py` | `5eb98b9510cb7278414e6674027f931698fc6979ef538b9bb3b9dfb22e4bb66c` |
| `src/khvris/core/agent.py` | `f307fcf0ec85724309f9327a93f92e1e9e54c9f0bb09127899df60276d515c57` |
| `src/khvris/core/errors.py` | `1751066d9f1ede5e8badb9f5e77bf6a640de7fbba06464a643060d79c389554a` |
| `src/khvris/core/events.py` | `92b955ad492baab97c9f17a4b3ba5685d31786a5cc5174b4374f92357e8166a3` |
| `src/khvris/events/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/orchestration/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/permissions/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/persistence/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/providers/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/providers/adapters/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/providers/adapters/openai_compatible/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/sessions/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `src/khvris/ui/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

Aggregate SHA-256 over sorted `sha256  relative-path` source manifest:
`3c72148d48f8385e9c209228d4807e4c848a38475dd992c542d41ebef60f9789` both before
and after.

Protected directory fingerprints were computed from paths, entry kinds and file
hashes without printing directory names or file contents. Baseline and final
fingerprints match:

| Directory | Baseline entries | Baseline/final aggregate |
| --- | ---: | --- |
| `homologation/` | 9,248 | `8f399dcd17b78857a678f1493829f666f6bc5e2091aa66b5ec9e51f1ce319152` |
| `runtime/` | Absent | `5ad38304b535c2987dbd24657c1a11b884984ff600d9f389deb0d4e634fee792` |

For E-R1, a fresh fingerprint snapshot was taken before final validation and
compared afterward using a separate canonical JSON encoding of sorted relative
path/type/content-hash tuples. The pre/post values matched: `homologation/` had
9,248 entries and digest
`e7d368a0c66d6407fa65e1d3e57cd7d1eb0193af57a32074ca39a1c8b71e46c8`;
`runtime/` remained absent. The historical E aggregate uses a different encoding,
so the E-R1 digest is compared only within this validation pass. No E-R1 command
targeted either protected directory for writing.

For E-R2, a before/after validation-pass snapshot used the same canonical JSON
encoding. `homologation/` contained 9,248 entries and both fingerprints were
`a2aa6aec1e845331d68cc827af55c707e68f9badf4a655b62bc25250a63cc6a8`; `runtime/`
remained absent in both snapshots. No E-R2 edit or command targeted either
protected directory for writing.

For E-R3, a before/after validation-pass snapshot used that canonical JSON
encoding. `homologation/` contained 9,248 entries and both fingerprints were
`a2aa6aec1e845331d68cc827af55c707e68f9badf4a655b62bc25250a63cc6a8`; `runtime/`
remained absent in both snapshots. E-R3 changed only contract tests and their
documentation.

## Changed-file inventory

Files changed or added for F0-T09-E-R2 and E-R3:

- `docs/project/audits/0001-agent-contracts-audit.md`
- `docs/project/issues/0001-agent-contracts.md`
- `tests/contracts/README.md`
- `tests/contracts/agent_adapter_contract.py`
- `tests/contracts/test_fake_adapter_contract.py`

No files or directories were renamed during E-R2 because no active in-repository
path used the old identity. The earlier deletion of `src/nexus_ai/` and addition
of `src/khvris/` remain pre-existing migration changes. No file under
`src/khvris/`, no AgentManager, no authentication/provider file, and no protected
directory was modified by this increment.

E-R3 modified the two contract test files and the contract README, audit and
Issue record. No production source or additional migration path changed.

The working tree also contains earlier KHVRIS migration edits and the pre-existing
untracked `src/khvris/`, `tests/fakes/`, `tests/contracts/` and unit test files.
Those migration/code changes were not reverted or rewritten in this audit.

## Final Git state and acceptance

- The audit began on branch `feature/001-agent-contracts` at HEAD
  `0903103ffe57b98eba218aee21f18cfb6483cc10`; this consolidated checkpoint
  includes the accepted migration and contract work.
- No remote was configured, and no push or remote issue action was performed.
- Existing KHVRIS migration changes preserved.
- `homologation/` and `runtime/` unchanged by content fingerprint.
- Human acceptance for F0-T09 was granted; local Issue #001 is marked accepted
  and closed. No GitHub issue was closed or contacted because no remote is
  configured.
- The checkpoint is the first consolidated local commit after human acceptance;
  its hash is reported in the final checkpoint report.
- No F0-T10 work started.
- Repository root rename is deferred until the active Codex/OpenCode and shell
  processes release this checkout; no `mv` operation was performed.

### Final acceptance checklist

- [x] Documentation matches current shared contract and distinguishes fake tests from native certification.
- [x] Contract-suite observations reviewed; independent capabilities, partial
  profiles, bounded waits and failure-safe teardown covered by 31 additional
  contract cases over the original E baseline.
- [x] Generic contracts no longer require fake IDs, categories or payload keys;
  fake-specific fixtures are asserted by fake-specific tests.
- [x] Restored-session source profiles, validated listed-session sources and
  cleanup-failure paths are covered.
- [x] Unsupported-operation waits are bounded; fake tests prove rejected
  foreign/unknown session requests do not invoke native hooks.
- [x] Active filesystem names, old-path references and deferred root migration
  are documented; no active project file rename was needed.
- [x] Complete pytest suite, reusable contract suite, collection, Ruff, compile, imports and package build passed.
- [x] Production source hashes unchanged; protected directories fingerprint unchanged.
- [x] Staged diff and whitespace checks reviewed; only approved project paths are included.
- [x] Human acceptance of Issue #001 recorded locally; no remote issue action.
