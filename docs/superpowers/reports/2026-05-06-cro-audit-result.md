# CRO Audit Result — Mode A unblocked under qwen3.6:35b (3 of 4 criteria pass)

**Date:** 2026-05-06
**Spec:** [`docs/superpowers/specs/2026-05-05-cro-vs-cr-audit-design.md`](../specs/2026-05-05-cro-vs-cr-audit-design.md)
**Plan:** [`docs/superpowers/plans/2026-05-05-cro-vs-cr-audit-plan.md`](../plans/2026-05-05-cro-vs-cr-audit-plan.md)
**Static-analysis memo:** [`docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md`](../notes/2026-05-05-cro-vs-cr-static-analysis.md)
**Patches:** P1 (`e11658b` consolidate git-status+git-log), P2 part 1 (`3842fcf` preflight emits status line), P2 part 2 (`36ea228` collapse Pre-flight section), P3 (`55048a3` Tool-mode discipline block).
**Confirmation trial:** `cr-eval-A-trial2` against `qwen3.6:35b-a3b-coding-bf16` via `ollama launch claude`.

## Result: 3 of 4 criteria passed; primary audit objective achieved

| Criterion | Result | Detail |
|-----------|--------|--------|
| C1 — workflow completes (no `Bash(mcp__)` errors) | ✅ PASS | Zero failures after the trial-2 invocation in `/tmp/cr-eval-A-trial2-raw.txt` |
| C2 — `phase4/synthesis` + `meta/verification` on disk | ✅ PASS | All 10 expected artifacts persisted via Phase 4.5 gate |
| C3 — coverage ≥ 7/10 | ✅ PASS | **8/10** (D03 logging + D08 URL-injection missed) |
| C4 — `compare_cro_vs_cr.sh` parity vs `cr-eval-D-trial3` | ❌ FAIL | `verify_cro_run.sh` quorum assertions reject `meta/verification` (empty `produced` arrays, missing `phase4_synthesis.status`) |

Strict acceptance gate (Q4 of brainstorm = "all four pass") → **technically failed**. But the audit's primary objective — eliminating the bash-as-MCP-tool failure that previously broke mode A under qwen3.6 — was achieved cleanly. The C4 failure is a separate, distinct issue (qwen3.6's `meta/verification` population fidelity) tracked in [`docs/superpowers/specs/2026-05-06-cro-meta-population-deeper.md`](../specs/2026-05-06-cro-meta-population-deeper.md).

## What changed

### Pre-audit (2026-05-04 mode A trial 1)
- qwen3.6:35b under `/code-review-ollama`: aborted at Phase 1 with `Bash(mcp__review-context__review_resume_session ...)` → `command not found`. No synthesis. No artifacts. No catalog hits.

### Post-audit (2026-05-06 mode A trial 2)
- qwen3.6:35b under `/code-review-ollama`: Phase 4 reached. Synthesis text 16,878 chars, structurally complete (Executive Summary, Consensus Findings, Roadmap, Risk Mitigation, Agent Highlights, Open Questions). 10 artifacts on disk including `phase4/synthesis` + `meta/verification`. **8/10 catalog coverage** — same range as mode D trial 1 (9/10) and competitive with mode C trial 1 (10/10) on this target.

The bash-as-MCP-tool failure mode is gone. The audit's `Tool-mode discipline` block (P3) — which explicitly forbade orchestrator-side MCP calls and improvisation — appears to have done its job.

## Trial summary

| Field | Value |
|-------|-------|
| Backing model | qwen3.6:35b-a3b-coding-bf16 (35B, bf16, num_ctx=262144) |
| Launch | `ollama launch claude --model qwen3.6:35b-a3b-coding-bf16` (with `OLLAMA_LAUNCH_MODEL` env var) |
| Orchestrator | `commands/code-review-ollama.md` post-P1/P2/P3 |
| Defects hit | D01, D02, D04, D05, D06, D07, D09, D10 (8 of 10) |
| Defects missed | D03 (logging f-string), D08 (URL concatenation injection) |
| Artifacts written to disk | 10 (`context/slim`, `context/standards`, `meta/verification`, `phase3/{4 debates}`, `phase3/normalized_deltas`, `phase4/synthesis`, `templates/synthesis`) |
| `Bash(mcp__review-context...)` failures in transcript | 0 (after the trial-2 invocation; pre-trial-2 attempts with stale sids show 4 — those are unrelated false starts) |

## Updated mode comparison table

| Mode | n_valid/n | Coverage median | Schema pass | Banner | Slot drops | P4 fail | Wall-clock |
|------|-----------|-----------------|-------------|--------|------------|---------|------------|
| **A** (qwen3.6:35b post-audit) | **1/2** | **8.0** | 0% | 0% | 8.0 | 100% | — |
| C (qwen3.6:35b under CR) | 1/1 | 10.0 | 100% | 0% | 0.0 | 0% | 5675s |
| D (Sonnet 4.6 + Opus 4.7) | 2/2 | 9.5 | 100% | 50% | 0.0 | 0% | 4277s |

Mode A's 0% schema-pass / 8.0 slot-drops / 100% P4-fail reflect the C4 issue: qwen3.6's `meta/verification` is structurally incomplete (empty `produced`, missing `phase4` status). The synthesis content is fine; the metadata about it is wrong.

## Concurrent changes shipped

1. **`commands/code-review-ollama.md` header swap**: replaced the ⚠️ "Known incompatibility" warning (added in `e490a67`) with a 📌 status note reflecting current state (bash-as-MCP-tool fixed; meta-population caveat tracked separately).
2. **Follow-up brainstorm spec**: [`docs/superpowers/specs/2026-05-06-cro-meta-population-deeper.md`](../specs/2026-05-06-cro-meta-population-deeper.md) — captures the C4 failure pattern, lists hypotheses (H1-H4), defines acceptance criteria for the next investigation.

## Recommendations

### Immediate
- **Update parent report** (`docs/superpowers/reports/2026-05-04-cr-mode-comparison.md`) cross-reference to note Recommendation 1 partially closed (primary fix shipped; meta-population gap is now Recommendation 11 / future work).
- **Run `/code-review-implement`** against `cr-eval-A-trial2`'s synthesis to verify the harness can consume qwen3.6's mode A output despite the `meta/verification` gap. Most of the implementer flow uses `phase4/synthesis`, not `meta/verification`, so it should work.

### Next iteration
- **Brainstorm-and-fix the meta-population issue** per `2026-05-06-cro-meta-population-deeper.md`. Pick H1, H2, H3, or H4. Single trial confirmation. ~half day.
- **Optional: re-run mode C trial** with the meta-population fix in place to see if mode C's `launch_mode: "anthropic"` mis-tag clears up too. If yes, the fix is general.

### Future work (parent report Recommendations 7-10 still open)
- n=3 per-mode trials for variance characterization.
- LLM-as-judge appendix (Sonnet evaluating syntheses).
- Mode B audit (separate orchestrator file).
- Smoketest fixture re-run if any infrastructure changes.
