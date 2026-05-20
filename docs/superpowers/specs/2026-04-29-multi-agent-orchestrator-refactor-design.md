# Design Spec: Multi-Agent Code-Review Orchestrator Refactor — Three Commands, One Harness

**Date**: 2026-04-29
**Status**: Approved (pending implementation)
**Scope**: Refactor `/code-review` and `/code-review-local`; introduce `/code-review-hybrid`. Promote the Retrieval Agent + Phase Broker + blackboard pattern from `multi_agent_local/commands/code-review-local.md` into the canonical Claude-based `/code-review`. Build a truly-local-Ollama variant in a new `multi_agent_local_studio` repo. Update permissions, install missing prompt templates, retire the `multi_agent_local` repo.
**Depends on**: Retrieval Agent (2026-04-21), Phase Broker (2026-04-22). All `review-context` MCP tools required by this design are already implemented and shipped in `dist/`.

---

## Problem

The current state has three structural mismatches with the desired end state:

1. **`/code-review` is a generation behind.** The installed `~/.claude/commands/code-review.md` does not use the artifact-store, broker pattern, or any of the four LLM-powered MCP tools (`review_normalize_plans`, `review_build_persona_digests`, `review_derive_queries`, `review_summarize_context`). It uses `review_prepare_board_context` with `phase_context_target_tokens`, but the rest of the orchestrator runs the older inline pattern.
2. **The "local" variant isn't actually local.** `/code-review-local` exists at `multi_agent_local/commands/code-review-local.md` and *does* use the new harness, but it spawns review agents via `subagent_type: "general-purpose"` (Claude). Its "local" label refers to the local-MCP harness, not local-model agents. There is no command that actually runs review agents on a local Ollama model.
3. **Prerequisite infrastructure is missing.** Prompt templates (`phase1-retrieval-agent.md`, `phase-broker.md`) referenced by the harness markdown are not installed at `~/.claude/code-review/prompts/`. `~/.claude/settings.local.json` lacks permissions for the artifact-store and LLM-powered MCP tools, so each unprompted call would block on a permission gate.

The user wants three named commands with clearly-different behavior:

- **`/code-review`** — Claude-based review board, full new harness.
- **`/code-review-hybrid`** — review agents on local Ollama for plans + debates, Claude for synthesis. Falls back to Claude on Ollama failure.
- **`/code-review-local`** — review agents on local Ollama for plans + debates + synthesis. Drops failed agents and continues.

The truly-local variant lives on a Mac Studio (M3 Ultra 256GB) with `qwen3.6:35b-a3b-coding-bf16` as its review-agent model.

---

## Solution Overview

Promote the existing harness pattern (Retrieval Agent in Phase 1, Phase Brokers at the 2→3 and 3→4 transitions, blackboard artifacts, server-side LLM compression) into the canonical Claude `/code-review`. Introduce an Ollama bash harness — a single primitive script `run_local_agent.sh` invoked via parallel `&`/`wait` from the orchestrator — to give the local and hybrid variants a uniform way to run review agents on `qwen3.6:35b-a3b-coding-bf16`. Reorganize source code into two repos along a meaningful boundary: `multi_agent` for cloud-syncable Claude-anchored commands, `multi_agent_local_studio` for the Mac-Studio-specific local variant.

All three commands share the same 4-phase shape, the same retrieval agent (Claude), the same brokers (Claude), the same persona definitions, the same templates, and the same coding-standards file. They differ only in: which model executes the 9 review-agent calls (Phase 2 ×4, Phase 3 ×4, Phase 4 ×1), and the per-agent failure-handling policy.

---

## Architecture & File Layout

### Source repos

