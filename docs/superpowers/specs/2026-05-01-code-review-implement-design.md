# Design Spec: `/code-review-implement{,-hybrid,-local}` — Implementer Agent Family

**Date**: 2026-05-01
**Status**: Approved (pending implementation)
**Scope**: Three new slash commands that take a `session_id` from a prior `/code-review-*` run and apply the synthesis recommendations to code, with per-unit verification, testing, and commits.
**Depends on**:
- `/code-review`, `/code-review-hybrid`, `/code-review-local` (2026-04-29 orchestrator refactor)
- review-context-mcp artifact persistence (commit `41c3970`, 2026-05-01)
- Phase Broker pattern (2026-04-22)
- Phase 1 Retrieval Agent (2026-04-21)

---

## Problem

The three review commands produce a Phase 4 synthesis report — a prioritized roadmap of code changes — but stop at "May I proceed with implementing the proposed changes?" There is no defined path from the synthesis to actual code edits. Users either:

1. Manually copy-paste the synthesis into a follow-up Claude prompt and let general-purpose Claude make changes (loses the structured roadmap, loses verification, loses per-unit tracking).
2. Implement by hand, which defeats the purpose of an automated review.
3. Skip implementation entirely, which means the review's value decays.

Three structural gaps prevent a clean handoff:

1. **Synthesis claims aren't ground-truthed against code.** The synthesis may say "build_normalized_path takes `dict`" — true or false? An implementer that trusts the synthesis blindly will fail when claims are stale, partial, or hallucinated.
2. **No per-change-unit isolation.** A 10-step refactor where step 7 fails should leave steps 1-6 cleanly committed and let the user decide what to do about 7. There's no harness that guarantees this.
3. **No model-aware dispatch.** Reviews can run on Claude (cloud), local Ollama, or hybrid. Implementation should respect the same boundaries — but currently has no surface that reflects the choice.

---

## Solution

Add three new slash commands — `/code-review-implement`, `/code-review-implement-hybrid`, `/code-review-implement-local` — that mirror the model-dispatch pattern of the three review commands. Each takes a `session_id` from a prior review of the corresponding variant, resumes the persistent artifact store, runs a multi-phase implementation harness, and commits per-unit on test pass.

The harness has five phases (one of which loops):

```
Phase 0 — Pre-flight (Bash, no model)
Phase 1 — Verification Agent (Claude + MCP, single call)
Per-unit loop:
  Phase 2.N — Implementer Agent (model varies per variant)
  Phase 3.N — Test Runner (Bash, no model)
  Phase 4.N — Commit (Bash, no model)
  User approval gate (skipped if --auto)
Final summary with implementer session_id
```

Phase 1 produces a **Verified Implementation Plan** artifact — the synthesis filtered through ground-truth checks against actual code. Only items classified `verified` or `partial` proceed to Phase 2. `contradicted` items are surfaced loudly. `unverifiable` items are skipped.

Phase 2 is sequential (one unit at a time), respecting the verified DAG's dependencies. Per-unit user approval is the default; `--auto` opts into autonomous mode.

The full architecture mirrors the existing `/code-review-*` harness pattern — broker-pattern artifact store, durable session_ids, MCP-heavy Phase 1, Augment-anchored verification.

---

## Architecture

### High-level

