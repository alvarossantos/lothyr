# ADR 0004 — LOTHYR project identity

- Status: Accepted for F0-T10 migration
- Date: 2026-12-23
- Issue: [#002 — LOTHYR project rebrand](../project/issues/0002-lothyr-rebrand.md)

## Context

The active product identity was KHVRIS, with distribution `khvris`, import
package `khvris` and executable `khvris`. Historical project records also use
Nexus AI. The product requires one stable identity across application text,
package paths, metadata and documentation.

## Decision

Use LOTHYR as the product and documentation name. Use distribution `lothyr-ai`,
Python package `lothyr_ai` under `src/lothyr_ai/`, and CLI command `lothyr`.
Rename the active source directory with `git mv`, update active imports and
references, and preserve protocol behavior and the accepted F0-T09 contract.

Historical F0-T09 records retain the names and chronology that were correct at
the time. The repository root remains `/home/alvaro/nexus-ai` during F0-T10;
Codex workspace/trust and process references require a separately controlled
post-session migration.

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

## Consequences

- Active source imports and installed metadata change to the new names.
- Existing external consumers of `khvris` imports or executable names need an
  explicit migration; no compatibility aliases are added without demonstrated
  need.
- The distribution name `lothyr-ai` is distinct from the import package
  `lothyr_ai` and CLI `lothyr` by design.
- Package rename does not certify native agent adapters or change protocols.
- Root path, Codex configuration and logo integration remain deferred.
