# CI Trigger and Validation Guide

## Purpose

This note documents how the Business OS safety workflow is triggered and how to interpret its results. It is deliberately documentation-only; it does not enable runtime execution, external integrations, or deployment.

## Workflow

- Workflow: `.github/workflows/business-os-safety-tests.yml`
- Branch trigger: push to `business-os/blueprint`
- Manual trigger: `workflow_dispatch`
- Path filters: `business-os/**`, the two Business OS bootstrap scripts, and this workflow file.
- Concurrency: runs for the same workflow/ref are grouped; a newer run cancels an older in-progress run so the newest branch tree is tested.

## Why the manual button may be absent

GitHub's Actions UI may not offer manual dispatch when the workflow definition is not present on the repository's default branch. Do not change the default branch or merge the Business OS feature branch merely to expose the button.

A commit that changes a path covered by the push path filters on `business-os/blueprint` is the safe way to request CI for that branch. Documentation changes under `business-os/**` qualify.

## What the current workflow checks

1. JSON Schemas and valid/invalid contract fixtures.
2. JSON, YAML, JSON5 configuration parsing and least-privilege OpenClaw policy assertions.
3. Shell syntax and the synthetic bootstrap safety harness.
4. Python control-plane unit tests, including guardrails, identity, authorization, persistence, approval grants, execution gateway, durable execution, and HTTP API shell tests.
5. Synthetic durable execution end-to-end recovery test.

## Acceptance and interpretation

- A green run proves only the checks in that workflow passed for the exact commit SHA shown on the run.
- Always verify that `head_sha` equals the current `business-os/blueprint` branch head before treating the result as current.
- A green CI run does not mean the Business OS is deployed, continuously running, connected to live services, or authorized to perform real-world side effects.
- All external adapters remain mock-only until separately reviewed, implemented, tested, and explicitly approved.
- Do not merge, deploy, provision paid infrastructure, or connect production systems as a consequence of a green CI run.

## Current operational boundary

This repository branch is a guarded implementation blueprint and local/synthetic control-plane prototype. Production deployment, tenant provisioning, live credentials, external side effects, and autonomous background operation remain separate gated milestones.