```
INVOCATION: /code-review-implement[-{hybrid,local}] <parent_session_id> [--auto] [--branch <name>]

Phase 0 — Pre-flight (Bash inline)
  ├─ Verify clean working tree (refuse if dirty)
  ├─ Verify lockfile (refuse if another implementer is active in this workspace)
  ├─ review_resume_session(parent_session_id) — load synthesis artifact
  ├─ Detect test runner (pytest/jest/cargo/go) — store as artifact
  ├─ Branch hygiene prompt (recommend new branch by default)
  ├─ Create implementer session_id: `implement-<parent_session_id>` (prefixed so artifacts don't collide with the parent review session; allows chaining via `parent_session_id` metadata)
  └─ Acquire lockfile (~/.cache/code-review-implement/<workspace_hash>.lock with current PID)

Phase 1 — Verification Agent (Claude + MCP, single Agent call)
  ├─ Read synthesis from parent session via review_read_artifact
  ├─ For each synthesis item: classify as verified | partial | contradicted | unverifiable
  ├─ For verified+partial code-change items: build dependency DAG
  └─ Output: phase1/verified_plan artifact (the implementable subset + DAG)

Per-unit loop (orchestrator-driven, sequential):
  for unit_N in verified_plan.actionable_units (DAG topological order):
    Phase 2.N — Implementer Agent (model varies)
      ├─ Build prompt: change spec + slim context + verified items
      ├─ Spawn implementer (Claude Agent OR run_local_agent.sh)
      ├─ For Ollama: parse output (full file content OR <<EDIT>> blocks)
      ├─ Apply: Write (create) or Edit (modify) or git rm (delete)
      └─ Output: phase2/unit_<N>_diff artifact

    Phase 3.N — Test Runner (Bash)
      ├─ Run detected test command
      ├─ Capture exit code + output
      └─ Output: phase3/unit_<N>_test_log artifact

    Phase 4.N — Commit (Bash, only if Phase 3 passed)
      ├─ Stage just this unit's files (no git add -A)
      ├─ git commit with descriptive message
      └─ Output: phase4/unit_<N>_commit_sha artifact

    User approval gate (skip if --auto):
      ├─ On success: "Continue to next unit?" (yes/no/abort)
      ├─ On test failure: "skip / retry / continue / abort"
      └─ On Phase 2 failure: "skip / fall back to Claude / abort" (hybrid+local)

Final summary
  ├─ Print branch name + per-unit commit SHAs
  ├─ Print skipped/failed units with reasons
  ├─ Print review-context session_id printout (uniform across all commands)
  └─ Suggest next steps: review diff, open PR, or discard branch
```

### Per-variant dispatch (only Phase 2.N differs)

| Variant | Phase 2.N model | Phase 2.N failure handling |
|---|---|---|
| `/code-review-implement` | Claude `Agent` (`subagent_type: "general-purpose"`) with Edit/Write/Read/Bash tool access. Agent directly modifies files in its session. Returns a brief "what I did" summary. | Retry once on Agent error. Then user gate: skip / retry / abort. |
| `/code-review-implement-hybrid` | Ollama via `run_local_agent.sh` with the implementer prompt template. Returns text matching the unit-type output format. Orchestrator parses + applies via Write/Edit. | Retry once with error feedback. Then user gate: skip / fallback to Claude / abort. (Claude fallback consistent with hybrid review semantics.) |
| `/code-review-implement-local` | Same mechanics as hybrid. | Same retry. Then user gate: skip / fallback to Claude / abort. **The "fallback to Claude" option breaks the all-local guarantee** — orchestrator surfaces this explicitly: `"Falling back to Claude breaks the all-local guarantee. Confirm? (y/n)"` |

Phases 0/1/3/4 are **identical across all three variants**. Phase 1 is always Claude (MCP requirement). Phases 0/3/4 are Bash, no model.

---

## Phase 1 — Verification Agent (detailed spec)

A single Claude `Agent` with `subagent_type: "general-purpose"` and full MCP access. Same shape as the `/code-review` Phase 1 retrieval agent.

### Inputs

- `session_id` (parent review session)
- Workspace root
- Synthesis text (read from parent session via `review_read_artifact`)

### Procedure

For each item in the synthesis, classify into one of four buckets:

**1. Concrete code-change items** (Section V "Code Changes Required" + Section IV "Implementation Roadmap" of the synthesis):

- `create_file`: confirm path doesn't exist (`Bash: test -f <path>`); confirm parent directory exists or is creatable.
- `modify_file`: confirm path exists; query Augment for the relevant region; confirm the synthesis's described state matches actual code.
- `delete_file`: confirm path exists.

**2. Code claims** (Section II Consensus Findings, Section III Disagreements, Section VIII Agent Highlights):

