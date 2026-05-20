# Code Review Mode Comparison — Test Strategy Design

**Date:** 2026-05-04
**Status:** Brainstormed and approved — ready for implementation plan
**Parent review session:** `code-review-ollama-design-review-2026-05-03` (synthesis merged into `master` 2026-05-03)
**Related commands:** `/code-review` (D), `/code-review-ollama` (A), `/code-review-local` (B), `/code-review` under `ollama launch claude` (C)

---

## Background

The repository now supports four execution modes for the code-review workflow:

- **(A) `/code-review-ollama` via `ollama launch claude`** — Ollama-aware orchestrator with strip pipeline, preflight, lockfile, keep-alive, and the just-merged banner-reliability + canonical-session-id rules.
- **(B) `/code-review-local`** — All-Ollama path housed in the sibling `multi_agent_local_studio` repo. Ollama backs every phase including synthesis.
- **(C) `/code-review` invoked via `ollama launch claude`** — Anthropic-targeted orchestrator running on an Ollama backend. No strip pipeline, no preflight, no lockfile. A control arm that tests whether the CRO-specific machinery is load-bearing.
- **(D) `/code-review` via standard Anthropic API** — Reference baseline. Highest reliability, highest variance in pricing, the canonical implementation.

We have never empirically compared these four modes. The board recommended testing this in synthesis session `code-review-ollama-design-review-2026-05-03`, and the user has asked for a structured comparison.

This spec defines the test strategy: prerequisites, fixtures, harness, scoring, and the report.

## Goals

1. Empirically compare modes (A), (B), (C), (D) on a single shared target with a known defect catalog.
2. Produce a Markdown comparison report that can be cited in future architectural decisions ("should we keep the CRO machinery?").
3. Keep operator burden bounded (~2 hours for the full pass) by automating the bug-prone parts (state validation, artifact capture, scoring) while leaving the intrinsically-manual parts (cross-repo invocation, /slash-command UX) to the operator.
4. Surface and ship one prerequisite fix that the synthesis missed — `phase4/synthesis` is not currently stored to the blackboard by any orchestrator command.

## Non-goals

