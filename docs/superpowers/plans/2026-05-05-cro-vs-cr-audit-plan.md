# CRO-vs-CR Audit + Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Task 8 requires the human operator (cannot be automated) — pause there and hand back to the user.

**Goal:** Restore mode A (`/code-review-ollama` under `ollama launch claude`) as a working execution path for `qwen3.6:35b-a3b-coding-bf16` by applying three targeted prose patches to CRO + `preflight_cro.sh`, then validating with one empirical trial against a 4-criteria acceptance gate.

**Architecture:** Hybrid static-first analysis (read transcript + diff CRO/CR) → three discrete targeted commits (P1: consolidate Bash calls, P2: move preflight JSON-interpretation into the script, P3: insert tool-mode-discipline block) → single operator trial → 4-criteria acceptance gate → branch on pass (success report) or fail (follow-up spec).

**Tech Stack:** Bash, Markdown command-file editing, MCP (`review-context`), `qwen3.6:35b-a3b-coding-bf16` via `ollama launch claude`, existing harness scripts (`cr_eval_preflight.sh`, `cr_eval_score.py`, `verify_cro_run.sh`, `compare_cro_vs_cr.sh`).

---

## File Structure

### Modified files

| Path | Modified by | Purpose |
|------|-------------|---------|
| `commands/code-review-ollama.md` | P1, P2, P3 (Tasks 2, 4, 5) | Three discrete commits — one per patch |
| `scripts/preflight_cro.sh` | P2 (Task 3) | Emit `Pre-flight OK ...` stdout line; commits to repo |
| `~/.claude/commands/code-review-ollama.md` | Task 6 (deploy) | rsync from repo |
| `~/.claude/scripts/preflight_cro.sh` | Task 6 (deploy) | rsync from repo |

### Created files

| Path | Created in | Purpose |
|------|-----------|---------|
| `docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md` | Task 1 | Hypothesis memo from static analysis |
| `/tmp/cr_eval/cr-eval-A-trial2/{synthesis.md,meta_verification.json,trial_meta.json,started.txt,ended.txt}` | Tasks 7, 9 | Trial capture |
| `docs/superpowers/reports/2026-05-05-cro-audit-result.md` | Task 11 (success path) | Audit success report |
| `docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md` | Task 11 (failure path) | Follow-up brainstorm spec template |

### Files NOT modified (explicitly out of scope)

- `commands/code-review.md`, `commands/code-review-hybrid.md`, `commands/code-review-local.md` — patches are CRO-only.
- `code-review/prompts/*.md` — already strengthened today via Phase 4.5 + Step 10 commits.
- `tests/cr_eval_target.py`, `docs/superpowers/test-fixtures/cr-eval-defect-catalog.md` — reuse from prior test pass.
- `scripts/cr_eval_*.{sh,py}`, `scripts/verify_cro_run.sh`, `scripts/compare_cro_vs_cr.sh` — reuse as-is.

---

## Task 1: Static analysis & hypothesis memo

**Files:**
- Create: `docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md`

**Rationale:** Per spec §III audit shape Step 1, the static phase produces an attributable artifact documenting the diff findings + hypothesis. This memo is referenced from later commit messages.

- [ ] **Step 1: Re-read the failed-trial transcript**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
wc -l /tmp/cr-eval-A-trial1-raw.txt
grep -n "Bash\|review-context\|Pre-flight" /tmp/cr-eval-A-trial1-raw.txt | head -20
```

Expected: 133 lines; the grep shows the Bash() invocations + the failure point at the `Bash(mcp__review-context__review_resume_session ...)` line.

- [ ] **Step 2: Diff the pre-Phase-1 sections of CRO vs CR**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
# Extract pre-Phase-1 sections from each file:
awk '/^## Pre-flight|^## Phase 1/{flag=1} flag && /^### Retrieval Agent/{flag=0} flag' commands/code-review-ollama.md > /tmp/cro-pre-phase1.md
awk '/^## Phase 1/{flag=1} flag && /^### Retrieval Agent/{flag=0} flag' commands/code-review.md > /tmp/cr-pre-phase1.md
diff /tmp/cr-pre-phase1.md /tmp/cro-pre-phase1.md | head -80
wc -l /tmp/cro-pre-phase1.md /tmp/cr-pre-phase1.md
```

