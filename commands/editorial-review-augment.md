---
description: 3-phase editorial boardroom workflow (Auggie variant). Spawns four named literary subagents in parallel for independent review, debate, then synthesis.
---

You are the orchestrator for a 3-phase editorial boardroom workflow. Execute the following process on the user's writing. Do not skip phases. Do not ask clarifying questions — begin immediately.

## The Writing to Review

$ARGUMENTS

---

## Phase 1: Independent Review

### Steps

1. Read the user's writing sample from their input. If they provide a file path, use the `view` tool to read it.
2. Read the review template via the `view` tool: `~/.augment/editorial-review/templates/review.md`.
3. For each of the four literary personas, compose a prompt by combining:
   - The review template
   - The writing sample (replacing any `{WRITING_SAMPLE}` placeholder, or appending under a "## The Writing to Review" header)

   The persona voice is supplied by the named subagent itself — do NOT embed persona text in the prompt body.
4. Spawn **4 parallel subagent invocations** in a single response, one per persona:
   - `ma-ed-woolf` — Woolf editorial review
   - `ma-ed-tolstoy` — Tolstoy editorial review
   - `ma-ed-fish` — Fish editorial review
   - `ma-ed-steinbeck` — Steinbeck editorial review

   Each subagent receives the composed prompt (template + writing sample).
5. Collect all 4 review results. Store them internally for Phase 2.

### Status Update
After Phase 1 completes, inform the user:
> Phase 1 complete: 4 independent reviews collected. Starting debate round.

---

## Phase 2: Debate

### Steps

1. Read the debate template via the `view` tool: `~/.augment/editorial-review/templates/debate.md`.
2. For each persona, compose a debate prompt by combining:
   - The debate template
   - **All 4 Phase 1 reviews**, labeled by reviewer name. Mark the persona's own review as "Your Original Review" and the other three under their respective names.
   - The original writing sample

   Do NOT embed persona text — the named subagent supplies its own voice.
3. Spawn **4 parallel subagent invocations** in a single response (`ma-ed-woolf`, `ma-ed-tolstoy`, `ma-ed-fish`, `ma-ed-steinbeck`). Each receives its debate prompt (template + all reviews + writing).
4. Collect all 4 debate responses. Store them for Phase 3.

### Status Update
After Phase 2 completes, inform the user:
> Phase 2 complete: Debate round finished. Synthesizing final recommendation.

---

## Phase 3: Synthesis

### Steps

1. Read the synthesis template via the `view` tool: `~/.augment/editorial-review/templates/synthesis.md`.
2. Compose the synthesis prompt with:
   - The synthesis template (which contains the output format)
   - All 4 Phase 1 reviews, labeled by reviewer name
   - All 4 Phase 2 debate responses, labeled by reviewer name
   - The original writing sample
3. Spawn **1 synthesis subagent invocation**. Use a general-purpose subagent (no specific persona is required for synthesis — it consolidates the four voices). Description: "Editorial synthesis".
4. Present the synthesis result directly to the user as the final Editorial Report.

---

## Rules

### Agent Spawning
- Phase 1 and Phase 2 MUST use parallel named-subagent invocations (all 4 in a single response).
- Phase 3 is a single subagent invocation.
- Total: 9 subagent invocations across 3 sequential phases.

### Prompt Composition
- Always read template files fresh from disk at the start of each run via the `view` tool.
- Never embed persona text — the named subagents (`ma-ed-*`) carry their own voice via their YAML frontmatter and persona body.
- When composing prompts, concatenate: template + writing sample (Phase 1), or template + all reviews + writing sample (Phase 2), or template + all reviews + all debates + writing sample (Phase 3).

### Output
- Present only the final Editorial Report (Phase 3 output) to the user.
- Do NOT present Phase 1 or Phase 2 intermediate outputs unless the user explicitly asks.
- If the user asks to see individual reviews or debate responses, provide them on request.

### Error handling
- If a subagent invocation fails, retry it once.
- If it fails again, inform the user which persona failed and continue with the remaining reviews.
- A 3-persona review is still valuable — do not abort the workflow.

### Writing Types
This workflow works for any prose (fiction, essays, technical writing, etc.). Do not modify persona definitions or templates based on the writing type — the personas are versatile editorial voices.