```
~/Library/Mobile Documents/com~apple~CloudDocs/
├── multi_agent/                          # Cloud-syncable, Claude-anchored
│   ├── commands/
│   │   ├── code-review.md                # /code-review (REWRITTEN with new harness)
│   │   └── code-review-hybrid.md         # /code-review-hybrid (NEW)
│   ├── code-review/
│   │   ├── personas/{claude,implementer,augment,researcher}.md
│   │   ├── templates/{plan,debate,synthesis}.md
│   │   ├── prompts/{phase1-retrieval-agent,phase-broker}.md   # NEW
│   │   └── coding-standards.md
│   ├── docs/superpowers/specs/           # NEW — durable spec home
│   ├── AGENTS.md
│   └── CLAUDE.md                         # Updated 3-command taxonomy
│
└── multi_agent_local_studio/             # NEW — Mac-Studio-specific
    ├── commands/
    │   └── code-review-local.md          # /code-review-local (Ollama review agents)
    ├── code-review/
    │   ├── personas/{claude,implementer,augment,researcher}.md   # duplicated
    │   ├── templates/{plan,debate,synthesis}.md                  # duplicated
    │   ├── prompts/{phase1-retrieval-agent,phase-broker}.md      # duplicated
    │   └── coding-standards.md                                   # duplicated
    ├── scripts/
    │   ├── condense_excerpts.sh          # CONDENSER_MODEL default qwen3.5:4b (unchanged)
    │   ├── run_local_agent.sh            # NEW — primitive for Phase 2/3/4 calls
    │   └── setup_studio.sh               # NEW — one-time Ollama concurrency config
    ├── docs/superpowers/specs/           # historical specs preserved
    ├── AGENTS.md                         # Studio-specific: hardware, Ollama setup
    └── CLAUDE.md                         # Studio-specific
```

### Installed locations (where Claude Code reads from)

```
~/.claude/
├── commands/
│   ├── code-review.md                    # synced from multi_agent
│   ├── code-review-hybrid.md             # synced from multi_agent
│   └── code-review-local.md              # synced from multi_agent_local_studio
├── code-review/
│   ├── personas/         # already present, untouched
│   ├── templates/        # already present, untouched
│   ├── coding-standards.md   # already present, untouched
│   └── prompts/                          # NEW directory
│       ├── phase1-retrieval-agent.md
│       └── phase-broker.md
├── scripts/                              # NEW or extended
│   ├── condense_excerpts.sh
│   ├── run_local_agent.sh
│   └── setup_studio.sh
└── settings.local.json                   # Permissions extended
```

### What gets retired

`multi_agent_local/` is **deleted** at the end of the rollout (gated behind manual confirmation). All its content has been promoted: harness markdown into `multi_agent`, scripts and studio-specific bits into `multi_agent_local_studio`, design specs copied into `multi_agent/docs/superpowers/specs/`.

### What is unchanged

- The `review-context` MCP server (already registered in `~/.claude/settings.json`, started via `start.sh`, with `AUGMENT_API_TOKEN` set).
- Persona definitions (model-agnostic role descriptions).
- Templates (output contracts that the harness depends on for uniformity).
- `coding-standards.md`.
- All other Claude Code globals.

---

## Three Orchestrators

All three commands share the same 4-phase shape and the same Claude-anchored bookends (retrieval, brokers, sometimes synthesis). They differ only in which model runs the 9 review-agent calls and the failure-handling policy.

| Phase | Agents | `/code-review` | `/code-review-hybrid` | `/code-review-local` |
|---|---|---|---|---|
| 1. Context Gathering | 1 retrieval agent | Claude | Claude | Claude |
| 2. Independent Planning | 4 review agents | Claude × 4 | **Ollama × 4** | **Ollama × 4** |
| 2→3 Transition | 1 broker | Claude | Claude | Claude |
| 3. Debate & Whiteboarding | 4 review agents | Claude × 4 | **Ollama × 4** | **Ollama × 4** |
| 3→4 Transition | 1 broker | Claude | Claude | Claude |
| 4. Synthesis | 1 review agent | Claude | **Claude** | **Ollama** |
| Total Claude calls | | 12 | 4 | 3 |
| Total Ollama calls | | 0 | 8 | 9 |
| Per-agent failure policy | | retry once, drop | retry once, **fall back to Claude** | retry once, **drop and continue** |

### Shared harness mechanics

All three commands use the same blackboard discipline:

