---
description: 5-phase implementer harness (Auggie hybrid variant). Phase 2.N implementer runs on local Ollama; Phase 1 verifier and orchestration run as named Auggie subagents. Per-unit Ollama failure falls back to a named ma-cr-implementer subagent.
---

# Code Review Implementer (Hybrid: Ollama + Auggie)

You are the orchestrator for `/code-review-implement-hybrid-augment`. Given a `parent_session_id` from a prior `/code-review*` run (any variant — the parent's model preference doesn't matter), you resume the persistent artifact store, run a 5-phase implementer harness, and apply the synthesis recommendations to the codebase. Phase 2.N implementer agents run on local Ollama (`qwen3.6:35b-a3b-coding-bf16` by default); Phase 1 verifier and orchestration stay on named Auggie subagents. On per-unit Ollama failure (after one retry with error feedback), the user is prompted to skip the unit, fall back to `ma-cr-implementer` for that one slot, or abort the run.

## The User's Request

$ARGUMENTS

---

## Phase 0: Pre-flight Checks (launch-process inline)

Phase 0 runs entirely in the orchestrator. No model calls. Each numbered step below must complete in order; abort on any failure unless an explicit user gate says otherwise.

1. **Parse arguments** from `$ARGUMENTS`. Extract:
   - `parent_session_id` (required, first positional arg)
   - `--auto` (optional flag): skip per-unit user approval gates after Phase 4 commits succeed
   - `--branch <name>` (optional): override default branch name for Phase 0 step 8
   - `--no-tests` (optional flag): skip Phase 3 entirely (each unit auto-passes test gating)
   - `--test-cmd "<cmd>"` (optional): override the detected test runner for Phase 3

   If `parent_session_id` is missing, abort with: `Usage: /code-review-implement-hybrid-augment <parent_session_id> [--auto] [--branch <name>] [--no-tests] [--test-cmd "<cmd>"]`.

2. **Verify Ollama setup**. Run `launchctl getenv OLLAMA_NUM_PARALLEL` via `launch-process`. If the value is empty or `1`, abort with: `OLLAMA_NUM_PARALLEL is not configured. Run: ~/.augment/scripts/setup_studio.sh — then retry.` Then run `ollama list 2>/dev/null | grep -q '^qwen3.6:35b-a3b-coding-bf16'` (or whichever value `CODE_REVIEW_LOCAL_MODEL` env points to). If the model is not pulled, abort with: `Model qwen3.6:35b-a3b-coding-bf16 not pulled. Run: ollama pull qwen3.6:35b-a3b-coding-bf16 — then retry.`

3. **Verify clean working tree**. Run `git status --porcelain` via `launch-process`. If output is non-empty, abort with: `Working tree is dirty. Run git status, stash or commit, then retry.`

4. **Verify parent session exists**. Call `review_resume_session` with `session_id: <parent_session_id>`. If the call errors, run `review_list_sessions`, print the available sessions to the user, and abort with: `Parent session <parent_session_id> not found. Available sessions listed above.`

5. **Read synthesis artifact**. Call `review_read_artifact` with `session_id: <parent_session_id>` and `artifact_keys: ["phase4/synthesis", "context/slim"]`. If `phase4/synthesis` is null/missing, abort with: `Parent session has no synthesis artifact. Was the review completed?`. The slim context is optional — if missing, proceed with empty slim context (sub-steps that reference it substitute the empty string).

6. **Detect test runner**. Run `~/.augment/scripts/detect_test_runner.sh "<workspace_root>"` via `launch-process`. Capture the output. If it returns `none` AND `--no-tests` flag is not set, print a warning and prompt the user:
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

7. **Acquire lockfile**. Compute the workspace hash via:
   ```
   echo "<workspace_root>" | sha256sum | head -c 16
   ```
   Lockfile path: `~/.cache/code-review-implement/<hash>.lock`. Create the parent directory if it doesn't exist (`mkdir -p`).

   - If the lockfile exists: read the recorded PID. If `kill -0 <pid>` succeeds, abort with: `Another implementer is running for this workspace (PID <pid>). Wait or kill it.`
   - If the recorded PID is no longer running, log a warning (`Stale lockfile from PID <pid> — removing.`) and remove it.
   - Create the lockfile and write the current bash PID (`$$`) into it.
   - Set up a shell trap to remove the lockfile on `EXIT`, `INT`, and `TERM`. Example: `trap 'rm -f ~/.cache/code-review-implement/<hash>.lock' EXIT INT TERM`.

