# Multi-Agent Workflow Agent Guide

> Authoritative ruleset for AI agents working in this repository.

## Rule Hierarchy

| Priority | Source | Scope |
|----------|--------|-------|
| 1 (highest) | `CLAUDE.md` | Workflow orchestration (preserved for reference) |
| 2 | This file (`AGENTS.md`) | Architecture and patterns |
| 3 | `agents/*.md` | Auggie subagent definitions |
| 4 | `editorial-review/personas/*.md`, `code-review/personas/*.md` | Source personas (mirrored into subagents) |
| 5 | Global rules (`~/.augment/rules/multi-agent-workflows.md`) | Universal defaults |

---

## Prerequisites

Before using code review workflows:

1. Install Auggie: `npm install -g @augmentcode/auggie` (requires Node.js 22+)
2. Authenticate: `auggie login`
3. Run the installer from this repo: `./scripts/install.sh`

The installer deploys commands, subagents, personas, templates, and hooks to `~/.augment/`.

---

## Architecture

### System Design

- **Orchestrator**: Main Auggie agent (or Augment Code VS Code plugin), instructed by CLAUDE.md
- **Editorial Reviewers**: Named Auggie subagents (`ma-ed-woolf`, `ma-ed-tolstoy`, `ma-ed-fish`, `ma-ed-steinbeck`) in `~/.augment/agents/`
- **Code Review Board**: Named Auggie subagents (`ma-cr-architect`, `ma-cr-implementer`, `ma-cr-codebase-specialist`, `ma-cr-researcher`) in `~/.augment/agents/`
- **Synthesizer**: General-purpose Auggie subagent invocation (no dedicated persona) for final synthesis
- **MCP servers** (four-tier preference — this section is authoritative): (1) `codebase-retrieval` (Augment) — primary for initial project and infrastructure reads; (2) `review_prepare_board_context` + `review_search_structured` (review-context MCP server) — primary board-bundle and structured-retrieval path; (3) `review_index_files` + `review_search` — legacy persistence and retrieval fallback; (4) direct `view` calls — last resort. If `codebase-retrieval` returns zero array elements (workspace not yet indexed), call `review_index_directory` from review-context with the workspace root, confirm readiness via `review_status` (`indexed_files_count > 0`), then retry; if `indexed_files_count` remains 0 after one retry, proceed with direct `view` fallback. `query` (code-inference-query MCP server) is used for corpus pattern lookups in Phase 1. **Phase 3/4 sub-agents do not call MCP tools directly** — the orchestrator performs all MCP work for debate and synthesis phases, embedding results in sub-agent prompts. Phase 2 planning agents are an exception with expanded per-guard tool budgets (2026-05-15 update, informed by [TowardsAI production multi-agent tuning](https://pub.towardsai.net/i-spent-months-tuning-multi-agent-systems-in-production-most-of-the-advice-out-there-is-wrong-87d3840d2a93) — ≤5 distinct tool types per agent is the accuracy sweet spot): Claude has a 4-tool / 11-call cap (`codebase-retrieval` 4 / `review_search` 3 / `tavily_search` 2 / `context7` 2); Implementer has a 5-tool / 14-call cap (same four plus `launch-process` for read-only grep/find/wc, 3 calls); Augment has a 4-tool / 11-call cap (`codebase-retrieval` 4 / `review_search_structured` 3 / `tavily_search` 2 / `context7` 2); the Researcher has a 4-tool / 16-call cap with Context7 and playwright-cli now first-class alongside Tavily (`tavily_search+extract` 6 / `context7` 4 / `playwright-cli` 4 / `review_search` 2). Guard language flipped from "only when context is insufficient" to "use retrieval tools by default for any non-trivial external claim, library reference, or pattern question." See Guard Canonical Definitions for the full guard text.
- **Scout MCP (optional, orchestrator-level only)**: When `scout` is available and the repo is scout-attached (probe via `mcp__scout__list_repositories`; treat any error or the repo's absence from the result as "not attached" and fall back silently, no retry), the orchestrator may use `changes_detect` (`scope: "compare", base_ref: "main"` — establishes the change surface first), `memory_search` (prior architectural decisions/discoveries about the touched area), `impact`, `call_graph`, `find_references`, `investigate` (`intent: "change"`), and `dead_code` (scoped narrowly near the diff) during Phase 1 Context Gathering to add blast-radius/call-graph/change-risk/prior-knowledge facts that `review_search`/`review_search_structured` cannot produce — those are chunk/embedding search, scout is graph-aware with a persistent per-repo daemon. Cap at 4 scout calls in Phase 1. This does **not** replace any review-context tool: `review_prepare_board_context`, `review_derive_queries`, `review_summarize_context`, `review_save_session`/`review_resume_session`, and `review_store_artifact`/`review_read_artifact` have no scout analog (scout's `memory_*` tools are a persistent code-knowledge bank, not a review-session blackboard) and remain the sole mechanism for cross-phase state. Do **not** add scout to any Phase 2 persona guard — see the Phase 2 spawn block in `commands/code-review-augment.md`; the ≤5-distinct-tool-type ceiling is empirically tuned and scout would push every guard over it, and all seven tools above are Phase-1/orchestrator-level change-surface concerns rather than per-persona verification tools. Design precedent: adopted identically in the sibling Claude Code repo (`multi-agent/AGENTS.md`), full rationale in `multi-agent/docs/superpowers/notes/2026-08-08-scout-vs-review-context.md`.
- **Standards hard gate**: the code-review analogue of the editorial workflow's AI hard gate, with identical semantics — deterministic (AST, not LLM judgment), structurally binding on the output (flagged items move to `#### Blocked: Standards Violations`), and degradation-safe (unavailable tool or non-Python diff ⇒ inactive, with a note). It never aborts the workflow or re-spawns agents. Unlike the editorial gate (and unlike the sibling Claude Code repo's `/code-review`, where the orchestrator calls the check directly), the deterministic check itself runs **inside the disposable Phase 1 Retrieval Agent** — `mcp__code-inference-query__check_against_standards` + `validate_boundary(boundary: "standards_verdict")` — per this repo's standing rule that the orchestrator never calls dynamic MCP tools directly. The orchestrator's role is confined to reading the resulting `context/standards_verdict` blackboard artifact and evaluating the gate at Phase 4, before composing the synthesis prompt. Gate conditions live as computed flags on that artifact (`flags.high_violation_density`, `flags.blocked_sections`), not in prompt prose. `info`-severity findings — notably §3.10 walrus opportunities — stay advisory and never arm the gate. See `commands/code-review-augment.md` Phase 1 Steps 5–6 and Phase 4's "Standards Hard Gate" subsection.
- **Researcher MCP tools** (orchestrator-only, Phase 1 Step 6): Tavily MCP for web search and documentation retrieval, Context7 MCP for official library/framework documentation, Augment Remote (`augment-remote` MCP server) for org-wide cross-repo pattern search via unified GitHub App index. Results are capped (Tavily ~500 tokens, Context7 ~750 tokens, Augment cross-repo ~500 tokens) and embedded in the Context Package under "External Documentation" and "Cross-Repository Patterns" sections. These results are **NOT** indexed into the `review_search` cache — they are available to sub-agents only through the embedded Context Package. If any MCP tool is unavailable, the corresponding section is omitted and the Researcher operates as a generalist reviewer.
- **Augment two-tier setup**: (1) `codebase-retrieval` (local, `auggie --mcp --mcp-auto-workspace`) — primary for intra-repo file retrieval, used in the three-tier fallback chain. Searches one `directory_path` per call. (2) `augment-remote` (HTTP, `https://api.augmentcode.com/mcp/`) — used by the Researcher in Phase 1 Step 6 for cross-repo pattern search. Queries a unified index of all repos connected via the Augment GitHub App. Falls back to local `codebase-retrieval` with explicit `directory_path` if remote is unavailable.

### Data Flow — Editorial Boardroom

```
Subagent (persona implicit) + Template + Writing → subagent invocation prompt (composed by orchestrator)
Phase 1 outputs → fed into Phase 2 prompts (via orchestrator)
Phase 1 + Phase 2 outputs → fed into Phase 3 prompt (via orchestrator)
```

### Data Flow — Code Review Board

```
Context Gathering (orchestrator) → Prepared Board Bundle → Context Package
  incl. Retrieval Agent's deterministic check_against_standards + validate_boundary("standards_verdict")
  on changed .py files → context/standards_verdict blackboard artifact (arms the Phase 4 standards gate)
Context Package + Role Preamble + Plan Template → 4 parallel named Auggie subagent invocations (Phase 2)
Phase 2 normalized deltas + Debate Template → 4 parallel named Auggie subagent invocations (Phase 3)
Standards hard gate check (orchestrator reads context/standards_verdict; high_violation_density → blocked actions leave the primary roadmap)
Phase 2 + Phase 3 outputs + Synthesis Template (+ Standards Hard Gate header when armed) → 1 general-purpose Auggie subagent invocation (Phase 4)
```

No agent-to-agent direct communication. The orchestrator is the postal service. Sub-agents do not call MCP tools or read files directly — the orchestrator retrieves all infrastructure content (persona text, template text, standards excerpts) via the prepared bundle, `review_search_structured`, or legacy `review_search` and embeds it in sub-agent prompts.

> **TODO**: `review_search` fallback to direct `view` triggers only on empty returns — not on truncated-but-nonempty returns. If `max_output_length` truncates a persona or template mid-file, the orchestrator embeds partial content with no warning and no error signal. Future improvement: detect truncation (e.g., check response length against `max_output_length`) and trigger fallback `view` when truncation is suspected.

### Code Inference Corpus

**Location**: `~/.augment/code-review/code-inference/`

| Sub-corpus | File | Shorthand | Content |
|------------|------|-----------|---------|
| `clean-code-python/` | `~/.augment/code-review/code-inference/clean-code-python/README.md` | `CC-Py §Section.N` | Clean Code principles adapted to Python (functions, variables, classes, DRY) |
| `fluent_python/` | `~/.augment/code-review/code-inference/fluent_python/fluent_python.md` | `FP2e §Topic` or `FP2e §Topic.N` | Pythonic idioms from Fluent Python 2e (data model, generators, descriptors, protocols, operators) |
| `design-patterns-python/` | `~/.augment/code-review/code-inference/design-patterns-python/src/{Pattern}/Conceptual/main.py` | `DP-Py §Pattern` | Design patterns implemented in Python (Strategy, Observer, Factory, etc.) |
| `example-code-2e/` | `~/.augment/code-review/code-inference/example-code-2e/` | `FP2e §Topic` (by chapter) | Runnable examples from Fluent Python 2e |
| `google-coding-standards/` | `~/.augment/code-review/code-inference/google-coding-standards/google-coding-standards.md` | `Google §N.N` | Google Python Style Guide (imports, exceptions, comprehensions, naming, type annotations) |
| `clean-code-inference/` | `~/.augment/code-review/code-inference/clean-code-inference/clean_code_text.md` | `CC §Topic` | Clean Code principles (Robert C. Martin) — naming, functions, smells, craftsmanship |

**Token optimization rules**:
- Query corpus via `query` (code-inference-query MCP server) during Phase 1 context gathering — do not read raw corpus files directly (they exceed 400K tokens).
- **Citation queries vs. NL queries**: Queries containing `§` route through exact keyword matching — always use citation format for sections you know by name (`"CC-Py §Functions"`, `"Google §2.7"`). Queries without `§` route through **vector search** for improved semantic recall — write them as descriptive 5-10 word phrases (`"decorator pattern class method wrapping"`, `"generator delegation yield from"`, `"mutable default argument anti-pattern"`), not single tokens. Mix both types per session: 2-3 citation lookups + 1-2 NL phrases covers the typical Phase 1 budget.
- Cache returned excerpts in the Context Package; sub-agents receive the package, not raw MCP calls or file reads. This applies to all content — personas, templates, and standards sections, not just corpus excerpts.
- Use shorthand citations (`CC-Py §Functions.2`, `FP2e §Descriptors.1`, `DP-Py §Strategy`, `CC §Smells`) in plans and debates instead of quoting full examples.
- Debate should default to a normalized plan-delta packet rather than retransmitting all four full plans. Fall back to full-plan retransmission only when the normalized packet would lose critical code references.
- **Precedence**: `coding-standards.md` is the authoritative source. Where corpus examples conflict with the standards on typing, naming, or style, the standards win.

### File Roles

| File | Role | When to Modify |
|------|------|----------------|
| `CLAUDE.md` | Orchestration logic | Workflow changes only |
| `agents/*.md` | Auggie subagent definitions (YAML frontmatter + persona body) | Subagent tuning (regenerate from source personas after editing) |
| `editorial-review/personas/*.md` | Editorial voices (source for `ma-ed-*` subagents) | Persona tuning |
| `editorial-review/templates/*.md` | Editorial phase structure | Editorial phase redesign |
| `editorial-review/output-format/*.md` | Report schema | Output redesign |
| `code-review/personas/*.md` | Engineering perspectives (source for `ma-cr-*` subagents) | Agent role tuning |
| `code-review/templates/*.md` | Code review phase structure | Code review phase redesign |
| `code-review/coding-standards.md` | Unified standards (authoritative) | Standards updates |
| `~/.augment/code-review/code-inference/` | Pattern corpus (read-only reference) | Adding new corpora |
| `commands/*.md` | Slash commands (project-local) | Invocation changes — **after editing, sync to `~/.augment/commands/` (see sync note at top of each command file)** |

---

## Adding a New Editorial Persona

1. Create `editorial-review/personas/{name}.md` following the existing structure:
   - Identity (who they are and what they bring)
   - Editorial Lens (5 specific axes of critique)
   - What You Praise (4-5 patterns)
   - What You Critique (4-5 patterns)
   - Tone (how they deliver feedback)
2. Create the corresponding Auggie subagent file at `agents/ma-ed-{name}.md` with YAML frontmatter (name, description, tools) followed by the persona body mirrored from step 1
3. Update `CLAUDE.md` Phase 1 and Phase 2 steps to include the new subagent
4. Update `editorial-review/templates/debate.md` if the review label format needs adjustment
5. Update `editorial-review/templates/synthesis.md` Reviewer Highlights section

## Modifying an Editorial Phase

1. Edit the relevant template in `editorial-review/templates/`
2. Ensure placeholder patterns match what CLAUDE.md's composition logic produces
3. Test with a short writing sample

## Removing an Editorial Persona

1. Delete the persona file from `editorial-review/personas/`
2. Update `CLAUDE.md` to remove references
3. Update `editorial-review/templates/synthesis.md` Reviewer Highlights section

---

## Adding a Code Review Agent Role

1. Create a new persona file in `code-review/personas/{name}.md` following the existing structure (Review Focus, Engineering Lens, What You Praise, What You Critique, Tone)
2. Create the corresponding Auggie subagent file at `agents/ma-cr-{name}.md` with YAML frontmatter (name, description, tools) followed by the persona body mirrored from step 1
3. Update `commands/code-review.md` to invoke the new subagent in Phase 2 and Phase 3
4. Update `CLAUDE.md` workflow summary table and agent roles to include the new agent
5. Update `code-review/templates/synthesis.md` Agent Highlights section
6. Adjust the agent count references (currently 4 planning + 4 debate + 1 synthesis = 9)

## Modifying a Code Review Phase

1. Edit the relevant template in `code-review/templates/`
2. Ensure the slash command in `commands/code-review.md` matches
3. Test with a small code change request

---

## Quick Reference: What NOT To Do

### Editorial Boardroom

| Don't | Why |
|-------|-----|
| Add writing-type-specific templates | Personas are versatile editorial voices |
| Let personas see each other in Phase 1 | Independence is the point |
| Skip Phase 2 (debate) | Debate creates the synthesis value |
| Have the orchestrator write its own reviews | It orchestrates only |
| Hardcode persona text in CLAUDE.md | Persona files in `editorial-review/personas/` are source of truth |
| Add more than one debate round in v1 | Token budget; one round is sufficient |

### Code Review Board

| Don't | Why |
|-------|-----|
| Let agents see each other's plans in Phase 2 | Independence produces diverse approaches |
| Skip Phase 3 (debate) | Debate surfaces hidden trade-offs |
| Begin implementation before user approval | The user gates all code changes |
| Hardcode agent preambles in CLAUDE.md | Persona files in `code-review/personas/` are source of truth |
| Summarize the user's request in the Context Package | Pass it verbatim to preserve nuance |
| Abbreviate Phase 2 plans in Phase 3 debate prompts | Agents need full plans to cross-reference specific proposals; one-line summaries cause debate failures |
| Skip context gathering (Phase 1) | Agents need codebase grounding to be useful |
| Give Phase 3/4 sub-agents unconstrained MCP tool access | Debate and synthesis agents are fully stateless; live MCP dependencies in those phases cause silent degradation. Phase 2 planning agents have explicit per-guard caps — see Guard Canonical Definitions |

---

## Guard Canonical Definitions

Canonical guard strings for Phase 2 planning agent prompts in `commands/code-review.md`. Phase 3 debate and Phase 4 synthesis always use the strict guard (no tools).

**Tool-budget philosophy (2026-05-15 update):** All planning guards encourage tool use *by default* for any non-trivial external claim, library reference, or pattern question. The context package is a starting point, not a stopping point. Each guard caps at ≤5 distinct tool types per agent (the empirical accuracy ceiling per [TowardsAI production multi-agent tuning](https://pub.towardsai.net/i-spent-months-tuning-multi-agent-systems-in-production-most-of-the-advice-out-there-is-wrong-87d3840d2a93)).

### Claude Planning Guard (4 tool types, max 11 calls)

```
You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use view, launch-process, save-file, str-replace-editor, web-fetch, or web-search. You MAY use these MCP tools (≤5 distinct tools, per Anthropic SDK + production multi-agent research): codebase-retrieval (max 4 calls), review_search (max 3 calls), tavily_search (max 2 calls, search_depth=basic), resolve-library-id + query-docs (max 2 paired calls). Total max 11 calls. Use retrieval tools by default for any non-trivial external claim, library reference, or pattern question — the context package is a starting point, not a stopping point. Record source for every external fact cited.
```

### Implementer Planning Guard (5 tool types, max 14 calls)

```
You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use view, save-file, str-replace-editor, web-fetch, or web-search. You MAY use these tools (≤5 distinct tools): codebase-retrieval (max 4 calls), review_search (max 3 calls), launch-process for read-only commands grep/find/wc -l only (max 3 calls), tavily_search (max 2 calls, search_depth=basic), resolve-library-id + query-docs (max 2 paired calls). Total max 14 calls. Use retrieval tools by default for runtime/perf claims, framework behavior questions, or library-API verification — the context package is a starting point, not a stopping point.
```

### Augment Planning Guard (4 tool types, max 11 calls)

```
You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use view, launch-process, save-file, str-replace-editor, web-fetch, or web-search. You MAY use these MCP tools (≤5 distinct tools): codebase-retrieval (max 4 calls), review_search_structured (max 3 calls), tavily_search (max 2 calls, search_depth=basic), resolve-library-id + query-docs (max 2 paired calls). Total max 11 calls. Use retrieval tools by default for cross-file consistency checks, convention lookups, or library-pattern verification.
```

### Researcher Guard (4 tool types, max 16 calls; Context7 + playwright-cli first-class)

```
You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use view, save-file, or str-replace-editor. You MAY use these tools (≤5 distinct tools, all first-class for external retrieval): tavily_search + tavily_extract (max 6 combined; forbidden: tavily_map, tavily_crawl, tavily_research), resolve-library-id + query-docs (max 4 paired calls — PRIORITY for library/framework/SDK docs), launch-process for playwright-cli subcommands open/goto/snapshot/screenshot/close only (max 4 fetches — PRIORITY for JS-gated or auth-walled docs that Tavily/Context7 cannot reach), review_search (max 2 calls). Total max 16 calls. **Retrieval priority** (no longer strict-sequential — use the best tool for the source): Context7 first for any documented library/framework/SDK (it returns version-specific official docs with no rate-limit cost); Tavily for blog posts, RFCs, advisories, or content not in Context7; playwright-cli for JS-gated/auth-walled/SPA pages Tavily cannot crawl. playwright-cli: open <url> opens the browser AND navigates — do NOT call goto <url> immediately after open with the same URL; use goto only to navigate to a different URL mid-session. Always call playwright-cli close before ending a fetch session. Record source URL and retrieval method for every external fact cited.
```

### Strict Guard (Phase 3 debate + Phase 4 synthesis, all agents)

```
You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use view, launch-process, save-file, str-replace-editor, web-fetch, web-search, or any MCP tool — operate solely from the embedded context package below; the orchestrator has already retrieved everything you need.
```

### Hybrid/Local Variant Note

Ollama agents in `code-review-hybrid.md` and `code-review-local.md` always use the strict guard — Ollama has no tool access. For Claude fallback agents in the hybrid variant, substitute the strict guard with the appropriate context-extension planning guard above.
