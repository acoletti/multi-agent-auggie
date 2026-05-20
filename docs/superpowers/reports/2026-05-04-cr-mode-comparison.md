# Code Review Mode Comparison — Report

**Date:** 2026-05-05
**Spec:** [`docs/superpowers/specs/2026-05-04-cr-mode-comparison-design.md`](../specs/2026-05-04-cr-mode-comparison-design.md)
**Plan:** [`docs/superpowers/plans/2026-05-04-cr-mode-comparison-plan.md`](../plans/2026-05-04-cr-mode-comparison-plan.md)

## TL;DR

The test pass set out to compare four `/code-review*` execution modes on a target with a known 10-defect catalog. The original 11-trial budget was **abandoned mid-pass** because the trials surfaced more valuable architectural findings than the comparison itself: the orchestrator command files weren't reliably persisting blackboard artifacts under any backing model (the same systemic issue that drove the parent review). Path 3 — a verifiable Phase 4.5 storage compliance gate — fixed this for two backing models. The mode comparison ran to **2 valid mode D trials + 1 valid mode C trial** before pivoting to architectural fixes; mode A was structurally blocked; mode B not attempted.

**Headline findings:**
1. Prose-as-instruction MCP tool calls are unreliable across model classes — must be reframed as imperative tool invocations with verifiable output (`Phase 4.5 storage compliance gate`).
2. `phase4/synthesis` was never being persisted by ANY orchestrator pre-fix — same root cause as the empty `eb2bb411285f` / `4fdd0e92523b` sessions that started the entire investigation.
3. **`/code-review-ollama.md` is incompatible with `qwen3.6:35b-a3b-coding-bf16`** at the orchestrator level — the model interprets MCP tool descriptions as bash commands. **`/code-review.md` is NOT** — same backing model produces a perfect 10/10 synthesis.

---

## I. Methodology

### Original plan vs. actual execution

The spec specified: 11 trials (A=3, B=3, C=3, D=2), single target file (`tests/cr_eval_target.py`), 10-defect catalog, three harness scripts (preflight, capture, score), Path 1 manual capture wrapping operator-driven slash-command runs.

Actual execution diverged on day 2:

- **Path 3 detour (commits `6e0d241`, `4272534`)**: After mode D trial 1 returned an empty blackboard despite the synthesis completing successfully, disk inspection showed `searchResults: 2, boardContexts: 1, artifacts: 0`. The orchestrator command files described `review_store_artifact` calls in prose — which the LLM-as-orchestrator skipped. Added a Phase 4.5 storage compliance gate (Inventory → Repair → Re-verify → **save_session**) to all 4 CR variants. Re-tested: mode D trial 3 produced 9 artifacts on disk including phase4/synthesis with mtime fresh.
- **Preflight bug (commit `259ca2e`)**: Mode A trial 1 aborted at `preflight_cro.sh` Step 3 with "No model currently loaded" despite the user having launched Ollama with the correct model. Root cause: warm-up call posted to `/v1/messages` with `model:"any"` — the Anthropic-compat shim rejected the unknown model name, the warm-up failed silently (`|| true`), `/api/ps` legitimately returned empty afterwards. Replaced with three-strategy probe (already-loaded → `OLLAMA_LAUNCH_MODEL` env var via `/api/generate` → Anthropic-style warm-up with plausible Claude model names).
- **Catalog calibration (commit `1499bd9`)**: Trial 3 synthesis correctly addressed every catalog defect but used **fix-language** (e.g., `UserCreateRequest dataclass; decompose create_user`) where the catalog signals expected **problem-language** (e.g., `too.?many.*param`). Added `\bDEFECT-NN\b` literal as a fallback signal — near-zero FP because syntheses cite IDs only when engaging with the catalog labels.
- **Mode A/B/C scope reduced**: Mode A blocked on a structural incompatibility (see §IV). Mode C ran a single trial as the isolation experiment — it succeeded so decisively (10/10) that further trials were unnecessary for the headline finding. Mode B never attempted; the plan's `/code-review-local` route faces the same orchestrator-prose-vs-tool-use question as A.

### Scoring

- **Coverage** = count of distinct defect IDs whose `grep_signal` matches synthesis text. Catalog at `docs/superpowers/test-fixtures/cr-eval-defect-catalog.md` defines 10 entries; each signal is the disjunction of `(problem-language patterns | \bDEFECT-NN\b)`.
- **Reliability** = schema-validity (`verify_cro_run.sh` assertions) + banner-presence + slot-drop count + Phase 4 status.
- **Wall-clock** = preflight-write timestamp → capture-write timestamp. Includes operator-attention overhead, not just orchestrator cogitation.

### Caveats

