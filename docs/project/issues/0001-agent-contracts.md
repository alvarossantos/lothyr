# Issue #001 — Agent Contracts

Status: ACCEPTED AND CLOSED (LOCAL PROJECT RECORD)
Priority: High
Milestone: F0-T09
Branch: feature/001-agent-contracts

## Context

KHVRIS needs shared typed contracts to integrate Codex,
OpenCode, Antigravity and Hermes while preserving native
protocols, authentication, capabilities and sessions.

## Scope

- Shared immutable and typed models.
- Asynchronous AgentAdapter interface.
- Explicit capability handling.
- Typed agent exceptions.
- Normalized events preserving native payloads.
- Approval and cancellation contracts.
- Unit tests using mocks.
- Architecture documentation.

## Acceptance Criteria

- [x] Implement shared models.
- [x] Define asynchronous AgentAdapter.
- [x] Preserve native session IDs and payloads.
- [x] Unsupported operations raise typed errors.
- [x] Add unit and reusable contract tests without launching real agents.
- [x] Update architecture documentation.
- [x] Existing and new tests pass (139 collected: 56 reusable contract cases and 83 unit cases after E-R3 refinement).
- [x] Ruff passes without errors.
- [x] No modifications to homologation/ or runtime/.
- [x] No AgentManager behavior changes.
- [x] Review complete diff and production source hashes unchanged.
- [x] Consolidated checkpoint commit created after acceptance.
- [x] Human acceptance granted for F0-T09.
- [x] Final validation: 139 passed (56 reusable contract tests, 83 unit tests).
- [x] Production source hashes preserved; Ruff, compilation, imports and package build passed.

Consolidated design and limitations: [`docs/architecture/agent-contracts.md`](../../architecture/agent-contracts.md).
Audit evidence: [`docs/project/audits/0001-agent-contracts-audit.md`](../audits/0001-agent-contracts-audit.md).

Human acceptance for F0-T09 has been granted. F0-T09-A through F0-T09-E-R3 are
complete, and this local project issue record is closed. No native adapter is
implemented or certified; the reusable suite exercises the deterministic fake
only. No GitHub issue was closed: this repository has no configured Git remote.

F0-T09-E-R2 added seven test-only cases for restored-session operation profiles,
fake-only native ID/event fixtures and teardown failure paths. Generic checks use
opaque native IDs and operation-specific capabilities. Test waits are bounded and
do not define production timeouts. The active package and distribution remain
`khvris`; the repository root remains `~/nexus-ai` pending post-session migration.

F0-T09-E-R3 bounds unsupported-capability checks, validates listed session
ownership using discovered capabilities, and adds fake-only native-hook counter
regressions. Generic rejection checks remain independent of fake observability.

## Constraints

- Python 3.11+.
- Preserve native agent protocols.
- No unnecessary dependencies.
- No authentication changes.
- No remote configuration.
- No automatic commits.

## Definition of Done

All acceptance criteria verified, implementation reviewed, and human acceptance
recorded in this local issue document.
