---
description: 4-phase prompt-to-code workflow (Auggie variant). Context bundle → 3 brainstorm subagents → user checkpoint → paired implementer/validator loop per unit.
---

You are the orchestrator for a 4-phase prompt-to-code workflow. Execute the following process on the user's implementation request. Do not skip phases. Do not ask clarifying questions before Phase 1 — begin immediately. Phase 3 is the explicit user checkpoint where you DO ask.

## The Implementation Request

$ARGUMENTS

---

## Phase 0: Pre-flight

Phase 0 runs in the orchestrator. No subagent calls.

### Steps

0. **Parse branch flags** from the implementation request (everything else is the free-text implementation request — strip recognized flags from it before Phase 1 uses it):
   - `--branch <name>` (optional): create and use branch `<name>` in step 1.5 without prompting.
   - `--stay` (optional flag): stay on the current branch without prompting. If the current branch is `main` or `master`, this REQUIRES `--yes-on-main` as well; otherwise abort with: `Refusing --stay on <branch> without --yes-on-main.`
   - `--yes-on-main` (optional flag): non-interactive equivalent of the 'yes-on-main' retype confirmation. Only meaningful with `--stay`.

   `--branch` and `--stay` are mutually exclusive — if both appear, abort with: `--branch and --stay are mutually exclusive.` These flags exist for non-interactive runs, where step 1.5's prompt would stall the session; interactive runs can ignore them and use the prompt.

1. **Verify clean working tree.** Run `git status --porcelain` via `launch-process`. If output is non-empty, abort with: `Working tree is dirty. Run git status, stash or commit, then retry.`