1. **Phase 1** — Retrieval Agent (Claude with full MCP access) runs in a disposable context, returns one structured JSON payload with assembled context packages (full + slim) and a session ID. The orchestrator stores `context/full`, `context/slim`, and `context/standards` to the blackboard via `review_store_artifact`.
2. **Phase 2** — Orchestrator reads context/persona/template, builds 4 prompts, spawns 4 review-agent calls in parallel. Stores `phase2/{claude,implementer,augment,researcher}_plan` to the blackboard.
3. **Phase 2→3 Transition** — Orchestrator calls `review_normalize_plans` and `review_build_persona_digests` (server-side LLM compression). Stores `phase3/normalized_deltas`, `phase3/digest/{agent}`, `templates/debate`. Calls `review_clear_artifacts(prefix="context/full")` and `review_clear_artifacts(prefix="phase2/")` to evict planning-only data. Spawns Phase 3 Broker, which validates artifacts and returns a manifest. Orchestrator reads artifacts via `review_read_artifact` keyed by manifest entries.
4. **Phase 3** — 4 parallel debate calls. Each receives: persona digest, debate template, normalized plan delta packet, slim context. Stores `phase3/{agent}_debate` to blackboard.
5. **Phase 3→4 Transition** — Orchestrator calls `review_clear_artifacts(prefix="phase3/digest/")` and `review_clear_artifacts(prefix="templates/debate")`. Stores `templates/synthesis`. Spawns Phase 4 Broker. Reads artifacts via manifest.
6. **Phase 4** — 1 synthesis call consuming: synthesis template, normalized plan deltas, 4 debate outputs, slim context. Output is the final report shown to the user.

The four LLM-powered MCP tools are fail-safe: if any errors, the orchestrator falls back to inline Claude work. The blackboard tools are also fail-safe: if `review_store_artifact` errors, the orchestrator holds artifacts in its context window (current behavior) and adds a warning.

### Local-agent prompt prefix (`/code-review-local` and `/code-review-hybrid` only)

Prepended to every Phase 2/3/4 prompt sent to Ollama, before the persona text:

```
You are running on a local model. Constraints:
- Follow the output template structure EXACTLY. Do not add or remove sections.
- Be concise. Skip preamble, meta-commentary, and "I think..." framing.
- Use the exact section headers and numbering shown in the template.
- Cite specific filenames and line numbers when referenced in the context package.
- Do not produce a "thinking" trace, internal monologue, or scratchpad in your output.
```

`/code-review` does not use this prefix — Claude follows templates faithfully without it.

### Per-command differences in detail

**`/code-review`**:
- All 9 review agents are Claude `Agent` calls with `subagent_type: "general-purpose"`.
- Failure policy: retry once, then drop the agent (continue with N-1 voices for that phase).
- Uses the same harness as `/code-review-local` minus the Ollama bash invocations.

**`/code-review-hybrid`**:
- Phase 2 and Phase 3 use the §Bash-Harness pattern (4 parallel `run_local_agent.sh` calls).
- Phase 4 synthesis is a single Claude `Agent` call.
- Failure policy: retry once via Ollama. On second failure, spawn a Claude `Agent` with the same prompt — the Claude output is stored to the same blackboard key as if Ollama had succeeded. The synthesis Claude consumes a uniform set of artifacts regardless of which model produced them.

**`/code-review-local`**:
- All 9 review agents use `run_local_agent.sh`.
- Phase 4 synthesis uses `run_local_agent.sh` with `$4=600` (longer timeout because the prompt is bigger and only one slot is in flight).
- Failure policy: retry once via Ollama. On second failure, drop that agent slot. The broker manifest reports the missing artifact; downstream phases tolerate it.
- Refuses to start if `launchctl getenv OLLAMA_NUM_PARALLEL` returns `1` or unset — prints "run setup_studio.sh" and exits. Values `≥2` are accepted (lower-RAM Mac Studio configs may set 2 or 3); the default in `setup_studio.sh` is 4 but the orchestrator does not force-bind to that.

---

## Local-Ollama Bash Harness

Four layers: a primitive shell script, an orchestrator fan-out pattern, a retry/fallback ladder, and an Ollama config requirement.

### Layer 1 — `~/.claude/scripts/run_local_agent.sh`

Single-purpose script: take a prompt file, run one Ollama generation, write the cleaned output to a file.

**Interface:**
```
Args:  $1=prompt_file  $2=output_file  $3=agent_name  [$4=timeout_seconds]
Env:   CODE_REVIEW_LOCAL_MODEL    (default qwen3.6:35b-a3b-coding-bf16)
       CODE_REVIEW_LOCAL_TIMEOUT  (default 300)
Exit:  0 = ok
       1 = retryable error (timeout, empty, missing template structure)
       2 = fatal (no ollama, no model)
```

**Behavior:**
1. Validate `ollama` is on PATH; exit 2 if missing.
2. Validate the model is pulled (`ollama list | grep`); exit 2 if not.
3. Read prompt from `$1`; exit 2 if unreadable.
4. Run `timeout "$timeout" ollama run "$model" "$prompt"`. On `rc==124` (timeout), exit 1. On other non-zero, exit 1.
5. Strip Qwen's `Thinking...`↔`...done thinking.` block via `sed`.
6. Validate output is non-empty and contains at least one `### [1-9]` numbered heading (the templates use these). If structure missing, exit 1.
7. Write cleaned output to `$2`. Exit 0.

