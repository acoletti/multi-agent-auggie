# CRO Audit — Meta-Population Deeper Investigation (Follow-up to 2026-05-05)

**Date:** 2026-05-06
**Status:** Brainstorming required — not yet scoped
**Parent audit:** [`docs/superpowers/specs/2026-05-05-cro-vs-cr-audit-design.md`](2026-05-05-cro-vs-cr-audit-design.md)
**Parent audit result:** [`docs/superpowers/reports/2026-05-06-cro-audit-result.md`](../reports/2026-05-06-cro-audit-result.md)
**Failed trial:** `cr-eval-A-trial2` (transcript at `/tmp/cr-eval-A-trial2-raw.txt`)

## Why a follow-up

The 2026-05-05 audit pass shipped P1/P2/P3 and ran a single confirmation trial against `qwen3.6:35b-a3b-coding-bf16`. Three of four acceptance criteria passed:

- C1 (workflow completes — no `Bash(mcp__)` errors): ✅
- C2 (`phase4/synthesis` + `meta/verification` on disk): ✅
- C3 (coverage ≥ 7/10): ✅ (8/10)
- C4 (`compare_cro_vs_cr.sh` parity vs `cr-eval-D-trial3`): ❌

C4 fails because qwen3.6 partially populates the typed `meta/verification` JSON:

```
phase2_plans.produced = []           (empty; should list 4 agents)
phase3_debates.produced = []         (empty; should list 4 debate agents)
phase4_synthesis.status = None       (missing; should be "ok")
```

`verify_cro_run.sh` quorum assertions correctly reject the artifact; `compare_cro_vs_cr.sh` (which calls `verify_cro_run.sh` first) inherits the failure.

This is a **different failure class** than the bash-as-MCP-tool issue the parent audit fixed. It's about how qwen3.6 constructs structured verification JSON, not about whether mode A's orchestration works.

## Context: same class of issue elsewhere

Mode C trial 1 (commit `eb80a4b871d6`, 2026-05-05) had a related but distinct meta-population issue: `launch_mode: "anthropic"` was hardcoded in the `meta/verification` JSON despite the trial running under `ollama launch claude`. That suggests qwen3.6's meta-construction:

- Pulls field values from the prompt template's example JSON rather than from observed runtime state.
- Doesn't reliably populate fields it would need to derive from preceding orchestrator state (the agents that ran, the phase4 outcome).

The pattern that worked under Sonnet 4.6 (mode D trial 3) — full population of all `meta/verification` fields — does not transfer to qwen3.6 even when the rest of the workflow does.

## Likely culprits (preliminary, before brainstorm)

1. **The meta/verification example JSON in the CRO Phase 4 instructions is being copied verbatim** rather than treated as a template. qwen3.6 may emit the example values (e.g., `"produced": ["<actual successful agents>"]` or `"status": "ok|failed"`) literally as strings or skip the field entirely if the placeholder substitution doesn't make sense to the model.

2. **The orchestrator doesn't have a clean state-tracking mechanism** for "which agents ran successfully in Phase 2/3" by the time it constructs `meta/verification`. CRO assumes the orchestrator just remembers, which Sonnet does well but qwen3.6 apparently doesn't.

3. **The Phase 4.5 storage compliance gate fires before the synthesis sub-agent returns**, so the orchestrator may be writing meta/verification with phase4 status = None because at that point Phase 4 hasn't actually completed.

## Hypothesis space

- **H1 (template-fidelity):** rewrite the meta/verification example JSON in CRO with explicit "FILL IN with actual values" markers; show concrete example outputs for `produced` and `status` fields rather than bracket-syntax placeholders.
- **H2 (state-checklist):** add an explicit "before constructing meta/verification, list the agents you actually called and their outcomes" step right before the artifact write.
- **H3 (deferred meta-write):** move the `meta/verification` write to AFTER the Phase 4.5 gate's re-verify step, so all phase outcomes are known.
- **H4 (separate follow-up artifact):** abandon the typed-JSON contract for Ollama-backed runs; emit a simpler verification artifact qwen3.6 can populate reliably; maintain parity-script compatibility via a translation layer.

## Acceptance criteria (preliminary)

The follow-up audit should restore C4 parity for mode A. Specifically:

- `verify_cro_run.sh --offline cr-eval-A-trial<N>` exits 0 against the next mode A trial.
- `phase2_plans.produced` and `phase3_debates.produced` contain the 4 expected agent names (or fewer with a `failed` entry per agent that dropped).
- `phase4_synthesis.status` is `"ok"` when synthesis succeeds.
- `launch_mode` matches the actual launch context (`"ollama"` for ollama-launched runs, `"anthropic"` for direct Anthropic API).

## Test scope (preliminary)

- Single confirmation trial under qwen3.6:35b after the meta-population fix lands.
- Optionally compare against mode C trial 1 (same backing model, simpler orchestrator) to see if mode C's meta-population improves once the meta-construction guidance is sharpened.

## Out of scope

- Multi-model generalization (still future work).
- Mode B (`/code-review-local`) — distinct prose; needs its own audit.
- Re-running the bash-as-MCP-tool audit — that succeeded; don't regress.
- Additional CRO prose changes outside the meta/verification construction step.

## Next steps

1. Re-run brainstorming flow (`superpowers:brainstorming`) with this spec as input.
2. The brainstorm should pin down: which hypothesis (H1-H4) drives the patch shape, what the empirical test predicate is, and whether the fix lands in CRO directly or also touches the shared template.
3. Plan should produce a single tight commit (or two — meta-construction prose + retrieval-agent template if applicable) and a single confirmation trial.