8. **Branch hygiene**. Run `git branch --show-current` via `launch-process` to capture the current branch. Compute the suggested branch name: `code-review-implement/<parent_session_id>`. If `--branch <name>` was provided, use that name and skip the prompt. Otherwise prompt:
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

9. **Create implementer session_id**. Set the implementer session as `implement-<parent_session_id>`. Store run metadata to the blackboard:
   - `review_store_artifact` with `session_id: implement-<parent_session_id>`, `artifact_key: "metadata/parent_session"`, `artifact_value`: a JSON string `{"parent_session_id": "<parent>", "started_at": "<ISO timestamp>", "branch": "<branch>", "test_command": "<cmd>"}`.

User-facing message: `Pre-flight complete. Branch: <name>. Test command: <cmd|none>. Starting Phase 1 verification.`

---

## Phase 1: Verification Agent (single Auggie subagent invocation)

A single subagent invocation ground-truths the synthesis claims against the actual codebase and emits a Verified Implementation Plan. Use a general-purpose subagent — no specific persona is required for verification.

1. **Read the prompt template** via the `view` tool: `$HOME/.augment/code-review/prompts/implement-verifier.md`.

2. **Substitute variables** in the template:
   - `{{workspace_root}}` → the resolved workspace root from Phase 0
   - `{{parent_session_id}}` → from arguments
   - `{{synthesis_text}}` → the `phase4/synthesis` artifact content captured in Phase 0 step 5

3. **Spawn the verification agent**. Spawn one general-purpose subagent invocation with description `"Phase 1 verification"` and the assembled prompt as the agent's instructions. The agent's Return Contract is fixed by the `implement-verifier.md` template — a single JSON object, no preamble, no markdown fencing.

4. **Parse the returned JSON payload**. The verifier returns ONLY the JSON object. Parse it strictly. If parsing fails, retry the subagent invocation once. On second failure, abort with: `Phase 1 verification failed: verifier returned malformed JSON twice. Cannot proceed.`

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

For each `unit` in topologically-sorted `actionable_units`, run Phases 2.N → 3.N → 4.N → user gate in sequence. One unit at a time. Do not parallelize.

### Phase 2.N: Implementer Agent (Ollama with Auggie fallback)