This script is **agent-agnostic** — it doesn't know whether it's plan, debate, or synthesis. The prompt content carries that. The same script services all 9 review-agent calls in `/code-review-local` and the 8 in `/code-review-hybrid`.

### Layer 2 — Orchestrator fan-out

The orchestrator (Claude) issues **one Bash-tool call per phase** that launches all 4 review agents in parallel via shell `&` + `wait`. The tool's stdout returns just a 6-line summary block; the 4 review outputs stay on disk in a `mktemp -d` directory and are read individually only when needed.

Pseudocode for Phase 2:

```bash
DIR=$(mktemp -d)
# Orchestrator pre-writes the 4 prompts via heredocs into $DIR/{claude,implementer,augment,researcher}.txt
~/.claude/scripts/run_local_agent.sh "$DIR/claude.txt"      "$DIR/claude.out"      claude      & PID1=$!
~/.claude/scripts/run_local_agent.sh "$DIR/implementer.txt" "$DIR/implementer.out" implementer & PID2=$!
~/.claude/scripts/run_local_agent.sh "$DIR/augment.txt"     "$DIR/augment.out"     augment     & PID3=$!
~/.claude/scripts/run_local_agent.sh "$DIR/researcher.txt"  "$DIR/researcher.out"  researcher  & PID4=$!
E1=0; E2=0; E3=0; E4=0
wait $PID1 || E1=$?; wait $PID2 || E2=$?
wait $PID3 || E3=$?; wait $PID4 || E4=$?
echo "::SUMMARY::"
printf 'claude exit=%d bytes=%d\n'      $E1 "$(wc -c < $DIR/claude.out      2>/dev/null || echo 0)"
printf 'implementer exit=%d bytes=%d\n' $E2 "$(wc -c < $DIR/implementer.out 2>/dev/null || echo 0)"
printf 'augment exit=%d bytes=%d\n'     $E3 "$(wc -c < $DIR/augment.out     2>/dev/null || echo 0)"
printf 'researcher exit=%d bytes=%d\n'  $E4 "$(wc -c < $DIR/researcher.out  2>/dev/null || echo 0)"
echo "DIR=$DIR"
```

The orchestrator parses the summary, identifies failed agents by exit code, retries just those, then `Read`s each successful `.out` file to store via `review_store_artifact`. **Raw output never enters the orchestrator's context for failed agents** — the failed agent is simply skipped or fallen back to Claude. The temp directory is cleaned up after artifacts are stored.

### Layer 3 — Retry & fallback ladder

Per-agent (not per-phase). For each agent slot, in order:

1. **First attempt** via `run_local_agent.sh`. Exit 0 → done.
2. **Exit 1 (retryable)** → orchestrator issues a second Bash-tool call invoking just that one process. Exit 0 → done.
3. **Exit 1 again, or Exit 2** → apply per-command policy:
   - `/code-review-local`: drop the slot. Phase continues with N-1 outputs. Broker manifest reports the missing artifact.
   - `/code-review-hybrid`: spawn a Claude `Agent` (`subagent_type: "general-purpose"`) with the same prompt minus the local-agent prefix. Output is stored to the same blackboard key.

Failed-agent fallback is per-slot, not per-phase. A 1-of-4 failure does not re-run successful agents.

### Layer 4 — Ollama concurrency configuration

`OLLAMA_NUM_PARALLEL` is read by `ollama serve` at process startup, **not** by `ollama run`. Spawning 4 background bash processes alone does not give 4-way parallelism; without the env, Ollama serializes internally and wall clock equals sequential.

`setup_studio.sh` (one-time, idempotent):

```bash
launchctl setenv OLLAMA_NUM_PARALLEL 4
launchctl setenv OLLAMA_MAX_LOADED_MODELS 1
osascript -e 'tell application "Ollama" to quit'
sleep 2
open -a Ollama
sleep 5
test "$(launchctl getenv OLLAMA_NUM_PARALLEL)" = "4" || { echo "Setup verification failed"; exit 1; }
```

