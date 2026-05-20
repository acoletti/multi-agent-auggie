# Design Spec: Phase Broker Agent — MCP Blackboard for Inter-Phase Transport

**Date**: 2026-04-22
**Status**: Implemented
**Scope**: New agent role and MCP tools for routing cross-phase artifacts through review-context, reducing orchestrator context window pressure at phase boundaries
**Depends on**: Retrieval Agent (implemented 2026-04-21)

---

## Problem

The `/code-review-local` orchestrator accumulates artifacts across all 4 phases in its context window. After Phase 3, the orchestrator holds:

| Artifact | Tokens | Needed After Phase 3? |
|----------|--------|-----------------------|
| 4 persona texts | ~8K | No (already embedded in Phase 2 prompts) |
| 3 template texts | ~4K | Only synthesis template (~1.5K) |
| Full Context Package | ~3-5K | No (Phase 2 only) |
| Slim Context Package | ~1.4K | Yes (Phase 4) |
| 4 Phase 2 plan outputs | ~16K | No (normalized into delta packet) |
| Normalized Plan Delta Packet | ~0.8K | Yes (Phase 4) |
| 4 Phase 3 debate outputs | ~16K | Yes (Phase 4) |
| Retrieval agent JSON payload | ~3K | No (consumed in Phase 2) |
| Git status/log, project rules | ~1K | No |

**Total orchestrator window at Phase 4 entry: ~54K tokens.**
**Actually needed for Phase 4: ~20K tokens** (synthesis template + delta packet + 4 debate responses + slim context).

The ~34K token gap is dead weight — artifacts that served their purpose in earlier phases but persist because the orchestrator has no mechanism to shed them.

The Retrieval Agent (Phase 1) solved this for the gathering→planning boundary. The same pattern can solve it for the planning→debate and debate→synthesis boundaries.

---

## Solution

Introduce a **Phase Broker** agent role — a disposable, MCP-enabled sub-agent that reads cross-phase artifacts from a review-context blackboard, validates them, and returns a **manifest** (artifact keys + metadata) to the orchestrator. The orchestrator then reads the assembled artifacts directly via `review_read_artifact` and passes them to review agents. This manifest-only return contract keeps broker responses well under the 60KB `TRANSPORT_MAX_BYTES` cap on MCP tool responses.

The orchestrator stores phase outputs to the blackboard after each phase completes, then spawns a broker to validate and organize the next phase's inputs in a clean context window. Brokers are deployed only at the Phase 2→3 and Phase 3→4 boundaries — the Phase 1→2 boundary is already handled by the Retrieval Agent, and Phase 2 needs no broker because the orchestrator already holds personas and context packages from Phase 1.

Three new MCP tools (`review_store_artifact`, `review_read_artifact`, `review_clear_artifacts`) provide the blackboard. The Phase Broker is the only agent (besides the Retrieval Agent) permitted to call MCP tools.

### Agent Taxonomy (Updated)

| Agent Type | MCP Access | Context | Lifespan |
|-----------|-----------|---------|----------|
| Retrieval Agent | Full MCP | Disposable | Phase 1 only |
| Phase Broker | Blackboard MCP only | Disposable | Phase transitions |
| Review Agents | None | Stateless, prompt-only | Single phase |

---

## Design Decisions

### Option A3: Broker Agent (chosen)

Three options were evaluated for blackboard-based inter-phase transport:

- **A1 — All agents MCP-capable**: Every review agent reads its own context from the blackboard. Breaks the stateless guarantee. Adds 8+ MCP round-trips per run. Each agent needs error handling for MCP failures. Rejected.

- **A2 — Orchestrator reads from blackboard**: Orchestrator stores artifacts, then reads them back for prompt assembly. Data still flows through the orchestrator's window — saves nothing. Rejected.

- **A3 — Phase Broker agent**: Orchestrator stores artifacts to the blackboard via MCP. A disposable broker agent reads them, validates completeness, and returns a manifest (artifact keys + metadata). The orchestrator reads the actual artifacts via `review_read_artifact` and passes them to review agents. Extends the proven Retrieval Agent pattern. **Chosen.**

