# `/code-review-ollama` Design

**Date:** 2026-05-03
**Status:** Revised post-board-review (session `code-review-ollama-design-review-2026-05-03`) — ready for implementation plan
**Related commands:** `/code-review` (Claude), `/code-review-local` (Ollama via raw `ollama run`), `/code-review-hybrid` (Ollama plans/debates + Claude synthesis)

---

## Background

Claude Code can be launched with a local Ollama model as the backing LLM via `ollama launch claude` (Ollama >= 0.15) or by setting `ANTHROPIC_BASE_URL=http://localhost:11434`. When launched this way, every Agent tool call routes through Ollama — including subagents spawned by `/code-review`. Subagents inherit the Ollama backing model **and retain full Claude Code tool access** (Read, Bash, MCP tools), unlike `/code-review-local` which uses raw `ollama run` with no tool access.

Empirical observation (run on 2026-05-03): launching Claude Code via Ollama and running `/code-review` completed all four phases successfully with zero Anthropic API token usage and zero tool-calling issues.

This document specifies a new `/code-review-ollama` command that adds Ollama-specific guardrails and a verification mechanism so this execution mode can be tested and trusted as a first-class variant.

### Foundational runtime constraints

Two upstream constraints shape the design and must be addressed explicitly:

1. **All subagents inherit the orchestrator's backing model** (anthropics/claude-code#38698, 2026-03-25 — "won't fix in 2.1, tracking 2.2"). Per-subagent provider routing is not shipped in Claude Code v2.1.x. Under `ollama launch claude`, every Agent tool invocation — retrieval agent, two phase brokers, four planners, four debaters, synthesis — runs against the local Ollama model. There is no in-session escape hatch to Anthropic for any single subagent.