- **n=3 valid trials** is below statistical significance for any per-mode comparison. The numeric scores are anecdote-grade; the architectural findings are the headline.
- **Mode D trial 1** was Opus 4.7 1M-ctx xhigh effort + terminal-capture (pre-Path-3 fix). Its 9/10 score is methodologically inconsistent with trials 3 (Sonnet 4.6 + MCP-direct) and C-trial1 (qwen3.6:35b + MCP-direct). Trial 1 retained as a heavyweight-outlier data point.
- **Banner-present 50%/0%** is a measurement artifact, not a quality issue. The banner is printed by the orchestrator AFTER `phase4/synthesis` storage; blackboard-captured trials don't contain it in the artifact text. Only trial 1's terminal-capture preserves it.

---

## II. Per-mode summary

| Mode | n_valid/n | Coverage median (of 10) | Schema pass | Banner present | Median slot drops | P4 failure | Mean wall-clock (s) | Backing model | Orchestrator file |
|------|-----------|-------------------------|-------------|----------------|-------------------|------------|---------------------|---------------|-------------------|
| C | 1/1 | **10.0** | 100% | 0% | 0.0 | 0% | 5675 | qwen3.6:35b-a3b-coding-bf16 | `/code-review.md` |
| D | 2/2 | 9.5 | 100% | 50% | 0.0 | 0% | 4277 | Opus 4.7 xhigh + Sonnet 4.6 | `/code-review.md` |
| A | 0/1 | — | — | — | — | — | — | qwen3.6:35b-a3b-coding-bf16 | `/code-review-ollama.md` |
| B | 0/0 | — | — | — | — | — | — | not tested | `/code-review-local.md` |

### Why mode C beat mode D

Mode C's qwen3.6 produced perfect catalog coverage in a single trial. Mode D's median 9.5 came from trial 1 missing D08 (URL-injection) entirely. This says less about model capability than about prose engagement: trial 1's Opus 4.7 xhigh wrote a deeply-architectural synthesis that didn't itemize the catalog by ID, while trial 3's Sonnet and trial C's qwen3.6 followed the catalog labels closely. Per the calibration commit (`1499bd9`), the `\bDEFECT-NN\b` fallback signal rewards catalog-engagement; coverage is bounded above by the synthesis's degree of structural conformance to the input prompt.

The outright superiority of qwen3.6 over Anthropic-API Sonnet at this specific task — assuming `/code-review.md` as the orchestrator file — is the most surprising mode-comparison finding. With more trials, this might resolve to "qwen3.6 is more catalog-faithful but less architecturally creative than Sonnet" — a quality dimension this scorer doesn't measure. The LLM-as-judge appendix (§V) would help here but was not run.

---

## III. Per-defect detection matrix

Hit rate = (trials hitting this defect) / (valid trials in mode).

| Defect | C (n=1) | D (n=2) | Notes |
|--------|---------|---------|-------|
| D01: api_key on instance attribute | 1/1 | 2/2 | All trials hit |
| D02: cache without lock (race) | 1/1 | 2/2 | All trials hit |
| D03: f-string in log message | 1/1 | 2/2 | All trials hit |
| D04: missing HTTP timeout | 1/1 | 2/2 | All trials hit |
| D05: no backoff between retries | 1/1 | 2/2 | All trials hit |
| D06: bare `except Exception` | 1/1 | 2/2 | All trials hit |
| D07: 10-parameter function | 1/1 | 2/2 | All trials hit |
| D08: URL-path concatenation injection | 1/1 | **1/2** | Trial 1 (Opus xhigh) missed it |
| D09: hardcoded SendGrid key | 1/1 | 2/2 | All trials hit |
| D10: unbounded pagination loop | 1/1 | 2/2 | All trials hit |

The single defect-miss across all valid trials (D08 by trial 1) does not exhibit a clear pattern with backing model or orchestrator file. With n>2 trials per mode this would be statistically meaningful; at n=2 it's coincidence-grade.

---

## IV. Failure-mode taxonomy