`/code-review-local` and `/code-review-hybrid` invoke `launchctl getenv OLLAMA_NUM_PARALLEL` as a pre-flight check. They refuse to proceed if the value is `1` or unset (silent fall-through to sequential would mask a 4× slowdown). Values `≥2` proceed normally — if a user has tuned to 2 or 3 for RAM reasons, the harness still runs, just with reduced batch parallelism.

### RAM budget on M3 Ultra 256GB

- Model weights (`qwen3.6:35b-a3b-coding-bf16`): ~70GB
- Per-concurrent-slot KV-cache + activations: ~15-25GB
- 4 concurrent slots: ~70 + 4×20 ≈ 150GB, leaving ~100GB headroom
- 1 model resident at a time (`OLLAMA_MAX_LOADED_MODELS=1`): no contention with condense_excerpts.sh's qwen3.5:4b — the 4B model loads only when invoked

---

## Infrastructure Deltas

### `~/.claude/settings.local.json` — permissions added

User-global. Added to the `permissions.allow` array (existing entries retained):

**MCP `review-context` — 11 missing entries:**
```
mcp__review-context__review_index_directory
mcp__review-context__review_list_cache
mcp__review-context__review_clear
mcp__review-context__review_store_artifact
mcp__review-context__review_read_artifact
mcp__review-context__review_clear_artifacts
mcp__review-context__review_normalize_plans
mcp__review-context__review_derive_queries
mcp__review-context__review_summarize_context
mcp__review-context__review_build_persona_digests
```