- Numeric claims (`main() is ~550 LOC`): query Augment, count actual lines. Mark `partial` within ±20%, `contradicted` if off by more.
- Existence claims (`argparse re-imported at line ~3323`): grep with `-n`, confirm.
- Absence claims (`acoustid missing from requirements.txt`): `cat requirements.txt | grep -c acoustid`.

**3. Subjective/architectural claims** (Section I executive summary, Section VII risk rankings, Section IX open questions): mark `unverifiable`. These don't drive action.

**4. Test requirements** (Section VI): convert to discrete change-units (e.g., "Add unit tests for ActionType enum" becomes a `create_file` or `modify_file` unit targeting `tests/test_models.py`).

### Tools (preference order)

1. `mcp__codebase-retrieval__codebase-retrieval` (Augment) — primary, scoped with `directory_path`
2. `mcp__review-context__review_search` — for sessions where relevant files are already indexed
3. Direct `Read` — only for short files (`requirements.txt`, `.gitignore`)
4. `Bash` — `test -f`, `wc -l`, `grep -n`, `ls` for filesystem checks

### Output: `phase1/verified_plan` artifact

```json
{
  "session_id": "music-library-full-review-2026-04-30",
  "verified_at": "2026-05-01T...",
  "actionable_units": [
    {
      "id": "unit-1",
      "type": "create_file",
      "path": "pyproject.toml",
      "synthesis_text": "Create. Define project metadata + pinned deps...",
      "advocated_by": "researcher",
      "verification_status": "verified",
      "verification_evidence": "test -f pyproject.toml → not found; parent dir exists",
      "depends_on": [],
      "risk_level": "low"
    },
    {
      "id": "unit-7",
      "type": "modify_file",
      "path": "music_library/orchestrator.py",
      "synthesis_text": "execute_sync refactored to submit() + future.result(timeout=30)",
      "advocated_by": "implementer",
      "verification_status": "verified",
      "verification_evidence": "grepped existing music_library_manager.py:430 — confirmed ThreadPoolExecutor without future.result()",
      "depends_on": ["unit-2", "unit-4", "unit-5", "unit-6"],
      "risk_level": "high"
    }
  ],
  "skipped_items": [
    {
      "synthesis_text": "main() is ~550 LOC",
      "verification_status": "partial",
      "verification_evidence": "actual count is 478 LOC — directionally correct"
    },
    {
      "synthesis_text": "Significant complexity requiring careful sequencing",
      "verification_status": "unverifiable",
      "reason": "subjective characterization — not directly actionable"
    }
  ],
  "contradicted_items": [],
  "warnings": []
}
```

`actionable_units` is the ordered DAG that Phase 2 walks. `skipped_items` are reported but not acted on. `contradicted_items` are surfaced loudly — the synthesis got something wrong.

---

## Phase 2 — Implementation (per unit, detailed spec)

### Unit type → execution path

| Unit type | Mechanics |
|---|---|
| `create_file` (e.g., `pyproject.toml`, `models.py`) | Implementer agent generates full file content. Orchestrator applies via `Write` tool. |
| `modify_file` (e.g., refactor `execute_sync`) | Implementer agent generates `<<EDIT>>...<<OLD>>...<<NEW>>...<<END>>` find/replace blocks. Orchestrator applies via `Edit` tool. |
| `delete_file` | No agent needed. Orchestrator runs `git rm <path>` directly — Phase 1 verified the file exists. |

### Prompt template for Ollama implementer (`run_local_agent.sh` payload)

```
[sub-agent guard]
[local-agent prompt prefix]

# Implementer Agent

You are an implementation engineer. Your task is to produce code changes
matching a verified synthesis recommendation. Do not invent additional
changes. Do not restructure code beyond the unit description.

## Task

Apply this single change-unit:

[VERIFIED UNIT JSON: id, type, path, synthesis_text, advocated_by, depends_on]

## Existing Code (modify_file only)

[content of the target file fetched via Augment, scoped to relevant region]

## Slim Context

[applicable coding standards + brief architecture summary]

## Output Format

For create_file: respond with ONLY the file content, in a single ```language code fence.

For modify_file: respond with one or more <<EDIT>> blocks:

  <<EDIT>>
  <<OLD>>
  [exact existing code to find]
  <<NEW>>
  [replacement code]
  <<END>>