1. **Build the prompt**: read `$HOME/.augment/code-review/prompts/implement-implementer.md` via the `view` tool. Substitute `{{workspace_root}}`, `{{unit_json}}` (the unit's JSON serialized), `{{slim_context}}` (from `context/slim` if available, else empty), and `{{existing_code}}`:
   - For `modify_file`: fetch the relevant region via `codebase-retrieval` with a query about the unit's path, scoped via `directory_path: <workspace_root>`.
   - For `create_file`: empty string.
   - For `delete_file`: skip the prompt assembly entirely — orchestrator runs `git rm <unit.path>` directly via `launch-process`, no agent needed.

2. **Write the prompt to a tmp file** via `launch-process`: `DIR=$(mktemp -d); echo "<assembled prompt>" > $DIR/unit_<N>.txt`.

3. **Spawn Ollama implementer**: `~/.augment/scripts/run_local_agent.sh "$DIR/unit_<N>.txt" "$DIR/unit_<N>.out" implementer 600`. The script handles `--think=false`, stdin redirect, and timeout. Capture exit code.

4. **On exit code 0**: parse the output file. For both `create_file` and `modify_file`, the format is identical — a single fenced code block containing the complete final file content. Extract content between the first ` ```<lang> ` and the matching ` ``` ` fence. Validate non-empty. Use the `save-file` tool to write the file at `<workspace_root>/<unit.path>` (save-file creates new files; for overwrites use `str-replace-editor` instead). The previous `<<EDIT>>`/`<<OLD>>`/`<<NEW>>` block format was retired in favor of full-file output — simpler parsing, no `apply_edit_blocks.sh` dependency.

   **Python syntax safety check** (only when `<unit.path>` ends in `.py`): after the write succeeds, run `python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "<workspace_root>/<unit.path>"` via `launch-process`. If exit code is non-zero (typically `IndentationError` or `SyntaxError`), treat this as a parse/apply failure and jump to step 5. The retry feedback prompt should include the captured stderr from the parse attempt. This catches a known qwen3.6-family quirk where the model occasionally emits +1 leading space on Python docstring lines (e.g., `def add(a, b):\n     """..."""\n    return ...`) — the file writes successfully but is invalid Python.

5. **On exit code 1, exit code 2, apply failure (empty content extracted, fence not found, or fence content is empty), or Python syntax-check failure**: this is a parse/apply failure. Retry once with feedback:
   - Build a feedback prompt: `"Your previous output for unit <unit.id> did not parse. Specifically: <error>. Re-emit the complete final file content in a single fenced ```<lang> ... ``` block."`
   - Run `run_local_agent.sh` again with the feedback prompt.
   - If the second attempt also fails, jump to step 6.

6. **On second failure**: enter the user gate. Print the failure reason. Options:
   - `[s]kip` — skip this unit, mark skipped, continue to next unit
   - `[f]allback` — fall back to a named `ma-cr-implementer` subagent for this unit only (proceeds to step 7)
   - `[a]bort` — stop the run

7. **Named-subagent fallback path**: spawn an `ma-cr-implementer` subagent invocation with description `"Implement <unit.id> (Auggie fallback)"`, and the same input prompt minus the local-agent prefix. The implementer subagent has `str-replace-editor`/`save-file`/`view`/`launch-process` tool access and operates directly on the workspace files. Capture diff via `git diff <unit.path>` (`launch-process`).

8. **Capture diff**: regardless of which path succeeded (Ollama or Auggie fallback), run `git diff <unit.path>` via `launch-process` to capture what changed. If the diff is empty after a "successful" agent call, treat as failure (jump back to step 5 if first attempt, step 6 if retry, step 6 if Auggie fallback also produced empty diff).

9. **Store the artifact**: `review_store_artifact` with key `phase2/unit_<N>_diff`, value JSON containing:
   ```json
   {
     "unit_id": "<unit.id>",
     "type": "<unit.type>",
     "path": "<unit.path>",
     "model_used": "qwen3.6:35b-a3b-coding-bf16" | "auggie (ma-cr-implementer fallback)",
     "operation": "save-file" | "str-replace-editor" | "git-rm",
     "before_sha": "<git rev-parse HEAD before phase 2>",
     "after_sha": null,
     "diff": "<captured>",
     "outcome": "applied"
   }
   ```

10. **Cleanup**: `rm -rf "$DIR"` via `launch-process` after artifact stored.

### Phase 3.N: Test Runner (launch-process, only if `test_command != "none"` and `--no-tests` is not set)

If `test_command == "none"` or `--no-tests` is set, skip Phase 3.N and proceed directly to Phase 4.N.

1. Run the captured `test_command` (e.g., `pytest -x`) via `launch-process`.
2. Capture exit code, wall-clock duration in milliseconds, and the last 1KB of stderr+stdout combined.
3. Build the artifact JSON:
   ```json
   {
     "unit_id": "<id>",
     "framework": "<pytest|jest|cargo|go|custom>",
     "command": "<full command>",
     "exit_code": <code>,
     "duration_ms": <ms>,
     "output_excerpt": "<excerpt>",
     "outcome": "<pass|fail>"
   }
   ```
4. Store as `phase3/unit_<N>_test_log` artifact via `review_store_artifact`.

5. **On test failure** (exit code non-zero):
   - Print: `Unit <N> (<unit.path>): tests FAILED.` followed by the `output_excerpt`.
   - User gate (skipped if `--auto`):
     - `[s]kip` — revert via `git checkout -- <files>`, mark the unit `skipped`, continue.
     - `[r]etry` — re-spawn the Phase 2.N agent with the failure attached as feedback: `Your previous edit caused this test failure: <log>. Please correct.` After the retry agent completes, re-run Phase 3.N once. If it fails again, drop back to this gate without the `[r]etry` option.
     - `[c]ontinue` — proceed to Phase 4.N commit despite failure (escape hatch — not recommended).
     - `[a]bort` — stop the run, jump to Final Summary.
   - In `--auto` mode, a Phase 3 failure auto-skips the unit (revert + mark skipped + continue).

6. **3-consecutive-failure guard**. Maintain an integer counter of consecutive units whose first Phase 3.N attempt failed. Increment on each first-attempt failure, reset to 0 on any successful Phase 3.N pass. If the counter reaches 3, auto-abort the entire run with: `Test infrastructure may be broken — 3 consecutive test failures across different units. Investigate before continuing.`

### Phase 4.N: Commit (launch-process, only if Phase 3.N passed or `--no-tests` is in effect)

1. **Stage only this unit's files**. Derive the file list from Phase 2's captured diff (the set of paths shown in `git diff`). Run `git add <file1> <file2> ...` listing them explicitly. NEVER use `git add -A` or `git add .`.

2. **Build the commit message**:
   - **Subject**: pick a conventional-commits type from the unit type:
     - `modify_file` → default `refactor`
     - `create_file` → default `feat`
     - `delete_file` → default `chore`
     The synthesis text may suggest a more specific type (e.g., `fix`, `test`, `docs`) — use it if clearly indicated, otherwise stick to the default.
     Scope is the file's parent directory name, falling back to the file's basename without extension if the file is at the workspace root.
     The subject body is the first 60 characters of `unit.synthesis_text`, trimmed to a clean word boundary.
     Example: `feat(models): create models.py with ActionType Enum`
   - **Body** (after a blank line): `Synthesis recommendation from review session <parent_session_id>. Unit <unit.id>. Advocated by <unit.advocated_by>.`

3. Run `git commit -m "<full message>"` via `launch-process`. Do NOT pass `--amend`. Do NOT pass `--no-verify`. Do NOT pass `-c commit.gpgsign=false`.

4. **On pre-commit hook failure**: treat this as a Phase 3.N failure. Jump back to the Phase 3.N user gate using the hook output as the failure reason. Increment the consecutive-failure counter (the hook is part of the test signal).

5. Capture the commit SHA via `git rev-parse HEAD` (`launch-process`). Store the `phase4/unit_<N>_commit_sha` artifact via `review_store_artifact` with payload:
   ```json
   {
     "unit_id": "<id>",
     "branch": "<branch>",
     "sha": "<full sha>",
     "message_subject": "<subject>",
     "files_committed": ["<path>", "..."],
     "committed_at": "<ISO timestamp>"
   }
   ```

6. **Stream a single-line progress marker to the user**. Immediately after the artifact is stored, print one line in this exact format (NO surrounding markdown, no code fence — plain text so it survives context compaction that drops the eventual Final Summary):

   ```
   [unit-<N>/<total>] committed <sha-short> <subject>
   ```

   This is the compaction-resilience guarantee: even if the run is auto-summarized before the Final Summary section executes, each unit's commit has already been surfaced to the user as a permanent line in the transcript. The Final Summary remains the authoritative end-of-run report; this is only a per-unit safety net.

### User approval gate (skip if `--auto`)

After Phase 4.N succeeds, prompt:
```
Unit <N> committed (<sha-short>). Continue to next unit? [y]es/[n]o/[a]bort:
```
- `y`: continue to the next unit.
- `n`: stop the run cleanly, jump to Final Summary.
- `a`: stop the run, jump to Final Summary (semantically the same here, but presented as an explicit abort path).

In `--auto` mode this gate is skipped entirely — Phase 4.N rolls directly into Phase 2.(N+1).

---

## Final Summary

After the per-unit loop ends — whether all units processed, the user halted, or an auto-abort fired:

1. **Compute totals**: `total` (count of `actionable_units`), `committed`, `skipped`, `failed`, `aborted`.

2. **Print summary** in this exact format:

```
Implementation run complete.

Branch: <branch>
Units: <total> actionable, <committed> committed, <skipped> skipped, <failed> failed

Committed:
  <id>  <sha-short>  <subject>
  ...

Skipped/Failed:
  <id>  <reason>
  ...

Next steps:
  Review:    git log --oneline main..HEAD
  Diff:      git diff main..HEAD
  Open PR:   gh pr create
  Discard:   git checkout main && git branch -D <branch>
```

3. **Save the implementer session**. Call `review_save_session` with `session_id: implement-<parent_session_id>`. This persists all phase artifacts (verified plan, per-unit diffs, per-unit test logs, per-unit commit SHAs, run metadata) to disk per the artifact persistence in review-context-mcp.

4. **Print the session_id printout** (uniform across all commands):

```
---
Session: implement-<parent_session_id>
Review context session: implement-<parent_session_id>
To resume or inspect:
  review_resume_session({ session_id: "implement-<parent_session_id>" })
```

The `Session: <session_id>` line is the machine-greppable canonical extract token — same format the four `/code-review*-augment` Final Summary banners use. Tooling that parses review output across the review-AND-implement family can use a single regex (`^Session: (\S+)`) for both.

5. **Release the lockfile**. The shell `EXIT` trap installed in Phase 0 step 7 handles this automatically. No explicit cleanup needed here.


---

## Rules

### Parallelism

- Phase 0: orchestrator inline (no subagents).
- Phase 1: 1 verification subagent invocation (Auggie general-purpose).
- Per unit: 1 Ollama implementer call via `launch-process` (with one retry; falls back to `ma-cr-implementer` subagent on second failure if user selects `[f]allback`) + orchestrator-driven test gate + commit.
- Final Summary: orchestrator inline.
- Total per run: 1 verifier subagent + N Ollama calls (N = actionable units) + optional fallback subagent calls — sequential.

### Agent taxonomy

- **Verification Agent** (Phase 1): general-purpose Auggie subagent. Tools: `view`, `codebase-retrieval`, `review_search_structured`. Returns Verified Implementation Plan JSON.
- **Implementer Agent** (Phase 2.N): local Ollama (`qwen3.6:35b-a3b-coding-bf16`) via `~/.augment/scripts/run_local_agent.sh`. Output is a fenced full-file block parsed by the orchestrator and applied via `save-file`/`str-replace-editor`.
- **Implementer Fallback** (Phase 2.N step 7): `ma-cr-implementer` named subagent. Tools: `view`, `codebase-retrieval`, `str-replace-editor`, `save-file`, `launch-process` (limited write). Invoked only when Ollama fails twice and the user selects `[f]allback`.
- **Test gate** (Phase 3.N) and **Commit** (Phase 4.N): orchestrator-inline (`launch-process` only) — no subagent calls.

### Failure policy

- Phase 1 verifier non-JSON: retry once → abort.
- Phase 2.N Ollama exit-code error or empty content: retry once with feedback → user gate (skip / Auggie fallback / abort).
- Phase 3.N test failure: user gate (skip / retry implementer / continue / abort); `--auto` mode auto-skip.
- Phase 4.N commit hook failure: same as Phase 3 failure (counts toward consecutive-failure guard).
- 3 consecutive Phase 3.N first-attempt failures: auto-abort the entire run.
- Lockfile present from a live PID: abort.
- Lockfile present from a dead PID: log warning, remove, proceed.

### Sub-agent rules

- The Phase 1 verifier and Phase 2.N Auggie-fallback implementer are full-context subagents. They have file-read access via `view` and (for the verifier) `codebase-retrieval`.
- The Auggie-fallback implementer subagent has full file-write access; the verifier subagent is read-only.
- The Ollama implementer has no file system access — the orchestrator owns the parse-and-apply step.
- Persona content is owned by the named subagent (`ma-cr-implementer`) for the fallback path — orchestrator never re-embeds persona text.

### Blackboard discipline

- All implementer-session artifacts go to `session_id: implement-<parent_session_id>`.
- Reading parent-session artifacts uses `session_id: <parent_session_id>` (no `implement-` prefix).
- Phase 0 step 4 calls `review_resume_session` on the parent. If you accidentally call it with the implementer session_id, the parent will not be loaded and Phase 0 step 5 will fail.
- The implementer session_id is NOT saved until Final Summary step 3 to limit MCP-server roundtrips. If the orchestrator crashes mid-run, the lockfile trap removes the lock but the implementer artifacts are lost in MCP memory. This is acceptable — the user can re-run with a fresh session_id.