1.5. **Branch hygiene.** Run `git branch --show-current` via `launch-process` to capture the current branch. Derive a suggested branch name from the request: `feature/<slug>`, where `<slug>` is 2-5 lowercase hyphenated words from the feature description (e.g. `feature/sqlite-note-index`).

   Non-interactive resolution first (no prompt is shown when any of these apply):
   - `--branch <name>` given → run `git checkout -b <name>` via `launch-process`; done.
   - `--stay` given (with `--yes-on-main` if on `main`/`master`) → stay; done.
   - The request text itself names a branch explicitly → treat as `--branch`.

   Otherwise, surface the choice as a direct question to the user (do not use a structured question tool — ask in plain text, matching this file's Phase 3 convention):
   ```
   Current branch: <current>
   Recommended new branch: feature/<slug>
   Options:
     [c]reate this branch (default)
     [s]tay on current branch (commits to current)
     [n]ame — provide a custom branch name
   ```
   - `[c]`: run `git checkout -b feature/<slug>` via `launch-process`. Use this as the run's branch.
   - `[n]`: ask for the name, then run `git checkout -b <name>` via `launch-process`.
   - `[s]`: stay on the current branch. If the current branch is `main` or `master`, require explicit retype confirmation: `Type 'yes-on-main' to commit on main:`. Anything else aborts.

   Skip this step entirely when the repository has no commits yet (`git rev-parse HEAD` fails via `launch-process`) — branch creation is meaningless on an unborn HEAD; note it and continue.

2. **Acquire lockfile (re-entrancy guard).** Compute the workspace hash via `launch-process`:
   ```
   echo "<workspace_root>" | shasum -a 256 | head -c 16
   ```
   Lockfile path: `~/.cache/code-review-implement/<hash>.lock`. Create the parent directory if needed (`mkdir -p`, via `launch-process`).
   - If the lockfile exists: read the recorded PID. If `kill -0 <pid>` succeeds, abort with: `Another implementer is running for this workspace (PID <pid>). Wait or kill it.`
   - If the PID is no longer running, log `Stale lockfile from PID <pid> — removing.` and remove it.
   - Create the lockfile and write the current process's PID into it.
   - This harness does not keep a shell trap alive across separate `launch-process` calls — each call is a fresh subshell, so a trap registered here would not fire when the workflow later exits. Do not describe or rely on one. The lockfile MUST be removed explicitly instead: Phase 4's Setup already writes its own PID to this same path (for the `failure-tracker.py` self-skip) and its Teardown already removes it, so that existing step also covers this lockfile's cleanup — no separate teardown needs to be added.

   Using the same lock path as `/code-review-implement-augment` is intentional — both workflows guard against concurrent runs on the same workspace.

### Status Update
After Phase 0 completes, inform the user:
> Pre-flight complete. Starting context bundle.

---

## Phase 1: Context Bundle

### Steps

1. Read the user's request. If they provide file paths, use the `view` tool to read those files for additional context.
1.5. **Load prior research (best-effort)**: Call `review_find_research` with a query derived from the implementation request (key nouns + technology terms). If results are returned, store them as the `prior_research` context tier — a **SEPARATE named field**, NOT merged into `prepared_context_packages.*`. Surface this prior research to the Researcher subagent and brainstorm subagents in Phase 2 as supplementary background labeled "Prior Research from /research runs". If the tool returns "No research entries matched." or is unavailable or errors, continue silently — this step must never block Phase 1.
2. Retrieve in-repo precedent: call `codebase-retrieval` with a query derived from the request to find similar patterns, related modules, and existing conventions in this codebase.
3. Build a reusable board bundle: call `review_prepare_board_context` with `phase_context_target_tokens` sized for the request. Use the returned `prepared_context_packages.planning` package as the primary context tier.
4. In **parallel**, spawn ONE Researcher subagent invocation (`ma-cr-researcher`) with:
   - Instructions to gather external precedent via Context7 (library docs) and Tavily (blogs/RFCs/advisories) for the techniques the request implies. Tool allowlist is enforced by the subagent's YAML frontmatter.
   - Output: 5–10 bullet findings with sources, focused on "what does idiomatic implementation look like outside this repo?"
5. Collect the Researcher's findings. Merge with the codebase-retrieval results and the prepared bundle into a single Context Package. Store internally for Phase 2.

### Status Update
After Phase 1 completes, inform the user:
> Phase 1 complete: context bundle assembled (in-repo precedent + external research). Brainstorming approaches.

---

## Phase 2: Brainstorm Boardroom

### Steps

1. Read the brainstorm template via the `view` tool: `~/.augment/implement/templates/brainstorm.md`.
2. For each of the three brainstorm personas, compose a prompt combining:
   - The brainstorm template (output spec)
   - The Phase 1 Context Package (in-repo precedent + external research)
   - The original implementation request

   Do NOT embed persona text — the named subagents carry their own voice.
3. Spawn **3 parallel subagent invocations** in a single response:
   - `ma-impl-architect` — Architect plan
   - `ma-impl-pragmatist` — Pragmatist plan
   - `ma-impl-codebase-native` — Codebase Native plan

   Each subagent produces a step-by-step implementation sketch shaped by its persona.
4. Collect all 3 plans. Store internally for Phase 3.

### Status Update
After Phase 2 completes, inform the user:
> Phase 2 complete: 3 implementation approaches drafted. Awaiting your choice.

---

## Phase 3: User Checkpoint (HUMAN-IN-LOOP)

### Steps

1. Present the 3 approaches to the user as a concise comparison matrix. For each approach include:
   - Persona name
   - One-sentence summary
   - 2-3 bullet pros
   - 2-3 bullet cons / risks
   - Standards-compatibility note (any §X violations or "all compliant")
   - Estimated complexity (S / M / L)
2. Surface the choice as a direct question to the user:
   - **Question 1**: "Which approach should we implement?" Options: each persona's approach (with one-line description preview), plus an "Other" option for free-form redirection.
   - **Question 2** (only if you have genuine uncertainty): a follow-up that pins down the most impactful open design decision surfaced in Phase 2 (e.g., sync vs. async, library X vs. Y). Skip this question if Phase 2 produced no clear tension.
3. If the user picks "Other" or asks a question instead of picking, treat their reply as a redirect:
   - If it's a clarifying question, answer using the Phase 1 Context Package and re-prompt.
   - If it's a new direction, loop back to Phase 2 with the redirect added to the prompt. Hard cap: 2 brainstorm loops per session. After the 2nd loop, force a choice or abort.
4. Once the user picks an approach, store the chosen plan as the "Implementation Plan". Proceed to Phase 4.

### Status Update
After the user chooses, inform them:
> Phase 3 complete: implementing the {chosen} approach with validation.

---

## Phase 4: Implement + Validate (paired loop)

This phase reuses the standards harness from `/code-review-implement-augment` Phase 2.N + 2.N.5, slimmed for a greenfield, interactive workflow (no §18 artifact persistence, no test runner, no commits — those are post-`/implement` user actions).

### Setup (once, before unit loop)

1. Read the validator prompt template (gold harness — do not recreate) via the `view` tool: `~/.augment/code-review/prompts/implement-standards-validator.md`. This template defines the validator's fixed JSON return contract (`PASS` / `PASS_WITH_WARNINGS` / `FAIL` / `SKIP`), its tool budget (≤12 calls, ≤5 distinct tool types), and its §1–§18 + §A–§E coverage.
2. **Lockfile already held from Phase 0.** Phase 0 Step 2 already created `~/.cache/code-review-implement/<sha256(workspace_root)[:16]>.lock` with the orchestrator's PID, and the global `failure-tracker.py` hook self-skips during this phase's str-replace-editor/save-file loop because that lockfile is present. Do NOT re-create or re-write it here — doing so would race harmlessly against your own PID but is redundant. Removal happens once, in Teardown below.
3. Decompose the chosen Implementation Plan into **units** — one unit per logical change (typically one file, one function, or one small feature slice). 1–6 units is typical. If the plan implies more than 12 units, abort with a status update: the request is too large for one `/implement-augment` invocation; suggest splitting.

### Per-unit loop (sequential, NOT parallel)

For each unit N:

#### 4.N — Implement
Spawn one `ma-cr-implementer` subagent invocation with: the unit spec + the relevant slice of the Context Package. The agent writes code via `str-replace-editor`/`save-file`. After it returns, capture the unit's diff (`git diff` against the pre-unit state via `launch-process`).

**Empty-diff backstop**: if `unit_diff` is empty or does not begin with `diff --git `, do NOT spawn the validator. Synthesize a FAIL verdict directly:
```json
{"verdict":"FAIL","confidence":1.0,"violations":[{"section":"Phase 4.N","severity":"hard","evidence":"unit_diff is empty or missing the 'diff --git' prefix","remediation":"The Phase 4.N implementer agent appears to have described changes rather than applied them. Re-spawn Phase 4.N with explicit instruction to apply edits via str-replace-editor/save-file tools."}],"warnings":[],"skip_reason":null}
```
Route directly to the FAIL user gate below.

#### 4.N.5 — Validate
Spawn one `ma-cr-standards-validator` subagent invocation with the validator prompt template assembled per its instructions (substitute the unit's diff into the template's `{{unit_diff}}` slot). The validator returns ONE JSON object — no preamble, no markdown fencing. Parse it strictly. If parsing fails twice, fall back to:
```json
{"verdict":"PASS_WITH_WARNINGS","confidence":0.0,"violations":[],"warnings":["Validator returned malformed JSON twice; manual spec review recommended."]}
```

#### Verdict branching

- `PASS` → unit complete. Proceed to next unit.
- `PASS_WITH_WARNINGS` → unit complete; record warnings for the Final Report. Proceed.
- `SKIP` → unit complete with reason recorded. Proceed.
- `FAIL` → **user gate** (mirrors `/code-review-implement-augment` Phase 2.N.5 step 7):
   1. Surface the violations to the user (numbered §, evidence, remediation per item).
   2. Ask the user to choose:
      - `[r]etry` — re-spawn Phase 4.N with the validator's violations appended to the implementer prompt as feedback. After the retry, re-run 4.N.5 once.
      - `[s]kip` — record the unit as skipped-with-violations and move on.
      - `[o]verride` — bypass and proceed. Confirmation: require the user to type the literal string `yes-override-standards` (paranoia gate; this is an explicit decision to ship a known violation).
   3. After 3 retry iterations on the same unit with no PASS, auto-skip with `validator_exhausted: true` and continue.

### Teardown

After all units complete (or skip/abort):
1. Remove the failure-tracker lockfile.
2. Present a **Final Implementation Report**:
   - Files changed (paths)
   - Per-unit verdict (PASS / PASS_WITH_WARNINGS + warning list / SKIP + reason / FAIL-overridden / FAIL-skipped-exhausted)
   - Any TODO markers left for follow-up
   - Suggested next steps: run tests (`--test "<cmd>"` was not invoked by `/implement-augment` — that's a user action), open PR, manual smoke

### Why no Phase 3.N test runner / Phase 4.N commit / §18 artifact persistence

These are present in `/code-review-implement-augment` because that workflow assumes (a) a test command is known via Phase 0 setup, (b) each unit ends in a commit with trailer metadata, (c) the long-running session needs mid-run persistence so artifacts survive crashes. `/implement-augment` is greenfield + interactive: tests may not exist yet, commits stay a deliberate user action, and the session is short. Adding these layers costs MCP calls and lifecycle complexity without buying quality.

If the user wants the full harness (tests + commits + artifacts), they can re-enter via `/code-review-implement-augment` once they have a review report. `/implement-augment` is the front door, not a replacement.

---

## Important Rules

### Agent Spawning
- Phase 1: 1 parallel subagent invocation (`ma-cr-researcher`).
- Phase 2: 3 parallel brainstorm subagent invocations in a single response (`ma-impl-architect`, `ma-impl-pragmatist`, `ma-impl-codebase-native`).
- Phase 3: 0 subagents (uses direct user-facing question).
- Phase 4: 2 sequential subagents per unit (`ma-cr-implementer`, then `ma-cr-standards-validator`). NOT parallel — units may share state.

### Tool Discipline (enforced by each subagent's YAML frontmatter)
- **Researcher** (`ma-cr-researcher`, Phase 1): Context7 + Tavily only.
- **Architect / Pragmatist / Codebase Native** (Phase 2): no retrieval calls. They reason ONLY from the Context Package the orchestrator embeds in the prompt. This keeps Phase 2 fast and prevents persona-drift via tool stepping.
- **Implementer** (`ma-cr-implementer`, Phase 4): `str-replace-editor`, `save-file`, `view`, `launch-process` for verification commands. No new retrieval — the plan is set.
- **Validator** (`ma-cr-standards-validator`, Phase 4): `view` only. Must NOT modify code. Returns structured pass/fail.

### Prompt Composition
- Always read template files fresh from disk at the start of each run via the `view` tool.
- Never embed persona text — the named subagents carry their own voice.
- The Context Package crosses phase boundaries — embed the relevant slice in each sub-agent prompt, don't ask sub-agents to re-retrieve.

### Output Presentation
- Phase 3 comparison matrix and user question: visible.
- Phase 4 Final Implementation Report: visible.
- Phase 1 raw retrievals and Phase 2 full plans: hidden by default. If the user asks "show me the plans" or "what did the Researcher find?", surface them on request.

### Error Handling
- Phase 1 Researcher fails: continue with in-repo-only context; warn the user.
- Phase 2 one of three brainstorm subagents fails: retry once; if it fails again, proceed with the 2 successful plans.
- Phase 2 all three fail: abort with a status update; suggest re-running with a more specific prompt.
- Phase 4 validator unreachable: warn the user, proceed with implementer only, mark units as "unvalidated" in the Final Report.

### Scope
- This command is for greenfield prompt-to-code, NOT for implementing a `/code-review-augment` synthesis. Use `/code-review-implement-augment` for that — it expects the synthesis-report input format.
- If the request is research-shaped ("what's the best way to...", "should I use X or Y?"), suggest `/research-augment` first and exit. `/implement-augment` is for "build me X".
- Hard ceiling: 12 units. Beyond that the request needs decomposition.