Each <<OLD>> must match existing content character-for-character including
indentation. Do not include any prose, explanation, or preamble. Just the
file content or edit blocks.
```

The strict find/replace format mirrors Claude Code's `Edit` tool semantics. If a `<<OLD>>` block doesn't match, the orchestrator detects on apply and retries with error feedback: `"Block N didn't match. Actual file content at the location: ... Re-emit with corrected <<OLD>>."`

### Phase 2.N output artifact (`phase2/unit_<N>_diff`)

```json
{
  "unit_id": "unit-2",
  "type": "create_file",
  "path": "music_library/models.py",
  "model_used": "qwen3.6:27b-coding-nvfp4",
  "operation": "Write",
  "before_sha": null,
  "after_sha": "abc123...",
  "diff": "...",
  "outcome": "applied",
  "applied_at": "2026-05-01T01:23:45Z"
}
```

For `modify_file`: stores edit blocks + a unified diff for human review.

### Failure handling within Phase 2.N

- **1st failure** (malformed output, `<<OLD>>` mismatch, write error): retry with error-feedback prompt
- **2nd failure**: user gate. Options vary per variant:
  - `/code-review-implement`: skip / retry / abort
  - `/code-review-implement-hybrid`: skip / fallback to Claude / abort
  - `/code-review-implement-local`: skip / fallback to Claude (with explicit "breaks all-local" confirmation) / abort

Falling back to Claude is mechanical: the orchestrator spawns a Claude `Agent` with the same input prompt and receives the same artifact format.

---

## Phase 3 — Test Runner (detailed spec)

After Phase 2.N applies a diff, Phase 3.N validates via the existing test suite.

### Test framework detection (Phase 0 sub-step, cached for the run)

| Framework | Detection signal |
|---|---|
| pytest | `pytest.ini` / `pyproject.toml` `[tool.pytest.ini_options]` / `tests/` directory |
| jest | `package.json` with `jest` field or jest config |
| cargo | `Cargo.toml` |
| go test | `go.mod` |
| mocha | `package.json` with `mocha` script |

If none detected: Phase 0 surfaces a warning. User options: provide `--test-cmd "<command>"` or run `--no-tests` (skips Phase 3 entirely; each unit auto-passes).

### Test commands (default; overridable via env `CODE_REVIEW_IMPLEMENT_TEST_CMD`)

- pytest → `pytest -x` (stop on first failure for speed)
- jest → `npx jest --bail`
- cargo → `cargo test --no-fail-fast`
- go → `go test ./...`

### Phase 3.N output artifact (`phase3/unit_<N>_test_log`)

```json
{
  "unit_id": "unit-2",
  "framework": "pytest",
  "command": "pytest -x",
  "exit_code": 0,
  "duration_ms": 12345,
  "test_counts": { "passed": 49, "failed": 0, "skipped": 0 },
  "output_excerpt": "<first 1KB + last 1KB>",
  "outcome": "pass"
}
```

### Phase 3.N failure UX

```
Unit 2 (create music_library/models.py): tests FAILED
  test_action_type_enum_values FAILED — AttributeError: ...
  3/49 tests failing

Options:
  [s]kip — revert this unit, mark skipped, continue to unit 3
  [r]etry — re-run Phase 2 with the failure as feedback
  [c]ontinue — commit despite failure (escape hatch, not recommended)
  [a]bort — stop the run, leave tree as-is