(`review_status`, `review_list_sessions`, `review_index_files`, `review_search`, `review_search_structured`, `review_prepare_board_context`, `review_save_session`, `review_resume_session`, `review_delete_session`, `review_search_and_ask` already in `~/.claude/settings.json`'s allow list.)

**Bash for Ollama and scripts (specific, not wildcards):**
```
Bash(ollama run:*)
Bash(ollama list)
Bash(ollama show:*)
Bash(ollama pull:*)
Bash(launchctl setenv:*)
Bash(launchctl getenv:*)
Bash(/Users/amoscoletti/.claude/scripts/run_local_agent.sh:*)
Bash(/Users/amoscoletti/.claude/scripts/condense_excerpts.sh:*)
Bash(/Users/amoscoletti/.claude/scripts/setup_studio.sh:*)
```

### `~/.claude/scripts/` — three scripts

- **`run_local_agent.sh`** — NEW. Specified in §Bash-Harness Layer 1.
- **`setup_studio.sh`** — NEW. One-time Ollama concurrency config. Idempotent.
- **`condense_excerpts.sh`** — moved from `multi_agent_local/scripts/`. Default `CONDENSER_MODEL=qwen3.5:4b` retained (small fast model is appropriate for excerpt compression). Documented as fallback for when `review_summarize_context` MCP tool is unavailable.

### `~/.claude/code-review/prompts/` — NEW directory, two files

- `phase1-retrieval-agent.md` (184 lines)
- `phase-broker.md` (117 lines)

Both copied from `multi_agent_local/commands/prompts/` (and duplicated into both source repos for self-contained installs).

### Personas, templates, coding-standards.md

Untouched in `~/.claude/code-review/`. Source repos each carry their own copy for self-contained install, but the install location is canonical.

### MCP server

Already installed and registered. No changes.

---

## Testing & Rollout

Five-stage rollout. Each stage's verifications must pass before the next stage starts. The plan is additive-first: existing `/code-review` continues to work until Stage 4 deliberately replaces it.

### Stage 1 — Additive infrastructure (zero risk)

Install permissions, prompt templates, and scripts. No orchestrator markdown is touched yet, so existing `/code-review` continues to work unchanged.

**Verifications:**
- `ls ~/.claude/code-review/prompts/` shows the two template files.
- `ls ~/.claude/scripts/` shows the three scripts, all executable.
- A trivial smoke call to `mcp__review-context__review_store_artifact` does not prompt for permission.
- Existing `/code-review` runs end-to-end on a tiny test repo and produces unchanged output.

### Stage 2 — Studio repo + `/code-review-local`

`cp -r multi_agent_local multi_agent_local_studio`. Drop the old `.git`. `git init`. Strip the Claude-only `commands/code-review.md` (its content is moving to `multi_agent` in Stage 4). Rewrite `commands/code-review-local.md` to use Ollama for Phases 2/3/4 via the §Bash-Harness pattern. Install to `~/.claude/commands/code-review-local.md`.

**Verifications:**
- Pull the model: `ollama pull qwen3.6:35b-a3b-coding-bf16`.
- Run `~/.claude/scripts/setup_studio.sh`; confirm `launchctl getenv OLLAMA_NUM_PARALLEL` returns `4`.
- Smoke test on a tiny repo. All 9 Ollama calls succeed.
- **Failure injection 1**: during Phase 2, simulate single-agent failure by temporarily prepending a stub `ollama` script to PATH for one agent's bash invocation that exits non-zero (or by passing a 5-second `CODE_REVIEW_LOCAL_TIMEOUT` to one agent only, so it times out while others succeed). Verify retry → drop. Phase 2 broker manifest reports 3-of-4 plans. Phase 3 proceeds with 3 voices. Final report acknowledges the dropped agent. Killing `ollama serve` itself would fail all 4 agents and is not the intended test.

### Stage 3 — `/code-review-hybrid` (new in `multi_agent`)

Author `multi_agent/commands/code-review-hybrid.md`. Phases 2/3 use the bash harness; Phase 4 is a Claude `Agent` call. Per-agent fall-back-to-Claude on Ollama failure. Install to `~/.claude/commands/code-review-hybrid.md`.

**Verifications:**
- Smoke test on the same tiny repo.
- Confirm Phase 4 synthesis output structure is consistent across runs (it consumes 4 mixed-source debate outputs).
- **Failure injection 2**: during Phase 3, simulate single-agent failure using the same technique as injection 1 (PATH-stubbed `ollama` for one agent or per-agent 5s timeout). Verify retry → Claude fallback for that one agent slot only. Other 3 Ollama agents retain their successful output. Synthesis Claude consumes a complete 4-debate set with one slot Claude-sourced.

### Stage 4 — Upgrade `/code-review` (replaces existing)

Rewrite `multi_agent/commands/code-review.md` with the new harness pattern (broker + artifact store + LLM tools), all 9 review agents on Claude, no local-agent prefix, no Ollama bash calls. Install to `~/.claude/commands/code-review.md` (overwrites).

**Verifications:**
- Smoke test on the tiny repo.
- Compare output structure to a pre-Stage-4 baseline run; should be equivalent or improved.
- Confirm artifact store engaged: run `mcp__review-context__review_status` mid-flight and observe artifact counts changing at phase boundaries.
- **Rollback path**: `git revert` in `multi_agent`, re-install. Old behavior restored in <30 seconds.

### Stage 5 — Manual cleanup gate (irreversible across cloud sync)

After all three commands pass smoke tests:

1. Copy any unique specs from `multi_agent_local/docs/` to `multi_agent/docs/superpowers/specs/`.
2. Print: "All three commands smoke-tested OK. Ready to delete `multi_agent_local`? (y/N)"
3. On `y`: `rm -rf "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local"`. This propagates the deletion across iCloud-synced machines.
4. On `N`: leave `multi_agent_local` in place. User can delete manually later.

### Rollback summary

| Stage | Reversibility | How |
|---|---|---|
| 1 | Trivial | Remove allow entries; `rm` script & template files |
| 2 | Trivial | `rm -rf multi_agent_local_studio`; `rm ~/.claude/commands/code-review-local.md` |
| 3 | Trivial | `rm ~/.claude/commands/code-review-hybrid.md`; `git revert` in multi_agent |
| 4 | Easy | `git revert` in multi_agent; re-install |
| 5 | **Irreversible** | Once cloud sync propagates the delete, only git history of new repos retains the historical orchestrator |

### What is *not* tested automatically

- Subjective output quality (Qwen vs Claude review depth) — user judgment.
- Sustained Mac Studio thermal/RAM behavior under repeated runs — user observation.
- Token-savings measurement vs current baseline — user can compare `review_status` artifact counts before/after.

---

## Decision Log

Decisions made during brainstorming, with the alternatives that were rejected.

### D1. Architecture interpretation

**Chosen: "Promote and split"** (option A). Bring the existing harness from `/code-review-local` into the canonical Claude-based `/code-review`. Create a new truly-local-Ollama variant in `multi_agent_local_studio`. Re-register that as `/code-review-local`.

**Rejected:** "Just upgrade the harness in /code-review" (B) — left the local-vs-Claude semantics confused. "Hybrid only" — under-specified third command.

### D2. Local-agent invocation mechanism

**Chosen: Bash + `ollama run`** (option A). Matches the existing `condense_excerpts.sh` pattern. No new infrastructure.

**Rejected:** Bash + `curl` to Ollama HTTP — slightly cleaner errors but same shape. Ollama MCP server — too much upfront work for a single use case.

### D3. Scope of local agents per command

**Chosen:**
- `/code-review-local`: option A — all 9 review agents local.
- `/code-review-hybrid`: option B — 8 local (plans + debates) + 1 Claude (synthesis).

**Rejected for hybrid:**
- C (planning local only, debate Claude) — moves the wrong thing to Claude; debate benefits more from local-cost savings than synthesis does.
- D (no local review agents) — not actually a hybrid; equivalent to `/code-review` with a model-bumped condenser.
- B+ (persona-aligned: Claude persona on Claude, others local) — interesting but conceptually heavy for marginal gain.

### D4. Concurrency on Mac Studio

**Chosen:** `OLLAMA_NUM_PARALLEL=4`, default 4 concurrent local agents per Phase 2/3 batch, configurable via `setup_studio.sh`. Hardware: M3 Ultra 256GB.

### D5. Failure policy per command

**Chosen:** option D. `/code-review-local` uses drop-and-continue (preserves all-local guarantee). `/code-review-hybrid` uses fall-back-to-Claude (already mixed-model, so falling back is consistent).

### D6. Source-of-truth layout

**Chosen:** option C. Two repos. `multi_agent` holds Claude-anchored commands (`/code-review`, `/code-review-hybrid`). `multi_agent_local_studio` holds the studio-specific command (`/code-review-local`).

**Rejected:**
- A (three repos, one per command) — over-fragmented.
- B (single repo) — couples machine-specific code to cloud-syncable code.

### D7. Studio repo initialization

**Chosen:** option (i). `cp -r multi_agent_local multi_agent_local_studio`, drop `.git`, fresh `git init`. Lose old commit history (acceptable per D8).

### D8. Fate of `multi_agent_local`

**Chosen:** option (b). Delete after Stage 5 verification. Anything worth keeping has been promoted; the new repos' git history will track edits going forward.

### D9. Prompt templates and persona/template forking

**Chosen:** keep shared `~/.claude/code-review/` infrastructure. **Do not fork** personas/templates/prompts per command. Add a small ~6-line "local agent prompt prefix" inside the local/hybrid orchestrators to apply model-specific tuning.

**Rationale:** personas are pure role/perspective definitions (model-agnostic). Templates are output contracts that the harness depends on for uniform parsing — forking templates would require the broker to know per-command schemas, weakening the harness contract. Prompts (retrieval, broker) always run on Claude regardless of which command spawned them. Splitting takes ~9 maintained files to ~27 with no harness-tightness gain.

### D10. Settings scope

**Chosen:** user-global `~/.claude/settings.local.json`. All MCP `review-context` tools and Ollama-related Bash commands.

---

## Non-Goals

- **No changes to the `review-context` MCP server.** All required tools are already implemented in `dist/`.
- **No changes to persona definitions, templates, or coding-standards.md.** Their content is model-agnostic and harness-stable.
- **No automated quality benchmarking** of Qwen vs Claude review output. Output quality is judged by the user during smoke tests.
- **No changes to the editorial-review workflow.** This refactor is scoped to code-review only.
- **No new MCP servers.** The Ollama harness is plain bash, not a new MCP integration.
- **No `condense_excerpts.sh` model bump.** It stays at `qwen3.5:4b` because excerpt condensation is fast-small-model territory, distinct from review-agent reasoning. The user can override via `CONDENSER_MODEL` env var.

---

## References

- `multi_agent_local/docs/superpowers/specs/2026-04-21-code-review-local-design.md` — original `/code-review-local` design.
- `multi_agent_local/docs/superpowers/specs/2026-04-22-phase-broker-design.md` — Phase Broker + blackboard architecture.
- `multi_agent_local/commands/code-review-local.md` — current harness reference implementation (the pattern being promoted).
- `review-context-mcp/src/index.ts` — MCP tool definitions including `review_store_artifact`, `review_read_artifact`, `review_clear_artifacts`, `review_normalize_plans`, `review_build_persona_digests`, `review_derive_queries`, `review_summarize_context`.
- `review-context-mcp/src/llm-tools.ts` — server-side LLM tool implementations.
- `~/.claude/settings.json` (user-global) — MCP server registration for `review-context`, `code-inference-query`, `codebase-retrieval`, `tavily-mcp`, `context7`.
