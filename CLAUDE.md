# Multi-Agent Workflows

## Project Purpose

This repository implements multi-agent review workflows. Each workflow spawns independent sub-agents that analyze a problem, debate each other's perspectives, and produce a synthesized recommendation.

### Available Workflows

| Workflow | Trigger | Agents | Phases |
|----------|---------|--------|--------|
| Editorial Boardroom | `/editorial-review-augment` | 4 named Auggie subagents (ma-ed-*) | 3 (review, debate, synthesis) |
| Code Review Board | `/code-review-augment` | 4 named Auggie subagents (ma-cr-*) + 1 retrieval subagent + 2 broker subagents | 4 (context, plan, debate, synthesis) |
| Code Review Board (Hybrid) | `/code-review-hybrid-augment` | 4×2 Ollama plans/debates + 1 Auggie synthesis + 1 Auggie retrieval + 2 Auggie brokers | 4 |
| Code Review Board (Local) | `/code-review-local-augment` | 4×2 Ollama plans/debates + 1 Ollama synthesis + 1 Auggie retrieval + 2 Auggie brokers (in `multi_agent_local_studio` repo) | 4 |
| Research Board | `/research-augment` | 3 named Auggie subagents (ma-rsh-librarian/-field-scout/-auditor) | 3 (frame, investigate, synthesis) |
| Implementation Board | `/implement-augment` | 3 named Auggie subagents (ma-impl-architect, ma-impl-pragmatist, ma-impl-codebase-native) + Researcher + Implementer/Validator pair | 4 (context, brainstorm, user-checkpoint, implement+validate) |

---

# Editorial Boardroom Workflow

## Workflow Trigger

Execute the 3-phase editorial workflow when the user:
- Invokes `/editorial-review-augment`
- Asks for an "editorial review", "boardroom review", or "editorial session"

The user will provide writing to review — either inline, as a file path, or pasted after the prompt.

---

## Phase 1: Independent Review

### Steps

1. Read the user's writing sample from their input. If they provide a file path, read the file.
2. The persona texts are loaded automatically when the subagents are invoked (definitions live in `~/.augment/agents/ma-ed-*.md`). The orchestrator does not read them.
3. Read the review template: `~/.augment/editorial-review/templates/review.md`
4. For each subagent invocation, compose a prompt containing the review template + writing sample (replacing any `{WRITING_SAMPLE}` placeholder, or appending under a "## The Writing to Review" header). The subagent's persona is implicit.
5. Invoke the `ma-ed-woolf`, `ma-ed-tolstoy`, `ma-ed-fish`, `ma-ed-steinbeck` subagents in parallel (issue all 4 in a single response). Each subagent receives one composed prompt. Use short descriptions: "Woolf editorial review", "Tolstoy editorial review", etc.
6. Collect all 4 review results. Store them internally for Phase 2.

### Status Update
After Phase 1 completes, inform the user:
> Phase 1 complete: 4 independent reviews collected. Starting debate round.

---

## Phase 2: Debate

### Steps

1. Read the debate template: `~/.augment/editorial-review/templates/debate.md`
2. For each subagent invocation, compose a debate prompt by combining:
   - The debate template (the persona is implicit in the subagent definition)
   - **All 4 Phase 1 reviews**, labeled by reviewer name. Include the subagent's own review marked as "Your Original Review" and the other three under their respective names.
   - The original writing sample
3. Invoke the `ma-ed-woolf`, `ma-ed-tolstoy`, `ma-ed-fish`, `ma-ed-steinbeck` subagents in parallel (issue all 4 in a single response). Each subagent receives its debate template + all reviews + writing.
4. Collect all 4 debate responses. Store them for Phase 3.

### Status Update
After Phase 2 completes, inform the user:
> Phase 2 complete: Debate round finished. Synthesizing final recommendation.

---

## Phase 3: Synthesis

### Steps

1. Read the synthesis template: `~/.augment/editorial-review/templates/synthesis.md`
2. Compose the synthesis prompt with:
   - The synthesis template (which contains the output format)
   - All 4 Phase 1 reviews, labeled by reviewer name
   - All 4 Phase 2 debate responses, labeled by reviewer name
   - The original writing sample
3. Issue **1 general-purpose Auggie subagent invocation** with the synthesis prompt. Description: "Editorial synthesis".
4. Present the synthesis result directly to the user as the final Editorial Report.

---

## Important Rules

### Agent Spawning
- Phase 1 and Phase 2 MUST use parallel named Auggie subagent invocations (all 4 in one message).
- Phase 3 is a single general-purpose Auggie subagent invocation.
- Total: 9 subagent invocations across 3 sequential phases.

### Prompt Composition
- Always read template files fresh from disk at the start of each run.
- Never hardcode persona content — the subagent definitions in `~/.augment/agents/ma-ed-*.md` (mirrored from `editorial-review/personas/`) are the source of truth.
- When composing prompts, concatenate: template + writing sample (persona is implicit in the subagent).