Choice (s/r/c/a):
```

The retry path re-spawns the same implementer agent with the test failure attached as feedback (`"Your previous edit caused this test failure: ... Please correct."`). One retry; if it fails again, drop back to the gate without the retry option.

---

## Phase 4 — Commit (detailed spec)

Only runs if Phase 3.N passes (or `--no-tests` mode is active).

### Process

1. Stage only the files this unit touched (`git add <files>` from Phase 2's diff). **Never `git add -A`.**
2. Build commit message:
   - Subject: `<conventional-type>(<scope>): <synthesis_text first 60 chars>`
   - Body: blank line, then `Synthesis recommendation from review session <session_id>. Unit <id>. Advocated by <agent>.`
3. `git commit -m "..."` (no `--amend`, no `--no-verify`).
4. Capture SHA, store as `phase4/unit_<N>_commit_sha` artifact.

### Commit artifact (`phase4/unit_<N>_commit_sha`)

```json
{
  "unit_id": "unit-2",
  "branch": "code-review-implement/music-library-full-review-2026-04-30",
  "sha": "abc123def456...",
  "message_subject": "feat(models): create models.py with ActionType Enum",
  "files_committed": ["music_library/models.py"],
  "committed_at": "..."
}
```

### Branch hygiene (Phase 0 sub-step)

```
Current branch: develop
Recommended: create new branch for this implementation.

Suggested name: code-review-implement/music-library-full-review-2026-04-30

Options:
  [c]reate this branch (default)
  [s]tay on current branch (will commit to current)
  [n]ame — provide your own branch name

Choice (c/s/n) [c]:
```

The branch enables `git diff main..code-review-implement/...` for review and `git branch -D` for cheap rollback.

### Final summary (after the per-unit loop)

```
Implementation run complete.

Branch: code-review-implement/music-library-full-review-2026-04-30
Units: 10 actionable, 7 committed, 2 skipped (test failure), 1 aborted

Committed:
  unit-1  abc123  feat(deps): create pyproject.toml with pinned acoustid
  unit-2  def456  feat(models): create models.py with ActionType Enum
  ... (5 more)

Skipped:
  unit-7  test failure (cli regression in test_argparse_subcommands)
  unit-9  user skipped — wanted to manually inspect first

Next steps:
  Review:    git log --oneline main..HEAD
  Diff:      git diff main..HEAD
  Open PR:   gh pr create
  Discard:   git checkout main && git branch -D <branch>

---
Review context session: implement-music-library-full-review-2026-04-30
To resume or inspect:
  mcp__review-context__review_resume_session({ session_id: "implement-music-library-full-review-2026-04-30" })
```

---

## Safety Constraints (hardcoded, not user-overridable)

The implementer commands carry blast-radius risk. These rules are baked into Phase 0 and the orchestrator markdown:

- **No force-push, ever.** No `git push --force`, no `git push --force-with-lease`. The implementer never pushes; user does that manually.
- **No commit hook bypass.** No `--no-verify`, no `-c commit.gpgsign=false`. Pre-commit hook failures are treated as Phase 4 failures and surfaced.
- **No `git add -A` or `git add .`.** Only the specific files this unit touched, derived from the Phase 2.N diff.
- **No edits outside workspace.** Refuse to act on any path outside `workspace_root`. Phase 1 rejects synthesis items with paths that escape.
- **No deletions outside synthesis.** Phase 1 rejects `delete_file` units for files not explicitly named.
- **No `rm -rf`.** Use `git rm <path>` so deletions are tracked. Multi-file deletes happen one `git rm` per file.
- **No re-entrancy.** Phase 0 detects existing implementer process via lockfile (`~/.cache/code-review-implement/<workspace_hash>.lock`) containing the running PID. Refuses to start a second one. The orchestrator removes the lockfile on normal exit, abort, or Ctrl-C (via shell trap). If the lockfile is stale (the recorded PID is no longer running), Phase 0 logs a warning and removes it before proceeding.
- **No commits on `main`/`master` by default.** Phase 0's branch prompt strongly recommends a feature branch when on these. User must explicitly type `[s]tay` to override.

---

## Error Handling Matrix

| Error | Handler |
|---|---|
| Pre-flight: dirty working tree | Refuse to start. Print `git status`, ask user to stash/commit. |
| Pre-flight: parent session not found | Print available sessions via `review_list_sessions`, exit cleanly. |
| Pre-flight: no test runner detected | Warn, ask user for `--test-cmd` or `--no-tests`. |
| Pre-flight: lockfile present | Refuse. Print PID, ask user to kill or wait. |
| Phase 1: 0 actionable units | "Nothing to implement." Exit 0, no commits. |
| Phase 1: contradicted items | List them, ask user whether to proceed with verified subset. |
| Phase 1: agent timeout/error | Retry once; on second failure, abort the run (no Phase 2 work happens). |
| Phase 2: malformed agent output | Retry with error feedback (1×); on failure, user gate. |
| Phase 2: file write fails (disk, permission) | Surface OS error, ask user. No automatic retry. |
| Phase 3: tests fail | User gate (skip/retry/continue/abort). |
| Phase 3: test runner exits non-zero from infra error | Surface to user, ask whether to retry the test command or skip Phase 3 for this unit. |
| Phase 4: pre-commit hook fails | Treat as Phase 3 fail. User gate. |
| Phase 4: 3 consecutive test failures across different units | Auto-abort with "Test infrastructure may be broken." |
| User Ctrl-C mid-run | Honor signal. Already-committed units stay. Print summary. |
| Workspace symlinked / path escapes workspace_root | Refuse all unit operations. |

---

## File Structure

### Common (lives in both source repos for self-contained installs)

```
~/.claude/code-review/prompts/
├── phase1-retrieval-agent.md           (existing, unchanged)
├── phase-broker.md                      (existing, unchanged)
├── implement-verifier.md                NEW — Phase 1 verifier prompt template
└── implement-implementer.md             NEW — Phase 2 implementer prompt template

