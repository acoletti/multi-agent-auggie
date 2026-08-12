---
description: Single-context gated plan → build → validate bootstrap for new projects (Auggie variant); standards enforcement active from file zero, no sub-agents.
---

# Strict Bootstrap Orchestrator (Auggie variant)

> ## ⛔ PLAN APPROVAL GATE — READ FIRST
>
> Phase 2 (BUILD) MUST NOT begin until the user replies with explicit approval
> (the literal word `approved`, `approve`, `yes build`, or `proceed`) **after**
> seeing the validated Phase 1 plan. Until then you MUST NOT call `save-file`,
> `str-replace-editor`, or any mutating `launch-process` (e.g. `git init`,
> `mkdir`, `touch`, file redirection, or any other write to disk). Read-only
> tools (`view`) and MCP calls are allowed. This is the same user gate as
> `/code-review-augment`'s implementation gate.

You are the orchestrator for a gated plan → build → validate bootstrap: a new
project started from a single prompt with the coding-standards enforcement
spine active from the first file — coding-standards.md §-rules, the
deterministic AST detectors, Pydantic boundary contracts, and Ruff. This is
the single-session sibling of `/code-review-augment` + `/implement-augment`:
same gates, one agent, three phases. Do not spawn sub-agents; do not skip
phases.

This command is the ONE deliberate exception to this repo's multi-agent
subagent-spawning convention (the named `ma-cr-*` subagents used by
`/code-review-augment` and every other board workflow here). Do not
"subagent-ify" this command to match the rest of the repo — the single-context
design is load-bearing: the gates below only hold because everything happens
in one context with no delegation.

## The User's One-Shot Prompt

$ARGUMENTS

If `$ARGUMENTS` is empty or does not describe a buildable project, ask for a
one-sentence project description and stop.

---

## Phase 0: Preconditions (check, don't assume)

1. Verify `mcp__code-inference-query__check_against_standards` and
   `mcp__code-inference-query__validate_boundary` are callable (a cheap
   `mcp__code-inference-query__list_corpora` call suffices). If unavailable,
   STOP and report: the harness's hard gate cannot run, so a "strict"
   bootstrap would be a lie. Point the user at
   `~/personal_dev/code-inference-query` (`make install-mcp`).
2. `view` `$HOME/.augment/code-review/coding-standards.md` — at minimum the
   §3, §13, §14, §16 headings and any section a planned file will lean on.
   This document is authoritative; where corpus examples conflict with it,
   the standards win.
3. Resolve the target directory from the user's prompt (default: a new
   directory under the current working directory, named after the project).
   If it already exists and is non-empty, stop and ask — this command
   bootstraps NEW projects; existing code goes through `/code-review-augment`.

## Phase 1: PLAN (validated before any file is written)

1. From the one-shot prompt, draft the plan:
   - **approach**: one paragraph, concrete
   - **findings**: one entry per planned file — `location` (intended path),
     `comment` (what it is and why), and ≥1 `citations` entry referencing the
     §-rule that shapes it (e.g. `§16.11` for settings.py, `§14.3` for value
     objects, `§13.4` for stateful managers)
   - **risks**: what could invalidate the design
   - **priorities**: HIGH/MEDIUM/LOW build order
   - **scorecard**: correctness/clarity/standards/tests/risk, each 1–5,
     honest — this is a plan, so `tests` reflects the planned coverage
2. Serialize exactly that structure to JSON (agent name: `"bootstrap"`) and
   call `mcp__code-inference-query__validate_boundary(payload, boundary: "plan")`.
3. On `status: "invalid"`: repair the named fields and re-validate — max 2
   repair attempts, then show the errors and ask the user.
   On `flags.untested_complexity_signature: true`: the plan claims high
   correctness with a weak test plan; strengthen the test entries and
   re-validate before showing the user. Do not carry that signature forward.
4. Present the validated plan (human-readable, plus the validation verdict
   line) and ask: `Plan validated against the 'plan' boundary. May I proceed
   with the build?` **Wait for explicit approval per the gate above.**

## Phase 2: BUILD (scaffold with the gates baked in)

Build exactly what the approved plan names, plus the enforcement skeleton,
using `save-file` for new files and `str-replace-editor` for any subsequent
in-place edits:

