# ADR 0003 — Separate agents from model providers

Status: Accepted

> Historical note: this decision was recorded when the product was named
> KHVRIS. That identity was later superseded by ADR 0004; terminology below is
> retained to preserve the decision's original context.

Agent integrations and model-provider integrations are separate subsystems.
A provider being supported by KHVRIS does not imply that every agent can route
requests through it. Compatibility is declared and tested per agent/provider
combination.