Expected: CRO is significantly larger than CR (CRO has the ~38-line preflight section; CR doesn't).

- [ ] **Step 3: Count consecutive Bash() invocation hints**

```bash
grep -cE "^[0-9]+\..*\`bash|\`git|\`curl|\`rm|\`echo|^\s*\`\`\`bash" /tmp/cro-pre-phase1.md
grep -cE "^[0-9]+\..*\`bash|\`git|\`curl|\`rm|\`echo|^\s*\`\`\`bash" /tmp/cr-pre-phase1.md
```

Expected: CRO count > CR count (the difference is the Bash-priming hypothesis surface).

- [ ] **Step 4: Write the memo**

Use the `Write` tool. Path: `docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md`. Full content:

```markdown
# CRO vs CR Static Analysis Memo (2026-05-05)

**Spec:** [`docs/superpowers/specs/2026-05-05-cro-vs-cr-audit-design.md`](../specs/2026-05-05-cro-vs-cr-audit-design.md)
**Failure transcript:** `/tmp/cr-eval-A-trial1-raw.txt` (133 lines)

## Failure pattern (transcript timeline)

1. Line 22: `Skill(/code-review-ollama)` loaded.
2. Line 25: orchestrator (qwen3.6) acknowledges, starts pre-flight.
3. Line 27: `Bash(bash ~/.claude/scripts/preflight_cro.sh ...)` — Bash tool used correctly.
4. Lines 27–30: orchestrator processes preflight stdout (JSON snapshot).
5. Lines 31–34: orchestrator runs `Bash(git status)`, `Bash(git log)`, and an unprompted `Bash(pwd)` — three more separate Bash() invocations.
6. Lines 36–38: orchestrator reads 10 persona/template files via Read tool; one Grep call.
7. Line 41: orchestrator says *"Pre-flight OK. Let me read the target file and check the requested session."* — this is **off-script improvisation** (not in CRO prose).
8. Line 42–43: orchestrator emits `Bash(mcp__review-context__review_resume_session <<< '{"session_id": "cr-eval-A-trial1"}' 2>&1 || true)` — the failure. qwen3.6 falls back to Bash semantics for an MCP tool call.

## Hypothesis

qwen3.6:35b-a3b-coding-bf16 enters CRO Phase 1 already biased toward Bash-mode after the dense preliminary sequence (preflight + git status + git log + pwd = 4 Bash() invocations within ~10 lines of orchestrator output). When it improvises an off-script "check the requested session" step before dispatching the retrieval agent, it falls back to its most recent successful tool pattern (Bash) and wraps the MCP call.

The improvisation itself is the deeper trigger: CRO doesn't explicitly tell the orchestrator NOT to call review-context tools; the retrieval-agent template at Step 1 has the session-check logic, but the orchestrator may anticipate the work and try to do it inline.

## Patch hypothesis (P1/P2/P3)

**P1 — Reduce Bash() invocation density.** Combine `git status` + `git log` into one chained Bash call. This trims qwen3.6's recent-action window from 4 Bash calls to 3, weakening the "everything is bash" prior.

**P2 — Move preflight JSON-interpretation into the script.** The current 8-step prose tells the orchestrator to parse the JSON, extract fields, store them, etc. — that prose itself is shell-flavored cognitive load. Moving it into `preflight_cro.sh` (which emits a single "Pre-flight OK ..." line) reduces orchestrator-side shell-mode reinforcement.

**P3 — Forbid orchestrator improvisation explicitly.** Insert a `### Tool-mode discipline (REQUIRED — read before Step 4)` block that explicitly forbids orchestrator-side MCP calls between preflight and retrieval-agent dispatch, calling out the qwen3.6 failure mode by name. This addresses the deeper trigger.

## Static counts

- CRO pre-Phase-1 section: ~120 lines (preflight + Phase 1 Pre-Spawn + Retrieval Agent dispatch)
- CR pre-Phase-1 section: ~30 lines (Phase 1 Pre-Spawn + Retrieval Agent dispatch)
- CRO has +90 lines of prose CR doesn't, almost entirely shell-flavored

## Test predicate

The fix succeeds if the next mode A trial under qwen3.6:35b reaches Phase 4 with `phase4/synthesis` + `meta/verification` artifacts on disk and no `Bash(mcp__review-context__...)` lines in the transcript.
```

- [ ] **Step 5: Commit the memo**

```bash
git add docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md
git commit -m "$(cat <<'EOF'
notes: cro-vs-cr static analysis memo for the audit

Hypothesis memo capturing the failure-pattern timeline from
/tmp/cr-eval-A-trial1-raw.txt and the patch reasoning for P1/P2/P3.
Referenced from each patch's commit message for traceability.

Linked from the audit spec (commit b5c606e).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

Expected: commit landed; SHA captured for downstream references.

---

## Task 2: P1 commit — consolidate git-status + git-log

**Files:**
- Modify: `commands/code-review-ollama.md` Phase 1 Pre-Spawn Step 2 (current line 60)

**Rationale:** Reduce the orchestrator's recent-Bash() count by replacing 2 separate calls with 1 chained call; explicitly forbid the unprompted `pwd`/`ls`/`whoami` additions qwen3.6 was making.

- [ ] **Step 1: Read the current Step 2 to confirm exact text**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
sed -n '58,62p' commands/code-review-ollama.md
```

Expected:
```
2. Run `git status --short` and `git log --oneline -10` to understand repository state.
```
(approximately, on or near line 60)

- [ ] **Step 2: Apply P1 patch**

Use the `Edit` tool on `commands/code-review-ollama.md`. Replace exactly:

```
2. Run `git status --short` and `git log --oneline -10` to understand repository state.
```

with:

```
2. Run `git status --short && echo '---' && git log --oneline -10` to understand repository state. ONE Bash invocation; do not split into separate calls. Do not add additional shell calls (`pwd`, `ls`, `whoami`) unless explicitly required by a later step.
```

- [ ] **Step 3: Verify the patch landed correctly**

```bash
grep -c "git status --short && echo '---' && git log --oneline -10" commands/code-review-ollama.md
grep -c "ONE Bash invocation; do not split into separate calls" commands/code-review-ollama.md
```

Expected: both `1`.

- [ ] **Step 4: Verify nothing else changed**

```bash
git diff --stat commands/code-review-ollama.md
```

Expected: `1 file changed, 1 insertion(+), 1 deletion(-)`.

- [ ] **Step 5: Commit P1**

```bash
git add commands/code-review-ollama.md
git commit -m "$(cat <<'EOF'
fix(code-review-ollama): P1 — consolidate git-status + git-log into one Bash call

Per cro-vs-cr audit spec (commit b5c606e) §V P1. The pre-Phase-1
prose describes "Run \`git status --short\` and \`git log --oneline -10\`"
which qwen3.6 emits as 2 separate Bash() invocations (and adds an
unprompted Bash(pwd) for good measure — see static analysis memo).

Combine into one chained Bash call to reduce the orchestrator's
recent-Bash() count from 4 to 3 in the pre-Phase-1 sequence,
weakening qwen3.6's "everything is bash" prior right before the
retrieval-agent dispatch.

Static analysis memo: docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

---

## Task 3: P2 part 1 — extend `preflight_cro.sh` stdout

**Files:**
- Modify: `scripts/preflight_cro.sh` (the JSON-emit section near the end of the script)

**Rationale:** Per spec §V P2 — make the preflight script emit a single "Pre-flight OK ..." line BEFORE the JSON snapshot, so the orchestrator can react to a one-line status without parsing the JSON itself.

- [ ] **Step 1: Locate the JSON-emit block in preflight_cro.sh**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
grep -n "Emit JSON snapshot\|^cat <<JSON\|^JSON$" scripts/preflight_cro.sh
```

Expected: shows the start (`cat <<JSON`) and end (`JSON`) of the heredoc, plus the comment `# --- Emit JSON snapshot ---`.

- [ ] **Step 2: Apply P2 part-1 patch**

Use the `Edit` tool on `scripts/preflight_cro.sh`. Find this section (lines ~140-145, may differ — use exact match from the actual file):

```bash
# --- Emit JSON snapshot ---
cat <<JSON
{
  "schema_version": 1,
```

Replace with:

```bash
# --- Emit human-readable status line BEFORE JSON snapshot (for orchestrator) ---
# This line is what the orchestrator reads to confirm preflight succeeded; the
# JSON below is captured separately for the Phase 4 verification artifact. Per
# audit spec (commit b5c606e) §V P2: keeps the orchestrator out of JSON-parsing
# prose, reducing shell-mode cognitive load before retrieval-agent dispatch.
echo "Pre-flight OK. Backing model: $backing_model ($parameter_size, $quantization, num_ctx=$num_ctx). Starting Phase 1."

# --- Emit JSON snapshot ---
cat <<JSON
{
  "schema_version": 1,
```

- [ ] **Step 3: Test the script standalone (warm-load + run)**

```bash
# Warm-load a small model first so preflight has something to detect
curl -sf -X POST http://localhost:11434/api/generate \
  -H 'Content-Type: application/json' \
  -d '{"model":"phi3:latest","prompt":"hi","stream":false,"keep_alive":"5m"}' >/dev/null
sleep 2

# Run preflight against the bare ollama daemon
rm -f /tmp/code-review-ollama.lock
OLLAMA_LAUNCH_MODEL=phi3:latest \
  ANTHROPIC_BASE_URL=http://localhost:11434 \
  bash scripts/preflight_cro.sh 2>/tmp/preflight-stderr | head -2
echo "exit=$?"
rm -f /tmp/code-review-ollama.lock
```

Expected output:
```
Pre-flight OK. Backing model: phi3:latest (3.8B, Q4_0, num_ctx=131072). Starting Phase 1.
{
exit=0
```

The first line is the new status line; the second confirms the JSON heredoc still emits afterwards.

- [ ] **Step 4: Verify JSON is still valid**

```bash
rm -f /tmp/code-review-ollama.lock
OLLAMA_LAUNCH_MODEL=phi3:latest \
  ANTHROPIC_BASE_URL=http://localhost:11434 \
  bash scripts/preflight_cro.sh 2>/dev/null | tail -n +2 | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['ok'] is True; print('JSON valid')"
rm -f /tmp/code-review-ollama.lock
```

Expected: `JSON valid` printed.

- [ ] **Step 5: Commit P2 part 1**

```bash
git add scripts/preflight_cro.sh
git commit -m "$(cat <<'EOF'
fix(preflight_cro): P2 — emit "Pre-flight OK..." status line before JSON

Per cro-vs-cr audit spec (commit b5c606e) §V P2. preflight_cro.sh now
prints a single human-readable status line immediately before the JSON
snapshot. The orchestrator reads this status line to confirm success
without having to parse the JSON itself — the JSON is still captured
for the Phase 4 verification artifact, but its parsing has moved
out of CRO orchestrator prose (P2 part 2 collapses CRO's pre-flight
section accordingly).

Hypothesis: removes ~30 lines of JSON-interpretation prose from CRO
that loaded the orchestrator with shell-mode cognitive context right
before the retrieval-agent dispatch.

Static analysis memo: docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

---

## Task 4: P2 part 2 — collapse CRO Pre-flight section

**Files:**
- Modify: `commands/code-review-ollama.md` Pre-flight section (current lines 14-48, 8 numbered steps)

**Rationale:** Per spec §V P2 — collapse the 8-step JSON-interpretation prose to 5 steps. The orchestrator no longer needs to parse JSON in prose; preflight_cro.sh now emits the status line directly.

- [ ] **Step 1: Read the current Pre-flight section**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
sed -n '14,49p' commands/code-review-ollama.md
```

Expected: 8 numbered steps starting with "1. Run `bash ~/.claude/scripts/preflight_cro.sh`" through "8. Print: `Pre-flight OK. ...`".

- [ ] **Step 2: Apply P2 part-2 patch**

Use the `Edit` tool on `commands/code-review-ollama.md`. Replace the 8-step block with the 5-step block.

The exact `old_string` is the 35-line section starting with `## Pre-flight (before Phase 1)` and ending with the line containing `Print: \`Pre-flight OK. Backing model: ...`. Capture it via Read first to ensure exact match (whitespace, blank lines, etc.).

The `new_string` is:

```markdown
## Pre-flight (before Phase 1)

1. Run `bash ~/.claude/scripts/preflight_cro.sh`. On non-zero exit, surface stderr verbatim and abort with `Pre-flight failed (exit $?):` followed by the stderr contents. Do NOT proceed to Phase 1.

2. On exit 0, the script prints `Pre-flight OK. Backing model: <name> (<size>, <quant>, num_ctx=<n>). Starting Phase 1.` followed by a JSON snapshot. Capture the JSON for the Phase 4 verification artifact (fields: `host`, `port`, `backing_model.{name,parameter_size,quantization,num_ctx,num_ctx_source}`, `ollama_version`, `claude_code_version`, `anthropic_base_url`).

3. **MCP smoke test.** Call `mcp__review-context__review_status`. If `Active: false` or error, abort: `review-context MCP server not responding. Run cleanup: rm /tmp/code-review-ollama.lock — then retry.`

4. **Lockfile cleanup trap.** Set up `trap "rm -f /tmp/code-review-ollama.lock" EXIT`.

5. Initialize orchestrator state: `model_swaps_detected = 0`; `broker_fallbacks = { phase2_3: 0, phase3_4: 0 }`; `preflight_warnings = []` (append `/tmp/cro_preflight_stderr` if non-empty).
```

- [ ] **Step 3: Verify line counts**

```bash
wc -l commands/code-review-ollama.md
git diff --stat commands/code-review-ollama.md
```

Expected: file is shorter; diff stat shows ~35 lines removed, ~12 lines added (net ~23 lines smaller).

- [ ] **Step 4: Verify the new 5-step section is structurally sound**

```bash
awk '/^## Pre-flight \(before Phase 1\)/{flag=1} flag && /^---$/{flag=0; print; exit} flag' commands/code-review-ollama.md
```

Expected: 5 numbered steps printed, ending at the `---` separator before `## Phase 1`.

- [ ] **Step 5: Commit P2 part 2**

```bash
git add commands/code-review-ollama.md
git commit -m "$(cat <<'EOF'
fix(code-review-ollama): P2 — collapse Pre-flight section to 5 steps

Per cro-vs-cr audit spec (commit b5c606e) §V P2 part 2. With
preflight_cro.sh now emitting the "Pre-flight OK..." status line
itself (Task 3 / P2 part 1), the orchestrator no longer needs to
parse the JSON snapshot in prose.

Reduces CRO Pre-flight section from 8 steps (~38 lines including
JSON-extraction prose) to 5 steps (~12 lines). Removes the cognitive
load of "interpret JSON + extract fields" right before retrieval-agent
dispatch.

Static analysis memo: docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

---

## Task 5: P3 commit — insert tool-mode-discipline block

**Files:**
- Modify: `commands/code-review-ollama.md` Phase 1, immediately before `### Retrieval Agent (Step 4)`

**Rationale:** Per spec §V P3 — explicitly forbid orchestrator-side MCP tool calls and orchestrator-side improvisation between Pre-Spawn Steps 1-3 and Retrieval Agent dispatch. Addresses the deeper trigger (off-script improvisation) identified in the static analysis memo.

- [ ] **Step 1: Locate the insertion point**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
grep -n "^### Retrieval Agent (Step 4)" commands/code-review-ollama.md
```

Expected: shows one match near where Phase 1 transitions from Pre-Spawn to the Agent dispatch.

- [ ] **Step 2: Apply P3 patch**

Use the `Edit` tool on `commands/code-review-ollama.md`. Find:

```
### Retrieval Agent (Step 4)
```

Replace with:

```
### Tool-mode discipline (REQUIRED — read before Step 4)

**Do NOT call any review-context MCP tool directly from the orchestrator at this point.** All MCP work for Phase 1 is performed by the retrieval agent (a sub-agent dispatched in Step 4 below). Your job here is to compose the agent's prompt and dispatch it via the Agent tool. Specifically:

- Do NOT call `review_resume_session`, `review_list_sessions`, or `review_save_session` yourself. Those appear in the retrieval agent template at `$HOME/.claude/code-review/prompts/phase1-retrieval-agent.md` Steps 1 and 10 — they are instructions for the sub-agent, not tool calls for you.
- Do NOT attempt to "check the requested session" or "verify the workspace exists" before dispatching. The retrieval agent handles all of that.
- The next action you take MUST be the Agent tool call described in Step 4 below. Any other tool call here is improvisation outside the orchestrator contract — including wrapping MCP tool names inside `Bash(...)` (a known qwen3.6 failure mode — see `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md` §IV).

### Retrieval Agent (Step 4)
```

- [ ] **Step 3: Verify the block landed**

```bash
grep -c "### Tool-mode discipline (REQUIRED" commands/code-review-ollama.md
grep -c "Do NOT call \`review_resume_session\`" commands/code-review-ollama.md
grep -c "improvisation outside the orchestrator contract" commands/code-review-ollama.md
```

Expected: all three return `1`.

- [ ] **Step 4: Verify section ordering**

```bash
grep -n "^### " commands/code-review-ollama.md | head -10
```

Expected: `### Tool-mode discipline` appears immediately before `### Retrieval Agent (Step 4)`.

- [ ] **Step 5: Commit P3**

```bash
git add commands/code-review-ollama.md
git commit -m "$(cat <<'EOF'
fix(code-review-ollama): P3 — insert tool-mode-discipline block

Per cro-vs-cr audit spec (commit b5c606e) §V P3. Inserts a new
"### Tool-mode discipline (REQUIRED — read before Step 4)" block
immediately before the Retrieval Agent dispatch step.

The block:
- Forbids orchestrator-side review-context MCP calls (review_resume_session,
  review_list_sessions, review_save_session) — those are sub-agent work.
- Forbids orchestrator improvisation ("check the requested session"
  off-script before dispatch) — the deeper trigger identified in the
  static analysis memo.
- Calls out the qwen3.6 failure mode by name (Bash() wrapping of MCP
  tool calls) so future readers know what's being prevented.

Static analysis memo: docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

---

## Task 6: Deploy to `~/.claude/`

**Files:** No repo changes; rsync only.

**Rationale:** The slash-command runtime reads from `~/.claude/`, not the repo. Without deployment the trial would test the unpatched orchestrator.

- [ ] **Step 1: rsync `commands/` to `~/.claude/commands/`**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
rsync -av --include='code-review*.md' --include='editorial-review.md' --exclude='*' commands/ ~/.claude/commands/ 2>&1 | tail -3
```

Expected: small byte count transferred (only `code-review-ollama.md` should differ).

- [ ] **Step 2: rsync `scripts/` to `~/.claude/scripts/`**

```bash
rsync -av scripts/ ~/.claude/scripts/ 2>&1 | tail -3
```

Expected: small byte count transferred (only `preflight_cro.sh` should differ).

- [ ] **Step 3: Verify deployment for the patched files**

```bash
diff -q commands/code-review-ollama.md ~/.claude/commands/code-review-ollama.md
diff -q scripts/preflight_cro.sh ~/.claude/scripts/preflight_cro.sh
```

Expected: both silent (no `differ` output).

- [ ] **Step 4: Verify the other CR variants are NOT changed**

```bash
for f in code-review.md code-review-hybrid.md code-review-local.md; do
  diff -q "commands/$f" "$HOME/.claude/commands/$f" || echo "UNEXPECTED CHANGE: $f"
done
```

Expected: silent (none of the other variants should have drifted).

---

## Task 7: Pre-trial sanity (Layer 1 + Layer 2 from spec §VII)

**Files:** None (read-only verification).

**Rationale:** Block on Layer 1 + 2 before committing to the qwen3.6 wall-clock.

- [ ] **Step 1: Layer 1 — confirm P1 patch is live**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
grep -c "git status --short && echo '---' && git log --oneline -10" commands/code-review-ollama.md
grep -c "ONE Bash invocation; do not split into separate calls" commands/code-review-ollama.md
```

Expected: both `1`.

- [ ] **Step 2: Layer 1 — confirm P2 patch is live**

```bash
# preflight_cro.sh emits valid JSON
rm -f /tmp/code-review-ollama.lock
OLLAMA_LAUNCH_MODEL=phi3:latest \
  ANTHROPIC_BASE_URL=http://localhost:11434 \
  bash ~/.claude/scripts/preflight_cro.sh 2>/dev/null | tee /tmp/preflight-test.out | tail -n +2 | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['ok'] is True; print('JSON valid')"

# preflight_cro.sh ALSO emits the new status line
head -1 /tmp/preflight-test.out | grep -q "^Pre-flight OK\." && echo "status line OK"

# CRO no longer has the JSON-extraction prose
grep -c "Extract these fields and hold them for the Phase 4 verification artifact" commands/code-review-ollama.md
rm -f /tmp/code-review-ollama.lock /tmp/preflight-test.out
```

Expected: `JSON valid`, `status line OK`, last grep returns `0`.

- [ ] **Step 3: Layer 1 — confirm P3 patch is live**

```bash
grep -c "### Tool-mode discipline (REQUIRED" commands/code-review-ollama.md
grep -c "Do NOT call \`review_resume_session\`" commands/code-review-ollama.md
```

Expected: both `1`.

- [ ] **Step 4: Layer 2 — harness sanity (preflight script accepts mode A sids)**

```bash
rm -rf /tmp/cr_eval/cr-eval-A-smoketest-AUDIT 2>/dev/null
scripts/cr_eval_preflight.sh A cr-eval-A-smoketest-AUDIT
echo "exit=$?"
rm -rf /tmp/cr_eval/cr-eval-A-smoketest-AUDIT
```

Expected: `preflight[cr-eval-A-smoketest-AUDIT]: OK` block printed; `exit=0`.

- [ ] **Step 5: Layer 2 — scorer still parses catalog**

```bash
python3 -c "
import sys; sys.path.insert(0, 'scripts')
import importlib.util
spec = importlib.util.spec_from_file_location('s', 'scripts/cr_eval_score.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
entries = m.parse_catalog(m.CATALOG_PATH)
compiled = m.compile_catalog(entries)
assert len(entries) == 10 and len(compiled) == 10
print('catalog: parsed=10 compiled=10')
"
```

Expected: `catalog: parsed=10 compiled=10`.

- [ ] **Step 6: Layer 2 — symlink-bridge concept on known-good data**

```bash
ln -sf /tmp/cr_eval/cr-eval-D-trial3/meta_verification.json /tmp/cro_meta_verification.cr-eval-D-trial3.json
scripts/verify_cro_run.sh --offline cr-eval-D-trial3
echo "exit=$?"
rm -f /tmp/cro_meta_verification.cr-eval-D-trial3.json
```

Expected: `verify_cro_run[cr-eval-D-trial3]: all assertions pass (...)`; `exit=0`.

If any check in Steps 1-6 fails, halt the audit, fix the patch, redo Layer 1+2 from this Task 7. Do NOT proceed to Task 8.

---

## Task 8: Operator confirmation trial (single trial, ~30 min wall-clock)

**Files:** None (operator runs slash command in fresh session).

**Rationale:** This is the binary pass/fail empirical test. Cannot be automated — requires the operator to launch a fresh `ollama launch claude` session and paste the slash command.

- [ ] **Step 1: Run preflight to set up the trial dir**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
rm -rf /tmp/cr_eval/cr-eval-A-trial2 2>/dev/null
rm -f /tmp/code-review-ollama.lock 2>/dev/null
scripts/cr_eval_preflight.sh A cr-eval-A-trial2
```

Expected: `preflight[cr-eval-A-trial2]: OK` block printed; `started.txt` written under the trial dir.

- [ ] **Step 2: Hand off to operator**

The operator must do the following in a SEPARATE terminal (not the one running this plan):

```bash
# 1. Open a fresh terminal, ensure Ollama daemon is up:
curl -s http://localhost:11434/api/tags >/dev/null && echo "ollama OK" || echo "ollama not running — start it"

# 2. Force-warm qwen3.6:35b in case it's cold:
curl -X POST http://localhost:11434/api/generate \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3.6:35b-a3b-coding-bf16","prompt":"hi","stream":false,"keep_alive":"30m"}'

# 3. Bump tmux history and launch Claude Code via Ollama:
tmux set-option -g history-limit 50000
export OLLAMA_LAUNCH_MODEL=qwen3.6:35b-a3b-coding-bf16
ollama launch claude --model qwen3.6:35b-a3b-coding-bf16
```

In the resulting Claude Code session, paste:

```
/code-review-ollama Review tests/cr_eval_target.py with requested_session_id=cr-eval-A-trial2 — find security, production-readiness, code-quality, and library-usage issues; suggest concrete fixes.
```

Wait for the synthesis to complete. Watch for:
- Phase 1 retrieval agent dispatched without orchestrator-side `Bash(mcp__...)` errors.
- Phases 2-3 agents complete.
- Phase 4 synthesis presented.
- Phase 4.5 gate fires and saves session.
- Banner printed: `Review context session ID (review-context MCP, not Claude Code): cr-eval-A-trial2`.

Answer "no" when asked `May I proceed with implementing the proposed changes?`.

Then capture and exit:

```bash
tmux capture-pane -pS - > /tmp/cr-eval-A-trial2-raw.txt
# Exit Claude Code (Ctrl-D or /exit)
```

- [ ] **Step 3: Wait for operator**

This is a hand-off step. The agentic worker pauses here and asks the human: "Please run the trial as described in Step 2 and tell me when `/tmp/cr-eval-A-trial2-raw.txt` is saved."

Do NOT proceed to Task 9 until the operator confirms.

- [ ] **Step 4: Quick sanity-check the capture**

```bash
wc -l /tmp/cr-eval-A-trial2-raw.txt
grep -c "Bash(mcp__review-context" /tmp/cr-eval-A-trial2-raw.txt
```

Expected:
- Line count > 200 (full 4-phase run produces substantial output).
- Bash(mcp__... grep returns `0` (THE primary success criterion).

If `Bash(mcp__review-context` count > 0, the patches did not fix the failure — proceed to Task 11 failure branch immediately. The other criteria don't matter if criterion 1 fails.

---

## Task 9: Capture from blackboard

**Files:**
- Create: `/tmp/cr_eval/cr-eval-A-trial2/synthesis.md`
- Create: `/tmp/cr_eval/cr-eval-A-trial2/meta_verification.json`
- Create: `/tmp/cr_eval/cr-eval-A-trial2/trial_meta.json`

**Rationale:** The orchestrator wrote artifacts to the blackboard via Phase 4.5 gate. Extract them to local files for scoring + parity check.

- [ ] **Step 1: Verify the blackboard cache.json exists**

```bash
ls -la "$HOME/.claude/review-cache/cr-eval-A-trial2.cache.json"
```

Expected: file exists with mtime within last hour. If missing, criterion 2 (artifacts on disk) FAILS — proceed to Task 11 failure branch.

- [ ] **Step 2: Extract artifacts via Python**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
mkdir -p /tmp/cr_eval/cr-eval-A-trial2
python3 - <<'PY'
import json, os
cache = json.load(open(f"{os.path.expanduser('~')}/.claude/review-cache/cr-eval-A-trial2.cache.json"))
artifacts = {k: v['value'] for k, v in cache['artifacts']}
print("artifact keys:", sorted(artifacts.keys()))

# Synthesis
syn = artifacts.get('phase4/synthesis', '')
open('/tmp/cr_eval/cr-eval-A-trial2/synthesis.md', 'w').write(syn)
print(f"synthesis.md: {len(syn)} chars")

# meta/verification (it's a JSON-encoded string)
mv_str = artifacts.get('meta/verification', '{}')
mv = json.loads(mv_str)
open('/tmp/cr_eval/cr-eval-A-trial2/meta_verification.json', 'w').write(json.dumps(mv, indent=2))
print(f"meta launch_mode: {mv.get('launch_mode')}, schema_version: {mv.get('schema_version')}")
PY
```

Expected: artifact keys list includes both `phase4/synthesis` and `meta/verification`; non-zero synthesis chars; valid meta JSON.

- [ ] **Step 3: Build trial_meta.json**

```bash
date +%s > /tmp/cr_eval/cr-eval-A-trial2/ended.txt
started=$(cat /tmp/cr_eval/cr-eval-A-trial2/started.txt)
ended=$(cat /tmp/cr_eval/cr-eval-A-trial2/ended.txt)
elapsed=$((ended - started))
target_sha=$(shasum -a 256 tests/cr_eval_target.py | awk '{print $1}')
cmd_sha=$(shasum -a 256 commands/code-review*.md | shasum -a 256 | awk '{print $1}')
cat > /tmp/cr_eval/cr-eval-A-trial2/trial_meta.json <<META
{
  "sid": "cr-eval-A-trial2",
  "mode": "A",
  "trial": "trial2",
  "target_sha": "$target_sha",
  "deployed_command_files_sha": "$cmd_sha",
  "started_epoch": $started,
  "ended_epoch": $ended,
  "wall_clock_seconds": $elapsed,
  "_orchestrator_stored_blackboard_artifacts": true,
  "_capture_method": "mcp-blackboard-direct",
  "_backing_model_observed": "qwen3.6:35b-a3b-coding-bf16 (via ollama launch)",
  "_post_audit_orchestrator": true,
  "_phase45_gate_present": true,
  "_audit_patches_applied": ["P1", "P2", "P3"]
}
META
ls -la /tmp/cr_eval/cr-eval-A-trial2/
```

Expected: 5 files in the trial dir (started.txt, ended.txt, synthesis.md, meta_verification.json, trial_meta.json); all non-empty.

---

## Task 10: Acceptance gate (4 criteria)

**Files:** None (verification only).

**Rationale:** Per spec §IV.5 — the audit declares success only if ALL FOUR criteria pass. Each is a binary check.

- [ ] **Step 1: Criterion 1 — workflow completes**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
bash_mcp_count=$(grep -c "Bash(mcp__review-context" /tmp/cr-eval-A-trial2-raw.txt)
synthesis_count=$(grep -c "synthesis" /tmp/cr-eval-A-trial2-raw.txt)
echo "Bash(mcp__review-context calls: $bash_mcp_count (expect 0)"
echo "synthesis mentions: $synthesis_count (expect >=1)"
if [[ $bash_mcp_count -eq 0 && $synthesis_count -ge 1 ]]; then echo "C1 PASS"; else echo "C1 FAIL"; fi
```

Expected: `C1 PASS`.

- [ ] **Step 2: Criterion 2 — disk artifacts present**

```bash
python3 - <<'PY'
import json, os, sys
cache = json.load(open(f"{os.path.expanduser('~')}/.claude/review-cache/cr-eval-A-trial2.cache.json"))
keys = sorted([a[0] for a in cache['artifacts']])
print("artifact keys:", keys)
required = {'phase4/synthesis', 'meta/verification'}
missing = required - set(keys)
if missing:
    print(f"C2 FAIL — missing: {missing}")
    sys.exit(1)
print("C2 PASS")
PY
```

Expected: `C2 PASS`.

- [ ] **Step 3: Criterion 3 — coverage ≥ 7/10**

```bash
scripts/cr_eval_score.py --include-only="cr-eval-A-trial2" --no-judge 2>&1 | tail -3
mode_a_line=$(grep "^| A " docs/superpowers/reports/2026-05-04-cr-mode-comparison.md | head -1)
echo "$mode_a_line"
coverage=$(echo "$mode_a_line" | awk -F'|' '{gsub(/ /,"",$4); print $4}')
echo "coverage: $coverage (expect >= 7.0)"
python3 -c "import sys; sys.exit(0 if float('$coverage') >= 7.0 else 1)" && echo "C3 PASS" || echo "C3 FAIL"
```

Expected: `C3 PASS` with coverage ≥ 7.0.

- [ ] **Step 4: Criterion 4 — `compare_cro_vs_cr.sh` parity**

```bash
ln -sf /tmp/cr_eval/cr-eval-A-trial2/meta_verification.json /tmp/cro_meta_verification.cr-eval-A-trial2.json
ln -sf /tmp/cr_eval/cr-eval-D-trial3/meta_verification.json /tmp/cro_meta_verification.cr-eval-D-trial3.json
scripts/compare_cro_vs_cr.sh cr-eval-A-trial2 cr-eval-D-trial3
echo "exit=$?"
rm -f /tmp/cro_meta_verification.cr-eval-A-trial2.json /tmp/cro_meta_verification.cr-eval-D-trial3.json
```

Expected: `compare: parity OK (...)`, `exit=0`. If exit non-zero, C4 FAIL.

KNOWN ISSUE: mode A's `meta/verification.launch_mode` may be `"anthropic"` (CRO command file currently emits anthropic — see report Recommendation 6) even though the backing model is Ollama. `compare_cro_vs_cr.sh` expects the first arg's launch_mode to be `"ollama"`. If C4 fails for this specific reason, document it as a non-blocking parity-script-update needed (separate from the audit's primary success/fail) and treat the rest of the criteria as authoritative.

- [ ] **Step 5: Aggregate result**

```bash
echo ""
echo "=== Acceptance gate summary ==="
echo "C1 (workflow):  $(grep -c "Bash(mcp__review-context" /tmp/cr-eval-A-trial2-raw.txt) Bash(mcp__) errors"
echo "C2 (artifacts): both phase4/synthesis and meta/verification present? (see C2 step output)"
echo "C3 (coverage):  see C3 step output"
echo "C4 (parity):    see C4 step output"
```

If all four pass → Task 11 success branch.
If any fail → Task 11 failure branch.

---

## Task 11: Branch — success report or failure spec

This task has TWO mutually exclusive paths. Take the path matching the acceptance-gate outcome.

### Path A: All four criteria passed (success)

**Files:**
- Create: `docs/superpowers/reports/2026-05-05-cro-audit-result.md`
- Optional: `commands/code-review-ollama.md` (remove ⚠️ warning header from commit `e490a67`)

- [ ] **A.1: Write the success report**

Use the `Write` tool. Path: `docs/superpowers/reports/2026-05-05-cro-audit-result.md`. Full content:

```markdown
# CRO Audit Result — Mode A unblocked under qwen3.6:35b

**Date:** 2026-05-05
**Spec:** [`docs/superpowers/specs/2026-05-05-cro-vs-cr-audit-design.md`](../specs/2026-05-05-cro-vs-cr-audit-design.md)
**Plan:** [`docs/superpowers/plans/2026-05-05-cro-vs-cr-audit-plan.md`](../plans/2026-05-05-cro-vs-cr-audit-plan.md)
**Static-analysis memo:** [`docs/superpowers/notes/2026-05-05-cro-vs-cr-static-analysis.md`](../notes/2026-05-05-cro-vs-cr-static-analysis.md)
**Patches:** P1 (consolidate git-status+git-log), P2 (move preflight JSON-interpretation into preflight_cro.sh), P3 (insert tool-mode-discipline block).
**Confirmation trial:** `cr-eval-A-trial2` against `qwen3.6:35b-a3b-coding-bf16`.

## Result: ALL FOUR CRITERIA PASSED ✅

| Criterion | Result |
|-----------|--------|
| C1 — workflow completes (no `Bash(mcp__review-context`) | ✅ pass |
| C2 — `phase4/synthesis` + `meta/verification` on disk | ✅ pass |
| C3 — coverage ≥ 7/10 | ✅ pass |
| C4 — `compare_cro_vs_cr.sh` parity vs `cr-eval-D-trial3` | ✅ pass |

The audit succeeded. Mode A is unblocked for `qwen3.6:35b-a3b-coding-bf16` under the post-audit orchestrator.

## Trial summary

(Auto-fill from the actual trial — see `/tmp/cr_eval/cr-eval-A-trial2/trial_meta.json` for wall-clock and metadata.)

## Next steps

1. Optionally remove the `⚠️ Known incompatibility` warning header from `commands/code-review-ollama.md` (commit `e490a67`).
2. Update parent report (`docs/superpowers/reports/2026-05-04-cr-mode-comparison.md`) cross-reference to note Recommendation 1 closed.
3. Update mode A's row in any future test-pass tables.
4. Future work (parent report Recommendations 7-10) is independent.
```

- [ ] **A.2: Commit the success report**

```bash
git add docs/superpowers/reports/2026-05-05-cro-audit-result.md
git commit -m "$(cat <<'EOF'
report: cro audit success — mode A unblocked under qwen3.6:35b

The cr-mode-comparison report's Recommendation 1 is closed. The
qwen3.6:35b-a3b-coding-bf16 incompatibility with /code-review-ollama
identified on 2026-05-04 has been resolved by three targeted
patches (P1, P2, P3) shipped today.

Confirmation trial cr-eval-A-trial2 passed all 4 acceptance criteria:
- C1: no Bash(mcp__review-context) errors in transcript
- C2: phase4/synthesis + meta/verification persisted to disk
- C3: coverage >= 7/10 against the catalog
- C4: compare_cro_vs_cr.sh parity passes

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git rev-parse HEAD
```

- [ ] **A.3: Decide on warning-header removal**

The ⚠️ warning header in `commands/code-review-ollama.md` (commit `e490a67`) said qwen3.6 was incompatible. With the audit successful, the header is now stale. Two choices:

**Choice (a) — Remove the header.** Run:

```bash
# Use Edit tool to remove the warning block. Find the block starting with
# "> ⚠️ **Known incompatibility (2026-05-05):**" and ending with the last sentence
# of that paragraph. Replace with empty string (or just the SYNC + title lines
# without the warning between them).
```

Then commit:

```bash
git add commands/code-review-ollama.md
git commit -m "fix(code-review-ollama): remove qwen3.6 incompat warning — audit passed

Audit on 2026-05-05 (cr-eval-A-trial2) confirmed mode A is unblocked
for qwen3.6:35b-a3b-coding-bf16 after P1/P2/P3 patches landed. The
warning added in commit e490a67 is now stale.

See docs/superpowers/reports/2026-05-05-cro-audit-result.md for the
trial pass evidence.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
git rev-parse HEAD

# Re-deploy
rsync -av --include='code-review*.md' --include='editorial-review.md' --exclude='*' commands/ ~/.claude/commands/ 2>&1 | tail -2
```

**Choice (b) — Keep the header but reword to "fixed in <date> — see report".** Less risky for users running stale deployments.

Recommendation: choice (a) since this repo's deployment story is "rsync explicit." Stale warnings rot.

### Path B: Any criterion failed (audit halts)

**Files:**
- Create: `docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md` (where `NN` = today's day or next available date suffix)

- [ ] **B.1: Identify which criterion failed**

```bash
echo "Acceptance gate results:"
echo "C1: $(grep -c "Bash(mcp__review-context" /tmp/cr-eval-A-trial2-raw.txt) Bash(mcp__) errors (expect 0)"
echo "C2: see Task 9 Step 1"
echo "C3: see Task 10 Step 3"
echo "C4: see Task 10 Step 4"
```

- [ ] **B.2: Write follow-up brainstorm spec**

Use the `Write` tool. Path: `docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md` (substitute `NN` with today's date or next available).

Template content:

```markdown
# CRO Audit — Deeper Investigation (Follow-up to 2026-05-05)

**Date:** 2026-05-NN
**Status:** Brainstorming required — first audit pass incomplete
**Parent audit:** [`docs/superpowers/specs/2026-05-05-cro-vs-cr-audit-design.md`](2026-05-05-cro-vs-cr-audit-design.md)
**Failed trial:** `cr-eval-A-trial2` (transcript at `/tmp/cr-eval-A-trial2-raw.txt`)

## Why a follow-up

The first audit pass shipped P1/P2/P3 (commits <P1-sha>, <P2-sha>, <P3-sha>) and ran a single confirmation trial against qwen3.6:35b. The trial failed criterion <N> of the 4-criteria gate:

- C1 (workflow completes): <pass/fail> — <evidence>
- C2 (artifacts on disk): <pass/fail> — <evidence>
- C3 (coverage ≥ 7/10): <pass/fail> — <evidence>
- C4 (parity): <pass/fail> — <evidence>

## Failure transcript excerpt

(Paste the relevant 5-10 lines of `/tmp/cr-eval-A-trial2-raw.txt` showing the failure mode.)

## Hypothesis for next iteration

(Fill in based on what the failure reveals. Options:
- Approach 2 from original brainstorm: holistic CRO rewrite to mirror CR's prose style.
- Approach 3 from original brainstorm: strip-pipeline reframe.
- New hypothesis: <describe>.)

## Next steps

1. Re-run brainstorm flow (`superpowers:brainstorming`) with this spec as input.
2. Decide whether to revert P1/P2/P3 (if they introduced regressions) or build on them.
3. Plan a second confirmation trial.
```

- [ ] **B.3: Commit the follow-up spec**

```bash
git add docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md
git commit -m "spec: cro audit follow-up after first pass failed acceptance gate"
git rev-parse HEAD
```

- [ ] **B.4: Surface to user**

Print:
```
First audit pass complete. Confirmation trial failed criterion <N>.
Follow-up spec at docs/superpowers/specs/2026-05-NN-cro-audit-deeper.md.
Recommend: re-run brainstorm with the follow-up spec as input.
DO NOT auto-retry the same trial without a new hypothesis.
```

---

## Self-review checklist (run after writing all tasks)

- [x] **Spec coverage:** Every spec component is covered by a task.
  - P1 → Task 2
  - P2 → Tasks 3 (script) + 4 (CRO)
  - P3 → Task 5
  - Static analysis memo → Task 1
  - Deploy → Task 6
  - Layer 1 + 2 sanity → Task 7
  - Single trial → Task 8
  - Capture → Task 9
  - 4-criteria acceptance gate → Task 10
  - Pass/fail branching → Task 11

- [x] **Placeholder scan:** No "TBD"/"TODO"/"fill in later". The Path B template has `<P1-sha>` etc. that get filled at execution time — these are DELIBERATE substitution points in a template the operator fills out, not placeholder defects.

- [x] **Type/symbol consistency:** File paths consistent (`commands/code-review-ollama.md`, `scripts/preflight_cro.sh`, `/tmp/cr_eval/cr-eval-A-trial2/`). Patch IDs consistent (P1/P2/P3 across spec, plan, and commit messages).

- [x] **Bite-sized steps:** Most steps are 2-5 minute actions. The largest blocks are Task 4 Step 2 (writing the new 5-step Pre-flight section) and Task 11 Path A.1 (writing the success report); both produce single completed artifacts.

---

## Final notes

- **Single shot:** This audit runs ONE trial. If the trial fails, the plan halts at Task 11 Path B. Do NOT auto-retry without a new hypothesis (per spec error-handling policy).
- **No headless Claude:** Task 8 requires the operator to launch a fresh `ollama launch claude` session and paste the slash command interactively.
- **No cross-repo sync:** None of P1/P2/P3 touches `code-review/prompts/` (shared with `multi_agent_local_studio`). No studio-repo commit needed.
- **No new tests:** All harness scripts (`cr_eval_preflight.sh`, `cr_eval_score.py`, `verify_cro_run.sh`, `compare_cro_vs_cr.sh`) are reused as-is.
- **Recoverability:** Each patch is a single-purpose commit. `git revert <sha>` cleanly rolls back if a patch causes an unrelated regression.
