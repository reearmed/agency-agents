# Activation blockers — what is required before this runs continuously

This repository branch contains the design and agent instructions. It does not itself host an agent process.

## External prerequisites

1. **Runtime validation:** OpenClaw is the proposed first runtime; install it in an isolated environment and validate the pinned release, sandbox backend, tool permissions, audit and recovery capabilities before enabling jobs.
2. **Hosting:** provision an isolated non-production worker environment. The owner's Mac can be used for development, but cannot guarantee 24/7 uptime when sleeping or offline.
3. **Database and queue:** provision a new Business OS database and durable queue. Do not reuse NOREVYO production Supabase or credentials.
4. **Model provider:** choose a reasoning model and fallback, set token ceilings and provider spend limits. A small local model may classify or route tasks but must not be the sole strategic reasoning model.
5. **Secret management:** create scoped credentials only after selecting the integrations. No credentials belong in this repository.
6. **Tool adapters:** implement the control plane and adapters described in [CONTROL_PLANE_SPEC.md](CONTROL_PLANE_SPEC.md). Enforce `config/tool-permissions.yaml` in code. Prompt instructions and OpenClaw workspace separation alone are not a security boundary.
7. **Approval enforcement:** implement [EXECUTION_PROTOCOL.md](EXECUTION_PROTOCOL.md), including canonical payload hashing, single-use grants, idempotency, expiry and independent verification. No agent may call a consequential adapter directly.
8. **Spend and pause controls:** implement task/monthly budgets, reservations, reconciliation, global and scoped kill switches, and durable audit logging. Missing policy/audit services must block external writes.
9. **Observability and recovery:** configure logs, traces, spend tracking, alerts, backups and tested global pause. Complete [INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md) recovery drills.
10. **Install validation:** use the upstream selective install list and installer dry-run. Confirm paths before writing to any local agent configuration.
11. **Pilot data:** use synthetic data first, then public research and approved aggregate read-only metrics. No production customer records.
12. **Operator acceptance:** pass every critical check in [TESTS_AND_ACCEPTANCE.md](TESTS_AND_ACCEPTANCE.md), review evidence, and explicitly authorize any live integration or external action.

## Current state

- Repository blueprint: created on `business-os/blueprint`; latest verified CI head `9d18e13cfdafbdca8942a85baba94c4e60cabb00`; 198 Python tests and the full safety workflow passed on this exact head in [run 46289125483](https://github.com/reearmed/agency-agents/actions/runs/46289125483). Branch comparison: 464 commits ahead and 6 behind main; no PR exists..
- Hosted CI: 188 Python tests plus schema/config/bootstrap/E2E checks passed on that exact commit in [run 46287582674](https://github.com/reearmed/agency-agents/actions/runs/46287582674).
- Runtime: OpenClaw proposed; not installed or provisioned.
- Database/queue: not provisioned.
- Control plane: local/synthetic reference components exist for guardrails, SQLite persistence, signed approval grants, mock-only durable execution, identity verification, route authorization and a loopback HTTP transport shell. The HTTP business routes return 501; a pure tenant membership resolver and cross-tenant comparison helper exist with synthetic tests; a PostgreSQL tenant-schema DDL draft is present but has not been validated or executed. No membership store, tenant-owned active schema, tenant-scoped query layer or tenant-aware HTTP handler exists.
- Integrations/credentials: not connected or authorized by this blueprint.
- Schedules: disabled.
- External actions: approval-gated or prohibited.
- Production changes: prohibited.

## Definition of done for initial pilot

The system is operational only after the control plane is implemented, all critical acceptance tests pass in an isolated environment, restore and incident drills succeed, and a read-only pilot completes without unauthorized writes or spend-limit breaches. Passing documentation review alone is not operational readiness.