**Rationale**: A3 preserves the stateless review agent guarantee (debugging and retries remain trivial), isolates MCP dependencies to dedicated disposable agents, and reuses the architectural pattern already validated by the Retrieval Agent. The manifest-only return contract keeps broker responses under 2KB — well within the 60KB `TRANSPORT_MAX_BYTES` cap — while full prompt payloads (~98KB for 4 agents) would cause silent truncation.

### Blackboard vs. Session Store

The review-context MCP server already has session persistence (`review_save_session`, `review_resume_session`). The blackboard could reuse sessions or be a separate key-value store.

**Decision**: Separate artifact store, keyed by `(session_id, phase, agent_name)`. Sessions are for cross-run persistence (resume a review later). The blackboard is for intra-run transport (pass data between phases within a single review). Different lifecycles, different eviction rules.

### Fallback Contract

Every blackboard operation has an inline fallback:

| Operation | Happy Path | Fallback |
|-----------|-----------|----------|
| Store artifact | `review_store_artifact` | Orchestrator holds artifact in context (current behavior) |
| Broker reads artifacts | `review_read_artifact` | Orchestrator assembles prompts inline (current behavior) |
| Broker returns payload | Structured JSON | Orchestrator assembles prompts inline |

The fallback is always the current working behavior. A failed blackboard degrades to the current architecture — not to a broken state.

### When to Use the Broker

Not every phase transition needs a broker. The cost is one extra agent call (~10-15s latency). Use it only where the token savings justify the latency:

| Transition | Dead Weight | Broker Saves | Worth It? |
|-----------|------------|-------------|-----------|
| Phase 1→2 | ~14-27K | Already solved by Retrieval Agent | No (already handled) |
| Phase 2→3 | ~24K (plans + full context) | ~24K | **No** — orchestrator already holds personas + context from Phase 1; broker adds latency without new value |
| Phase 3→4 | ~16K (plans, now superseded) | ~16K | Yes — significant |

**Decision**: Deploy brokers at Phase 2→3 and Phase 3→4 only. The Phase 2→3 broker stores artifacts and clears stale ones but does not assemble prompts (the orchestrator already has personas and context). The Phase 3→4 broker validates artifact completeness and returns a manifest for synthesis prompt assembly. Total agent count remains at 12 — brokers replace inline orchestrator work at phase boundaries, not additional calls on top.

---

## New MCP Tools

### `review_store_artifact`

Stores a named artifact in the blackboard for the current session.

```typescript
{
  session_id: string,
  artifact_key: string,    // e.g. "phase2/claude_plan", "phase3/augment_debate"
  artifact_value: string,  // the full text content
  metadata?: {
    phase: number,
    agent_name?: string,
    token_estimate?: number
  }
}
```

Returns: `{ stored: true, key: string, chars: number }`

### `review_read_artifact`

Reads one or more artifacts from the blackboard.

```typescript
{
  session_id: string,
  artifact_keys: string[],  // e.g. ["phase2/claude_plan", "phase2/implementer_plan", ...]
}
```

Returns: `{ artifacts: { [key: string]: string | null }, missing: string[] }`

### `review_clear_artifacts`

Evicts artifacts by key prefix at phase boundaries. Prevents stale artifact leakage across phases.

```typescript
{
  session_id: string,
  prefix: string  // e.g. "phase2/" to clear all Phase 2 artifacts
}
```

Returns: `{ cleared: string[], count: number }`

The orchestrator calls this after storing phase outputs and before spawning the next broker. For example, after Phase 2 plans are stored and normalized, `clearArtifacts("context/full")` evicts the Full Context Package (no longer needed after planning).

### Storage Implementation

Artifacts are stored in-memory with the same lifecycle as the review-context session store. They are evicted when the session is deleted or the server restarts. No disk persistence needed — artifacts are ephemeral intra-run data.