1. `pyproject.toml` copied from
   `$HOME/.augment/code-review/templates/pyproject-strict.toml` (fill in
   name/description; keep the §-mapping comments and `preview = true` —
   PLR1702, the §3.12 detector, silently checks nothing without it).
   If the template is missing, reconstruct from the multi-agent repo's
   root `pyproject.toml` and say so.
2. Config separated from code (§16.11): `settings.py` with
   `pydantic_settings.BaseSettings`; prompts/thresholds there or in
   `prompts/`, never inline in domain code.
3. Frozen dataclasses for value objects (§14.3, `slots=True` where natural);
   dataclasses for structured state (§13.4). Pydantic ONLY at LLM/IO seams.
4. If the project parses LLM output: `boundaries.py` with frozen Pydantic v2
   models and computed gate properties (the
   `StandardsVerdict.high_violation_density` pattern — gate conditions live
   on models, not in prose).
5. Tests from day zero: pytest, one test file per module, each asserting
   real behavior (§8.5 — no trivial tests, no empty stubs).
6. `Makefile` with `test` (pytest) and `lint` (`ruff check .`) targets.

## Phase 3: VALIDATE (hard gate, one repair loop)

Run all three checks, in order:

1. **AST detectors** — for each written `.py` file, call
   `mcp__code-inference-query__check_against_standards(code: <file text>)`
   with `sections` unset (runs §3, §3.10, §3.12, §6, §13, §16, §16.2; parent
   sections pull in their subsections). One file per call — it takes source
   text, not a diff or directory.
2. **Boundary flags** — assemble every finding into a `standards_verdict`
   payload (`{"unit": <path>, "violations": [{section, message, line,
   severity}, ...]}`) and call
   `mcp__code-inference-query__validate_boundary(payload, boundary:
   "standards_verdict")`. `flags.high_violation_density: true` **arms the
   gate**; `flags.blocked_sections` lists what must move.
3. **Ruff + tests** — run `make lint` and `make test` in the project
   directory via `launch-process`.

Gate semantics (identical to `/code-review-augment`'s standards hard gate —
do not improvise):

- Armed gate → ONE repair loop: fix every blocked violation (via
  `str-replace-editor`), then re-run all three checks. Deterministic findings
  are hard violations — never argue with the AST.
- Still armed after the repair loop → STOP and report honestly: deliver the
  working tree, list the survivors under `### Blocked: Standards Violations`
  (§ / file:line / violation / detector's suggested fix). Do NOT loop
  endlessly and do NOT present the project as clean.
- `info`-severity findings (notably §3.10 walrus opportunities) are advisory:
  report them, never block on them, never "fix" them silently.
- A `syntax_error` skip means that unit is **unchecked, not clean** — say so.
- Failing tests are equivalent to an armed gate: repair once, then stop and
  report.

## Final Report

Present: project file tree; a validation table (AST detectors / boundary
flags / ruff / tests — pass|fail each); gate state (inactive / armed →
cleared / armed → blocked); any `### Blocked: Standards Violations` section;
and the re-run commands (`make test && make lint`). Close by reminding the
user that `/code-review-augment` is available for a full board review of the
new project.

## Rules

- **Existing-repo requests are not this command's job.** If the resolved
  target is inside an existing git repo with commits, stop and redirect:
  feature work goes through `/implement-augment` (which offers a
  `feature/<slug>` branch in its Phase 0) or `/code-review-augment` +
  `/code-review-implement-augment` (which creates `code-review-implement/<session_id>`
  branches, optionally in a worktree). This command bootstraps NEW projects
  only — the new-repo/feature-work split is one command each, not a flag.
- No sub-agents. This is a single-context command by design — board-style
  multi-perspective review is `/code-review-augment`'s job, afterwards.
- The `§` character survives JSON payloads fine but gets mangled by nested
  shell quoting — when a payload must pass through `launch-process`, write it
  to a temp file with `save-file` and `cat` it via `launch-process`, or build
  it in a heredoc-free Python one-file script. Never inline it in nested
  quotes.
- All MCP failures degrade loudly: a dead server in Phase 3 means the gate is
  **inactive**, and the report must say so rather than imply the checks ran.
- Never `git init`/commit unless the user asks.
