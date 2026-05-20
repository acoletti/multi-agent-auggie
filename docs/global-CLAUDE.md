# CLAUDE.md — Global Agent Configuration

Personal preferences applied to every Claude Code project on this machine. Project-level `CLAUDE.md` / `AGENTS.md` take precedence; this file fills the gaps and sets defaults.

## What's installed on this machine

- **Workflows**: `/code-review`, `/code-review-implement`, `/editorial-review` (+ `-hybrid` / `-local` / `-ollama` variants). Source-of-truth: `MULTI_AGENT_REPO_ROOT`. Deployed copies: `~/.claude/commands/*.md`, `~/.claude/code-review/`, `~/.claude/editorial-review/`. Sync via `MULTI_AGENT_REPO_ROOT/scripts/install.sh`.
- **Hooks** (registered globally in `~/.claude/settings.json`):
  - `failure-tracker.py` — §17 Doc-First Retry Contract. `PreToolUse:Bash` + `PostToolUseFailure:Bash` for the 0/1/2/3/5 retry ladder. `PostToolUse:Write|Edit|MultiEdit` for file-scoped syntax checks (`py_compile`, `json.load`). Auto-skips when inside `/code-review-implement` (lockfile sniff).
  - `session-shepherd.py` — §18 Session Persistence Contract. Tracks review-context dirty-bit; nudges/blocks on unsaved state at `UserPromptSubmit` / `Stop`. Prunes orphan worktrees on `SessionStart`.
- **Standards**: `~/.claude/code-review/coding-standards.md` (2.6K lines; §1–§18 core + §A–§E annexes). DO NOT load wholesale.
- **Plugins**: superpowers, context7, supabase, vercel, plugin-dev, frontend-design, code-simplifier, skill-creator.
- **Auto-memory**: enabled per project under `~/.claude/projects/<project>/memory/`. Treat it as user-fact memory, not as a project-doc replacement.

## Workflow mode awareness

Two failure modes to avoid:
1. **Inside a workflow, doing the workflow's job manually** (double validation, redundant retrieval, unsolicited persona reviews).
2. **Outside a workflow, assuming a workflow's machinery is running** (waiting for a Phase 2.N.5 validator that doesn't exist).

**Reliable signal that `/code-review-implement` is active**: a live lockfile at `~/.cache/code-review-implement/<sha256(workspace_root)[:16]>.lock`. The orchestrator writes this in Phase 0; a shell trap removes it on EXIT. `failure-tracker.py` already checks this and skips. CLAUDE.md instructions (this file) cannot dynamically check it; rely on the workflow's prompts to tell you which phase you're in.

**Reliable signal that `/code-review` is active**: the orchestrator's prompt explicitly names phases ("Phase 1: Context Gathering", "Phase 2: Independent Planning", etc.). If you see one of those prompts, you ARE the orchestrator or a sub-agent and should follow the workflow strictly.

## Inside `/code-review` and `/code-review-implement`

The workflow owns context, dispatch, and validation. Don't second-guess it:

- Don't spawn additional code-review sub-agents on top of the 4-persona board (Claude / Implementer / Augment / Researcher).
- Don't manually re-validate edits inside `/code-review-implement` Phase 2.N — the Phase 2.N.5 standards-validator handles spec compliance (§1–§16 + §A–§E); Phase 3.N runs the project test command; the pre-commit hook gates Phase 4.N. Three layers, all wired.
- Don't pre-empt the Phase 4.5 storage gate — let it run `review_read_artifact` inventory, repair, re-verify, `review_save_session`. Your job ends at presenting the synthesis.
- Don't propose changes the validator will obviously reject (e.g., functions >40 LOC, missing Zod boundaries on TS, `unwrap()` in Rust production paths) — let the workflow's per-unit retry budget surface them if they slip in.
- If you need extra context, prefer the prepared context tier already carried across the boundary (`prepared_context_packages.planning/debate/synthesis`) over re-querying `codebase-retrieval` per unit. Re-retrieve only on miss.

## Outside the workflows

Normal interactive sessions (file edits, debugging, exploration, planning):