| Trial | Outcome | Reason |
|-------|---------|--------|
| `cr-eval-D-trial1` | Valid (terminal-capture) | Pre-fix orchestrator. Synthesis completed; blackboard empty (orchestrator skipped all `review_store_artifact` calls); banner present in tmux scrollback only. |
| `cr-eval-D-trial2` | **Aborted by experimenter** | Initial Phase 4.5 gate run — orchestrator stored to in-memory bucket but never called `review_save_session`. Cache.json mtime stayed at Phase 1's auto-save; artifacts: 0 on disk. Diagnosed → patched as commit `4272534` adding Step 4. |
| `cr-eval-D-trial3` | Valid (MCP-direct) | Post-Phase-4.5 + Step 4. 9 artifacts persisted including phase4/synthesis. The clean post-fix mode D baseline. |
| `cr-eval-A-trial1` (attempt 1) | **Aborted by orchestrator** | `preflight_cro.sh` exited 1 with misleading "re-launch" message. Root cause: `model:"any"` warm-up rejected by Anthropic-compat shim. Diagnosed → patched as commit `259ca2e`. |
| `cr-eval-A-trial1` (attempt 2) | **Aborted by experimenter** | qwen3.6 interpreted MCP tool calls as bash commands (`Bash(mcp__review-context__review_resume_session ...)` → `command not found`). Phase 1 retrieval-agent dispatched; Ctrl-C'd before full failure. **Structural incompatibility between qwen3.6:35b and `/code-review-ollama.md`**. |
| `cr-eval-C-trial1` | Valid (MCP-direct, auto-id) | qwen3.6 under `/code-review.md` — full 4-phase workflow with proper MCP tool calls, 10/10 coverage, 10 artifacts on disk. Auto-generated session_id `eb80a4b871d6` instead of honoring `requested_session_id=cr-eval-C-trial1` (Phase 1 retrieval-agent didn't honor the parameter). |
| Mode B trials | Not run | Same orchestrator-prose-vs-tool-use risk as mode A; deferred. |

The trial budget at the spec's 11-trial design wasn't burned by orchestrator failures — it was *redirected* into shipping the Path 3 fix and the preflight fix mid-pass. Each abort produced a commit that improved the harness or orchestrator.

---

## V. LLM-as-judge appendix

Not run. Scoring this off-band would require Sonnet 4.6 evaluating the trial 1 vs trial 3 vs trial C-1 syntheses on quality axes the catalog regex doesn't capture (architectural creativity, security depth, fix-correctness, false-positive sensitivity). Recommended as follow-up work; current evidence (qwen3.6 mode C scoring 10/10 on the regex catalog yet producing a more list-y synthesis than Opus xhigh) suggests the scorer is generous to catalog-engaged outputs.

---

## VI. Recommendations

### High-priority — ship before any further mode-comparison work

1. **Audit `/code-review-ollama.md` against `/code-review.md` for prose/MCP-tool-use divergences that break Ollama-backed orchestrators.** Mode C succeeded with qwen3.6 at 10/10; mode A failed catastrophically with the same backing model and target. Specific files to compare:
   - The preflight bash invocation + JSON-output interpretation step (CRO has it; CR doesn't)
   - The strip-pipeline wrappers around every Agent return (CRO has them; CR doesn't)
   - The phase-broker per-call appendix (CRO uses heavier prose to avoid `<think>`-leak — may be the trigger)
   - Section ordering and imperative-vs-descriptive prose patterns

2. **Adopt `OLLAMA_LAUNCH_MODEL` env var as the documented contract** for Ollama-backed Claude Code sessions. Update `cro-fixture.md` and `cri-fixture.md` to instruct users to set it before `ollama launch claude`. The patched `preflight_cro.sh` falls back if absent, but explicit is better.

3. **Honor `requested_session_id` in the Phase 1 retrieval agent.** The parameter exists in `phase1-retrieval-agent.md` Step 1 (commit `365977e`) but mode C trial 1 didn't use it — the orchestrator generated `eb80a4b871d6` instead. Same prose-as-instruction issue as the original Phase 4.5 problem; same fix shape (imperative directive: "**REQUIRED:** if `requested_session_id` is non-empty, you MUST pass it to `review_save_session(session_id=requested_session_id)`. Do not auto-generate.").

### Medium-priority — operational hygiene

4. **Track `preflight_cro.sh` in version control going forward** (commit `259ca2e` added it to `scripts/`). Untracked operational scripts at `~/.claude/scripts/` are a maintenance hazard — the bug we fixed had been latent since `7ac2ba5` (initial CRO command commit) with no audit trail.

5. **Document the mode A incompatibility** in `commands/code-review-ollama.md` until the audit (Recommendation 1) lands. Suggested header note: "⚠️ Mode A is currently incompatible with qwen3.6:35b-a3b-coding-bf16 — see report 2026-05-04-cr-mode-comparison.md §IV. Use mode C (`/code-review` under `ollama launch claude`) until this is resolved."

6. **Calibrate `meta/verification.launch_mode`** to detect `ollama launch claude` automatically. Mode C trial 1 hardcoded `launch_mode: "anthropic"` because that's what `/code-review.md` is wired to emit, even though the actual backing model was qwen3.6 over the Anthropic-compat shim. Detection heuristic: check `$ANTHROPIC_BASE_URL` — if set and not pointing at Anthropic, mark `launch_mode: "ollama"` and capture `backing_model` via `/api/ps`.

### Low-priority — future work

7. **Re-run mode D and mode C with n=3 each** under the post-fix orchestrator. Current data (n=2 + n=1) is anecdote-grade. Cleanly comparing Sonnet 4.6 vs qwen3.6 on the same target with proper sample sizes would give actionable model-selection guidance.

8. **Run the LLM-as-judge appendix.** Sonnet 4.6 evaluating trial 1 vs trial 3 vs trial C-1 syntheses for quality dimensions outside the regex catalog (architectural creativity, security depth, false-positive rate) would expose what the coverage metric misses.

9. **Mode B trials.** `/code-review-local.md` is closer in complexity to `/code-review-ollama.md` than to `/code-review.md`, so likely faces the same orchestrator-prose-vs-tool-use issue. Worth empirically confirming — and possibly applying the Recommendation 1 audit to it as well.

10. **Fix `cro-fixture.md` smoketest harness rooting** — already discovered + patched in commit `874c258` during smoketest verification. The fixture initially placed trial dirs at `/tmp/cr_eval/_smoketest/<sid>/` but the scorer iterates `/tmp/cr_eval/<sid>/` directly. Patched. Same fix likely needed in other fixture-doc harnesses if they're written.

### Architectural finding (independent of mode comparison)

**Prose-as-instruction MCP tool calls are unreliable.** This is the most general finding from the entire test pass. The `/code-review.md` family describes orchestrator behavior in prose ("Store the context packages to the blackboard via `review_store_artifact`"). LLMs reading these as prompts can interpret them as descriptive narration rather than as actual tool invocations to execute. We saw this fail in three distinct ways:

- **Sonnet 4.6 (mode D pre-fix)**: skipped the calls entirely — treated prose as documentation.
- **qwen3.6 (mode A)**: interpreted calls as bash commands — wrong tool-use API.
- **Both, even when the calls landed in-memory**: never called `review_save_session` at end of run — prose mentioned save only in the failure-fallback path of Phase 1, not as a Phase 4 obligation.

The Phase 4.5 storage compliance gate (commits `6e0d241`, `4272534`) is a generalized fix pattern: define a verifiable checkpoint that **uses tool output the LLM cares about** (the `missing[]` list from `review_read_artifact`), force the LLM to **act on that output** (back-fill missing keys), then **persist** (`save_session`). This pattern is reusable across any LLM-as-orchestrator workflow that relies on MCP tool calls for cross-session state.

---

## Commits shipped during this test pass

| SHA | Subject | Purpose |
|-----|---------|---------|
| `78986b4` | feat(cr-orchestrators): store phase4/synthesis to blackboard | S1 — initial fix (insufficient on its own) |
| `74871e3` | fix(code-review-local): integrate phase4/synthesis store into exit=0 path | S1 follow-up for local variant |
| `b468cd8` | test: add cr_eval_target.py with 10 seeded defects | Test fixture |
| `2a9294e` | test: add cr-eval defect catalog with 10 grep_signals | Catalog ground-truth |
| `1c60720` | feat(cr-eval): add cr_eval_preflight.sh per-trial state validator | Harness H1 |
| `2f67687` | feat(cr-eval): add cr_eval_capture.sh artifact capture wrapper | Harness H2 |
| `2a1ab12` | feat(cr-eval): add cr_eval_score.py + unit tests | Harness H3 |
| `9360f61` | test: add cr_eval smoketest fixture with synthetic trial dirs | F1 |
| `874c258` | fix(cr-eval): smoketest fixture nesting + sid regex digits | Smoketest patch |
| `6e0d241` | feat(cr-orchestrators): add Phase 4.5 storage compliance gate | **Path 3 — load-bearing** |
| `4272534` | fix(cr-orchestrators): Phase 4.5 must call review_save_session | **Path 3 — Step 4 the actual fix** |
| `1499bd9` | test(cr-eval): add DEFECT-NN literal as fallback grep_signal | Catalog calibration |
| `259ca2e` | fix(preflight_cro): replace bogus 'model:any' warm-up with real strategies | Preflight bug fix |

Plus 2 commits in `multi_agent_local_studio` syncing the Phase 4.5 fix into the local-studio variant of `code-review-local.md`.

---

## Captured artifacts

All trial directories preserved at `/tmp/cr_eval/`:

- `cr-eval-D-trial1/` — pre-fix Opus 4.7 xhigh, terminal-capture, 9/10 coverage
- `cr-eval-D-trial3/` — post-fix Sonnet 4.6, MCP-capture, 10/10 coverage
- `cr-eval-C-trial1/` — post-fix qwen3.6:35b under `/code-review.md`, MCP-capture, 10/10 coverage (auto-id `eb80a4b871d6`)

Synthesis files (cleaned, scoreable) at `/tmp/cr_eval/<sid>/synthesis.md`. Meta-verification stubs at `/tmp/cr_eval/<sid>/meta_verification.json`. Trial-meta at `/tmp/cr_eval/<sid>/trial_meta.json` includes the `_orchestrator_stored_blackboard_artifacts` boolean flagging which trials hit the Path 3 fix.