- Testing more than four modes (e.g., `/code-review-hybrid`'s pure-Anthropic synthesis variant). Out of scope; no demand signal.
- Building a CI-grade regression suite. This is a one-shot exploratory comparison, not an ongoing benchmark.
- Statistical significance testing beyond medians and pass-rates. Sample sizes (n=3, n=2) are too small for confidence intervals.
- Comparing tokens consumed or dollar cost — captured as metadata only, not a headline metric.
- Automating Ollama variance suppression (e.g., forcing `temperature=0`). We measure the modes as users actually run them.

---

## Effectiveness rubric

The comparison reports two headline axes per mode — (b) coverage and (d) reliability — plus an LLM-as-judge spot check (a) and a metadata-only wall-clock column (c).

### Headline (b) — Surface-defect coverage

For each trial: (defects with grep_signal hit in `phase4/synthesis` text) / (catalog size). Per mode: median across trials.

### Headline (d) — Reliability / failure modes

Per trial: schema-validity (`verify_cro_run.sh` assertion pass), banner presence in synthesis text, per-phase agent slot drop count, `phase4_synthesis.status`. Per mode: pass-rate percentages and aggregated drop counts.

### Spot check (a) — LLM-as-judge

Per mode: pick best + worst trial by (b) coverage. Send both `synthesis.md` files to a Claude Sonnet prompt requesting a one-paragraph quality assessment. Append all per-mode pairs to the report appendix.

### Metadata only (c) — Token / time efficiency

Per trial: wall-clock seconds (passively captured by preflight/capture timestamp delta). Token counts NOT tracked. Surfaced as a low-priority column; omitted when missing.

---

## Modes — execution detail

| Mode | Command | Launch | Backing model | Preflight | Strip pipeline | Lockfile | CWD requirement |
|------|---------|--------|---------------|-----------|----------------|----------|-----------------|
| A | `/code-review-ollama` | `ollama launch claude` | Ollama (any) | Yes | Yes | Yes | This repo |
| B | `/code-review-local` | normal Claude Code | Claude (orchestrator) + Ollama (sub-agents via `run_local_agent.sh`) | No | Yes (via `run_local_agent.sh`) | No | `multi_agent_local_studio` repo |
| C | `/code-review` | `ollama launch claude` | Ollama (any) | No | No | No | This repo |
| D | `/code-review` | normal Claude Code | Claude (Anthropic API) | No | No (defense-in-depth strip on broker outputs only) | No | This repo |

Mode (C) is explicitly framed as an "expected-degraded" control arm in the report. Its hypothesis: *do the CRO-specific safety nets earn their keep, or does naked `/code-review` on Ollama work well enough?*

---

## Trials

11 total runs. Per-mode count chosen to catch flagrant variance without inflating wall-clock budget.

| Mode | Trials | Session IDs |
|------|--------|-------------|
| A | 3 | `cr-eval-A-trial1`, `cr-eval-A-trial2`, `cr-eval-A-trial3` |
| B | 3 | `cr-eval-B-trial1`, `cr-eval-B-trial2`, `cr-eval-B-trial3` |
| C | 3 | `cr-eval-C-trial1`, `cr-eval-C-trial2`, `cr-eval-C-trial3` |
| D | 2 | `cr-eval-D-trial1`, `cr-eval-D-trial2` |

Deterministic naming relies on the `requested_session_id` parameter introduced in commit `365977e` (Phase 1 retrieval agent). Each trial gets a fresh review-context session — no artifact bleed.

---

## Architecture

```
┌─ Prerequisites (one-time, before first trial) ────────────────────────┐
│  S1   Add review_store_artifact("phase4/synthesis", ...) to all 4    │
│       command files (CR, CRO, hybrid, local).                         │
│  P1   Restore pre-remediation tests/cr_eval_target.py from git.       │
│  P2   Generate ground-truth defect catalog from prior remediation     │
│       synthesis report.                                               │
│  P3   Deploy mode B's command file to ~/.claude AND to                │
│       multi_agent_local_studio working copy.                          │
│  D1   rsync repo → ~/.claude (commands/, code-review/, scripts/).     │
└────────────────────────────────────────────────────────────────────────┘

┌─ Per-trial (manual run, scripted guardrails) ─────────────────────────┐
│  scripts/cr_eval_preflight.sh ${mode} ${sid}                          │
│        ↓ exit 0 only if state is clean                                │
│  Operator opens correct shell, runs slash command with                │
│      requested_session_id=${sid} against tests/cr_eval_target.py      │
│        ↓ synthesis presented; banner shows ${sid}                     │
│  scripts/cr_eval_capture.sh ${sid}                                    │
│        ↓ writes /tmp/cr_eval/${sid}/{meta_verification.json,          │
│                                       synthesis.md, trial_meta.json,  │
│                                       started.txt, ended.txt}         │
│  Next trial.                                                          │
└────────────────────────────────────────────────────────────────────────┘

┌─ Scoring (after all 11 trials) ───────────────────────────────────────┐
│  scripts/cr_eval_score.py /tmp/cr_eval/ <catalog>                     │
│        ↓ writes docs/superpowers/reports/2026-05-04-cr-mode-          │
│          comparison.md                                                │
└────────────────────────────────────────────────────────────────────────┘
```

---

## Components

### Prerequisite components (one-time)

| ID | Component | Path | Notes |
|----|-----------|------|-------|
| **S1** | `phase4/synthesis` storage clause | 4 command files: `commands/code-review.md`, `code-review-ollama.md`, `code-review-hybrid.md`, `code-review-local.md` | ~5-line block immediately before "Present synthesis result", calling `review_store_artifact(session_id, "phase4/synthesis", <text>, { phase: 4 })`. Identical wording across all four files for parity. Single coordinated commit. |
| **P1** | Pre-remediation target file | `tests/cr_eval_target.py` (new path; keep the post-fix `smoke_test_target.py` intact) | Restored via `git log --follow --all -- tests/smoke_test_target.py` → pick the commit immediately before remediation → `git show <sha>:tests/smoke_test_target.py > tests/cr_eval_target.py`. Header comment cites the source SHA. |
| **P2** | Defect catalog | `docs/superpowers/test-fixtures/cr-eval-defect-catalog.md` | Numbered list extracted from the remediation commit's synthesis report. Schema per defect: `{id, severity, line, summary, grep_signal}`. ~8–14 defects expected. |
| **P3** | Mode B cross-repo deploy | `multi_agent_local_studio` working copy + `~/.claude/commands/code-review-local.md` | Symlink or rsync our just-merged `commands/code-review-local.md`. Both sites must agree. |
| **D1** | `~/.claude` deployment | `~/.claude/commands/`, `~/.claude/code-review/`, `~/.claude/scripts/` | rsync from repo. Verify with `diff -r repo deployed → 0 differences`. |

### Harness scripts (new)

| ID | Component | Path | Responsibility |
|----|-----------|------|----------------|
| **H1** | `cr_eval_preflight.sh` | `scripts/cr_eval_preflight.sh` | Validates per-trial state. Exits 0/1/2. On exit 0, writes `/tmp/cr_eval/${sid}/started.txt` (epoch seconds). |
| **H2** | `cr_eval_capture.sh <sid>` | `scripts/cr_eval_capture.sh` | Prints exact `mcp__review-context__review_read_artifact(...)` snippets for the operator to paste into the active Claude Code session. Waits via `read -p`. Validates non-empty file writes post-paste. Writes `/tmp/cr_eval/${sid}/ended.txt` on entry. Idempotent. |
| **H3** | `cr_eval_score.py` | `scripts/cr_eval_score.py` | Reads all `/tmp/cr_eval/cr-eval-*/` directories + the catalog. Computes per-trial coverage / FP / schema / banner / drop / wall-clock; aggregates per-mode medians and pass-rates. Runs LLM-as-judge spot check. Writes `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md`. |

### Smoketest fixture

| ID | Component | Path | Responsibility |
|----|-----------|------|----------------|
| **F1** | Scorer smoketest fixture | `tests/cr_eval_smoketest_fixture.md` | Pre-populated synthetic trial directories under `/tmp/cr_eval/_smoketest/` with known coverage values. Asserts scorer math, catalog parsing, error paths. Sister to `cro-fixture.md`. |

---

## Data flow

### One-time setup

Sequential, blocking:

1. **Ship S1** — edit the four command files in one commit, fast-forward into `master`.
2. **Deploy `~/.claude`** — rsync `commands/`, `code-review/`, `scripts/` from this repo to `~/.claude/`. Verify with `diff -r`.
3. **Restore P1** — locate the pre-remediation `tests/smoke_test_target.py` SHA, `git show <sha>:... > tests/cr_eval_target.py`, commit.
4. **Build P2** — extract the defect catalog from the remediation commit's synthesis, write `cr-eval-defect-catalog.md`, commit.
5. **Cross-repo P3** — deploy mode B's command file to `multi_agent_local_studio` and `~/.claude/commands/code-review-local.md`. Both must match.
6. **Smoketest** — run Layer 1 + Layer 2 + Layer 3 from the testing section. Block on smoketest pass before the real test pass.

### Per-trial flow (×11)

```
For each (mode M, trial N):
   sid = "cr-eval-${M}-trial${N}"

   scripts/cr_eval_preflight.sh ${M} ${sid}    # exit 0 = ready

   Operator opens correct shell:
     M=A: bash + ollama launch claude (this repo cwd)
     M=B: cd multi_agent_local_studio + bash
     M=C: bash + ollama launch claude (this repo cwd)
     M=D: bash (this repo cwd, Anthropic API path)

   Operator runs in the resulting Claude Code session:
     /code-review[-ollama|-local] requested_session_id=${sid}
     target file = tests/cr_eval_target.py

   scripts/cr_eval_capture.sh ${sid}           # paste-snippets + read prompt
        ↓ writes /tmp/cr_eval/${sid}/{
            meta_verification.json,
            synthesis.md,
            trial_meta.json,                   # {mode, trial, target_sha, deployed_sha}
            started.txt, ended.txt             # passive wall-clock
          }
```

### Aggregation

```
scripts/cr_eval_score.py /tmp/cr_eval/ docs/superpowers/test-fixtures/cr-eval-defect-catalog.md

  Per trial computes:
    coverage_pct, false_positive_count, schema_valid, banner_present,
    slot_drop_count, wall_clock_sec

  Per mode aggregates:
    median(coverage), median(slot_drop), p4_failure_rate,
    schema_pass_rate, banner_present_rate, mean(wall_clock)

  LLM-as-judge: best+worst per mode → Sonnet pair-evaluation prompt → appendix

  Writes:
    docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
      I.   Methodology + matrix
      II.  Per-mode summary table
      III. Per-defect detection matrix (modes × defects)
      IV.  Failure-mode taxonomy
      V.   LLM-as-judge appendix
      VI.  Recommendations
```

---

## Error handling

The test pass tolerates per-trial failures because mode (C) is expected to degrade and Ollama variance is what we are measuring. Hard-fail conditions are limited to the few that would silently invalidate results.

### Trial-level

| Failure | Source | Behavior | Recorded as |
|---------|--------|----------|-------------|
| Strip-fail abort (Ollama modes) | `strip_thinking.sh` non-zero | Per just-merged strip-contract clause: orchestrator MUST still print banner + attempt `meta/verification` write with `phase4_synthesis.status="failed"`. Capture proceeds normally; scorer marks `phase4_failed=true`. | Data, not abort |
| Banner missing despite trial completing | Operator transcript inspection | Capture script's stub-paste validation expects banner phrasing; if absent, exit 1 + retry prompt. | Retry once; if still missing, mark `banner_drop=true` and continue |
| `review_save_session` returned null | Phase 1 retrieval agent | Banner shows `<not saved — review_save_session failed>`. Capture detects null marker, scrapes synthesis from terminal, marks `session_unsaved=true`. | Data point |
| Mode B cross-repo CWD wrong | Operator | Preflight catches before run starts (exit 2). | Pre-trial halt |
| Stale CRO lockfile | Concurrent trial mishap | Preflight exit 2 with explicit message. Operator clears manually if confirmed stale. | Pre-trial halt |
| Wrong target file SHA | Fixture drift | Preflight exit 1: target file SHA != expected. | Pre-trial halt |
| Deployed `~/.claude/` differs from repo | Mid-pass `cp` happened | Preflight exit 1; halt the affected mode, redeploy. | Pre-trial halt |

### Capture-level

| Failure | Behavior |
|---------|----------|
| `session_id` not in `review_list_sessions` | Capture lists recent sessions, prompts to confirm correct sid (typo guard). |
| `phase4/synthesis` artifact missing | Indicates S1 didn't deploy. Placeholder `synthesis.md` with `## ARTIFACT MISSING — phase4/synthesis not stored. Likely deployment drift.` Scorer marks `coverage=N/A`. |
| `meta/verification` artifact missing | Same placeholder pattern. |
| `synthesis.md` written but zero bytes | Capture exits 1; operator decides retry vs accept. |
| Wrong sid pasted into snippet | Snippet echoes expected sid in prompt; operator confirms. |

### Scoring-level

| Failure | Behavior |
|---------|----------|
| Catalog malformed (missing `grep_signal`) | Scorer fails loud, exit 1, no report. |
| Catalog `grep_signal` is invalid regex | Scorer fails loud at parse time; lists offending defect ID. |
| Trial directory missing for an expected sid | Scorer reports `trial-not-captured`, treats as `coverage=0` for median but flags. |
| Empty `synthesis.md` (placeholder marker) | Trial excluded from per-mode coverage median; counted in `trials_invalid`. |
| LLM-as-judge call fails | Appendix V emits `LLM-as-judge unavailable: <reason>`; rest of report still ships. |
| All trials of a mode invalid | Mode row shows `n=0/expected` and a `trials_invalid_reason` column; report still ships. |

### Cross-cutting policy

- **Trial independence**: a failed trial never aborts the test pass.
- **Idempotent capture**: re-running on the same sid overwrites cleanly.
- **Mid-pass deployment drift**: preflight catches it on the next trial; no in-flight protection.
- **No automatic retries**: every retry is operator-initiated. Variance under retry is data; silent re-rolling would corrupt the median.

---

## Testing the harness

Three layers of meta-testing, all cheap. Run all three before committing 2+ hours to the real test pass.

### Layer 1 — Unit-equivalent (offline, against synthetic stubs)

Reuse the `cro-fixture.md` pattern. Pre-populate synthetic trial directories under `/tmp/cr_eval/_smoketest/` with known coverage values. Sister fixture lives at `tests/cr_eval_smoketest_fixture.md` (component F1).

Assertions:
- Mode A median coverage matches the median of the seeded {hit-counts}.
- Trials marked `ARTIFACT MISSING` are excluded from median, counted in `trials_invalid`.
- Catalog with malformed `grep_signal` → scorer exits 1 with named offender.
- Catalog with invalid regex → scorer exits 1 at parse time.

### Layer 2 — Component-equivalent (real but trivial state)

**Preflight smoke** (~10 sec total):
1. Known-good state → exit 0.
2. Touch `/tmp/code-review-ollama.lock` → exit 2.
3. Move a deployed file out of place → exit 1.
4. Use a `requested_session_id` that matches a completed session → exit 2.
5. Cleanup.

**Capture smoke** (uses two known-state sessions as free fixtures):
1. Run against `eb2bb411285f` (the diagnostic session that started this whole thread — confirmed has all four artifacts missing). Expect placeholder-marker files, exit 0 with warning.
2. Run against `implement-code-review-ollama-design-review-2026-05-03` (today's run — confirmed has stored artifacts). Expect populated files, exit 0 clean.
3. Run against `not-a-real-sid-xyz`. Expect typo-guard prompt, exit 1 if operator declines.

### Layer 3 — End-to-end smoke (one mode × one trial)

Single mode (D) trial run against `cr_eval_target.py`, treated as a dry-run of the full pipeline:

```
preflight D cr-eval-smoketest-D
operator: /code-review requested_session_id=cr-eval-smoketest-D, target=cr_eval_target.py
capture cr-eval-smoketest-D
score /tmp/cr_eval/  cr-eval-defect-catalog.md  --include-only=cr-eval-smoketest-*
   → docs/superpowers/reports/2026-05-04-cr-mode-comparison-SMOKE.md
```

Mode D chosen because (a) cheapest and most reliable; (b) if D doesn't work, no other mode will; (c) validates the report skeleton without committing to all 11 trials.

If the smoketest report renders correctly, proceed with confidence.

### What we are NOT testing

- Each prerequisite (S1 commit, P1 git restore, P2 catalog write, P3 cross-repo deploy) — one-off, manual, self-evidencing.
- Harness script performance — trivial bash + small Python.
- CI integration — one-shot pass, not a regression suite.

---

## Open questions and deferred decisions

No questions block writing the implementation plan. Two items intentionally deferred until implementation:

1. **`cr_eval_score.py` LLM-as-judge model**: Default to Claude Sonnet 4.6 (current latest). Revisit only if its qualitative outputs prove unreliable for the pair-evaluation prompt.
2. **Mode B's `requested_session_id` propagation**: The just-merged retrieval-agent change adds the parameter, but the local-studio variant of `/code-review-local` may reference an older copy of `phase1-retrieval-agent.md` in its own repo's `code-review/prompts/`. P3 deployment must include syncing the updated retrieval-agent template into `multi_agent_local_studio` before mode B trials begin. The `cr_eval_preflight.sh` mode-B branch verifies this.

---

## Out of scope

- Token-counting per trial (skipped per (c) decision).
- Statistical inference beyond medians and pass-rates.
- A self-running headless Claude harness (Approach 2 of brainstorm; punted in favor of Approach 3).
- Hybrid-variant testing (`/code-review-hybrid`).
- Production-grade scorer for ongoing benchmarking.

---

## Implementation plan

To be produced by the next skill (`superpowers:writing-plans`). Expected order:

1. Ship S1 (single commit; 4 files).
2. Deploy `~/.claude/`.
3. Restore P1 target file.
4. Build P2 catalog.
5. Cross-repo P3.
6. Author H1, H2, H3, F1 (parallelizable).
7. Run Layer 1, 2, 3 smoketests.
8. Run real 11-trial pass.
9. Generate report.
10. Capture findings + recommendations.
