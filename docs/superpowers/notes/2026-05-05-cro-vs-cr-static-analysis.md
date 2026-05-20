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
7. Line 48: orchestrator says *"Pre-flight OK. Let me read the target file and check the requested session."* — this is **off-script improvisation** (not in CRO prose).
8. Line 52: orchestrator emits `Bash(mcp__review-context__review_resume_session <<< '{"session_id": "cr-eval-A-trial1"}' 2>&1 || true)` — the failure. qwen3.6 falls back to Bash semantics for an MCP tool call.

## Hypothesis

qwen3.6:35b-a3b-coding-bf16 enters CRO Phase 1 already biased toward Bash-mode after the dense preliminary sequence (preflight + git status + git log + pwd = 4 Bash() invocations within ~10 lines of orchestrator output). When it improvises an off-script "check the requested session" step before dispatching the retrieval agent, it falls back to its most recent successful tool pattern (Bash) and wraps the MCP call.

The improvisation itself is the deeper trigger: CRO doesn't explicitly tell the orchestrator NOT to call review-context tools; the retrieval-agent template at Step 1 has the session-check logic, but the orchestrator may anticipate the work and try to do it inline.

## Patch hypothesis (P1/P2/P3)

**P1 — Reduce Bash() invocation density.** Combine `git status` + `git log` into one chained Bash call. This trims qwen3.6's recent-action window from 4 Bash calls to 3, weakening the "everything is bash" prior.

**P2 — Move preflight JSON-interpretation into the script.** The current 8-step prose tells the orchestrator to parse the JSON, extract fields, store them, etc. — that prose itself is shell-flavored cognitive load. Moving it into `preflight_cro.sh` (which emits a single "Pre-flight OK ..." line) reduces orchestrator-side shell-mode reinforcement.

**P3 — Forbid orchestrator improvisation explicitly.** Insert a `### Tool-mode discipline (REQUIRED — read before Step 4)` block that explicitly forbids orchestrator-side MCP calls between preflight and retrieval-agent dispatch, calling out the qwen3.6 failure mode by name. This addresses the deeper trigger.

## Static counts

All counts reproducible from the repo root.

**Pre-Phase-1 prose extraction** (used for line-count comparison):

```bash
awk '/^## Pre-flight|^## Phase 1/{flag=1} flag && /^### Retrieval Agent/{flag=0} flag' commands/code-review-ollama.md | wc -l
awk '/^## Phase 1/{flag=1} flag && /^### Retrieval Agent/{flag=0} flag' commands/code-review.md | wc -l
```

- CRO pre-Phase-1 section: **61 lines** (Pre-flight + Phase 1 Pre-Spawn through "### Retrieval Agent")
- CR pre-Phase-1 section: **25 lines** (Phase 1 Pre-Spawn only — no preflight)
- Delta: **+36 lines** of prose in CRO that CR doesn't have, dominated by the 8-step preflight section. The shell-flavored portion (steps with `bash`/`curl`/`echo` references) is the Bash-priming hypothesis surface.

**Bash-invocation-hint count** (counts numbered steps that mention shell verbs):

```bash
grep -cE "^[0-9]+\..*(\`bash|\`git|\`curl|\`rm|\`echo)|^\s*\`\`\`bash" commands/code-review-ollama.md  # → 4
grep -cE "^[0-9]+\..*(\`bash|\`git|\`curl|\`rm|\`echo)|^\s*\`\`\`bash" commands/code-review.md  # → 1
```

This is broader than `grep -c "Bash("` — it captures prose hints (markdown-fenced `git status`, etc.) that prime an LLM-orchestrator toward shell-mode interpretation, not just literal `Bash(...)` invocations.

**Transcript line refs** (cited in the timeline section above):

```bash
grep -nE "Skill\(|preflight_cro|git status|git log|pwd|review_resume_session|Let me read" /tmp/cr-eval-A-trial1-raw.txt
```

Lines 22, 27, 31, 37, 43, 48, 52 in the transcript correspond to the timeline numbered steps 1, 3, 5a, 5b, 5c, 7, 8 above.

## Test predicate

The fix succeeds if the next mode A trial under qwen3.6:35b reaches Phase 4 with `phase4/synthesis` + `meta/verification` artifacts on disk and no `Bash(mcp__review-context__...)` lines in the transcript.
