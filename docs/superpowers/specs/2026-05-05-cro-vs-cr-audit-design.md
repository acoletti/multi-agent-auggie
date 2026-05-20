# `/code-review-ollama` Audit + Remediation — Design

**Date:** 2026-05-05
**Status:** Brainstormed and approved — ready for implementation plan
**Parent report:** [`docs/superpowers/reports/2026-05-04-cr-mode-comparison.md`](../reports/2026-05-04-cr-mode-comparison.md) (commit `9a8bd11`) — §IV mode A failure analysis, §VI Recommendation 1
**Related commands:** `/code-review-ollama` (target of fix), `/code-review` (working baseline / comparison reference)

---

## Background

The mode-comparison test pass on 2026-05-04 surfaced a structural incompatibility between `commands/code-review-ollama.md` (CRO) and `qwen3.6:35b-a3b-coding-bf16` as the backing model under `ollama launch claude`. The orchestrator (qwen3.6 reading the CRO slash command file as a prompt) wraps MCP tool descriptions inside `Bash(...)` invocations rather than invoking them via Claude Code's tool-use API. Concrete failure (transcript at `/tmp/cr-eval-A-trial1-raw.txt`):

```
⏺ Bash(mcp__review-context__review_resume_session <<< '{"session_id": "cr-eval-A-trial1"}' 2>&1 || true)
  ⎿  (eval):1: command not found: mcp__review-context__review_resume_session
```

The same backing model under `commands/code-review.md` (CR — simpler, no preflight, no strip pipeline, no `<think>`-leak guard) ran the full 4-phase workflow and produced 10/10 catalog coverage (mode C trial 1, session `eb80a4b871d6`). So the breakage is in CRO's prose specifically, not in qwen3.6's MCP-tool-use ability.

Re-reading the failure transcript closely: qwen3.6 correctly used the Bash tool for `bash ~/.claude/scripts/preflight_cro.sh`, `git status`, `git log`, `pwd` (the last unprompted), then read 10 persona/template files via the Read tool, then said *"Pre-flight OK. Let me read the target file and check the requested session"* and Bash-wrapped a review-context MCP call. The trigger looks like **off-script improvisation** — qwen3.6 anticipated needing to check the requested session, fell back to Bash semantics for the MCP call, and broke. Adjacent contributing factor: **dense Bash() invocations in the orchestrator's pre-Phase-1 sequence** that prime qwen3.6 toward bash-mode.

This audit applies three targeted patches (P1/P2/P3) addressing both the mode-priming and improvisation patterns, then validates with a single confirmation trial against qwen3.6.

## Goals