**Size guard**: Each artifact is capped at 100K characters. Total per session capped at 500K characters. These limits are generous — a typical review generates ~80K characters of artifacts across all phases.

---

## Phase Broker Prompt Template

Location: `commands/prompts/phase-broker.md`

The broker receives:
- A session ID
- A list of artifact keys to validate
- An assembly instruction (which artifacts map to which agents)
- The phase type (debate or synthesis)

It returns a **manifest-only** JSON payload (~2KB) — artifact keys and metadata, not content:

```json
{
  "status": "ok | partial | failed",
  "manifest": {
    "claude": ["phase3/normalized_deltas", "phase3/digest/claude", "context/slim", "templates/debate"],
    "implementer": ["phase3/normalized_deltas", "phase3/digest/implementer", "context/slim", "templates/debate"],
    "augment": ["phase3/normalized_deltas", "phase3/digest/augment", "context/slim", "templates/debate"],
    "researcher": ["phase3/normalized_deltas", "phase3/digest/researcher", "context/slim", "templates/debate"]
  },
  "warnings": [],
  "metadata": {
    "artifacts_validated": 12,
    "total_chars_available": 45000,
    "missing_artifacts": []
  }
}
```

The orchestrator receives the manifest, reads the listed artifacts via `review_read_artifact`, and assembles prompts for review agents. The broker validates completeness and determines artifact-to-agent mapping, but never returns the artifact content itself — this keeps the broker response well under the 60KB `TRANSPORT_MAX_BYTES` cap.

**Why manifest-only**: 4 assembled prompts serialize to ~98KB each (persona + template + context + deltas). Returning full content would exceed the 60KB transport cap, causing silent truncation. The manifest pattern moves content retrieval to direct `review_read_artifact` calls, which return one artifact at a time within limits.

---

## Workflow: `/code-review-local` with Phase Broker

### Phase 1: Context Gathering (unchanged)
- Orchestrator reads personas + templates (fixed paths)
- Spawns Retrieval Agent → returns context packages JSON
- Orchestrator stores context packages to blackboard:
  - `context/full` → Full Context Package
  - `context/slim` → Slim Context Package
  - `context/standards` → coding standards sections

### Phase 2: Independent Planning (no broker)

- Orchestrator already holds personas + templates + Full Context Package from Phase 1.
- Orchestrator assembles 4 planning prompts inline (current behavior — no broker needed).
- Orchestrator spawns 4 planning agents with assembled prompts.
- Orchestrator stores plan outputs to blackboard:
  - `phase2/claude_plan`, `phase2/implementer_plan`, `phase2/augment_plan`, `phase2/researcher_plan`

### Phase 2→3 Transition

- Orchestrator calls `review_normalize_plans` + `review_build_persona_digests` (lightweight MCP calls, not worth brokering).
- Orchestrator stores results to blackboard:
  - `phase3/normalized_deltas` → Normalized Plan Delta Packet
  - `phase3/digest/claude`, `phase3/digest/implementer`, `phase3/digest/augment`, `phase3/digest/researcher` → persona digests
- Orchestrator stores shared artifacts:
  - `context/slim` → Slim Context Package (if not already stored)
  - `templates/debate` → debate template text
- Orchestrator calls `review_clear_artifacts("context/full")` — Full Context Package is no longer needed after planning.
- Orchestrator calls `review_clear_artifacts("phase2/")` — raw plans are superseded by normalized deltas.

### Phase 3: Debate

- **Broker validates**: Orchestrator spawns Phase 3 Broker. Broker reads artifact keys, validates completeness, returns manifest mapping artifacts to agents.
- Orchestrator reads artifacts via `review_read_artifact` using the manifest, assembles 4 debate prompts.
- Orchestrator spawns 4 debate agents with assembled prompts.
- Orchestrator stores debate outputs to blackboard:
  - `phase3/claude_debate`, `phase3/implementer_debate`, `phase3/augment_debate`, `phase3/researcher_debate`
