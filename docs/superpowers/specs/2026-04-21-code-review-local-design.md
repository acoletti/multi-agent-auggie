# Design Spec: `/code-review-local` — LLM-Assisted Context Processing

**Date**: 2026-04-21
**Status**: Implemented
**Scope**: New slash command variant with server-side LLM tools for token-optimized code review

---

## Problem

The existing `/code-review` workflow consumes ~58K input tokens per run. The dominant cost is context package replication: the Full Context Package (~5K tokens) is sent to all 4 Phase 2 agents, and the Slim Context Package (~1.4K tokens) is sent to all 4 Phase 3 agents plus synthesis. Additional orchestrator tokens are spent on inline text transformations: manually extracting plan deltas, trimming persona files, formulating retrieval queries, and summarizing external documentation.

## Solution

Offload token-expensive text transformations to the review-context MCP server's LLM tools. Four new server-side tools handle query derivation, context summarization, plan normalization, and persona digestion — reducing orchestrator token consumption and improving consistency across runs.

This is exposed as `/code-review-local` and coexists with the original `/code-review`.

## Design Decisions

### Architecture: Server-Side LLM Tools

Instead of local Ollama condensation (explored in the original design draft), the implementation uses the Augment LLM backend via four new MCP tools registered in `review-context-mcp/src/index.ts`. Each tool is built as a handler factory in `llm-tools.ts` that receives an `LlmClient` instance.

**Rationale**: Server-side tools eliminate the local Ollama dependency, provide consistent behavior across machines, and enable the orchestrator to call them like any other MCP tool rather than shelling out to a script.

### Tool Inventory

| Tool | Factory | Purpose | Phase |
|------|---------|---------|-------|
| `review_derive_queries` | `createDeriveQueriesHandler` | Generate focused retrieval queries from user request | Phase 1 (Step 2) |
| `review_summarize_context` | `createSummarizeContextHandler` | Compress text to a character budget | Phase 1 (Steps 5, 7) |
| `review_normalize_plans` | `createNormalizePlansHandler` | Extract compact plan deltas for debate | Phase 3 (pre-spawn) |
| `review_build_persona_digests` | `createBuildPersonaDigestsHandler` | Extract compact persona digests for debate | Phase 3 (pre-spawn) |

### Shared Infrastructure

- **`LlmClient`** (`llm-client.ts`): Wraps Augment's LLM backend via Vercel AI SDK v5. Maps `maxTokens` → `maxOutputTokens`. Resolves credentials from env vars or `resolveAugmentCredentials()`. Configurable via `REVIEW_LLM_DEFAULT_MODEL`, `REVIEW_LLM_TIMEOUT_MS`, `REVIEW_LLM_DEBUG`.

- **`toErrorResult`** (`llm-tools.ts`): Canonical MCP error builder. Returns `{ content: [{ type: "text", text: "Error: ..." }], isError: true }`. Used by all 17 tool handlers (4 factory + 13 inline).

- **`tryParseJson`** (`llm-tools.ts`): Discriminated-union parser for LLM responses. Strips markdown fences (first block only), attempts `JSON.parse`, returns `{ ok: true, text }` or `{ ok: false, text }`. Used by `normalize_plans`, `derive_queries`, and `build_persona_digests`.

### What Gets Processed Server-Side

1. **Query derivation** (Phase 1): User request → focused semantic + citation queries for codebase and corpus search
2. **External doc summarization** (Phase 1): Raw Tavily/Context7/cross-repo results → character-budgeted summaries with preserved keywords
3. **Code excerpt condensation** (Phase 1): Raw `focused_code_excerpts` → compressed version via `review_summarize_context` at 60% of original character count
4. **Plan normalization** (Phase 3): 4 full Phase 2 plans → compact delta packet (~200 tokens/plan) preserving Problem, Solution, Key files/symbols, Steps, Risks, Priority
5. **Persona digestion** (Phase 3): 4 full persona definitions → compact digests keeping Review Focus, Engineering Lens, What You Praise, What You Critique, Tone

### What Passes Through Unchanged

- Templates (plan, debate, synthesis)
- Coding standards sections
- Corpus citations
- Slim Context Package (debate/synthesis tiers) — already within budget

### Fallback Strategy

All four LLM tools are fail-safe. On any failure (API unavailable, timeout, non-JSON response), the orchestrator falls back to manual inline processing — the same approach used by the standard `/code-review` command. A code review with full-token inline processing is always better than no code review.

---

## File Layout

| File | Type | Purpose |
|------|------|---------|
| `commands/code-review-local.md` | New | Slash command — variant of `code-review.md` with LLM tool steps |
| `review-context-mcp/src/llm-client.ts` | New | LlmClient wrapper for Augment LLM backend |
| `review-context-mcp/src/llm-tools.ts` | New | Handler factories + `toErrorResult` + `tryParseJson` |
| `review-context-mcp/src/index.ts` | Modified | 4 new tool registrations, error handling consolidated to `toErrorResult` |
| `review-context-mcp/test/llm-client.test.js` | New | 4 tests for LlmClient contracts |
| `review-context-mcp/test/llm-tools.test.js` | New | 18 tests for handler + parser contracts |
| `AGENTS.md` | Modified | Document MCP toolchain and data flow |
| `CLAUDE.md` | Modified | Add workflow table entry |

