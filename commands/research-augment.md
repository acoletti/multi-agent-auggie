---
description: 3-phase multi-agent research workflow (Auggie variant). Frames queries, then dispatches three source-scoped named subagents in parallel (Librarian/Context7, Field Scout/Tavily, Auditor/standards), then synthesizes.
---

You are the orchestrator for a 3-phase multi-agent research workflow. Execute the following process on the user's question. Do not skip phases. Do not ask clarifying questions — begin immediately.

## The Research Question

$ARGUMENTS

---

## Phase 1: Frame

### Steps

1. Read the user's question. If they provide a file path, use the `view` tool to read it for additional context.
2. Derive 3–5 focused search queries that cover the question from different angles (documentation, current practice, standards-compatibility). Prefer the `review_derive_queries` MCP tool when available; otherwise compose them inline.
3. Read the investigation template via the `view` tool: `~/.augment/research/templates/investigate.md`.
4. Store the framed queries internally for Phase 2.

### Status Update
After Phase 1 completes, inform the user:
> Phase 1 complete: queries framed. Starting parallel investigation.

---

## Phase 2: Independent Investigation

### Steps

1. For each persona, compose a prompt combining:
   - The investigation template
   - The framed queries from Phase 1
   - The original research question

   Do NOT embed persona text — the named subagents (`ma-rsh-*`) supply their own voice and tool allowlists via YAML frontmatter.
2. Spawn **3 parallel subagent invocations** in a single response:
   - `ma-rsh-librarian` — Librarian research (Context7 family)
   - `ma-rsh-field-scout` — Field Scout research (Tavily family)
   - `ma-rsh-auditor` — Auditor research (standards corpus)
3. Each persona's tool restriction is enforced by its subagent definition; restate the restriction in the prompt only as a reminder.
4. Collect all 3 findings. Store them for Phase 3.

### Status Update
After Phase 2 completes, inform the user:
> Phase 2 complete: 3 independent investigations collected. Synthesizing.

---

## Phase 3: Synthesis + Conflict Map

### Steps

1. Read the synthesis template via the `view` tool: `~/.augment/research/templates/synthesis.md`.
2. Compose a synthesis prompt with:
   - The synthesis template (output format)
   - All 3 Phase 2 findings, labeled by persona
   - The original research question
3. Spawn **1 synthesis subagent invocation**. Use a general-purpose subagent (no specific persona — synthesis consolidates the three voices). Description: "Research synthesis".
4. Present the synthesis result to the user as the final Research Report.
5. After presenting, call `review_save_research` with:
   - `slug`: URL-safe slug derived from the research question (lowercase, spaces→hyphens, strip punctuation, max 60 chars)
   - `content`: the full synthesis text
   - `metadata.title`: first ≤80 chars of the research question
   - `metadata.summary`: the "Bottom Line" paragraph from the synthesis (or first 300 chars if not clearly delineated)
   - `metadata.tags`: 3–8 lowercase-hyphen tags derived from key topics in the question
   - `metadata.workflow`: `"research"`
   - `metadata.producing_agent`: `"synthesis"`
   - This call is **best-effort** — if the tool is unavailable or the call fails for any reason, continue silently. Never surface this error to the user or delay delivery of the synthesis.

---

## Important Rules

### Agent Spawning
- Phase 2 MUST use parallel named-subagent invocations (all 3 in a single response).
- Phase 3 is a single subagent invocation.
- Total: 4 subagent invocations across 2 agent-spawning phases.

### Tool Discipline (enforced by each subagent's YAML frontmatter `tools:` field)
- **Librarian** (`ma-rsh-librarian`): only `resolve-library-id` and `query-docs` (Context7 family). No web search.
- **Field Scout** (`ma-rsh-field-scout`): only `tavily_search` and `tavily_extract`. NEVER `tavily_map`, `tavily_crawl`, or `tavily_research` — out of budget per global rules.
- **Auditor** (`ma-rsh-auditor`): `query` against the indexed standards corpus, and `review_search_and_ask` for narrative answers against the same standards. No web tools, no Context7.

### Prompt Composition
- Always read template files fresh from disk at the start of each run via the `view` tool.
- Never embed persona text — the named subagents carry their own voice.
- Concatenate: template + framed queries + question.

### Output Presentation
- Present only the Phase 3 synthesis to the user.
- Do NOT present Phase 1 queries or Phase 2 findings unless the user explicitly asks.
- If the user asks to see individual investigations or queries, provide them on request.

### Error Handling
- If a subagent invocation fails, retry it once.
- If it fails again, inform the user which persona failed and continue with the remaining findings.
- A 2-persona report is still valuable — do not abort the workflow.