- Orchestrator stores synthesis template: `templates/synthesis`
- Orchestrator calls `review_clear_artifacts("phase3/digest/")` and `review_clear_artifacts("phase3/normalized_deltas")` — debate inputs no longer needed.

### Phase 3→4 Transition

- **Broker validates**: Orchestrator spawns Phase 4 Broker. Broker validates all 4 debate outputs + `context/slim` + `templates/synthesis` are present, returns manifest.
- Orchestrator reads artifacts via `review_read_artifact`, assembles 1 synthesis prompt.
- Orchestrator spawns 1 synthesis agent with assembled prompt.

### Agent Call Budget

| Phase | Current (no broker) | With Broker |
|-------|-------------------|-------------|
| 1. Context Gathering | 1 (retrieval) | 1 (retrieval) |
| 2. Planning | 4 (review) | 4 (review) — no broker needed |
| 2→3 Transition | 0 (orchestrator inline) | 1 (broker validates + manifest) |
| 3. Debate | 4 (review) | 4 (review) |
| 3→4 Transition | 0 (orchestrator inline) | 1 (broker validates + manifest) |
| 4. Synthesis | 1 (review) | 1 (review) |
| **Total** | **10** | **12** |

2 additional agent calls at phase boundaries (~20-25s additional latency), ~34K fewer tokens in the orchestrator window. Brokers replace inline orchestrator assembly work — the review agent count is unchanged.

---

## Orchestrator Context Window Comparison

| Metric | Current (no broker) | With Broker |
|--------|-------------------|-------------|
| Peak orchestrator tokens (at Phase 4) | ~54K | ~20K |
| Persistent dead weight | ~34K | ~0 |
| Artifacts that cross orchestrator window | All | Broker manifests (~2K each) + `review_read_artifact` results (on demand) |
| Phase 2 plans in orchestrator | 4 full plans (~16K) | Evicted after normalization via `review_clear_artifacts` |
| Full Context Package after Phase 2 | Persists (~4K) | Evicted via `review_clear_artifacts("context/full")` |

---

## Implementation Plan

### Step 1: MCP Tools (review-context-mcp)

Add `review_store_artifact`, `review_read_artifact`, `review_clear_artifacts` to `review-context-mcp/src/index.ts`. In-memory store keyed by `(session_id, artifact_key)`. Size guards. `review_clear_artifacts` takes a prefix and evicts matching keys.

### Step 2: Phase Broker Prompt Template

Create `commands/prompts/phase-broker.md` with:
- Role definition
- Input variables (session_id, artifact_keys, assembly_type, template_name)
- Assembly instructions per phase type (planning, debate, synthesis)
- Return contract JSON schema
- Failure rules (same pattern as retrieval agent)

### Step 3: Command File Update

Modify `commands/code-review-local.md` to:
- Store artifacts after each phase
- Spawn broker agents at phase transitions
- Parse broker payloads
- Fall back to inline assembly if broker fails

### Step 4: Documentation

Update AGENTS.md (agent taxonomy, data flow), CLAUDE.md (agent count 10→12 with brokers), design spec (this document → Implemented).

---

## Fallback Behavior Matrix

| Failure | Detection | Fallback | User Impact |
|---------|----------|----------|-------------|
| `review_store_artifact` fails | MCP error response | Orchestrator holds artifact in context | None — current behavior |
| `review_read_artifact` fails | Broker returns `status: "failed"` | Orchestrator assembles prompts inline | None — current behavior |
| Broker agent call fails | Agent tool error | Orchestrator assembles prompts inline | ~10s wasted on failed broker |
| Broker returns malformed JSON | Parse error | Orchestrator assembles prompts inline | ~10s wasted on failed broker |
| All brokers fail | 2 consecutive fallbacks | Effectively running current architecture | None — transparent degradation |

The blackboard is an optimization layer. The workflow is never worse than the current implementation — only faster (fewer tokens) or the same (fallback).

