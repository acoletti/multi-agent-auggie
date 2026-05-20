---
description: 5-phase implementer harness (Auggie variant). Resumes a parent /code-review-augment session and applies the synthesis recommendations unit-by-unit with implementer + standards-validator gates.
---

# Code Review Implementer (Auggie variant)

You are the orchestrator for `/code-review-implement-augment`. Given a `parent_session_id` from a prior `/code-review-augment` run, you resume the persistent artifact store, run a 5-phase implementer harness, and apply the synthesis recommendations to the codebase. All review-agent calls in this command are named Auggie subagent invocations (`ma-cr-*`) — the Auggie variant. Local Ollama models are used in `/code-review-implement-hybrid-augment` and `/code-review-implement-local-augment` instead.

## The User's Request

$ARGUMENTS

---

## Phase 0: Pre-flight Checks (launch-process inline)

Internally remind yourself: this implementer applies committed code edits to the user's workspace; treat every step as load-bearing. Plan the per-unit loop carefully before starting Phase 1.

Phase 0 runs entirely in the orchestrator. No model calls. Each numbered step below must complete in order; abort on any failure unless an explicit user gate says otherwise.

1. **Parse arguments** from `$ARGUMENTS`. Extract:
   - `parent_session_id` (required, first positional arg)
   - `--auto` (optional flag): skip per-unit user approval gates after Phase 4 commits succeed
   - `--branch <name>` (optional): override default branch name for Phase 0 step 7
   - `--no-tests` (optional flag): skip Phase 3 entirely (each unit auto-passes test gating)
   - `--test-cmd "<cmd>"` (optional): override the detected test runner for Phase 3
   - `--no-validate` (optional flag): skip Phase 2.N.5 standards-validator gate entirely (escape hatch — not recommended)
   - `--validate-min-lines N` (optional, default 30): minimum diff size in LOC to trigger validation. Diffs below this threshold are skipped UNLESS they touch annex-language source files (.ts/.tsx/.sql/.rs/.toml/.json), which always validate
   - `--validate-docs` (optional flag): include .md / docs files in validation (default: skip)
   - `--worktree` (optional flag): run all implementer edits in an isolated `git worktree` at `<repo>/.worktrees/implement-<parent_session_id>` instead of the main checkout (§10.1 atomic-change blast-radius reduction per code-review synthesis 2026-05-16). The branch is still created via `git worktree add -b`; `AUGMENT_PROJECT_DIR` continues to point at the original repo so shepherd state stays shared. On successful run the worktree is LEFT IN PLACE for the user to inspect / open a PR from / merge; use `git worktree remove` manually when ready (or pair with `--worktree-cleanup`).
   - `--worktree-cleanup` (optional flag, no-op without `--worktree`): after a successful final summary, run `git worktree remove <path>` automatically. Default off (the worktree is the user's audit surface for the run; cleanup is opt-in to avoid losing context on abort).
   - `--abort` (optional flag, internal): if the orchestrator decides to abort mid-run for non-implementer reasons (e.g., the parent synthesis is malformed beyond recovery), it stores `meta/aborted=true` to the implement session via `review_store_artifact` so the session-shepherd's Stop hook skips the dirty-bit nag (§18 contract opt-out).

   If `parent_session_id` is missing, abort with: `Usage: /code-review-implement-augment <parent_session_id> [--auto] [--branch <name>] [--no-tests] [--test-cmd "<cmd>"] [--no-validate] [--validate-min-lines N] [--validate-docs] [--worktree] [--worktree-cleanup]`.

2. **Verify clean working tree**. Run `git status --porcelain` via `launch-process`. If output is non-empty, abort with: `Working tree is dirty. Run git status, stash or commit, then retry.`

3. **Verify parent session exists**. Call `review_resume_session` with `session_id: <parent_session_id>`. If the call errors, run `review_list_sessions`, print the available sessions to the user, and abort with: `Parent session <parent_session_id> not found. Available sessions listed above.`

4. **Read parent-session artifacts**. Call `review_read_artifact` with `session_id: <parent_session_id>` and the full expected key list per the §18 Session Persistence Contract:

   ```
   artifact_keys: [
     "phase4/handoff",
     "phase4/synthesis",
     "context/slim",
     "prepared_context_packages/planning",
     "prepared_context_packages/debate",
     "prepared_context_packages/synthesis"
   ]
   ```

   Process the returned `artifacts` map:

   - **`phase4/synthesis`** (the human contract): if null/missing, abort with `Parent session has no synthesis artifact. Was the review completed?`. This remains the source of truth for the free-text fallback path.
   - **`phase4/handoff`** (the §18.4 typed contract): if present, parse strictly. Validate `schema_version == "1.0"` and `code_changes` is an array. On parse/validation success, set `handoff_typed = <parsed object>` for Phase 1 to consume directly. On parse failure, log a one-line warning (`Note: phase4/handoff present but malformed (<reason>) — falling back to free-text §V parse.`) and set `handoff_typed = null`. If absent, set `handoff_typed = null` with a one-line note (`Note: phase4/handoff absent (legacy session or producer pre-§18) — Phase 1 verifier will parse free-text §V.`).
   - **`context/slim`**: optional — if missing, proceed with empty slim context (sub-steps that reference it substitute the empty string).
   - **`prepared_context_packages/planning|debate|synthesis`** (carried context tiers): if any are present, parse them (each is a JSON string) and hold for per-unit prompt assembly in Phase 2.N (preferred over `codebase-retrieval` re-retrieval). If all three are missing, emit a visible WARNING (not a soft note): `WARNING: parent session <id> has no prepared_context_packages tiers — the Phase 1 retrieval agent either pre-dates §18 or its Step 9.5 self-validation gate failed. Phase 2.N implementer will re-retrieve via codebase-retrieval per unit; context drift from the planning/debate/synthesis tiers is possible.` Continue — missing tiers are NOT a fatal error; the implementer's re-retrieval fallback still works. If only some tiers are missing, emit the same WARNING scoped to the absent keys.

   The implementer Phase 2.N prompt assembly (Phase 2.N step 1, `{{existing_code}}` substitution) prefers `prepared_context_packages.planning.sections` filtered to the unit's path over a fresh `codebase-retrieval` query. Re-retrieval remains the fallback when the tier is absent or doesn't cover the unit's path.

5. **Detect test runner**. Run `~/.augment/scripts/detect_test_runner.sh "<workspace_root>"` via `launch-process`. Capture the output. If it returns `none` AND `--no-tests` flag is not set, print a warning and prompt the user:
   ```
   No test runner detected. Options:
     [c]ontinue without tests (skip Phase 3 for all units)
     [t]est-cmd: provide a custom test command
     [a]bort
   ```
   - `[c]`: set internal `test_command = "none"`, treat as if `--no-tests` was provided.
   - `[t]`: prompt for the command, store as `test_command`.
   - `[a]`: abort.

   If `--no-tests` is set, force `test_command = "none"` regardless of detection. If `--test-cmd "<cmd>"` is set, use that and skip the prompt. Otherwise, use the detected command.

6. **Acquire lockfile**. Compute the workspace hash via:
   ```
   echo "<workspace_root>" | sha256sum | head -c 16
   ```
   Lockfile path: `~/.cache/code-review-implement-augment/<hash>.lock`. Create the parent directory if it doesn't exist (`mkdir -p`).

   - If the lockfile exists: read the recorded PID. If `kill -0 <pid>` succeeds, abort with: `Another implementer is running for this workspace (PID <pid>). Wait or kill it.`
   - If the recorded PID is no longer running, log a warning (`Stale lockfile from PID <pid> — removing.`) and remove it.
   - Create the lockfile and write the current bash PID (`$$`) into it.
   - Set up a shell trap to remove the lockfile on `EXIT`, `INT`, and `TERM`. Example: `trap 'rm -f ~/.cache/code-review-implement-augment/<hash>.lock' EXIT INT TERM`.

7. **Branch hygiene**. Run `git branch --show-current` via `launch-process` to capture the current branch. Compute the suggested branch name: `code-review-implement/<parent_session_id>`. If `--branch <name>` was provided, use that name and skip the prompt.

   **Without `--worktree`** (default): prompt:
   ```
   Current branch: <current>
   Recommended new branch: code-review-implement/<parent_session_id>
   Options:
     [c]reate this branch (default)
     [s]tay on current branch (commits to current)
     [n]ame — provide a custom branch name
   ```
   - `[c]`: run `git checkout -b code-review-implement/<parent_session_id>`. Use this as the run's branch.
   - `[n]`: prompt for the name, then run `git checkout -b <name>`.
   - `[s]`: stay on the current branch. If the current branch is `main` or `master`, require explicit retype confirmation: `Type 'yes-on-main' to commit on main:`. If the user types anything else, abort.

   Honor `--branch <name>`: create that branch via `git checkout -b <name>` without prompting. If on `main`/`master` while `--branch` is unset and the user picks `[s]tay`, apply the `yes-on-main` retype gate.

   **With `--worktree`**: skip the branch-checkout prompts. Compute `branch = <user-supplied --branch | code-review-implement/<parent_session_id>>` and `worktree_path = <workspace_root>/.worktrees/implement-<parent_session_id>`. The `[s]tay` option is unavailable in worktree mode — a worktree always creates its own branch. Add `.worktrees/` to `.gitignore` if not already present (one-line append, no commit). Proceed to step 7.5.

7.5. **Worktree setup (only if `--worktree` set)**:
   - Run `git worktree add -b <branch> <worktree_path> HEAD` via `launch-process`. This creates BOTH the new branch AND the isolated checkout at `<worktree_path>` pointing at the new branch. Pre-flight step 2 already guaranteed a clean working tree.
   - On failure (path already exists, branch already exists, disk full): abort with the exact `git worktree add` error. Do NOT attempt fallback to in-place checkout silently — the flag was explicit.
   - Export two values for all subsequent phases:
     - `IMPLEMENT_WORKTREE = <worktree_path>` — used as the `cwd` for all `launch-process`/`str-replace-editor`/`save-file`/`view` operations on workspace files from Phase 2.N onward.
     - `IMPLEMENT_WORKSPACE_ROOT = <worktree_path>` — substituted for `{{workspace_root}}` in all implementer / validator / verifier prompts.
   - **CRITICAL**: do NOT export `AUGMENT_PROJECT_DIR` to the worktree path. The session-shepherd hook reads its state.json from `$AUGMENT_PROJECT_DIR/.augment/.shepherd/state.json`; if `AUGMENT_PROJECT_DIR` flips to the worktree, the dirty-bit tracking fragments across two state files. Keep `AUGMENT_PROJECT_DIR` pointing at the original repo root for the entire run.
   - Log to user: `Worktree created at <worktree_path>. Branch: <branch>. All edits will land here until 'Final Summary' (use --worktree-cleanup to remove on success).`

8. **Create implementer session_id**. Set the implementer session as `implement-<parent_session_id>`. Store run metadata to the blackboard:
   - `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "metadata/parent_session"`, `artifact_value`: a JSON string `{"parent_session_id": "<parent>", "started_at": "<ISO timestamp>", "branch": "<branch>", "test_command": "<cmd>"}`.

User-facing message: `Pre-flight complete. Branch: <name>. Test command: <cmd|none>. Starting Phase 1 verification.`

---

## Phase 1: Verification Agent (single subagent invocation)

A single subagent invocation ground-truths the synthesis claims against the actual codebase and emits a Verified Implementation Plan. Use a general-purpose subagent — no specific persona is required for verification.

1. **Read the prompt template**. Use the `view` tool to load `$HOME/.augment/code-review/prompts/implement-verifier.md`.

2. **Substitute variables** in the template:
   - `{{workspace_root}}` → the resolved workspace root from Phase 0
   - `{{parent_session_id}}` → from arguments
   - `{{handoff_typed}}` → the parsed `phase4/handoff` object captured in Phase 0 step 4 (`handoff_typed`). If it is `null` (artifact absent or malformed), substitute the literal string `null` — the verifier's decision tree routes to the free-text fallback path on null.
   - `{{synthesis_text}}` → the `phase4/synthesis` artifact content captured in Phase 0 step 4. This is the fallback input used only when `handoff_typed` is null.

3. **Spawn the verification agent**. Spawn one general-purpose subagent invocation with description `"Phase 1 verification"` and the assembled prompt as the agent's instructions. The agent's Return Contract is fixed by the `implement-verifier.md` template — a single JSON object, no preamble, no markdown fencing.

4. **Parse the returned JSON payload**. The verifier returns ONLY the JSON object. Parse it strictly.
   - **First parse failure**: retry the subagent invocation once with the same prompt.
   - **Second parse failure**: per §17.3 "pivot, don't persist", DO NOT abort. Store the raw return text as `phase1/verification_raw_<attempt>` (artifact key, JSON stringify the raw text). Then prompt the user:
     ```
     Phase 1 verifier returned malformed JSON twice. Options:
       [s]kip verification — treat handoff_typed as the verified plan if non-null; otherwise abort
       [r]etry once more with explicit "return ONLY a JSON object" reminder prepended
       [a]bort the run
     ```
     - `[s]`: if `handoff_typed` is non-null, synthesize a minimal `Verified Implementation Plan` from it (`actionable_units` mirror `handoff_typed.code_changes` 1:1 with `verification_status: "unverifiable"` and a warning). If `handoff_typed` is null, abort.
     - `[r]`: re-spawn the verifier once more with a "return ONLY a JSON object — no preamble" prefix. On the rare third failure, abort with: `Phase 1 verification failed after three attempts. Aborting.`
     - `[a]`: abort.
   - In `--auto` mode, the second parse failure auto-picks `[s]` (skip-with-handoff if available, else abort).

   **Schema validation** (after a successful JSON parse): confirm the payload includes `actionable_units[]`, `skipped_items[]`, `contradicted_items[]`, and `consumed_from` ∈ {`"phase4/handoff"`, `"phase4/synthesis_fallback"`}. On schema mismatch, treat as a parse failure and follow the user gate above.

5. **Validate the payload**:
   - `actionable_units` must be an array (possibly empty).
   - `contradicted_items` must be an array.
   - If `contradicted_items` is non-empty: surface them loudly to the user. List each one with its `synthesis_text` and `verification_evidence`. Then prompt: `Synthesis contains <N> contradicted claims. Proceed with the verified subset (<K> actionable units) anyway? (y/n)`. If the user says `n`, abort.
   - If `actionable_units` is empty: print `No actionable units found. Nothing to implement. Exiting.` Exit gracefully — no commits — but DO save the implementer session via `review_save_session` first so the verification artifact persists.

6. **Store the verified plan**. Call `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "phase1/verified_plan"`, `artifact_value: <JSON.stringify(payload)>`, and `metadata: { phase: 1, agent_name: "verifier" }`.

7. **Topological sort**. Order `actionable_units` by their `depends_on` edges. The orchestrator walks them in this order in the per-unit loop. If a cycle is detected, abort with: `Verified plan contains a dependency cycle: <cycle>. The verifier produced an invalid DAG.`

User-facing message: `Phase 1 complete: <N> actionable units, <K> skipped, <C> contradicted. Starting per-unit implementation loop.`

---

## Per-unit loop (orchestrator-driven, sequential)

For each `unit` in topologically-sorted `actionable_units`, run Phases 2.N.0 → 2.N → 2.N.5 → 3.N → 4.N → user gate in sequence. One unit at a time. Do not parallelize.

### Phase 2.N.0: Stale Artifact Check (orchestrator, gated)

Before invoking the Phase 2.N implementer agent, the orchestrator re-verifies that the in-memory context tier matches what's on disk. This guards against drift introduced by:
- Files edited by a prior unit in this run that share a hot module with the current unit.
- Out-of-band edits the user made between units.
- Concurrent /code-review-implement-augment runs on a different branch landing changes that mutate shared modules (rare but possible).

**Gate.** Skip Phase 2.N.0 entirely if:
- Environment variable `SHEPHERD_STALE_CHECK=off` is set (escape hatch for runs where the user has manually accepted drift risk), OR
- The blackboard contains a `meta/phase_skip_acknowledged` sentinel artifact for this `unit.id` (per-unit opt-out the orchestrator can write when the user picks `[s]kip` in a prior gate but wants to retry without re-checking).

Otherwise execute the four steps below (default: `SHEPHERD_STALE_CHECK=on`).

**Steps:**

1. **Resume the parent session.** Call `review_resume_session({ session_id: "<parent_session_id>" })`. This re-binds the on-disk blackboard to the in-memory MCP daemon. Without this, step 2's `review_read_artifact` may operate on stale state. The session-shepherd `UserPromptSubmit` resume-hint contract assumes this call.

2. **Re-read the canonical artifacts.** Call `review_read_artifact` with keys `["phase4/handoff", "meta/manifest"]` (the manifest is optional — present only if a prior unit's Phase 4.N committed it). Capture the returned `code_changes[]` entry whose `id` matches the current `unit.id`. If the read returns `missing: ["phase4/handoff"]`, this is a hard failure — abort the unit with: `Phase 2.N.0 cannot verify unit <id> against parent session; parent handoff missing.` and route to the user gate as a Phase 2 failure.

3. **Targeted codebase-retrieval for the unit's paths.** Call `codebase-retrieval` with `directory_path: <unit.path's parent directory>` and an `information_request` describing the symbol or region named in `unit.synthesis_text`. Per-key, NOT whole-bundle (§4 Scope).

4. **Per-key mtime/hash diff against Phase 0 snapshot.** Compare the current file's mtime/hash against the snapshot captured in `prepared_context_packages.planning.sections` (Phase 0 step 4). Possible outcomes:
   - **No drift** (mtime ≤ Phase 0 snapshot AND content hash matches): proceed to Phase 2.N normally. Skip the refresh; the implementer prompt uses the existing `{{existing_code}}` substitution.
   - **Drift detected on this unit's path** (mtime or hash differs): log `Stale: <unit.path> drifted since Phase 0 snapshot — refreshing context tier.` and refresh ONLY the affected `meta/unit_state/<unit_id>` key via a fresh `codebase-retrieval`. Store the refreshed snapshot back to the blackboard. The implementer prompt then uses the refreshed content.
   - **Drift detected on OTHER paths** (a prior unit modified a shared module): log `Stale: <other-path> drifted (not this unit's path); cross-unit drift is the standards-validator's domain — proceeding.` Do NOT refresh; let Phase 2.N.5 surface the violation if relevant.

**Anti-doubling.** This check is the workflow-layer half of §18.5 enforcement. The hook-layer half (session-shepherd SubagentStop observer + UserPromptSubmit resume-required nudge) catches cross-session drift. The two layers have non-overlapping scopes per the anti-doubling rule — do NOT replicate per-key staleness logic into the shepherd hook.

### Phase 2.N: Implementer Agent (`ma-cr-implementer`)

1. **Build the prompt**. Use the `view` tool to load `$HOME/.augment/code-review/prompts/implement-implementer.md`. Substitute:
   - `{{workspace_root}}` → `IMPLEMENT_WORKSPACE_ROOT` if `--worktree` is set, otherwise the resolved repo workspace root. This is the directory the implementer's `str-replace-editor`/`save-file`/`launch-process` operate against.
   - `{{unit_json}}` → the unit's JSON serialized as a string
   - `{{slim_context}}` → the `context/slim` artifact content from Phase 0 step 4 (empty string if missing)
   - `{{existing_code}}` → **prefer the cross-boundary `prepared_context_packages.planning` tier** captured in Phase 0 step 4: if the planning tier covers `unit.path` (search its `sections[].path` field for an exact or prefix match), embed the matching section's rendered markdown verbatim. Re-retrieval fallback: if the planning tier is null OR does not cover `unit.path`, fall back to `codebase-retrieval` with a query about `unit.path` and the function/region named in `unit.synthesis_text`. For `create_file` and `delete_file`, set to empty string.

2. **Dispatch by unit type**:
   - `delete_file`: orchestrator runs `git rm <unit.path>` directly via `launch-process`. No subagent call. Skip ahead to Phase 3.N.
   - `create_file` or `modify_file`: spawn an `ma-cr-implementer` subagent invocation with description `"Implement <unit.id>: <unit.synthesis_text first 50 chars>"`, and the assembled prompt as the agent's instructions. The implementer subagent has full `str-replace-editor`/`save-file`/`view`/`launch-process` access — it operates directly on the workspace files. The implementer prompt template specifies full-file fenced content as the strict output, but the subagent is allowed to use `str-replace-editor`/`save-file` instead. Either path is acceptable.

3. **Capture diff**. After the agent completes:
   - Run `git diff <unit.path>` via `launch-process` and assign the output to `raw_diff`.
   - If `raw_diff` is empty: treat this as a Phase 2 failure (the agent didn't actually modify anything). `delete_file` units never reach this check — they are handled by `git rm` in step 2 and skip directly to Phase 3.N.
   - Verify that `raw_diff` begins with the prefix `diff --git `. If it does not, treat this as a Phase 2 failure with reason: `"Diff output is not a unified git diff ('diff --git' prefix absent). The agent may have described changes rather than applying them."` Record this as the `diff` field in the Phase 2 artifact so the failure is auditable.
   - Use `raw_diff` as the `diff` value in the Phase 2 artifact (step 4 below).

4. **Store the artifact**. Call `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "phase2/unit_<N>_diff"`, and `artifact_value` set to a JSON string with shape:
   ```json
   {
     "unit_id": "<id>",
     "type": "<create_file|modify_file|delete_file>",
     "path": "<path>",
     "model_used": "auggie-via-named-subagent",
     "operation": "<str-replace-editor|save-file|git-rm>",
     "before_sha": "<git rev-parse HEAD before the edit>",
     "after_sha": null,
     "diff": "<captured git diff output>",
     "outcome": "applied"
   }
   ```

5. **Failure handling**:
   - If the subagent invocation returns an error: retry once with the same prompt.
   - On second failure: enter the user gate.
   - User gate options:
     - `[s]kip` — revert this unit's changes via `git checkout -- <files>` (file list derived from the captured diff or the unit's path), mark the unit `skipped`, continue to the next unit.
     - `[r]etry` — re-spawn the agent with feedback prepended: `Your previous attempt failed: <error>. Please correct.`
     - `[a]bort` — stop the run, leave whatever has already been committed, jump to Final Summary.

### Phase 2.N.5: Standards-Validator Agent (`ma-cr-standards-validator`)

**Skip gate** (per Phase 0 flags):
- If `--no-validate` is set, skip this phase entirely with `skip_reason: "--no-validate"`.
- If the captured `unit_diff` size is below `--validate-min-lines` (default 30 LOC) AND the diff does NOT touch annex source files (.ts/.tsx/.sql/.rs/.toml/.json), skip with `skip_reason: "diff_below_threshold:<N>_lines"`.
- If the captured `unit_diff` touches ONLY `.md` or `/docs/` files AND `--validate-docs` is NOT set, skip with `skip_reason: "docs_only"`.
- The unit type is `delete_file` (deletions don't have a diff to validate — handled by §B.1 append-only check upstream in Phase 1), skip with `skip_reason: "delete_file"`.

**When skipping**: before proceeding to Phase 3.N: (a) call `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "phase2_5/unit_<N>_validator"`, and `artifact_value` set to a JSON string of `{"verdict":"SKIP","confidence":1.0,"violations":[],"warnings":[],"skip_reason":"<which condition matched>"}` (§18.2 mandatory — every unit including SKIP decisions must have a validator artifact); then (b) call `review_save_session` with `session_id: implement-<parent_session_id>` to persist the SKIP artifact to disk. Units that produce no commit (no-change cases) bypass Phase 4.N and never reach the Phase 4.N session-save step — this call is their only persistence checkpoint. Do NOT inflate `applied_units[]`.

Otherwise execute the 8 steps below.

1. **Read the prompt template**. Use the `view` tool to load `$HOME/.augment/code-review/prompts/implement-standards-validator.md`. This is the gold prompt — do NOT recreate it inline. The template owns the 18 standards-compliance sections + 5 annex languages, the JSON return contract (`PASS` / `PASS_WITH_WARNINGS` / `FAIL` / `SKIP`), and the tool budget (≤14 calls, ≤5 distinct tool types). The orchestrator's job is only to substitute variables and dispatch.

2. **Substitute variables** in the template:
   - `{{unit_id}}` → the current unit's `id` field
   - `{{unit_path}}` → the file path being modified
   - `{{unit_diff}}` → the captured Phase 2.N diff (NOT a re-computed one; reuse the artifact's `diff` field)
   - `{{unit_synthesis_text}}` → the unit's `synthesis_text` (the original rationale from the parent synthesis)
   - `{{slim_context}}` → the `context/slim` artifact content from Phase 0 step 4 (empty string if missing)
   - `{{workspace_root}}` → `IMPLEMENT_WORKSPACE_ROOT` if `--worktree` is set, otherwise the resolved repo workspace root

3. **Spawn the standards-validator agent**. Spawn one `ma-cr-standards-validator` subagent invocation with description `"Standards validation: <unit.id>"` and the assembled prompt as the agent's instructions. The agent has the exact tool budget per the template (orchestrator must NOT add or remove tools at dispatch time).

4. **Parse the returned JSON payload** strictly. The validator returns ONLY the JSON object — no preamble, no markdown fencing. Tolerated drift: if the response begins with ```` ```json```` and ends with ```` ``` ````, strip the fences and retry the parse.

5. **First parse failure**: retry the subagent invocation once with the same prompt.

6. **Second parse failure**: per §17.3 "pivot, don't persist", DO NOT abort. Store the raw return text as `phase2_5/unit_<N>_validator_raw_attempt_<K>` (artifact key). Synthesize a degraded verdict:
   ```json
   {
     "verdict": "PASS_WITH_WARNINGS",
     "confidence": 0.0,
     "violations": [],
     "warnings": ["Validator returned malformed JSON twice; manual review recommended for unit <id>."],
     "skip_reason": null
   }
   ```
   Continue to step 7 with this synthesized verdict. Log a one-line warning to the user: `Validator output malformed for unit <id> — synthesized PASS_WITH_WARNINGS verdict for audit continuity.`

7. **Store the validator artifact** (mandatory, before any verdict branching — §18.2). Call `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "phase2_5/unit_<N>_validator"`, `artifact_value: <JSON.stringify(payload)>`, and `metadata: { phase: 2.5, agent_name: "standards-validator", unit_id: "<id>", verdict: "<PASS|PASS_WITH_WARNINGS|FAIL|SKIP>" }`. This call must execute before step 8's verdict branch — do not defer, conditionalize, or skip it. If `review_store_artifact` itself fails, log a warning and continue (do not abort the verdict branch).

8. **Apply the verdict to the per-unit user gate**:
   - **`PASS`**: continue to Phase 3.N as normal. No user prompt.
   - **`PASS_WITH_WARNINGS`**: print the warnings inline (numbered list, prefixed `[warning <i>]`). Continue to Phase 3.N. Do NOT block — warnings are informational. Warnings are recorded in the per-unit user-gate summary for the Final Summary report.
   - **`SKIP`** (e.g., empty unit diff, content not Python+annex covered): record `skip_reason` from the validator. Continue to Phase 3.N. Do NOT block; SKIP is the validator's way of saying "out of scope".
   - **`FAIL`**: this is the production gate. Format the violations as a numbered list with `§<section>`, `severity`, `evidence`, `remediation`. Prompt the user:
     ```
     Validator FAIL on unit <id> (<N> violations). Options:
       [r]etry the implementer with violations as feedback (one retry per unit)
       [s]kip this unit (rollback edits, mark skipped, continue)
       [o]verride and continue (records FAIL into the unit log; not recommended)
       [a]bort the run
     ```
     - `[r]`: re-spawn Phase 2.N with the violation list prepended to the implementer prompt as `### Feedback from prior attempt — address these violations:`. Then re-run Phase 2.N.5 once. If the second attempt also FAILs, the gate re-prompts WITHOUT the `[r]` option (single retry budget).
     - `[s]`: revert via `git checkout -- <files>`, mark unit `skipped_validator_fail`, continue.
     - `[o]`: record FAIL in the artifact's `validator_override: true` field, continue to Phase 3.N. The Final Summary will surface this as an audit item.
     - `[a]`: abort the run, skip to Final Summary.
   - In `--auto` mode: FAIL → auto-`[s]kip`. Warnings → continue. SKIP → continue.

   After applying the verdict, append the audit fields `{ "user_choice": "<choice>", "retry_count": <int> }` to the stored artifact via a follow-up `review_store_artifact` call (same key — overwrites). This is post-hoc audit metadata; the §18.2 mandatory persistence has already happened in step 7.

### Phase 3.N: Test Gate (orchestrator inline)

1. **Skip condition**: if `test_command` is `none`, set unit's `test_status = skipped`, jump to Phase 4.N.
2. **Run the test command** via `launch-process`. Honor any test-runner-specific stdin/output requirements.
3. **Outcome**:
   - **All tests pass**: set `test_status = pass`, jump to Phase 4.N.
   - **Tests fail**: enter the user gate.
   - User gate options:
     - `[r]etry` — re-spawn Phase 2.N implementer with the test failure output prepended as feedback. Then re-run Phase 3.N. (Single retry budget; if it fails again, the gate re-prompts WITHOUT `[r]`.)
     - `[s]kip` — revert this unit's changes via `git checkout -- <files>`, mark `skipped_test_fail`, continue.
     - `[o]verride` — keep the changes, set `test_status = fail_override`, continue to Phase 4.N. Final Summary surfaces this.
     - `[a]bort`.
   - In `--auto` mode: test failure → auto-`[s]kip`.

### Phase 4.N: Commit (orchestrator inline)

1. **Skip condition**: if the unit was skipped (Phase 2.N or 3.N decision), do NOT commit. Continue to the next unit.
2. **Compose commit message**:
   ```
   <unit.synthesis_text first 70 chars>

   Origin: parent_session=<parent_session_id> unit=<unit.id>
   Plan: code-review-implement-augment Phase 1 verifier
   Implementer: ma-cr-implementer (Auggie)
   ```
3. **Stage and commit**:
   - `git add -A`
   - `git commit -m "<message>"` via `launch-process` (`<message>` passed via stdin or a tmpfile if multiline).
4. **Capture `after_sha`**: `git rev-parse HEAD`. Update the Phase 2 artifact's `after_sha` field via `review_store_artifact` (overwrite the same artifact key).
5. **Persist session to disk** (§18.2 mid-run persistence guarantee). Call `review_save_session` with `session_id: implement-<parent_session_id>`. This checkpoints all in-memory artifacts accumulated so far — the verified plan, all per-unit validator results, and this unit's commit SHA — to disk. Without this call, if the orchestrator session ends before the Final Summary (crash, context-limit compaction, user interrupt), all those artifacts are lost. The Final Summary step also saves, but this per-unit save is the durability checkpoint.
6. **Per-unit user gate** (unless `--auto` is set):
   - Print the unit summary: `Unit <N>/<total> committed: <commit_sha>. Validator: <verdict>. Tests: <test_status>. Continue?`
   - User options:
     - `[y]es` (default) — proceed to next unit.
     - `[n]o` — pause; ask whether to abort or skip the current unit (revert and continue).

### Phase 5: Final Summary

After all units complete (or the user aborts):

1. **Aggregate**:
   - Total units: `<N>`
   - Applied: `<count>`
   - Skipped (with reason breakdown: implementer-fail, validator-fail, test-fail, manual-skip)
   - Validator overrides: `<count>` (audit flag for review)
   - Test overrides: `<count>`
   - Commits made: `<count>` (with SHA list)
   - Branch: `<name>`
2. **Format report**:
   ```
   # /code-review-implement-augment summary

   Parent session: <parent_session_id>
   Implementer session: implement-<parent_session_id>
   Branch: <name>
   Units: <applied>/<total> applied (<skipped> skipped)
   Validator: <pass>/<warned>/<skipped>/<failed>/<overridden>
   Tests: <pass>/<skipped>/<failed>/<overridden>

   ## Applied units
   - <unit_id>: <synthesis_text first 70 chars> — commit <sha>
   ...

   ## Skipped units
   - <unit_id>: <reason>

   ## Audit flags (if any)
   - Validator overrides on units: <ids>
   - Test overrides on units: <ids>

   ## Next steps
   - Review the diff: `git log --oneline <branch>`
   - Push: `git push origin <branch>`
   - Open a PR
   ```
3. **Store the summary** as `phase5/summary` (a JSON object with the same fields as the report).
4. **Save the implementer session**: `review_save_session({ session_id: "implement-<parent_session_id>" })`.
5. **Print** the formatted report to the user.
6. **Worktree cleanup (only if `--worktree` set)**: After printing the Final Summary, decide what to do with the worktree:
   - If `--worktree-cleanup` was passed AND the run reached the Final Summary (i.e., not aborted mid-way): run `git worktree remove <worktree_path>` via `launch-process`. On success log `Worktree removed: <worktree_path>`. On failure (uncommitted changes in the worktree, file lock, etc.), do NOT retry — log `Worktree cleanup failed: <error>. Run 'git worktree remove --force <path>' manually if you want to discard the work.` and continue. The branch is left intact on success or failure.
   - Otherwise (default, or run was aborted): leave the worktree in place. Print one extra line at the end of Final Summary:
     ```
     Worktree: <worktree_path>
       Inspect: cd <worktree_path> && git log --oneline
       Open PR: cd <worktree_path> && gh pr create
       Remove when done: git worktree remove <worktree_path>
     ```
7. **Lockfile cleanup**: rely on the `trap` set in Phase 0 step 6 to remove the lockfile on `EXIT` (orchestrator's normal exit). Do NOT remove the lockfile inline here — the trap is the single source of truth for cleanup ordering. (Defensive removal here would race with the trap on signal-driven exits.)


---

## Rules

### Parallelism

- Phase 0: orchestrator inline (no subagents).
- Phase 1: 1 verification subagent invocation.
- Per unit: 1 implementer subagent (`ma-cr-implementer`) + 1 standards-validator subagent (`ma-cr-standards-validator`, unless skipped by Phase 0 flags) + orchestrator-driven test gate + commit.
- Phase 5: orchestrator inline.
- Total per run: 1 verifier + 2 × N (implementer + validator) per unit (N = actionable units) — sequential.

### Agent taxonomy

- **Verification Agent** (Phase 1): general-purpose subagent. Tools: `view`, `codebase-retrieval`, `review_search_structured`. Returns Verified Implementation Plan JSON.
- **Implementer Agent** (Phase 2.N): `ma-cr-implementer`. Tools: `view`, `codebase-retrieval`, `str-replace-editor`, `save-file`, `launch-process` (limited write). One per unit. Persona-owned by the named subagent — no persona text in orchestrator-side prompts.
- **Standards-Validator Agent** (Phase 2.N.5): `ma-cr-standards-validator`. Tools: `view`, `codebase-retrieval`, `review_search`, `code-inference-query` (standards corpus semantic search fallback). ≤14 calls, ≤5 distinct tool types. Read-only — never writes to disk. Returns one JSON verdict.
- **Test gate** (Phase 3.N) and **Commit** (Phase 4.N) are orchestrator-inline (`launch-process` only) — no subagent calls.

### Failure policy

- Phase 1 verifier non-JSON: retry once → if 2nd fails, surface user gate (skip/retry/abort) per §17.3 "pivot, don't persist". In `--auto` mode the gate auto-picks skip-with-handoff if available, else abort.
- Phase 1 verifier reports `contradicted_items`: user must approve to proceed with the verified subset.
- Phase 2.N implementer error: retry once → if 2nd fails, surface user gate (skip/retry/abort).
- Phase 2.N empty diff: gate as Phase 2 failure (skip/retry/abort).
- Phase 2.N.5 validator non-JSON: retry once → if 2nd fails, synthesize PASS_WITH_WARNINGS verdict per §17.3 with `Validator returned malformed JSON twice; manual review recommended for unit <id>` warning. Continue to Phase 3.N. Log to user.
- Phase 2.N.5 FAIL: user gate per §17.2 (single-retry budget, default escalation [r]/[s]/[o]/[a]); `--auto` mode auto-skip.
- Phase 3.N test failure: user gate (single-retry budget) — [r]etry implementer / [s]kip / [o]verride / [a]bort; `--auto` mode auto-skip.
- Phase 4.N commit failure (no changes staged, hook rejection): record error, mark unit failed, user gate.
- Lockfile present from a live PID: abort.
- Lockfile present from a dead PID: log warning, remove, proceed.

### Sub-agent rules

- The Phase 1 verifier and Phase 2.N implementer and Phase 2.N.5 validator are full-context subagents. They have file-read access via `view` and (for the verifier and validator) `codebase-retrieval`.
- The implementer subagent has full file-write access; the validator subagent has only read access.
- The implementer is told (via the prompt template) it MAY use `str-replace-editor`/`save-file`/`view` instead of returning a full-file fenced block, but the orchestrator must still capture the resulting `git diff` for the artifact.
- The validator MUST be read-only — never give it `str-replace-editor` / `save-file` / `launch-process` (writes).
- Persona content is owned by the named subagent — orchestrator never re-embeds persona text.

### Blackboard discipline

- All implementer-session artifacts go to `session_id: implement-<parent_session_id>`.
- Reading parent-session artifacts uses `session_id: <parent_session_id>` (no `implement-` prefix).
- Phase 0 step 3 calls `review_resume_session` on the parent. If you accidentally call it with the implementer session_id, the parent will not be loaded and Phase 0 step 4 will fail.
- The implementer session is persisted twice per unit: (a) Phase 2.N.5 step 7 stores the validator verdict and step 8 overwrites it with the user choice; (b) Phase 4.N step 5 calls `review_save_session` after each commit. SKIP-gated units (Phase 2.N.5 skip path) also persist their SKIP artifact + save session inline before bypassing Phase 4.N. This gives at-least-once durability per unit so a mid-run crash never loses validator history. The Final Summary step is a final flush, not the only save.
- The PHASE 2 artifact for each unit is created in 2.N step 4, updated in 4.N step 4 (commit SHA). Other artifacts are written-once.
- **Canonical artifact key format (§18.2)**: `phase2_5/unit_<N>_validator` where `<N>` is the unit's numeric step index (e.g., `phase2_5/unit_1_validator`, `phase2_5/unit_3_validator`). Every usage of this key in the orchestrator — SKIP inline storage, validator agent storage, commit-message trailers, Final Summary inventory — MUST use this exact format. Do not vary casing, separators, or field order.

### Implementation gate

The orchestrator HOLDS the gate. Sub-agents (implementer, validator, verifier) have their own gates per their prompt templates and tool budgets.

- Phase 4.N commits create new branch history. They are NOT pushed automatically.
- The user is the final gate. After Phase 5 the user runs `git push origin <branch>` and opens the PR.
- If the orchestrator detects the user said "stop", "abort", or "cancel" at any user gate, treat it as `[a]bort` and skip to Final Summary.

### Output

- Phase 0 messages (pre-flight summary): visible.
- Phase 1 verifier summary (units found, skipped, contradicted): visible.
- Per-unit status (Phase 2/3/4): visible (one-line per unit + commit SHA).
- Phase 2 implementer raw diffs: visible only on failure or on explicit user request.
- Phase 5 Final Summary: visible (the deliverable).
- Validator full violation lists: visible on FAIL only.