### Output Presentation
- Present only the final Editorial Report (Phase 3 output) to the user.
- Do NOT present Phase 1 or Phase 2 intermediate outputs unless the user explicitly asks.
- If the user asks to see individual reviews or debate responses, provide them on request.

### Error Handling
- If a subagent invocation fails, retry it once.
- If it fails again, inform the user which persona failed and continue with the remaining reviews.
- A 3-persona review is still valuable — do not abort the workflow.

### Writing Types
This workflow works for any prose (fiction, essays, technical writing, etc.). Do not modify persona definitions or templates based on the writing type — the personas are versatile editorial voices.

---

# Code Review Board Workflow

## Workflow Trigger

Execute the 4-phase code review workflow when the user:
- Invokes `/code-review-augment`
- Asks for a "code review", "architecture review", or "implementation review"

The user will provide a description of the code change, feature, or bug — either inline, as file paths, or via IDE selection.

**Canonical definition**: The full workflow is defined in `commands/code-review.md`. The summary below is for reference only — the command file is the source of truth for execution.

---

## Workflow Summary

| Phase | What Happens | Agent Calls |
|-------|-------------|-------------|
| 1. Context Gathering | Orchestrator retrieves project context via `codebase-retrieval` first, then calls `review_prepare_board_context` (with `phase_context_target_tokens`) to build a reusable board bundle. Returns `prepared_context_packages.planning/debate/synthesis` — use these directly as context tiers. `review_index_files` + `review_search` remain legacy fallback paths. External documentation via Tavily/Context7/Augment cross-repo is layered onto the prepared bundle before saving the session. | 0 (orchestrator only) |
| 2. Independent Planning | 4 parallel named Auggie subagent invocations — one per persona (ma-cr-architect, ma-cr-implementer, ma-cr-codebase-specialist, ma-cr-researcher) | 4 |
| 3. Debate & Whiteboarding | 4 parallel named Auggie subagent invocations — each sees the normalized plan-delta packet plus slim context from their perspective, with full plans only as fallback | 4 |
| 4. Synthesis | 1 general-purpose Auggie subagent invocation — produces final report | 1 |

**Total**: 9 subagent invocations across 3 agent-spawning phases.

### Agent Roles

| Agent | Perspective | Subagent / Persona File |
|-------|------------|--------------|
| ma-cr-architect | Senior architect — clean design, pragmatic trade-offs | `~/.augment/agents/ma-cr-architect.md` (mirrors `code-review/personas/claude.md`) |
| ma-cr-implementer | Implementation engineer — runtime behavior, production-readiness | `~/.augment/agents/ma-cr-implementer.md` (mirrors `code-review/personas/implementer.md`) |
| ma-cr-codebase-specialist | Codebase specialist — consistency, convention adherence | `~/.augment/agents/ma-cr-codebase-specialist.md` (mirrors `code-review/personas/augment.md`) |
| ma-cr-researcher | External docs & cross-repo specialist — documentation currency, API validation | `~/.augment/agents/ma-cr-researcher.md` (mirrors `code-review/personas/researcher.md`) |

### Key Rules

- All reviewer agents are invoked as named Auggie subagents (`ma-cr-*`); the synthesis step uses a general-purpose Auggie subagent invocation.
- All persona, template, and coding-standards files live in `$HOME/.augment/code-review/` — use `$HOME`-expanded absolute paths (e.g., `$HOME/.augment/code-review/`), not `~` paths or relative paths. MCP tool path parameters do not expand `~`; the `view` tool does. This allows the command to run in any repository.
- `AGENTS.md` and `CLAUDE.md` in the target project root are **optional** — read them if present for project-specific rules, skip if absent.
- **MCP toolchain**: See `AGENTS.md §System Design` for the authoritative preference order (`codebase-retrieval` → `review_prepare_board_context`/`review_search_structured` → `review_index_files`/`review_search` → direct `view`).
- Phase 2 and Phase 3 MUST use parallel named Auggie subagent invocations (all 4 in one message).
- **Infrastructure files** (personas, templates, coding-standards.md): Index or retrieve them in Phase 1, then reuse them for later phases via `review_search_structured`/`review_search`. Orchestrator embeds retrieved text in sub-agent prompts. Direct `view` is fallback only. Do not hardcode content in the command file.
- **Target repository files** (project files under review): Always indexed/read fresh per run — never cached between sessions.
- The Context Package must include the user's verbatim request, not a summary.
- Debate defaults to a normalized plan-delta packet instead of replaying all full plans to every reviewer. Only fall back to full-plan retransmission when the normalized packet loses critical code references.
- Present only the Phase 4 synthesis to the user; intermediate outputs on request only.
- Do NOT begin implementing changes until the user explicitly approves the recommendation.