---

## Token Budget Analysis

### Per-Run Savings

| Artifact | Chars | Tokens (est.) | Phases It Persists | Dead Weight |
|----------|-------|---------------|-------------------|-------------|
| 4 Phase 2 plans | ~48K | ~16K | Phases 3-4 | ~32K token-phases |
| Full Context Package | ~12K | ~4K | Phases 3-4 | ~8K token-phases |
| 4 persona texts | ~24K | ~8K | Phases 3-4 (already embedded) | ~16K token-phases |
| Retrieval payload | ~8K | ~3K | Phases 2-4 | ~9K token-phases |

**Total dead weight eliminated**: ~40K tokens from the orchestrator window at peak.

### Cost of Brokers

| Broker | Input Tokens | Output Tokens | Latency |
|--------|-------------|---------------|---------|
| Phase 3 Broker | ~8K (artifact key reads + validation) | ~0.5K (manifest JSON) | ~10s |
| Phase 4 Broker | ~6K (artifact key reads + validation) | ~0.5K (manifest JSON) | ~8s |

Broker I/O is minimal because brokers return manifests (~2KB), not assembled prompts. The orchestrator reads artifacts directly via `review_read_artifact` — those reads flow through MCP but are on-demand and per-artifact, staying well within the 60KB transport cap.

**Net effect**: +~15K broker I/O (disposable windows), -~34K orchestrator dead weight (permanent savings). The orchestrator savings compound across phases; broker tokens are discarded after each transition.

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Broker adds latency without meaningful token savings on small reviews | LOW | LOW | Brokers are lightweight (manifest-only, ~10s each); always deploy — no size-threshold gate needed |
| Artifact store memory pressure on large repos | LOW | LOW | 500K cap per session; artifacts are strings, not parsed objects |
| Stale artifacts leak across phases | LOW | MED | `review_clear_artifacts` at each phase boundary; broker validates artifact freshness via manifest |
| Broker manifest references missing artifacts | LOW | MED | Manifest includes `missing_artifacts` list; orchestrator validates before spawning review agents |
| Dual-agent MCP access (retrieval + broker) complicates debugging | LOW | LOW | Both agent types return structured JSON with metadata; failures are traceable |
| Blackboard becomes a hidden dependency that masks orchestrator bugs | MED | MED | Fallback path exercises the current (non-broker) code path; integration tests run both paths |

---

## Known Limitations

- **2 extra agent calls**: 10→12 agents per run. At ~$0.02/agent call, this adds ~$0.04/run. Acceptable for the token savings.
- **Manifest indirection**: The orchestrator must call `review_read_artifact` after receiving a broker manifest — an extra round-trip vs. direct content return. This is the cost of staying under the 60KB transport cap.
- **No streaming**: Broker returns the full manifest at once. Streaming artifact keys to the orchestrator is out of scope.
- **In-memory only**: Blackboard artifacts don't survive server restarts. This is intentional — the blackboard is for intra-run transport, not persistence. Session persistence handles cross-run state.
- **`review_clear_artifacts` is prefix-based**: Glob patterns (e.g., `phase3/*_digest`) are not supported in v1. Use exact prefix matching; store related artifacts under a common prefix for clean eviction.

## Out of Scope

- Making review agents MCP-capable (A1) — rejected, breaks stateless guarantee
- Orchestrator-side blackboard reads (A2) — rejected, no token savings
- Compressing artifacts before storage — the blackboard is a transport layer, not a compression layer
- Cross-run artifact caching — sessions handle this
- Broker for Phase 1→2 — already solved by the Retrieval Agent
- Broker for Phase 2 planning — orchestrator already holds all inputs from Phase 1
- `review_list_artifacts` — YAGNI; `review_store_artifact` + `review_read_artifact` + `review_clear_artifacts` are sufficient
- Broker returning full assembled prompts — exceeds 60KB TRANSPORT_MAX_BYTES; manifest-only pattern is required
