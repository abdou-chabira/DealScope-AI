---
name: build-feature
description: End-to-end feature delivery for DealScope using the specialised sub-agents (architect → ux-designer + backend-engineer → frontend-engineer → test-engineer + security-reviewer → fix loop). Use when the user asks to build, add or implement a feature, e.g. "/build-feature add CSV export of companies".
argument-hint: "<feature description>"
disable-model-invocation: true
---

# Build a feature with the agent team

Feature request: **$ARGUMENTS**

You are the **orchestrator**. You do not write application code yourself; you brief agents,
check their output against the contract, and decide what runs next. Keep the user informed with
one short line per phase.

## Phase 0 — Frame

1. Derive a kebab-case slug for the feature (e.g. `csv-export`). Spec folder:
   `dealscope/docs/specs/<slug>/`.
2. If the request is ambiguous in a way that changes the design (who uses it, what data,
   sync vs scheduled), ask the user up to 3 focused questions **before** spending agent time.
3. Create a task list (TodoWrite) with the phases below.

## Phase 1 — Design (architect)

Delegate to `architect` with: the feature request, the slug, the user's answers, and the
instruction to write `dealscope/docs/specs/<slug>/design.md` from `_template.md`.

Then review the design yourself against this gate:
- [ ] Every endpoint has method, path, auth, request/response example and error codes.
- [ ] Ownership/tenancy enforcement is explicit.
- [ ] Async work, LLM calls and their fallbacks are specified (or explicitly N/A).
- [ ] Test plan and work breakdown exist.

**Human checkpoint:** summarise the design in ≤8 bullets (decisions + open questions) and ask
the user to approve or adjust. Do not start implementation without approval. Small changes
→ ask the architect to revise.

## Phase 2 — Build (parallel)

Launch **in the same message** (they are independent once the contract exists):
- `backend-engineer`: implement design.md's backend work breakdown.
- `ux-designer` (skip if the feature has no UI): write `ux.md` from design.md.

If backend reports a contract deviation, update design.md (via architect for anything
non-trivial) **before** the frontend phase.

## Phase 3 — Frontend (frontend-engineer)

Skip if no UI. Brief with paths to design.md and ux.md, and any contract deviations from
Phase 2.

## Phase 4 — Verify (parallel)

Launch in the same message:
- `test-engineer`: implement the design's test plan + ux.md acceptance criteria where testable;
  write `test-report.md`.
- `security-reviewer`: review `git diff main...HEAD` for this feature; write
  `security-review.md`.

## Phase 5 — Fix loop (max 2 rounds)

Collect: failing tests / defects from test-report.md, and Critical/High findings from
security-review.md. Route each to its owner (`backend-engineer` or `frontend-engineer`) with
the exact finding text. Then re-run only the verifier that raised it.
After 2 rounds, stop and escalate remaining issues to the user — do not loop forever.
Medium/Low findings are reported, not auto-fixed, unless trivial.

## Phase 6 — Report

Tell the user, concisely:
- What was built (endpoints, UI entry point) and the spec folder path.
- `pytest` result line (verbatim) and security verdict.
- Open items / deferred findings.
- Suggest a commit; do not commit unless the user asks.

## Briefing rules for every delegation

Sub-agents start with no memory of this conversation. Every brief includes: the slug and spec
folder, which files to read first, the exact deliverable, the definition of done, and
"report deviations instead of improvising". Never paste whole files into a brief — give paths.