2. **Subagents do NOT inherit MCP server credentials** (anthropics/claude-code#38712, closed 2026-04-30 as "won't fix in 2.1"). The Researcher persona subagent cannot reliably call Tavily/Context7 from inside its Phase 2/3 execution. The orchestrator must embed retrieved external doc text in the Researcher subagent prompt rather than delegating the fetch.

## Goals

1. Provide a command that is reliable when run via `ollama launch claude`, with explicit pre-flight checks and prompt-format guards.
2. Provide a verification mechanism (artifact + script + fixture) that proves a run completed all four phases under Ollama, without log-scraping.
3. Reuse all existing infrastructure (personas, templates, brokers, blackboard) so the variant evolves with the rest of the code-review family.
4. Eliminate silent-corruption failure modes — thinking-residue contamination, num_ctx misdetection, mid-run model swap — via explicit assertions that fail loud.

## Non-goals

- Auto-detecting Ollama mode inside `/code-review` (rejected — keeps the existing 320-line orchestrator simple).
- An Ollama-launch variant of `/code-review-implement` (separate scope; existing `-local` and `-hybrid` implementer commands cover that side via raw `ollama run`).
- Automating `ollama launch claude` from a script (interactive, out of scope).
- Comparing synthesis quality between modes (qualitative; not part of the structural contract).

---

## Architecture

`/code-review-ollama` is `/code-review` plus targeted additions. All four review personas, templates, brokers, and the blackboard are unchanged. The same 4-phase flow (context → 4 plans → 4 debates → 1 synthesis), the same 12 agent calls, and the same retrieval/broker structure remain.

The additions:

1. **Pre-flight check** (extracted to `~/.claude/code-review/scripts/preflight_cro.sh`).
2. **Local-agent prompt prefix** prepended to every subagent prompt, referencing a shared **strip contract** at `~/.claude/code-review/prompts/local-agent-strip-contract.md`.
3. **Substitution-override token budgets** passed to `review_prepare_board_context` and `review_normalize_plans`.
4. **Post-run verification artifact** (`meta/verification`) with typed schema.
5. **Single-session-per-host invariant** enforced by a lockfile, plus `keep_alive` warm-up to prevent mid-run model eviction.
6. **Researcher persona doc-text embedding** — orchestrator embeds Tavily/Context7 results in the Researcher subagent prompt (workaround for #38712).

The verification artifact (#4) is also added to `/code-review` with the same shape but `launch_mode: "anthropic"`, so the cross-mode parity script can read the same key from both commands. Per §4.1, this is implemented as a single atomic write with a transaction key (multi-field payload), not as multiple commits.

A shared **thinking-strip contract** is back-ported to `/code-review-local` (which already does its own stripping in `run_local_agent.sh`) and to `/code-review` so all three commands reference the same source-of-truth file via `<!-- SYNC: -->` markers.

## Pre-flight check

Lives in `~/.claude/code-review/scripts/preflight_cro.sh` (extracted to match `run_local_agent.sh` `verb_noun.sh` convention with a `§15`-style header docstring). The orchestrator invokes it as a single Bash call before Phase 1. Six checks in order:

1. **Verify Ollama-launched session.** Parse `$ANTHROPIC_BASE_URL` host:port; abort if port is not `11434`. Use Python's `urllib.parse` to handle `localhost`, `127.0.0.1`, `0.0.0.0`, and IPv6 `[::1]:11434`. Abort with: `This command requires Claude Code to be launched via 'ollama launch claude'. Detected ANTHROPIC_BASE_URL=<value>. For Anthropic-API runs, use /code-review instead.`

2. **Verify Ollama daemon is up.** `curl -sf http://$HOST:11434/api/tags >/dev/null`. On failure: `Ollama daemon not reachable at $HOST:11434. Run: ollama serve (or restart Ollama.app) — then retry.`

3. **Force-load and identify backing model.** Send a single 1-token completion via `POST /v1/messages` (Anthropic-compat shim) to force model load — `ollama launch claude` does not guarantee a warm model before first request. Then `curl -s http://$HOST:11434/api/ps` and parse the `models` field. Abort if empty: `No model currently loaded after force-load probe. Re-launch with: ollama launch claude --model <model-id>.` Capture: model name, parameter_size, quantization.

4. **Resolve `num_ctx` authoritatively.** `curl -s http://$HOST:11434/api/show -d '{"model":"<model>"}'` and parse JSON with a fallback chain:
   - First: `parameters.num_ctx`
   - Second: `model_info[].context_length` where the key matches the model family (`llama.context_length`, `qwen2.context_length`, `qwen3.context_length`, etc.)
   - Third: any single `context_length` key in `model_info`
   - Fourth: fail closed — abort with `Could not resolve num_ctx for <model>. /api/show response did not contain parameters.num_ctx or model_info[].context_length.`

   If resolved value is below 32768, **warn (do not abort)**: `Backing model context window is <N> tokens. /code-review-ollama uses up to 12000 for planning context. Run will proceed but may truncate.`

5. **Lockfile guard.** Acquire `/tmp/code-review-ollama.lock` via `flock -n`. On contention: `Another /code-review-ollama run is in progress (lock held by PID <pid>). Wait or kill that run.` Releases on script exit (orchestrator wraps with `trap`).

6. **MCP smoke test.** Call `mcp__review-context__review_status`. If errors or returns `Active: false`, abort with: `review-context MCP server not responding. Restart Claude Code or check MCP server logs.`

Capture also: `ollama --version` and `claude --version` for the verification artifact.

If all six pass, write the `meta/preflight` artifact (see Verification Artifact Schema below) and print: `Pre-flight OK. Backing model: <name> (<parameter_size>, <quantization>, num_ctx=<value>). Starting Phase 1.`

### Pre-flight exit-code contract

- `0` — all checks pass; preflight artifact written.
- `1` — recoverable failure (daemon not running, model not loaded, lock held). Specific stderr message guides remediation. No artifact written.
- `2` — fatal misconfiguration (BASE_URL not Ollama, MCP server down). No artifact written.

### Keep-alive on phase entry

To prevent mid-run model eviction (`OLLAMA_KEEP_ALIVE_DEFAULT` may evict between phases under memory pressure), the orchestrator sends `POST /api/generate` with `{"model": "<name>", "keep_alive": "30m", "prompt": ""}` at:
- End of pre-flight (initial warm)
- Start of Phase 2
- Start of Phase 3
- Start of Phase 4

Each call also re-queries `/api/show` and compares the resolved `num_ctx` and `parameter_size` against the preflight snapshot. On mismatch (mid-run model swap), record a warning in `meta/verification` and continue with the new resolved value.

## Local-agent prompt prefix and shared strip contract

A shared file at `~/.claude/code-review/prompts/local-agent-strip-contract.md` defines the thinking-strip patterns used by every command in the family (CRO, CRL, CR). Format:

```
<!-- SYNC: Source of truth is commands/prompts/local-agent-strip-contract.md — deploy copy to $HOME/.claude/code-review/prompts/local-agent-strip-contract.md -->
# Local-Agent Output Strip Contract

The following residue patterns must be removed from local-model output before any downstream consumer (broker, blackboard, debate prompt, synthesis prompt) reads it. Apply non-greedy, global, in this exact order:

1. `<think>[\s\S]*?</think>` — Qwen3 base thinking blocks
2. `Thinking\.\.\..*?\.\.\.done thinking\.` — Qwen3 plain-text thinking markers (with dotall flag)
3. `<\|channel\|>analysis<\|message\|>[\s\S]*?<\|(end|message)\|>` — harmony-channel reasoning emitted by some Qwen3 builds shipped after 2026-01-15

After stripping, assert that NONE of these substrings remain: `<think`, `</think`, `<|channel|`, `Thinking...`. If any remains, fail loud — do not silently pass through.
```

This file is referenced by:
- `~/.claude/code-review/scripts/run_local_agent.sh` (sed strip + post-strip grep assertion replaces the current single-pattern strip)
- `~/.claude/commands/code-review-ollama.md` (orchestrator-side strip applied to each Agent tool result before storing to blackboard or passing to brokers)
- `~/.claude/commands/code-review-local.md` (back-port reference; existing logic in `run_local_agent.sh` is the implementation)
- `~/.claude/commands/code-review.md` (back-port reference; for defense-in-depth — Anthropic-API outputs should never have these patterns but the assertion is a cheap sanity check)

The local-agent prompt prefix prepended to every CRO subagent prompt:

```
You are running on a local model. Constraints:
- Follow the output template structure EXACTLY. Do not add or remove sections.
- Be concise. Skip preamble, meta-commentary, and "I think..." framing.
- Use the exact section headers and numbering shown in the template.
- Cite specific filenames and line numbers when referenced in the context package.
- Do not produce a "thinking" trace, internal monologue, or scratchpad in your output.
```

Note: the per-command full prefix is NOT factored into the shared file. `/code-review-hybrid` has Claude-fallback availability that diverges; only the strip contract and broker JSON appendix (next section) are genuinely identical across commands and shared.

### Belt-and-suspenders: non-thinking Modelfile variant

Because `--think=false` is an `ollama run` CLI flag with no equivalent in the Anthropic-compat HTTP shim, the strip is the only client-side defense against thinking-mode residue. To raise the floor, document (in the test-fixture spec) creation of a non-thinking Modelfile variant:

```
FROM qwen3.6:35b-a3b-coding-bf16
PARAMETER think false
```

This is recommended, not required. The 3-pattern strip + fail-loud assertion handles models without the variant.

## Token budgets (substitution override)

The Phase 1 retrieval-agent prompt template at `~/.claude/code-review/prompts/phase1-retrieval-agent.md` lines 141-146 hardcodes default substitution values for `review_prepare_board_context`:

```
phase_context_target_tokens: {planning: 5000, debate: 1400, synthesis: 1600}
```

`/code-review-ollama` overrides these substitution values at the orchestrator-side prompt assembly:

| Param | `/code-review` substitution | `/code-review-ollama` substitution |
|-------|------------------------------|-------------------------------------|
| `phase_context_target_tokens.planning` | 5000 | **12000** |
| `phase_context_target_tokens.debate` | 1400 | **6000** |
| `phase_context_target_tokens.synthesis` | 1600 | **6000** |

For `review_normalize_plans` (Phase 2→3 transition), the literal at `commands/code-review.md` line 124 (`target_tokens_per_plan: 200`) is overridden in CRO to `target_tokens_per_plan: 150`.

The CRO budgets are **higher** than canonical, not lower. Rationale: Ollama context is local with no per-token cost, so generous context can compensate for weaker single-shot reasoning relative to Claude. Once the strip contract is correct (Section "Local-agent prompt prefix"), thinking-residue tokens never reach budget accounting — model-layer thinking-token spend is a separate concern handled by `num_ctx` headroom + non-thinking Modelfile variant.

## Broker JSON contract guard

Both phase brokers (Phase 2→3 and Phase 3→4) must return manifest-only JSON. The orchestrator appends one extra line to the broker prompt at call time:

```
Output only the JSON object. No markdown fence, no prose before or after. Do not emit <think> blocks, analysis channels, or any text before or after the JSON.
```

This is a per-call appendix added by the orchestrator, **not** an edit to `code-review/prompts/phase-broker.md` (shared with `/code-review`). Idempotency: orchestrator parses broker output with `json.loads`; on failure strips ```` ```json/``` ```` fences and retries parse; on second failure, logs to `meta/broker_failures.jsonl` and falls back to inline assembly.

## Researcher persona — external doc embedding

Per #38712, the Researcher subagent cannot reliably call Tavily/Context7 from inside its prompt. The orchestrator (which retains MCP access) must:

1. In Phase 1, the retrieval agent already calls Tavily and Context7 and embeds summaries in the Full Context Package (existing behavior).
2. In Phase 2/3, the Researcher subagent receives the embedded external-doc summaries through the prompt; it does NOT attempt fresh fetches.

This is a documentation/contract change, not a code change — the existing retrieval flow already does this. The design doc must explicitly call it out so future maintainers don't refactor toward subagent-side fetching when v2.2 ships per-subagent MCP credentials.

## Verification artifact (Phase 4)

At the end of Phase 4, immediately before printing the session_id banner, the orchestrator writes a single atomic artifact (transaction key, multi-field payload — preserves §4.1 atomicity):

```
review_store_artifact(session_id, "meta/verification", <json>, { phase: 4 })
```

JSON shape (typed):

```json
{
  "schema_version": 1,
  "command": "/code-review-ollama",
  "launch_mode": "ollama",
  "ollama_version": "0.15.3",
  "claude_code_version": "2.1.39",
  "anthropic_base_url": "http://localhost:11434",
  "backing_model": {
    "name": "qwen3.6:35b-a3b-coding-bf16",
    "parameter_size": "35B",
    "quantization": "bf16",
    "num_ctx": 32768,
    "num_ctx_source": "parameters.num_ctx | model_info.qwen3.context_length"
  },
  "phases": {
    "phase1_retrieval": { "status": "ok|partial|failed", "session_id": "<id>" },
    "phase2_plans": {
      "expected": ["claude", "implementer", "augment", "researcher"],
      "produced": ["claude", "implementer", "augment", "researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude", "implementer", "augment", "researcher"],
      "produced": ["claude", "implementer", "augment", "researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok|failed" }
  },
  "token_budgets_applied": { "planning": 12000, "debate": 6000, "synthesis": 6000 },
  "broker_fallbacks": { "phase2_3": 0, "phase3_4": 0 },
  "model_swaps_detected": 0,
  "preflight_warnings": [],
  "timestamp": "2026-05-03T12:34:56Z"
}
```

Field types: `num_ctx: integer` (not string), `port` (in parsed BASE_URL): `integer == 11434`, `produced`/`failed`: `list[str]` and `list[{agent: str, reason: str, ms?: integer}]` respectively, `timestamp`: ISO-8601 string.

Quorum-based parity rule: `len(phase2_plans.produced) >= 3` and `len(phase3_debates.produced) >= 3`. Strict equality with a Claude-launched run is NOT required — Ollama variance can drop one slot legitimately.

`/code-review` will be updated with the same artifact write but with `command: "/code-review"`, `launch_mode: "anthropic"`, `ollama_version: null`, `backing_model: null`. This is the only change to `/code-review`.

## Failure handling

Inherits all rules from `/code-review` (per-agent retry once, drop on second failure, blackboard fallback to in-context, broker fallback to inline assembly) plus:

| Failure mode | Handling |
|--------------|----------|
| Pre-flight check fails (any of 6) | `preflight_cro.sh` exits 1 or 2; orchestrator surfaces stderr message and aborts before Phase 1. No partial work. |
| Phase 2 returns 0 successful plans | Abort with: `0 of 4 Phase 2 agents produced parseable output. Check Ollama daemon (curl localhost:11434/api/ps), backing model, and re-launch session if needed.` |
| Broker returns non-JSON | First retry after ```` ```json ```` fence-strip. On second failure, log to `meta/broker_failures.jsonl`, increment `broker_fallbacks.<phase>`, fall back to inline assembly. |
| Subagent emits thinking-residue despite prefix | Orchestrator-side strip per shared contract (3 patterns, non-greedy global). Post-strip assertion: if any of `<think`, `</think`, `<\|channel\|`, `Thinking...` substrings remain, fail loud — abort with `Thinking-residue assertion failed for <agent> phase <N>. Strip contract may be incomplete; capture full agent output to meta/strip_failures/<id> for analysis.` |
| Mid-run model swap detected (`/api/show` re-query at phase entry) | Record swap in `meta/verification.model_swaps_detected`; continue with new resolved `num_ctx`. |
| Lockfile contention | Pre-flight Step 5 aborts with PID of holder. |
| Verification artifact write fails | Print verification JSON inline as part of session banner; do not abort. |
| `num_ctx` resolution fails (all 4 fallbacks miss) | Pre-flight Step 4 aborts. No silent default. |
| MCP credential failure inside Researcher subagent | Caught by retrieval-agent embedding (see "Researcher persona" section); subagent never attempts the call. If a future Researcher prompt template tries direct fetch, the call returns auth error; treat as Researcher-slot failure with retry-once policy. |

## Test fixture (`docs/superpowers/test-fixtures/cro-fixture.md`)

Modeled on `cri-fixture.md`'s four-section structure:

### Setup
Synthetic Python project at `/tmp/cro_test_fixture/`:
- `app.py` with two functions and one obvious gap (e.g., a missing input-validation case for an integer parameter — should raise `ValueError`, currently silently returns).
- `tests/test_app.py` with a baseline test pair.
- `pyproject.toml` for pytest config.
- `git init` + initial commit.

Smaller than CRI fixture so a full review fits in 12k context.

### Snapshot (pre-population for offline verifier testing)
Mirroring CRI's double `review_save_session` pattern: pre-populate `meta/verification` artifact with a synthetic-but-valid payload so `verify_cro_run.sh` can be exercised without a live `ollama launch claude` run:

```bash
mcp__review-context__review_save_session(session_id="cro-test-fixture-2026-05-03")
mcp__review-context__review_store_artifact(
  session_id="cro-test-fixture-2026-05-03",
  artifact_key="meta/verification",
  artifact_value="<canned JSON matching the schema above with launch_mode=ollama and produced=[all 4]>"
)
mcp__review-context__review_save_session(session_id="cro-test-fixture-2026-05-03")
```

### Invocation
- **Standard review request** (fixed prompt for both CRO and CR runs):
  `Review app.py for input validation gaps and propose tests for any edge cases the current tests miss.`
- **CRO**: launch Claude Code via `ollama launch claude --model <model>`, invoke `/code-review-ollama`.
- **CR**: launch Claude Code normally (Anthropic API), invoke `/code-review`.

### Assertions (validation script `scripts/verify_cro_run.sh <session_id>`)

Reads `meta/verification` via `mcp__review-context__review_read_artifact` and asserts:

- `schema_version == 1`
- `launch_mode` matches expected (`"ollama"` or `"anthropic"`)
- `len(phase2_plans.produced) >= 3` (quorum)
- `len(phase3_debates.produced) >= 3` (quorum)
- `phase4_synthesis.status == "ok"`
- When `launch_mode == "ollama"`:
  - `backing_model.name`, `backing_model.parameter_size`, `backing_model.quantization` are non-empty strings
  - `backing_model.num_ctx` is an integer >= 32768 (or warn-only if lower)
  - `ollama_version` is a non-empty string

On any failed assertion, prints which one tripped and exits 1.

**Offline-mode flag**: `verify_cro_run.sh --offline <session_id>` skips assertions that require a live MCP-backed daemon check; use this for unit-testing against the pre-populated fixture session.

### Reset between runs

```bash
cd /tmp/cro_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-ollama/* 2>/dev/null || true
mcp__review-context__review_delete_session("cro-test-fixture-2026-05-03")
```

### Variant-specific verification

Document recommended models and timing bands:
- `qwen3.6:35b-a3b-coding-bf16` (target model): expected wall-clock per phase ~2-5 min on M3 Max 128GB.
- `qwen3.6:27b-coding-q4_K_M`: faster but quantization-correlated bugs (see MEMORY.md docstring-indent precedent) — capture quantization in artifact for reproducibility.

## Cross-mode parity test

`scripts/compare_cro_vs_cr.sh <ollama_session_id> <anthropic_session_id>` is a wrapper that:

1. Calls `verify_cro_run.sh --offline` against each session.
2. Reads both `meta/verification` artifacts.
3. Asserts: both `phase4_synthesis.status == "ok"`, both quorum-met (`len(produced) >= 3` for plans and debates), agent name overlap (no slot dropped in BOTH runs).
4. Does **NOT** assert equality of produced counts (Ollama variance can legitimately drop one slot).
5. Does **NOT** compare synthesis text — model outputs differ; structural parity is the contract.

The user runs this manually after launching each session — there is no automated session-launch (interactive `ollama launch claude` is out of scope).

## Per-Agent deadlines

The Agent tool has no exposed wall-clock timeout. Anthropic's published cap is 900s per subagent; Ollama agents may run longer due to thinking-mode token spend.

For the initial implementation, deadlines are **TBD pending fixture-derived timing data**. The single ceiling constant: **750s** for the retrieval agent (900s Anthropic cap minus broker overhead for `review_prepare_board_context` cold-start of 90-180s observed). All other phases inherit the Agent tool default for the first iteration.

After the first fixture-instrumented run, the design will be revised with measured values. This avoids cargo-culting unsourced numbers (e.g., 600s/480s) into the contract.

Backpressure note (§13): four parallel subagents against a single resident Ollama model are serialized at the daemon. Documenting this here so timing analysis from the fixture run accounts for queue depth.

## File layout

All new files live alongside existing equivalents.

```
~/.claude/commands/code-review-ollama.md                              # NEW — the command (~400 lines)
commands/code-review-ollama.md                                        # NEW — synced copy with SYNC marker

~/.claude/code-review/prompts/local-agent-strip-contract.md           # NEW — shared strip patterns
commands/prompts/local-agent-strip-contract.md                        # NEW — synced copy with SYNC marker

~/.claude/code-review/scripts/preflight_cro.sh                        # NEW — pre-flight script
scripts/preflight_cro.sh                                              # NEW — synced copy

docs/superpowers/test-fixtures/cro-fixture.md                         # NEW — fixture spec
scripts/verify_cro_run.sh                                             # NEW — validation script
scripts/compare_cro_vs_cr.sh                                          # NEW — cross-mode parity wrapper

docs/superpowers/specs/2026-05-03-code-review-ollama-design.md        # this design doc
```

Modified:

```
~/.claude/code-review/scripts/run_local_agent.sh                      # 3-pattern strip + fail-loud assertion
~/.claude/commands/code-review.md                                     # add meta/verification write
commands/code-review.md                                               # synced copy
~/.claude/commands/code-review-local.md                               # back-port strip contract reference
commands/code-review-local.md                                         # synced copy
.claude/settings.local.json                                           # allowlist additions for new bash patterns + scripts
```

Sync convention: every synced file pair carries `<!-- SYNC: Source of truth is <path> — deploy copy to $HOME/<path> -->` headers per existing convention (§4.6).

Unchanged:

- `code-review/personas/*.md`
- `code-review/templates/*.md`
- `code-review/prompts/phase1-retrieval-agent.md`
- `code-review/prompts/phase-broker.md`
- `/code-review-hybrid` command

## Settings allowlist

The new command requires the following additions to `.claude/settings.local.json`:

```
Bash(curl -s http://localhost:11434/api/tags)
Bash(curl -sf http://localhost:11434/api/tags*)
Bash(curl -s http://localhost:11434/api/ps*)
Bash(curl -s http://localhost:11434/api/show*)
Bash(curl -s http://localhost:11434/api/generate*)
Bash(curl -s http://127.0.0.1:11434/api/*)
Bash(ollama show:*)
Bash(ollama --version)
Bash(claude --version)
Bash(/Users/amoscoletti/.claude/code-review/scripts/preflight_cro.sh:*)
Bash(/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh:*)
Bash(/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh:*)
Bash(flock:*)
```

This mirrors the precedent set by `/code-review-local` in the same file.

## Out of scope

- Auto-detection inside `/code-review` (Approach C — rejected).
- Ollama-launch variant of `/code-review-implement` (separate scope).
- Automated `ollama launch claude` invocation (interactive).
- Synthesis-quality comparison between modes.
- Cross-repo prefix dedup via `scripts/lib/` (Researcher's suggestion — out of scope for this PR; tracked separately if `multi_agent_local_studio` consolidation happens).
- Concrete per-Agent deadlines in seconds (deferred to first fixture run; only retrieval cap of 750s set initially).

## Open questions (carried from synthesis)

1. **Agent-tool semantics under `ollama launch claude`** — confirm `subagent_type: "general-purpose"` honors semantics under the compat shim. Current design assumes all-Ollama per #38698; revisit if behavior diverges.
2. **Per-Agent deadline ceiling** — to be filled in from fixture-instrumented run output.
3. **Non-thinking Modelfile variant naming** — defer to local convention; recommend a `-nothink` suffix.