~/.claude/scripts/
├── run_local_agent.sh                   (existing, unchanged)
├── condense_excerpts.sh                 (existing, unchanged)
├── setup_studio.sh                      (existing, unchanged)
├── apply_edit_blocks.sh                 NEW — parses <<EDIT>> blocks, applies via Edit semantics
└── detect_test_runner.sh                NEW — detects pytest/jest/cargo/go, emits command

~/.claude/commands/
├── code-review.md                       (existing, unchanged)
├── code-review-hybrid.md                (existing, unchanged)
├── code-review-local.md                 (existing, unchanged)
├── code-review-implement.md             NEW — Claude variant
├── code-review-implement-hybrid.md      NEW — Ollama+Claude
└── code-review-implement-local.md       NEW — Ollama-only (in studio repo)
```

### Per-source-repo additions

**`multi_agent/`:**
- `commands/code-review-implement.md` — Claude variant orchestrator
- `commands/code-review-implement-hybrid.md` — Hybrid variant orchestrator
- `code-review/prompts/implement-verifier.md` — Phase 1 verifier template
- `code-review/prompts/implement-implementer.md` — Phase 2 implementer template

**`multi_agent_local_studio/`:**
- `commands/code-review-implement-local.md` — Local-Ollama variant orchestrator
- `code-review/prompts/implement-verifier.md` — same content (mirror)
- `code-review/prompts/implement-implementer.md` — same content (mirror)
- `scripts/apply_edit_blocks.sh` — bash utility for `<<EDIT>>` block parsing
- `scripts/detect_test_runner.sh` — bash utility for test framework detection

The orchestrator markdown is heavily templated and structurally similar to the existing review commands. Per-variant differences are minimal (Phase 2.N model dispatch + failure-handling labels). Most of the file is shared boilerplate for Phases 0/1/3/4.

---

## Decision Log

Decisions made during brainstorming, with the alternatives that were rejected.

### D1. Scope of one invocation

**Chosen: Per-unit approval default, `--auto` flag for autonomous mode.**

**Rejected:**
- Single approval at start, full autonomy by default — too risky for refactors that include file deletions
- Cherry-pick mode (`--step <N>`) — useful as a future v2 evolution, but not v1
- Always interactive, no autonomous mode — too much friction for confident users

### D2. Architecture pattern

**Chosen: Multi-phase harness mirroring `/code-review`** — Phase 1 verification → per-unit loop (Phase 2/3/4) → final summary.

**Rejected:**
- Single Claude/Ollama agent doing everything sequentially — no isolation, hard to recover from partial failures
- Two-phase (planning + execution) without verification — loses the ground-truth check that's the whole point

### D3. Verification scope

**Chosen: Full claim audit** — verify every concrete code claim that affects implementation, plus dependency DAG, plus pre-existence of files involved.

**Rejected:**
- Code-claims-only — doesn't catch invented dependencies or wrong file paths
- Trust the synthesis — the music_library run already produced unverified claims worth catching
- Two-tier with `--strict` flag — over-flexible; one strong default is better

### D4. Phase 2 execution

**Chosen: Sequential, one unit at a time, respecting DAG dependencies.**

**Rejected:**
- DAG-aware parallel — per-unit user approval gates fight with parallel execution; refactor work has implicit ordering
- Single agent processes all units in one call — loses isolation, hurts rollback granularity

### D5. Phase 3 test handling

**Chosen: Run existing tests after each unit, stop on failure, surface user gate.**

**Rejected:**
- Run tests once at the end — loses per-unit attribution of failures
- Auto-rollback on failure — takes user agency away
- TDD discipline (write failing test first) — doesn't fit refactor work where existing tests are the contract

### D6. Phase 4 commit strategy

**Chosen: Auto-commit per unit on test pass.** One commit per change-unit, descriptive message, branch-scoped.

**Rejected:**
- Stage only, batch commit at end — loses per-unit rollback
- No commits, leave staged — too much friction
- User-flag-controlled — premature optionality

### D7. Per-variant model dispatch

**Chosen:**
- `/code-review-implement`: Phase 2 = Claude `Agent`
- `/code-review-implement-hybrid`: Phase 2 = Ollama with Claude fallback (consistent with hybrid review)
- `/code-review-implement-local`: Phase 2 = Ollama with explicit Claude-fallback gate (breaks all-local but available)

**Rationale:** Phase 1 (verification) requires MCP access → always Claude. Phases 3/4 are mechanical Bash → no model. Phase 2 is the only model-variable phase, and it inherits the model preference of the parent review.

### D8. Output format for Ollama implementer

**Chosen:**
- `create_file`: full file content in a single markdown code fence
- `modify_file`: `<<EDIT>>...<<OLD>>...<<NEW>>...<<END>>` find/replace blocks (mirrors `Edit` tool semantics)
- `delete_file`: no agent — orchestrator runs `git rm` directly

**Rejected:**
- Unified diff format — fragile parsing, models produce malformed diffs
- Full new file content for `modify_file` — risks unintended changes; surgical edits are safer

### D9. Branch hygiene

**Chosen: Recommend new branch by default** (`code-review-implement/<session_id>`), let user override via `[s]tay` or `[n]ame` options.

**Rationale:** Branch boundary is the cheapest rollback unit. `git branch -D` discards an entire bad implementation in one command.

---

## Non-Goals

- **No automatic PR creation.** Implementer commits to a branch; user runs `gh pr create` themselves.
- **No automatic merging or pushing.** All git operations are local. User decides when to push or merge.
- **No multi-repo support.** Implementer operates on a single workspace. Cross-repo refactors are out of scope.
- **No code reformatting beyond what's in the synthesis.** The implementer doesn't run `black`/`prettier`/`gofmt` unless the synthesis explicitly requests it.
- **No test generation beyond what's in the synthesis.** If the synthesis says "add unit tests for X," that's a normal change-unit. The implementer doesn't invent tests on its own.
- **No self-modification of the implementer commands.** Out of scope; the user maintains those.
- **No retry beyond 1×.** The implementer fails fast and surfaces decisions to the user. Doesn't try harder than necessary.

---

## References

- `multi_agent/docs/superpowers/specs/2026-04-29-multi-agent-orchestrator-refactor-design.md` — orchestrator refactor producing the three review commands
- `multi_agent/docs/superpowers/specs/2026-04-22-phase-broker-design.md` — Phase Broker architecture inherited here
- `multi_agent/docs/superpowers/specs/2026-04-21-code-review-local-design.md` — original local-Ollama design
- `review-context-mcp/src/context-manager.ts` — artifact store + persistent saveSession (commit `41c3970`)
- `~/.claude/code-review/prompts/phase1-retrieval-agent.md` — Phase 1 retrieval pattern that the verifier mirrors
- `~/.claude/scripts/run_local_agent.sh` — Ollama invocation primitive (with `--think=false` and `</dev/null` fixes)