### Key Contracts

1. **ParseResult discriminated union**: `{ ok: true; text: string } | { ok: false; text: string }` — enables TypeScript control-flow narrowing. Every consumer of `tryParseJson` handles both paths.

2. **toErrorResult propagation**: All 17 tool handlers use `toErrorResult(err)` for error paths. The 4 factory handlers use it internally; the 13 inline handlers import it from `llm-tools.ts`.

3. **maxTokens → maxOutputTokens mapping**: `LlmClient.generate()` maps `options.maxTokens` to Vercel AI SDK v5's `maxOutputTokens` parameter. All callers pass `maxTokens`; the mapping is centralized.

4. **Zod schema ↔ handler signature alignment**: Each tool's Zod schema defines the exact shape that its handler factory receives. The 4 LLM tools use factory-returned handlers; alignment is verified by TypeScript compilation.

5. **Timeout and maxTokens clamp**: Default timeout 30s (configurable via `REVIEW_LLM_TIMEOUT_MS`). `MAX_OUTPUT_TOKENS = 8192` ceiling in summarize handler (unreachable given Zod max `target_chars=20000` → computed max ~6667).

---

## Differences from `/code-review`

| Aspect | `/code-review` | `/code-review-local` |
|--------|---------------|---------------------|
| Query derivation | Manual by orchestrator | `review_derive_queries` |
| External doc summarization | Manual by orchestrator | `review_summarize_context` |
| Code excerpt condensation | None (full excerpts) | `review_summarize_context` at 60% budget |
| Plan normalization (Phase 3) | Manual extraction | `review_normalize_plans` |
| Persona digestion (Phase 3) | Manual trimming | `review_build_persona_digests` |
| LLM dependency | None (beyond sub-agents) | Augment API (fail-safe) |
| Phase structure | 4 phases, 9 agents | 4 phases, 10 agents (+ retrieval agent) |

---

## Phase 1 Retrieval Agent

**Added post-implementation** to reduce orchestrator context window waste.

### Problem

All Phase 1 MCP tool results (raw Augment retrieval, Tavily JSON, Context7 docs, board bundle builder_input, corpus citations) persist in the orchestrator's context window across all 4 phases. This adds ~14-27K tokens of intermediate output that serves no purpose after context package assembly.

### Solution

Split Phase 1 into orchestrator pre-spawn (small fixed reads) and a Retrieval Agent (all dynamic MCP work). The retrieval agent runs in a disposable context window and returns one JSON payload with assembled context packages.

### What Stays with the Orchestrator

- Resolve repo root, git status/log (~1K tokens, needed for orchestrator decisions)
- Read 4 persona files + 3 templates (~28K chars, fixed known paths, needed verbatim in Phases 2-4)

### What Moves to the Retrieval Agent

- Session check/resume
- Query derivation (`review_derive_queries`)
- Codebase probe (`mcp__codebase-retrieval__codebase-retrieval`)
- Infrastructure index (`review_index_files`)
- Corpus queries (`mcp__code-inference-query__query`)
- External docs (Tavily, Context7, augment-remote) + summarization
- Board bundle (`review_prepare_board_context`)
- Code excerpt condensation (`review_summarize_context`)
- Standards retrieval
- Context package assembly
- Session save

### Return Contract

```json
{
  "status": "ok | partial | failed",
  "session_id": "string | null",
  "context_packages": {
    "full": "assembled Full Context Package markdown",
    "slim": "assembled Slim Context Package markdown"
  },
  "coding_standards_sections": "relevant sections only",
  "warnings": [],
  "errors": [],
  "metadata": { "session_resumed": false, "total_mcp_calls": 0, ... }
}
```

### Token Savings

| Metric | Without Retrieval Agent | With Retrieval Agent |
|--------|------------------------|---------------------|
| Orchestrator Phase 1 footprint | ~32-45K tokens | ~18-24K tokens |
| Persistent waste across Phases 2-4 | ~14-27K tokens | 0 |

### Files

- Prompt template: `commands/prompts/phase1-retrieval-agent.md`
- Command integration: Phase 1 of `commands/code-review-local.md`

---

## Known Limitations

- **Dual-package type hazard**: `@ai-sdk/provider@3.0.8` (auggie-sdk) vs `@ai-sdk/provider@2.0.1` (ai@5). Structurally identical `LanguageModelV2` but nominally incompatible. Suppressed with `@ts-expect-error`. Safe at runtime (duck-typing). Tracked with inline TODO.
- **MAX_OUTPUT_TOKENS ceiling**: 8192 is unreachable given current Zod constraints. Serves as a safety net if Zod ranges are widened.
- Local Ollama remains available as a fallback for the Researcher's external documentation lookups when cloud tools are unavailable — but it is not used for the core condensation pipeline.

## Out of Scope

- Condensing the Slim Context Package (debate/synthesis) — already within budget
- Condensing persona text or templates — these are structured review assets, not raw code
- Replacing sub-agent cloud calls with local models — local models lack reasoning depth for planning/debate
- Modifying the existing `/code-review` command — it remains unchanged as the baseline
