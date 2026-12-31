# F0-T10 — LOTHYR Rebrand Audit

**Status:** F0-T10 implementation accepted by a human on 2026-12-23; local Issue #002 accepted and closed; checkpoint commit authorized.
**Issue:** [#002 — LOTHYR project rebrand](../issues/0002-lothyr-rebrand.md)
**Branch:** `feature/002-lothyr-rebrand`
**Starting HEAD:** `4979e862d0e11e32e76cbb1de963942d0bf89f1b`
**Checkpoint:** authorized; this report records pre-commit evidence and does not anticipate or invent a commit hash. No remote is configured and no push is authorized.

## Result

The active product identity is LOTHYR. Distribution metadata is `lothyr-ai`,
Python import/source package is `lothyr_ai` at `src/lothyr_ai/`, and the console
entry point is `lothyr`. The old active source directory was physically renamed
using `git mv`. No compatibility aliases were added.

The shared agent contract, native protocol boundaries, AgentManager behavior,
provider behavior and security rules were preserved. The migration changes names,
imports, metadata, bootstrap display text and documentation only. No native
adapter was introduced or certified.

## Filesystem migration

`src/khvris/` was renamed to `src/lothyr_ai/` using one `git mv` of the complete
directory. Git recognizes 27 source paths as renames:

- `__init__.py`, `__main__.py`.
- `agents/__init__.py`, `agents/base.py`, `agents/defaults.py`,
  `agents/manager.py`.
- `agents/adapters/__init__.py` and adapter package `__init__.py` files for
  `antigravity`, `codex`, `hermes`, and `opencode`.
- `config/__init__.py`, `context/__init__.py`, `core/__init__.py`,
  `core/_immutable.py`, `core/agent.py`, `core/errors.py`, `core/events.py`.
- `events/__init__.py`, `orchestration/__init__.py`, `permissions/__init__.py`,
  `persistence/__init__.py`, `providers/__init__.py`,
  `providers/adapters/__init__.py`,
  `providers/adapters/openai_compatible/__init__.py`, `sessions/__init__.py`,
  and `ui/__init__.py`.

No other active file or directory name containing the former product/package
identity was found. `src/khvris.egg-info/` is an ignored, generated metadata
directory left by an earlier build; it is not source and was not included. The
new build generated ignored metadata under `src/lothyr_ai.egg-info/`. `.gitignore`
continues to exclude `*.egg-info/`, build/dist directories, virtual environments,
caches, `.env*`, databases and `/homologation/runtime/`.

## Package, imports and documentation

- `pyproject.toml`: distribution `lothyr-ai`; CLI
  `lothyr = lothyr_ai.__main__:main`; package discovery remains under `src/`.
- All production imports, test imports, fakes, contracts and compatibility checks
  use `lothyr_ai`.
- README and current architecture documentation use LOTHYR and the new package
  paths. The overview's former Nexus Session Registry concept is now described as
  the LOTHYR Session Registry.
- ADRs 0001–0003 retain KHVRIS terminology with an explicit historical note;
  their original decisions were not rewritten as though LOTHYR existed then.
- F0-T09 Issue #001 and audit #001 remain unchanged as accepted historical
  records. ADR 0004 and Issue #002 mention former names only to explain the
  transition and deferred workspace-root migration.
- No separate provider-specific documentation or project script files existed
  beyond the reviewed project docs, `pyproject.toml`, and package entry point.

## Branding asset

The user approved the darkened LOTHYR visual direction on
2026-12-23: a symmetric futuristic helmet in near-black on a charcoal
background, with a restrained neon-purple visor/upper accent. The visual
language is minimal, Warframe/Cephalon-inspired, without a border or text.

Preserve this approved direction in future brand assets. The exact generated
image filename and repository asset path have not yet been verified, and no
logo image was integrated into the repository during F0-T10. Do not generate
a replacement, select a different variant, or describe the asset as integrated.
Identification/export of the exact approved image and repository integration
remain deferred.

## Formal acceptance and deferred work

Human acceptance was explicitly granted on 2026-12-23. The F0-T10
implementation and completed acceptance criteria are approved. Local Issue #002
is accepted and closed as a project record, and the checkpoint commit is
authorized. This does not represent a GitHub issue closure; no remote is
configured. The pre-commit Git inventory below records the state before the
authorized checkpoint operation.

The following work remains deferred and is outside this checkpoint:

- Identify and integrate the exact approved LOTHYR logo image.
- Migrate the repository root from `/home/alvaro/nexus-ai` to `~/lothyr`.
- Migrate Codex workspace and trust configuration in a controlled operation.
- Clean up stale ignored `src/khvris.egg-info/` metadata.
- Execute compatibility validation directly under Python 3.11.
- Implement and certify native agent adapters.
- Establish commercial trademark and domain availability conclusively.

## Validation

| Check | Result |
| --- | --- |
| Full pytest suite | **139 passed**. |
| Reusable contract tests | **56 passed**. |
| Ruff on `src/lothyr_ai` and `tests` | Passed. |
| Python compilation | Passed using the existing Python 3.14.10 environment. |
| Imports | `lothyr_ai`, adapter, manager, agent, event and error modules imported. |
| CLI | Built `lothyr` console script executed from a temporary `--no-deps` install; it returned the documented bootstrap `SystemExit` message. No dependency was installed. |
| Sdist and wheel | Built with `--no-isolation`; no dependency was installed. |
| Artifact inspection | Distribution metadata says `lothyr-ai`; wheel entry point is `lothyr`; package files use `lothyr_ai`; sdist/wheel contain no old Python package paths. |
| `git diff --check` | Passed. |
| Python 3.11 | Not verified; no `python3.11` executable is available. |

The suite remained at 139 tests (56 contracts, 83 unit tests); no tests were
removed. The package build outputs were written to `/tmp`.

All 27 Python source files were compared with their F0-T09 versions after
applying only the mechanical `khvris` → `lothyr_ai` and `KHVRIS` → `LOTHYR`
identity substitutions. There were zero differences beyond those substitutions,
confirming contract and AgentManager behavior was not changed by the rebrand.

## Protected data integrity

The earlier F0-T10 validation report recorded 9,248 `homologation/` entries and
historical digest
`a2aa6aec1e845331d68cc827af55c707e68f9badf4a655b62bc25250a63cc6a8` before and
after that validation pass. For this checkpoint operation, the repository
contains 9,248 entries. A fresh deterministic fingerprint at checkpoint
preflight was `796151d06d260c37f6deef4ace2ed5c5575467b54edbd9585f9f45ff3b272014`.
The historical report identifies canonical JSON over sorted relative-path,
entry-kind and content-hash tuples, but does not preserve the exact serialization
implementation; a reproduction attempt yielded a different digest. Therefore
the historical digest is retained as reported evidence, not asserted equivalent
to this checkpoint fingerprint. The same checkpoint algorithm will be rerun
after the commit and compared with the preflight digest. No operation targeted
homologation contents. `runtime/` was absent at preflight.

## Remaining old-name references

| Classification | References and rationale |
| --- | --- |
| Active | None found in current application source, package metadata, active tests, README or current architecture docs. |
| Historical | F0-T09 Issue #001/audit #001 record KHVRIS correctly for that increment. ADRs 0001–0003 retain their original name with a historical banner. ADR 0004 and Issue #002 describe the former identity/package as migration context. |
| Local/external | The checkout remains `/home/alvaro/nexus-ai`, and `~/.codex/config.toml` still references it. Neither is changed by this increment. Root migration is deferred until dependent processes are closed. |
| Generated/ignored | `src/khvris.egg-info/` is stale ignored build metadata, not an active package path; it remains excluded by `.gitignore`. |
| Protected | Homologation path-name scan found no old-name path components; contents remain untouched. |

## Git state before authorized checkpoint

Before final acceptance and staging, the branch was created from the confirmed
T09 checkpoint. The recorded pre-commit status was: 27 source renames staged by
`git mv`; 24 content paths modified but unstaged; three new local documents
untracked (this audit, ADR 0004, and Issue #002). The acceptance authorizes
review and creation of one checkpoint; the hash is intentionally recorded only
after Git creates it.

The 24 unstaged paths are:

- `README.md`, `pyproject.toml`.
- `docs/architecture/agent-contracts.md`, `docs/architecture/overview.md`.
- `docs/decisions/0001-desktop-first.md`,
  `docs/decisions/0002-native-agent-protocols.md`,
  `docs/decisions/0003-agent-provider-separation.md`.
- `src/lothyr_ai/__main__.py`, `src/lothyr_ai/agents/base.py`,
  `src/lothyr_ai/agents/defaults.py`, `src/lothyr_ai/agents/manager.py`,
  `src/lothyr_ai/core/agent.py`, `src/lothyr_ai/core/errors.py`,
  `src/lothyr_ai/core/events.py`.
- `tests/__init__.py`, `tests/contracts/README.md`,
  `tests/contracts/agent_adapter_contract.py`,
  `tests/contracts/test_fake_adapter_contract.py`, `tests/fakes/__init__.py`,
  `tests/fakes/agent_adapter.py`, `tests/unit/test_agent_adapter.py`,
  `tests/unit/test_agent_events_errors.py`, `tests/unit/test_agent_manager.py`,
  `tests/unit/test_agent_models.py`.

The three untracked paths are `docs/decisions/0004-project-identity.md`,
`docs/project/issues/0002-lothyr-rebrand.md`, and this audit. No other paths are
staged. No remote was configured. The repository root remains
`/home/alvaro/nexus-ai`; F0-T11 and root migration were not started.