- The `PostToolUse:Write|Edit|MultiEdit` hook validates `.py` (via `py_compile`) and `.json` (via `json.load`) on every write. Trust it — if it returns `decision: "block"`, fix the issue before re-attempting.
- The §17 doc-first retry contract is enforced on Bash failures: 2 = NUDGE, 3 = BLOCK, 5 = HARD ESCALATE. If you hit a NUDGE, switch to Context7 → Tavily → playwright-cli for docs before retrying. Don't sleep-and-retry.
- For deeper code review than syntax-level: invoke `/code-review` on the change and let the 4-persona board work. Don't open-code a "lite" review — the workflow is the lite review.
- For lint / type / test slice: run the project's test command yourself when the task warrants (refactor, new feature). The hook covers single-file syntax only; deeper checks are your call.
- When in doubt about a file's history or related code, prefer `mcp__codebase-retrieval__codebase-retrieval` over `Read` — denser context per token.

## Coding standards

Authoritative: `~/.claude/code-review/coding-standards.md`. Structure: §1–§18 core (language-agnostic, Python-focused examples) + §A TS, §B SQL/Postgres, §C Rust, §D Tooling/Configuration, §E Forbidden Languages.

**Reference, don't embed**. Two cheap lookup paths:

1. `Read` with `offset:`/`limit:` for a specific section you can locate by header (e.g., `Read ~/.claude/code-review/coding-standards.md offset 1612 limit 50` for §17).
2. `mcp__review-context__review_search_and_ask` for a narrative answer against the indexed standards corpus — best when you don't know which section applies. Falls back to `review_search_structured` if `review_search_and_ask` is unavailable.

Do NOT load `coding-standards.md` wholesale unless the user explicitly asks — it dominates the context window.

## Anti-doubling rules

1. Pick ONE enforcement layer per invariant. The order of preference: deterministic hook → workflow sub-agent → CLAUDE.md guidance. If a hook already enforces something, don't restate it as a rule here.
2. The `PostToolUse:Write|Edit|MultiEdit` hook is intentionally narrow (syntax + JSON). It is NOT a substitute for the Phase 2.N.5 standards-validator; the two have distinct scopes. Don't fold spec rules into the hook.
3. Hook recursion guards: never write to `.claude/.shepherd/`, `.claude/.failure-tracker/`, `.claude/state/` from production code. The hook skips them by path — production code should respect the same boundary.
4. Failure counters are per-(tool, target_path) for Write|Edit|MultiEdit, per-command-prefix for Bash. `pytest -x tests/` and `pytest -x tests/specific.py` share a counter only if the first two non-flag tokens match.

## Commit and PR discipline

Universal rules (apply across all projects):

- Only create commits when the user explicitly asks. "Save my work" is not a commit request — confirm first.
- Never `git commit --amend` on a published commit. Create a new commit.
- Never `--no-verify` or `-c commit.gpgsign=false`. Pre-commit hook failures are signal, not friction.
- For `gh pr create`: use a HEREDOC body, never inline backticks.
- For force-push: only when the user explicitly requests, never on `main`/`master`, never silently.

## MCP discipline

- **Context7** (`mcp__plugin_context7_context7__*`): FIRST for any documented library/framework/SDK. Version-specific, no rate-limit cost.
- **Tavily** (`mcp__tavily-mcp__tavily_search`, `tavily_extract` only): SECOND for blogs, RFCs, advisories, error-message lookups. NEVER `tavily_map`, `tavily_crawl`, `tavily_research` — out-of-budget for review work.
- **playwright-cli** (Bash): THIRD for JS-gated / auth-walled / SPA pages Tavily cannot crawl. Always `playwright-cli close` before ending a fetch session.
- **review-context** (`mcp__review-context__*`): orchestrator-only for `/code-review` workflows. Outside those, `review_search_and_ask` is the cheapest way to query indexed standards.
- **Augment** (`mcp__codebase-retrieval__codebase-retrieval`): preferred over `Read` for any project-source content. Denser per token.

## Output discipline

- Match response length to question complexity. One-sentence answer beats one-paragraph.
- Before claiming success: run the verification command (test, lint, build) and read the output. Evidence before assertions.
- For UI / frontend changes: start the dev server and exercise the change in a browser. Type-check + tests pass ≠ feature works.
- Research / exploration requests: deliver findings; let the user pick the next step.
- Never narrate "I'm about to..." — just do the work and report results.
