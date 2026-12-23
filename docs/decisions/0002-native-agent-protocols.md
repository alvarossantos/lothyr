# ADR 0002 — Preserve native agent protocols

Status: Accepted

> Historical note: this decision was recorded when the product was named
> KHVRIS. That identity was later superseded by ADR 0004; terminology below is
> retained to preserve the decision's original context.

KHVRIS uses a common application-level adapter contract while preserving each
agent's native protocol, lifecycle, authentication, history semantics, and
capabilities. The common contract is an orchestration boundary, not a protocol
replacement.
