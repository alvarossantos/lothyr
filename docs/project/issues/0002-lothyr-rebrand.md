# Issue #002 — LOTHYR project rebrand

Status: ACCEPTED AND CLOSED (LOCAL PROJECT RECORD)
Priority: High
Milestone: F0-T10
Branch: feature/002-lothyr-rebrand

## Context

The active application identity is migrating from KHVRIS to LOTHYR. This issue
tracks the product, Python package, distribution, executable and active
documentation migration. It is a local project record; no Git remote is
configured.

## Scope

- Product and documentation identity: LOTHYR.
- Distribution: `lothyr-ai`.
- Python import package and source directory: `lothyr_ai` and `src/lothyr_ai/`.
- CLI executable: `lothyr`.
- Physical directory rename from `src/khvris/` to `src/lothyr_ai/` with `git mv`.
- Active imports, entry points, scripts, docs and test fixtures.
- Project identity ADR and final migration audit.
- Record the approved visual direction and track identification/integration of the exact logo image asset.
- Preserve the F0-T09 issue/audit as historical records.

## Acceptance criteria

- [x] Active product identity is LOTHYR; remaining old names are historical,
      local-root, or generated ignored metadata references.
- [x] Distribution is `lothyr-ai`, import package is `lothyr_ai`, CLI is `lothyr`.
- [x] `src/khvris/` was physically renamed to `src/lothyr_ai/` with `git mv`;
      no other active old-name file/directory path was found.
- [x] Internal/test imports, metadata, scripts and active documentation use LOTHYR.
- [x] Agent contract behavior, AgentManager behavior and security rules are unchanged.
- [x] Full pytest, contract tests, Ruff, compilation, `lothyr_ai` import checks,
      CLI validation and no-isolation sdist/wheel build pass.
- [x] Build artifacts contain the expected distribution/package/entry point.
- [x] `homologation/` before/after fingerprints match; `runtime/` remains absent.
- [x] Remaining old-name references are classified as historical, external/local,
      or generated and ignored.
- [x] Final audit is recorded; no commit or push was made before explicit human
      acceptance. The separately authorized local checkpoint is documented here.
- [x] Approved LOTHYR visual direction is documented; exact image asset identification and repository integration remain explicitly deferred.

## Restrictions

- Do not modify homologation artifacts/schemas, native protocols, authentication,
  provider behavior or AgentManager behavior.
- Do not create `runtime/`, install unnecessary dependencies or edit
  `~/.codex/config.toml`.
- Preserve historical F0-T09 records and existing migration history.
- Keep the repository root at `/home/alvaro/nexus-ai` until a separate post-session
  migration. This remains in force.
- During implementation, do not create a GitHub issue, configure a remote, commit,
  push or start F0-T11. Human acceptance on 2026-12-23 separately authorized the
  single local checkpoint commit.

## Homologation plan

1. Re-run contract and unit tests, lint, compilation, import and packaging checks
   using the existing environment.
2. Compare the `homologation/` fingerprint captured before work against the final
   fingerprint, and verify `runtime/` is absent.
3. Do not modify approved protocol artifacts or treat rebranding as protocol
   homologation. Native agent adapters remain separately unimplemented and
   uncertified.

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

## Validation summary

- Full test suite: 139 passed; reusable adapter contract suite: 56 passed.
- Ruff, Python compilation, imports and CLI entry-point validation passed.
- Sdist and wheel built with existing dependencies using `--no-isolation`; their
  metadata, package paths and console entry point were inspected.
- The 9,248-entry `homologation/` fingerprint matched before/after; `runtime/`
  remained absent.

## Acceptance

Human acceptance was explicitly granted on 2026-12-23. The F0-T10
implementation is approved, all acceptance criteria above are complete, and
local Issue #002 is accepted and closed. The checkpoint commit was authorized
on 2026-12-23. This is a local project record; no GitHub issue was created or
closed because no Git remote is configured.

## Deferred work

- Identify and integrate the exact approved LOTHYR logo image; no replacement
  asset is authorized by this issue.
- Migrate the repository root from `/home/alvaro/nexus-ai` to `~/lothyr` after
  dependent processes are closed.
- Migrate Codex workspace and trust configuration in a separately controlled
  operation.
- Clean up stale ignored `src/khvris.egg-info/` metadata in a controlled
  cleanup; it is excluded from the checkpoint.
- Direct Python 3.11 compatibility execution remains unverified.
- Native agent adapters remain unimplemented and uncertified.
- Commercial trademark and domain availability have not been conclusively
  established.

These items are outside the approved F0-T10 rebranding implementation and
checkpoint.
