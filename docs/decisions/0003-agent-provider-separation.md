# ADR 0003 — Separate agents from model providers

Status: Accepted

Agent integrations and model-provider integrations are separate subsystems.
A provider being supported by KHVRIS does not imply that every agent can route
requests through it. Compatibility is declared and tested per agent/provider
combination.