1. Restore mode A (`/code-review-ollama` under `ollama launch claude`) as a working execution path for `qwen3.6:35b-a3b-coding-bf16` — same backing model the user runs in production.
2. Preserve CRO's load-bearing Ollama-specific machinery (preflight script, strip pipeline, lockfile, keep-alive, broker `<think>`-leak guard from commit `4346193`) — these address real Ollama quirks and are not the trigger.
3. Maintain cross-mode parity (`compare_cro_vs_cr.sh`'s structural assertions on `meta/verification` continue to pass).
4. Produce a verifiable artifact (the trial transcript + scored synthesis) so the fix is reproducible and the report can stand on empirical evidence.

## Non-goals

- Multi-model generalization (qwen3-coder, llama3-groq-tool-use, deepseek-r1, etc.) — future work per parent report Recommendation 9.
- Holistic CRO rewrite — Q2 explicitly chose targeted patches over rewrite.
- Strip-pipeline reframe — Approach 3 from brainstorming, reserved as escalation if this audit's patches fail.
- `/code-review-local.md` (mode B) — distinct prose; warrants its own audit if needed.
- Wall-clock or token-cost optimization — orthogonal to the bash-as-MCP-tool-call bug.
- Statistical significance — single confirmation trial gives binary pass/fail per Q1+Q3 budget.

---

## Locked decisions (from brainstorming)

| Question | Choice | Rationale |
|----------|--------|-----------|
| Q1 — Methodology | **(c) hybrid: static-first + 1 empirical trial** | Static analysis is cheap, qwen3.6 trials cost ~30min wall-clock each, single confirmation trial after the patches is enough binary signal |
| Q2 — Patch shape | **(a) targeted patches** | One commit per discrete prose pattern; attribution-clean; preserves CRO's load-bearing extras intact |
| Q3 — Test scope | **(a) qwen3.6:35b only** | Direct failure evidence is qwen3.6-specific; multi-model is future work |
| Q4 — Acceptance criteria | **(d) all four pass** | Workflow + on-disk artifacts + coverage ≥ 7/10 + `compare_cro_vs_cr.sh` parity. Strict gate for a single-shot audit. |
| Approach | **Minimum-mode-priming bundle** | Patches address the specific transcript-confirmed failure mode without scope-creep into Approach 2 (holistic) or Approach 3 (strip-reframe) |

---

## Architecture

### Hypothesis being tested

qwen3.6 enters Phase 1 of CRO already biased toward Bash-mode because the orchestrator's pre-Phase-1 prose drives ≥4 consecutive Bash() invocations (preflight + git status + git log + an unprompted pwd). When the orchestrator improvises an off-script "check the requested session" step before dispatching the retrieval agent, qwen3.6 falls back to Bash semantics for the MCP call. The fix combines (a) reducing Bash() invocation density and (b) explicitly forbidding orchestrator improvisation between preflight and retrieval-agent dispatch.

### Audit shape

```
1. Static phase (no code changes)
   ├─ Re-read /tmp/cr-eval-A-trial1-raw.txt — confirm failure pattern
   ├─ Diff CRO vs CR pre-Phase-1 sections
   └─ Capture findings memo (committed alongside patches)

2. Patch phase (3 commits, no trial between)
   ├─ P1: consolidate git-status + git-log into one Bash invocation
   ├─ P2: move preflight JSON-interpretation into preflight_cro.sh
   └─ P3: insert tool-mode-discipline block before retrieval-agent dispatch

3. Deploy phase
   ├─ rsync commands/ → ~/.claude/commands/
   └─ rsync scripts/ → ~/.claude/scripts/

4. Validation phase (single trial)
   ├─ scripts/cr_eval_preflight.sh A cr-eval-A-trial2
   ├─ Operator: ollama launch + /code-review-ollama in fresh tmux
   └─ Capture: tmux capture-pane → /tmp/cr-eval-A-trial2-raw.txt

5. Acceptance phase (4 criteria gate)
   ├─ Workflow completes (no Bash(mcp__...) errors)
   ├─ Disk artifacts include phase4/synthesis + meta/verification
   ├─ Coverage ≥ 7/10
   └─ compare_cro_vs_cr.sh passes vs mode D trial 3

6. Pass/fail branching
   ├─ ALL FOUR PASS → write success report → unblock CRO for qwen3.6
   └─ ANY FAIL    → halt; write follow-up brainstorm spec; do NOT retry without new hypothesis
```

### Total budget

~1 hour static-analysis prep + ~30 min wall-clock for the trial + ~30 min capture/score/write-up = **~2 hours operator time**.

---

## Components

### P1 — Consolidate git-status + git-log into one Bash invocation

**File:** `commands/code-review-ollama.md` Phase 1 Pre-Spawn Step 2 (current line 60).

**Current:**
```markdown
2. Run `git status --short` and `git log --oneline -10` to understand repository state.
```

qwen3.6 emits this as 2 separate Bash() calls (and added an unprompted `pwd`).

**Patch:**
```markdown
2. Run `git status --short && echo '---' && git log --oneline -10` to understand repository state. ONE Bash invocation; do not split into separate calls. Do not add additional shell calls (`pwd`, `ls`, `whoami`) unless explicitly required by a later step.
```

**Diff size:** ~2 lines.

### P2 — Move preflight JSON-interpretation INTO `preflight_cro.sh`

**Files:**
- `scripts/preflight_cro.sh` — extend the JSON snapshot with a leading stdout line: `Pre-flight OK. Backing model: <name> (<size>, <quant>, num_ctx=<n>). Starting Phase 1.` (currently emitted by the orchestrator per CRO Pre-flight Step 8).
- `commands/code-review-ollama.md` Pre-flight section (current lines 14–48) — collapse Steps 1–8 into:

```markdown
## Pre-flight (before Phase 1)

1. Run `bash ~/.claude/scripts/preflight_cro.sh`. On non-zero exit, surface stderr verbatim and abort with `Pre-flight failed (exit $?):` followed by the stderr contents. Do NOT proceed to Phase 1.

2. On exit 0, the script prints `Pre-flight OK. Backing model: ...` and a JSON snapshot. Capture the JSON for the Phase 4 verification artifact (fields: `host`, `port`, `backing_model.{name,parameter_size,quantization,num_ctx,num_ctx_source}`, `ollama_version`, `claude_code_version`, `anthropic_base_url`).

3. **MCP smoke test.** Call `mcp__review-context__review_status`. If `Active: false` or error, abort: `review-context MCP server not responding. Run cleanup: rm /tmp/code-review-ollama.lock — then retry.`

4. **Lockfile cleanup trap.** Set up `trap "rm -f /tmp/code-review-ollama.lock" EXIT`.

5. Initialize orchestrator state: `model_swaps_detected = 0`; `broker_fallbacks = { phase2_3: 0, phase3_4: 0 }`; `preflight_warnings = []` (append `/tmp/cro_preflight_stderr` if non-empty).
```

**Hypothesis:** removes ~30 lines of JSON-interpretation prose that loads the orchestrator with "this is a shell exercise" right before Phase 1.

**Diff size:** ~30 lines removed from CRO; ~10 lines added to `preflight_cro.sh`.

### P3 — Insert tool-mode-discipline block before retrieval-agent dispatch

**File:** `commands/code-review-ollama.md` Phase 1, immediately before `### Retrieval Agent (Step 4)`.

**New text:**

```markdown
### Tool-mode discipline (REQUIRED — read before Step 4)

**Do NOT call any review-context MCP tool directly from the orchestrator at this point.** All MCP work for Phase 1 is performed by the retrieval agent (a sub-agent dispatched in Step 4 below). Your job here is to compose the agent's prompt and dispatch it via the Agent tool. Specifically:

- Do NOT call `review_resume_session`, `review_list_sessions`, or `review_save_session` yourself. Those appear in the retrieval agent template at `$HOME/.claude/code-review/prompts/phase1-retrieval-agent.md` Steps 1 and 10 — they are instructions for the sub-agent, not tool calls for you.
- Do NOT attempt to "check the requested session" or "verify the workspace exists" before dispatching. The retrieval agent handles all of that.
- The next action you take MUST be the Agent tool call described in Step 4 below. Any other tool call here is improvisation outside the orchestrator contract — including wrapping MCP tool names inside `Bash(...)` (a known qwen3.6 failure mode — see `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md` §IV).
```

**Diff size:** ~12 lines added.

### Patch ordering

P1 → P2 → P3 → confirmation trial. Each in its own commit (per Q2's targeted-patches discipline). No trial between commits — they're a coordinated set whose effect is tested together.

### Out of scope (not patched)

- The strip pipeline (Approach 3 escalation if this audit fails).
- `phase1-retrieval-agent.md` (already strengthened today via Phase 4.5 + Step 10 imperative directives).
- Phases 2-4 prose in CRO — never reached in the failed trial; cannot have caused the bug.
- The `⚠️ Known incompatibility` warning header (commit `e490a67`) — leave in place until the audit success report removes it.

---

## Data flow

### One-time setup

```
Static analysis prep
  ↓
P1 commit → P2 commit → P3 commit
  ↓
rsync commands/ → ~/.claude/commands/
rsync scripts/  → ~/.claude/scripts/
```

### Single confirmation trial

```
Operator setup:
  rm -f /tmp/code-review-ollama.lock
  rm -rf /tmp/cr_eval/cr-eval-A-trial2
  scripts/cr_eval_preflight.sh A cr-eval-A-trial2

Operator runs (fresh tmux + ollama-launched session):
  tmux set-option -g history-limit 50000
  export OLLAMA_LAUNCH_MODEL=qwen3.6:35b-a3b-coding-bf16
  ollama launch claude --model qwen3.6:35b-a3b-coding-bf16

  # In Claude Code:
  /code-review-ollama Review tests/cr_eval_target.py with requested_session_id=cr-eval-A-trial2 ...
  # Answer "no" to implement gate

  tmux capture-pane -pS - > /tmp/cr-eval-A-trial2-raw.txt
```

### Acceptance gate

```
Criterion 1: Workflow completes
  grep -c "Bash(mcp__review-context__" /tmp/cr-eval-A-trial2-raw.txt   → expect 0
  grep -c "synthesis"                  /tmp/cr-eval-A-trial2-raw.txt   → expect ≥1

Criterion 2: Disk artifacts present
  python3 -c "
    import json
    d = json.load(open('~/.claude/review-cache/cr-eval-A-trial2.cache.json'))
    keys = [a[0] for a in d['artifacts']]
    assert 'phase4/synthesis' in keys
    assert 'meta/verification' in keys
  "

Criterion 3: Coverage ≥ 7/10
  # Extract synthesis to /tmp/cr_eval/cr-eval-A-trial2/synthesis.md from blackboard
  # Extract meta_verification.json similarly
  scripts/cr_eval_score.py --include-only="cr-eval-A-trial2" --no-judge
  # Inspect report's mode A row: coverage_median ≥ 7

Criterion 4: compare_cro_vs_cr.sh parity
  # Bridge harness path → verifier path via symlink:
  ln -sf /tmp/cr_eval/cr-eval-A-trial2/meta_verification.json   /tmp/cro_meta_verification.cr-eval-A-trial2.json
  ln -sf /tmp/cr_eval/cr-eval-D-trial3/meta_verification.json   /tmp/cro_meta_verification.cr-eval-D-trial3.json
  scripts/compare_cro_vs_cr.sh cr-eval-A-trial2 cr-eval-D-trial3
  # Expect exit 0
```

### Branching

- **All four pass** → audit successful. Write `docs/superpowers/reports/2026-05-05-cro-audit-result.md`. Optionally remove the ⚠️ warning header from CRO (commit `e490a67`).
- **Any fail** → audit halts. Write follow-up spec at `docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md` capturing failed criterion, transcript excerpt, hypothesis for next iteration.

---

## Error handling

| Failure | Source | Behavior |
|---------|--------|----------|
| Patch breaks `preflight_cro.sh` standalone | P2 | Run `bash ~/.claude/scripts/preflight_cro.sh` standalone after P2; expect exit 0 + JSON. If broken, fix before deploy. |
| Deployment skew (rsync race) | Deploy | `diff -q` between repo and `~/.claude/` must be silent post-deploy |
| Ollama daemon dies mid-run | Trial | Halt; operator restarts; re-run from preflight |
| `Bash(mcp__review-context__...)` in transcript | Trial | Audit FAILS criterion 1; halt + spec |
| Trial completes but blackboard empty | Trial | Phase 4.5 gate failed under qwen3.6+CRO; new finding; halt + spec |
| Coverage < 7/10 | Score | Audit FAILS criterion 3; follow-up considers prompt-quality interventions |
| `compare_cro_vs_cr.sh` exits non-zero | Parity | Audit FAILS criterion 4; targeted patch as follow-up (`launch_mode` tag, agent overlap) |
| User Ctrl-C mid-run | Trial | No partial credit; trial state discarded |

**Cross-cutting policy:**
- Audit is single-shot. No "retry the same trial hoping for different luck."
- All 3 patches are isolated single-purpose commits → `git revert <sha>` cleanly rolls back.
- No cross-repo (studio) sync needed — none of P1/P2/P3 touch shared files.

---

## Testing the audit harness

Three layers of pre-trial validation, all cheap. Block on each before proceeding.

### Layer 1 — Static checks after each patch (<1 min each)

After P1: `grep`-confirm new combined-shell line present, old separate-call form gone.
After P2: `bash preflight_cro.sh` standalone returns valid JSON AND prints "Pre-flight OK..." line; CRO no longer contains the JSON-parsing prose.
After P3: `grep`-confirm "Tool-mode discipline" block present.

### Layer 2 — Pre-trial harness sanity (~30 sec)

```bash
scripts/cr_eval_preflight.sh A cr-eval-A-smoketest-AUDIT  # exit 0; cleanup after
python3 -c "...parse_catalog + compile_catalog asserts 10/10..."

# Validate symlink-bridge approach end-to-end on known-good data:
ln -sf /tmp/cr_eval/cr-eval-D-trial3/meta_verification.json /tmp/cro_meta_verification.cr-eval-D-trial3.json
scripts/verify_cro_run.sh --offline cr-eval-D-trial3   # expect exit 0
rm -f /tmp/cro_meta_verification.cr-eval-D-trial3.json
```

### Layer 3 — Mode D regression (skip)

Mode D doesn't exercise CRO — it uses CR. Running CRO under mode D is hacky and ~70 min wall-clock. The qwen3.6 trial IS the regression test.

### Smoketest fixture

Not needed. None of P1/P2/P3 touches scoring math.

---

## Open questions

None blocking. One implementation decision deferred to the implementation plan:

1. **Static-analysis memo location**: where does the diff-and-hypothesis memo live? Proposed: `docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md`. Short, narrative; not a formal spec.

---

## Out of scope

- Multi-model generalization (per Q3).
- Strip-pipeline reframe (Approach 3 escalation).
- Mode B trials and `/code-review-local.md` audit.
- CRO rewrite to hold prose-style symmetric with CR (Approach 2).
- Statistical inference; n=1 is binary signal only.
- LLM-as-judge appendix (parent report's future-work item).

---

## Implementation plan

To be produced by `superpowers:writing-plans`. Expected order:

1. Static analysis: read trial transcript, diff CRO vs CR pre-Phase-1, write memo.
2. P1 commit: consolidate git-status + git-log.
3. P2 commit: move preflight JSON-interpretation into `preflight_cro.sh`.
4. P3 commit: insert tool-mode-discipline block.
5. Deploy: rsync to `~/.claude/`.
6. Layer 1 + Layer 2 pre-trial sanity.
7. Operator runs the single confirmation trial.
8. Score against catalog; check 4 acceptance criteria.
9. If pass: write success report; optionally drop the ⚠️ header.
10. If fail: write follow-up spec.
