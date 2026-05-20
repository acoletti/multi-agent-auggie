# Multi-Agent Code-Review Orchestrator Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Promote the existing harness pattern (Retrieval Agent + Phase Brokers + blackboard) into the canonical Claude `/code-review`, build a truly-local-Ollama variant `/code-review-local`, and add `/code-review-hybrid` (8 Ollama + 1 Claude). Reorganize source into two repos and retire the old `multi_agent_local`.

**Architecture:** All three commands share the same 4-phase shape (retrieval Claude → 4 review agents → broker Claude → 4 review agents → broker Claude → 1 synthesis). They differ only in which model executes the 9 review-agent calls and the failure-handling policy. The local/hybrid variants invoke Ollama via a single primitive bash script (`run_local_agent.sh`) launched in parallel via shell `&`/`wait` from the orchestrator's Bash tool. Permissions, prompt templates, and scripts are installed under `~/.claude/` once and shared across all three commands.

**Tech Stack:** Claude Code (orchestrator), Bash 4+ on macOS, Ollama with `qwen3.6:35b-a3b-coding-bf16` (local), Node.js review-context MCP server (already running), `launchctl` for env config. No new dependencies.

**Reference:** `docs/superpowers/specs/2026-04-29-multi-agent-orchestrator-refactor-design.md`

---

## Stage 1 — Additive Infrastructure

This stage is **zero risk to the existing `/code-review`**. Permissions, scripts, and prompt templates are installed under `~/.claude/` without touching any orchestrator markdown.

### Task 1.1: Pre-flight inventory

**Files:** None — verification only.

- [ ] **Step 1: Verify Ollama is installed**

```bash
command -v ollama && ollama --version
```

Expected: a path and version string. If missing, run `brew install ollama` (or download from https://ollama.com).

- [ ] **Step 2: Verify the review-context MCP server is registered**

```bash
grep -A 2 '"review-context"' ~/.claude/settings.json | head -10
```

Expected: a stdio command stanza with `start.sh`. If missing, the MCP server registration must be added (out of scope — see spec §References).

- [ ] **Step 3: Verify the AUGMENT_API_TOKEN is set**

```bash
grep AUGMENT_API_TOKEN ~/.claude/settings.json | head -1
```

Expected: a non-empty token string. The LLM-powered tools (`review_normalize_plans` etc.) need this.

- [ ] **Step 4: Verify the source repos exist**

```bash
ls -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent" \
      "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local" \
      "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/review-context-mcp"
```

Expected: all three paths exist. `multi_agent_local_studio` should NOT exist yet — it will be created in Stage 2.

---

### Task 1.2: Add MCP-tool and Bash permissions to user settings.local.json

**Files:**
- Modify: `/Users/amoscoletti/.claude/settings.local.json`

- [ ] **Step 1: Read current settings.local.json**

```bash
cat /Users/amoscoletti/.claude/settings.local.json
```

Note the existing `permissions.allow` array. We will append to it without removing any entries.

- [ ] **Step 2: Add the 11 missing MCP review-context permissions and 9 Bash permissions**

Use the Edit tool on `/Users/amoscoletti/.claude/settings.local.json`. Inside the existing `"allow": [ ... ]` array, **append** these entries (preserve the existing entries):

```json
"mcp__review-context__review_index_directory",
"mcp__review-context__review_list_cache",
"mcp__review-context__review_clear",
"mcp__review-context__review_store_artifact",
"mcp__review-context__review_read_artifact",
"mcp__review-context__review_clear_artifacts",
"mcp__review-context__review_normalize_plans",
"mcp__review-context__review_derive_queries",
"mcp__review-context__review_summarize_context",
"mcp__review-context__review_build_persona_digests",
"Bash(ollama run:*)",
"Bash(ollama list)",
"Bash(ollama show:*)",
"Bash(ollama pull:*)",
"Bash(launchctl setenv:*)",
"Bash(launchctl getenv:*)",
"Bash(/Users/amoscoletti/.claude/scripts/run_local_agent.sh:*)",
"Bash(/Users/amoscoletti/.claude/scripts/condense_excerpts.sh:*)",
"Bash(/Users/amoscoletti/.claude/scripts/setup_studio.sh:*)"
```

- [ ] **Step 3: Verify JSON validity**

```bash
python3 -m json.tool /Users/amoscoletti/.claude/settings.local.json > /dev/null && echo OK
```

Expected: `OK`. If the parser errors, fix the syntax (commas, quoting) before continuing.

- [ ] **Step 4: Verify the new entries are present**

```bash
grep -c "review_store_artifact\|review_normalize_plans\|run_local_agent.sh" /Users/amoscoletti/.claude/settings.local.json
```

Expected: `3` (one match for each).

---

### Task 1.3: Install prompt templates to user-global location

**Files:**
- Create: `/Users/amoscoletti/.claude/code-review/prompts/phase1-retrieval-agent.md`
- Create: `/Users/amoscoletti/.claude/code-review/prompts/phase-broker.md`

- [ ] **Step 1: Create the prompts directory**

```bash
mkdir -p /Users/amoscoletti/.claude/code-review/prompts
```

- [ ] **Step 2: Copy the templates from the reference repo**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local/commands/prompts/phase1-retrieval-agent.md" \
   /Users/amoscoletti/.claude/code-review/prompts/phase1-retrieval-agent.md

cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local/commands/prompts/phase-broker.md" \
   /Users/amoscoletti/.claude/code-review/prompts/phase-broker.md
```

- [ ] **Step 3: Verify both files installed and readable**

```bash
wc -l /Users/amoscoletti/.claude/code-review/prompts/phase1-retrieval-agent.md \
      /Users/amoscoletti/.claude/code-review/prompts/phase-broker.md
```

Expected: roughly `184` and `117` lines, totaling around `301`.

---

### Task 1.4: Install condense_excerpts.sh to user-global scripts/

**Files:**
- Create: `/Users/amoscoletti/.claude/scripts/condense_excerpts.sh`

- [ ] **Step 1: Create the scripts directory**

```bash
mkdir -p /Users/amoscoletti/.claude/scripts
```

- [ ] **Step 2: Copy condense_excerpts.sh from the reference repo**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local/scripts/condense_excerpts.sh" \
   /Users/amoscoletti/.claude/scripts/condense_excerpts.sh
chmod +x /Users/amoscoletti/.claude/scripts/condense_excerpts.sh
```

- [ ] **Step 3: Verify executable**

```bash
test -x /Users/amoscoletti/.claude/scripts/condense_excerpts.sh && echo OK
```

Expected: `OK`. The default `CONDENSER_MODEL` stays at `qwen3.5:4b` (per spec §Non-Goals) — do not edit.

---

### Task 1.5: Write run_local_agent.sh (TDD: test fixture first)

**Files:**
- Create: `/Users/amoscoletti/.claude/scripts/run_local_agent.sh`
- Create: `/tmp/test_run_local_agent.sh` (test harness, throwaway)

- [ ] **Step 1: Write a failing-first test harness**

Create `/tmp/test_run_local_agent.sh`:

```bash
#!/usr/bin/env bash
# Test harness for run_local_agent.sh
# Each case writes a prompt to a tmpfile, calls the script, asserts exit code and output.
set -e

SCRIPT="/Users/amoscoletti/.claude/scripts/run_local_agent.sh"
TMP=$(mktemp -d); trap "rm -rf $TMP" EXIT

echo "=== Case 1: missing ollama → exit 2 ==="
PATH=/usr/bin:/bin "$SCRIPT" "$TMP/p" "$TMP/o" agent 5 2>/dev/null
test $? -eq 2 && echo "PASS" || { echo "FAIL"; exit 1; }

echo "=== Case 2: missing prompt file → exit 2 ==="
"$SCRIPT" "$TMP/nonexistent.txt" "$TMP/o" agent 5 2>/dev/null
test $? -eq 2 && echo "PASS" || { echo "FAIL"; exit 1; }

echo "=== Case 3: real prompt produces output (requires ollama + model) ==="
echo "Write a single line: ### 1. Hello" > "$TMP/p"
"$SCRIPT" "$TMP/p" "$TMP/o" agent 60
test $? -eq 0 && grep -q "###" "$TMP/o" && echo "PASS" || { echo "FAIL"; exit 1; }
```

- [ ] **Step 2: Run the test, expect Case 1 and 2 to FAIL because the script doesn't exist yet**

```bash
chmod +x /tmp/test_run_local_agent.sh
/tmp/test_run_local_agent.sh
```

Expected: error like "No such file or directory" (script doesn't exist).

- [ ] **Step 3: Implement run_local_agent.sh**

Create `/Users/amoscoletti/.claude/scripts/run_local_agent.sh` with this exact content:

```bash
#!/usr/bin/env bash
# Single-purpose script: take a prompt file, run one Ollama generation,
# write cleaned output to a file. Used by /code-review-local and /code-review-hybrid.
#
# Args:  $1=prompt_file  $2=output_file  $3=agent_name  [$4=timeout_seconds]
# Env:   CODE_REVIEW_LOCAL_MODEL    (default qwen3.6:35b-a3b-coding-bf16)
#        CODE_REVIEW_LOCAL_TIMEOUT  (default 300)
# Exit:  0=ok, 1=retryable error, 2=fatal (no ollama, no model, no prompt file)

set -uo pipefail

prompt_file="${1:-}"
output_file="${2:-}"
agent_name="${3:-unnamed}"
timeout_secs="${4:-${CODE_REVIEW_LOCAL_TIMEOUT:-300}}"
model="${CODE_REVIEW_LOCAL_MODEL:-qwen3.6:35b-a3b-coding-bf16}"

if [[ -z "$prompt_file" || -z "$output_file" ]]; then
    echo "run_local_agent[$agent_name]: usage: $0 prompt_file output_file agent_name [timeout]" >&2
    exit 2
fi

if ! command -v ollama >/dev/null 2>&1; then
    echo "run_local_agent[$agent_name]: ollama not found on PATH" >&2
    exit 2
fi

if [[ ! -r "$prompt_file" ]]; then
    echo "run_local_agent[$agent_name]: cannot read prompt file: $prompt_file" >&2
    exit 2
fi

# Verify the model is pulled
if ! ollama list 2>/dev/null | awk '{print $1}' | grep -q "^${model}$"; then
    echo "run_local_agent[$agent_name]: model not pulled: $model — run: ollama pull $model" >&2
    exit 2
fi

prompt_content="$(cat "$prompt_file")"

# Run with wall-clock timeout. ollama itself has no built-in timeout.
raw_output="$(timeout "$timeout_secs" ollama run "$model" "$prompt_content" 2>/dev/null)"
rc=$?
if (( rc == 124 )); then
    echo "run_local_agent[$agent_name]: timeout after ${timeout_secs}s" >&2
    exit 1
fi
if (( rc != 0 )); then
    echo "run_local_agent[$agent_name]: ollama run exited with $rc" >&2
    exit 1
fi

# Strip Qwen's "Thinking..." block (between "Thinking..." and "...done thinking.")
cleaned="$(echo "$raw_output" | sed '/^Thinking\.\.\.$/,/^\.\.\.done thinking\.$/d')"

# Strip leading/trailing blank lines
cleaned="$(echo "$cleaned" | awk 'NF{found=1} found' | tac | awk 'NF{found=1} found' | tac)"

if [[ -z "$cleaned" ]]; then
    echo "run_local_agent[$agent_name]: empty output after stripping" >&2
    exit 1
fi

# Quality check: review templates always have at least one numbered section heading
if ! echo "$cleaned" | grep -qE '^### [1-9]'; then
    echo "run_local_agent[$agent_name]: output missing template structure (### N. heading)" >&2
    exit 1
fi

echo "$cleaned" > "$output_file"
exit 0
```

- [ ] **Step 4: Make executable**

```bash
chmod +x /Users/amoscoletti/.claude/scripts/run_local_agent.sh
```

- [ ] **Step 5: Re-run Cases 1 and 2 of the test harness**

```bash
/tmp/test_run_local_agent.sh 2>&1 | head -10
```

Expected: Case 1 PASS, Case 2 PASS. Case 3 may fail if Ollama or the model isn't available yet (will be addressed in Task 2.13).

- [ ] **Step 6: Cleanup**

```bash
rm /tmp/test_run_local_agent.sh
```

---

### Task 1.6: Write setup_studio.sh

**Files:**
- Create: `/Users/amoscoletti/.claude/scripts/setup_studio.sh`

- [ ] **Step 1: Implement setup_studio.sh**

Create `/Users/amoscoletti/.claude/scripts/setup_studio.sh`:

```bash
#!/usr/bin/env bash
# One-time setup for /code-review-local on Mac Studio.
# Sets OLLAMA_NUM_PARALLEL=4 and OLLAMA_MAX_LOADED_MODELS=1 system-wide,
# restarts the Ollama application, and verifies the env was applied.
# Idempotent — safe to re-run.
set -euo pipefail

DESIRED_PARALLEL="${OLLAMA_NUM_PARALLEL_OVERRIDE:-4}"

echo "[setup_studio] Setting OLLAMA_NUM_PARALLEL=$DESIRED_PARALLEL system-wide"
launchctl setenv OLLAMA_NUM_PARALLEL "$DESIRED_PARALLEL"
launchctl setenv OLLAMA_MAX_LOADED_MODELS 1

echo "[setup_studio] Restarting Ollama application"
osascript -e 'tell application "Ollama" to quit' 2>/dev/null || true
sleep 2
open -a Ollama
sleep 5

actual="$(launchctl getenv OLLAMA_NUM_PARALLEL || echo)"
if [[ "$actual" != "$DESIRED_PARALLEL" ]]; then
    echo "[setup_studio] FAIL: OLLAMA_NUM_PARALLEL is '$actual', expected '$DESIRED_PARALLEL'" >&2
    exit 1
fi

echo "[setup_studio] OK"
echo "  OLLAMA_NUM_PARALLEL=$(launchctl getenv OLLAMA_NUM_PARALLEL)"
echo "  OLLAMA_MAX_LOADED_MODELS=$(launchctl getenv OLLAMA_MAX_LOADED_MODELS)"
```

- [ ] **Step 2: Make executable**

```bash
chmod +x /Users/amoscoletti/.claude/scripts/setup_studio.sh
```

- [ ] **Step 3: Smoke-run (idempotency check)**

Skip running it now if Ollama isn't installed/started yet. We'll run it for real in Task 2.13 after the model is pulled.

Expected: `chmod` succeeds.

---

### Task 1.7: Stage 1 verification

**Files:** None — verification only.

- [ ] **Step 1: Verify all Stage 1 artifacts exist**

```bash
ls -la \
  /Users/amoscoletti/.claude/scripts/run_local_agent.sh \
  /Users/amoscoletti/.claude/scripts/setup_studio.sh \
  /Users/amoscoletti/.claude/scripts/condense_excerpts.sh \
  /Users/amoscoletti/.claude/code-review/prompts/phase1-retrieval-agent.md \
  /Users/amoscoletti/.claude/code-review/prompts/phase-broker.md
```

Expected: 5 files listed, all readable.

- [ ] **Step 2: Verify settings.local.json contains the new entries**

```bash
python3 -c "import json; d=json.load(open('/Users/amoscoletti/.claude/settings.local.json')); allow=d['permissions']['allow']; need=['mcp__review-context__review_store_artifact','mcp__review-context__review_normalize_plans','Bash(ollama run:*)','Bash(/Users/amoscoletti/.claude/scripts/run_local_agent.sh:*)']; missing=[x for x in need if x not in allow]; print('OK' if not missing else f'MISSING: {missing}')"
```

Expected: `OK`.

- [ ] **Step 3: Verify the existing /code-review still works (regression check)**

In a small test repo (or any repo with a few files), run `/code-review tiny test request`. Confirm it completes without permission prompts and produces a final synthesis report. **No orchestrator markdown has been changed yet, so this should be identical to before Stage 1.**

If a permission prompt appears, the cause is a tool that wasn't permitted before but is now invoked because the existing `/code-review` happens to call one of the new tools. Add the missing entry and continue.

---

## Stage 2 — Studio Repo + `/code-review-local`

Build the truly-local Ollama orchestrator. New repo `multi_agent_local_studio`, rewritten `code-review-local.md` using the bash harness, install + smoke test + failure injection.

### Task 2.1: Create multi_agent_local_studio via cp -r + fresh git init

**Files:**
- Create dir: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/`

- [ ] **Step 1: Verify the destination doesn't exist yet**

```bash
test ! -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" && echo OK
```

Expected: `OK`. If it already exists, abort and consult the user — something has happened out of plan order.

- [ ] **Step 2: Copy the source repo**

```bash
cp -r "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local" \
      "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
```

- [ ] **Step 3: Reset git history**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
rm -rf .git
git init -b main
```

- [ ] **Step 4: Verify file structure carried over**

```bash
ls -la "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/" | head -20
```

Expected: same top-level entries as `multi_agent_local` (commands/, code-review/, scripts/, docs/, etc.) but with a fresh empty `.git`.

---

### Task 2.2: Strip the Claude-only command and ensure scripts/prompts are present

**Files:**
- Delete: `multi_agent_local_studio/commands/code-review.md`
- Verify: `multi_agent_local_studio/commands/prompts/{phase1-retrieval-agent,phase-broker}.md`
- Verify: `multi_agent_local_studio/scripts/condense_excerpts.sh`

- [ ] **Step 1: Remove the Claude-only command file**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
rm commands/code-review.md
ls commands/
```

Expected: `commands/` now contains only `code-review-local.md` and `prompts/` (and `editorial-review.md` if it was carried over — leave it).

- [ ] **Step 2: Move prompts into the canonical location inside the studio repo**

The harness markdown references `~/.claude/code-review/prompts/`. Inside this source repo, the parallel canonical home is `code-review/prompts/`, not `commands/prompts/`. Reorganize:

```bash
mkdir -p code-review/prompts
git mv commands/prompts/phase1-retrieval-agent.md code-review/prompts/phase1-retrieval-agent.md 2>/dev/null \
  || mv commands/prompts/phase1-retrieval-agent.md code-review/prompts/phase1-retrieval-agent.md
git mv commands/prompts/phase-broker.md code-review/prompts/phase-broker.md 2>/dev/null \
  || mv commands/prompts/phase-broker.md code-review/prompts/phase-broker.md
rmdir commands/prompts
```

- [ ] **Step 3: Verify scripts/condense_excerpts.sh is present**

```bash
ls scripts/condense_excerpts.sh
```

Expected: file present (carried via `cp -r`).

---

### Task 2.3: Add run_local_agent.sh and setup_studio.sh to the studio repo

**Files:**
- Create: `multi_agent_local_studio/scripts/run_local_agent.sh`
- Create: `multi_agent_local_studio/scripts/setup_studio.sh`

- [ ] **Step 1: Copy from the user-global install (single source of truth)**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
cp /Users/amoscoletti/.claude/scripts/run_local_agent.sh scripts/run_local_agent.sh
cp /Users/amoscoletti/.claude/scripts/setup_studio.sh scripts/setup_studio.sh
chmod +x scripts/run_local_agent.sh scripts/setup_studio.sh
```

- [ ] **Step 2: Verify**

```bash
ls -la scripts/
```

Expected: 3 executable scripts (`condense_excerpts.sh`, `run_local_agent.sh`, `setup_studio.sh`).

---

### Task 2.4: Author Studio CLAUDE.md (hardware + setup)

**Files:**
- Modify: `multi_agent_local_studio/CLAUDE.md`

- [ ] **Step 1: Read the existing CLAUDE.md to preserve its workflow taxonomy section**

```bash
head -80 "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/CLAUDE.md"
```

- [ ] **Step 2: Replace the file with a studio-focused version**

Use the Write tool to replace `multi_agent_local_studio/CLAUDE.md` with:

```markdown
# Multi-Agent Workflows — Mac Studio Local Variant

## Project Purpose

This repository implements `/code-review-local`, the truly-local Ollama variant of the multi-agent code-review workflow. Review-agent calls (planning, debate, synthesis) execute on `qwen3.6:35b-a3b-coding-bf16` via Ollama. The retrieval agent and phase brokers continue to run on Claude (they call MCP tools and produce structured JSON, which local models handle poorly).

This repo is **machine-specific** — tuned for a Mac Studio M3 Ultra 256GB. The cloud-syncable Claude-anchored variants (`/code-review`, `/code-review-hybrid`) live in the sibling `multi_agent` repo.

## Command

| Command | Trigger | Agents | Phases |
|---------|---------|--------|--------|
| Code Review Board (Local) | `/code-review-local` | 1 retrieval (Claude) + 2 brokers (Claude) + 4×2 plans/debates (Ollama) + 1 synthesis (Ollama) | 4 |

## Hardware Assumption

- Mac Studio M3 Ultra, 256GB unified memory
- Default `OLLAMA_NUM_PARALLEL=4` (configurable via `setup_studio.sh`'s `OLLAMA_NUM_PARALLEL_OVERRIDE` env)
- Default `OLLAMA_MAX_LOADED_MODELS=1`
- Model `qwen3.6:35b-a3b-coding-bf16` (~70GB on disk, MoE with ~3B active params)

For a smaller Mac Studio (96-128GB), set `OLLAMA_NUM_PARALLEL_OVERRIDE=2` before running `setup_studio.sh`. The orchestrator accepts any value `≥2`.

## One-Time Setup

```bash
ollama pull qwen3.6:35b-a3b-coding-bf16
~/.claude/scripts/setup_studio.sh
```

`setup_studio.sh` is idempotent — safe to re-run after Ollama updates or system restarts.

## Important Rules

- **Failure policy**: a single Ollama review-agent failure (after one retry) results in dropping that agent slot. The phase continues with N-1 voices. The synthesis still runs.
- **Pre-flight check**: `/code-review-local` aborts with a clear message if `launchctl getenv OLLAMA_NUM_PARALLEL` returns `1` or unset. Run `setup_studio.sh` first.
- **Output presentation**: only the Phase 4 synthesis is shown to the user. Intermediate phase outputs are stored to the blackboard via `review_store_artifact` and not surfaced.
- **No code edits**: the orchestrator does not begin implementation until the user explicitly approves the recommendation (same gate as the Claude variants).
```

- [ ] **Step 3: Verify file**

```bash
head -30 "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/CLAUDE.md"
```

Expected: the new content.

---

### Task 2.5: Author Studio AGENTS.md

**Files:**
- Modify: `multi_agent_local_studio/AGENTS.md`

- [ ] **Step 1: Replace AGENTS.md with a studio-specific version**

Use the Write tool to replace `multi_agent_local_studio/AGENTS.md` with:

```markdown
# AGENTS.md — Mac Studio Local Variant

## System Design

This repo provides `/code-review-local`, an all-Ollama review-agent variant of the multi-agent code-review workflow. The harness pattern (Retrieval Agent → 4 review agents → Phase Broker → 4 review agents → Phase Broker → 1 synthesis) is identical to the Claude-anchored variants in `multi_agent`. The only differences are:

1. The 9 review-agent calls (Phase 2 ×4, Phase 3 ×4, Phase 4 ×1) execute via `~/.claude/scripts/run_local_agent.sh` invoking `ollama run qwen3.6:35b-a3b-coding-bf16` — not via the Claude `Agent` tool.
2. Each review-agent prompt is prefixed with the local-agent prompt prefix (constraints to keep Qwen output structure-compliant).
3. On per-agent failure (after one retry), the slot is dropped — no fallback to Claude. The phase continues with N-1 voices.
4. The orchestrator pre-flights `launchctl getenv OLLAMA_NUM_PARALLEL` and refuses to proceed if `1` or unset.

The retrieval agent and the two phase brokers run on Claude (`subagent_type: "general-purpose"`) regardless. They call MCP tools and produce structured JSON.

## MCP Toolchain Preference

(Same as the multi_agent repo — see that AGENTS.md for the full preference order.)

## Bash Harness

`run_local_agent.sh` is the single primitive: prompt file → cleaned output file. The orchestrator (Claude) issues one Bash-tool call per phase that fans out 4 parallel `run_local_agent.sh` invocations via shell `&` + `wait`, then parses a 6-line summary block. Raw review-agent output never enters the orchestrator's context for failed agents.

## Local-Agent Prompt Prefix

Prepended to every Phase 2/3/4 prompt sent to Ollama, before the persona text:

```
You are running on a local model. Constraints:
- Follow the output template structure EXACTLY. Do not add or remove sections.
- Be concise. Skip preamble, meta-commentary, and "I think..." framing.
- Use the exact section headers and numbering shown in the template.
- Cite specific filenames and line numbers when referenced in the context package.
- Do not produce a "thinking" trace, internal monologue, or scratchpad in your output.
```
```

- [ ] **Step 2: Verify**

```bash
wc -l "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/AGENTS.md"
```

Expected: roughly 30-40 lines.

---

### Task 2.6: Rewrite code-review-local.md — header + Phase 1 (Retrieval)

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md`

This is the orchestrator markdown rewrite. We will replace it section-by-section. Phase 1 is largely unchanged from the existing harness — it spawns the Retrieval Agent and stores context to the blackboard.

- [ ] **Step 1: Read the existing file as the base template**

```bash
cat "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md" | head -90
```

This file is the Claude-based reference. We'll modify it in place.

- [ ] **Step 2: Replace the header block**

Use Edit tool. Find:

```
# Code Review Orchestrator (LLM-Assisted)
```

Replace with:

```
# Code Review Orchestrator (Local Ollama)
```

Find the description sentence:

```
You are the orchestrator for a multi-agent code review and implementation planning workflow with LLM-assisted context processing. This variant offloads token-expensive text transformations (query derivation, context summarization, plan normalization, persona digestion) to the review-context MCP server's LLM tools, delegates all Phase 1 dynamic retrieval to a Retrieval Agent, and uses a blackboard artifact store with Phase Broker agents to shed dead-weight tokens at phase boundaries — keeping raw MCP results and stale artifacts out of the orchestrator's context window. Execute the following 4-phase process on the user's request. Do not skip phases. Do not ask clarifying questions unless a missing path or file makes progress impossible.
```

Replace with:

```
You are the orchestrator for a multi-agent code review and implementation planning workflow. Review agents (Phases 2/3/4) run on a local Ollama model; the retrieval agent and phase brokers run on Claude. This variant uses a blackboard artifact store with Phase Broker agents to shed dead-weight tokens at phase boundaries, and offloads context summarization, plan normalization, and persona digestion to the review-context MCP server's LLM tools. Execute the following 4-phase process on the user's request. Do not skip phases. Do not ask clarifying questions unless a missing path or file makes progress impossible.

## Pre-Flight Check

Before starting Phase 1, verify the local Ollama harness is configured:

1. Run `bash -c 'val=$(launchctl getenv OLLAMA_NUM_PARALLEL); echo "OLLAMA_NUM_PARALLEL=$val"'`. If the value is empty or `1`, abort with: `OLLAMA_NUM_PARALLEL is not configured. Run: ~/.claude/scripts/setup_studio.sh — then retry.`
2. Run `ollama list 2>/dev/null | grep -q "^qwen3.6:35b-a3b-coding-bf16"`. If exit non-zero, abort with: `Model qwen3.6:35b-a3b-coding-bf16 not pulled. Run: ollama pull qwen3.6:35b-a3b-coding-bf16 — then retry.`
3. Run `test -x ~/.claude/scripts/run_local_agent.sh`. If missing, abort with: `Local-agent harness not installed. See multi_agent_local_studio/README.`

If all three pass, proceed to Phase 1.
```

- [ ] **Step 3: Phase 1 (Retrieval Agent) — verify unchanged**

The Phase 1 section (orchestrator pre-spawn + retrieval agent spawn + parse return + blackboard store) does not change between Claude-only and local variants — Phase 1 always uses Claude. Skim the existing Phase 1 section. If it matches the spec §"Three Orchestrators" Phase 1 description (1 Claude retrieval agent + 3 blackboard stores at end), leave it as-is.

Expected: no edits to Phase 1.

---

### Task 2.7: Rewrite code-review-local.md — Phase 2 (Ollama bash fan-out + drop policy)

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Phase 2 section)

- [ ] **Step 1: Locate the Phase 2 section**

The Phase 2 header in the existing file is:

```
## Phase 2: Independent Planning (run all 4 in parallel)
```

Followed by content that uses `Make 4 parallel Agent calls in one message, each using subagent_type: "general-purpose".`

- [ ] **Step 2: Replace Phase 2 with the Ollama bash fan-out version**

Use Edit tool to replace the entire Phase 2 block (from `## Phase 2: Independent Planning` through but NOT including the next `## Phase 3:` heading) with:

```markdown
## Phase 2: Independent Planning (4 Ollama agents in parallel)

Read the planning template, persona texts, and the Full Context Package from the blackboard via `review_read_artifact` (keys `templates/plan` is not stored — read it directly from `~/.claude/code-review/templates/plan.md` since you held it from Phase 1; `context/full` is stored).

For each of the 4 personas (claude, implementer, augment, researcher), build the prompt:

1. **Sub-agent guard** (prepend, identical text required):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow.`
2. **Local-agent prompt prefix** (prepend, identical text required):
   ```
   You are running on a local model. Constraints:
   - Follow the output template structure EXACTLY. Do not add or remove sections.
   - Be concise. Skip preamble, meta-commentary, and "I think..." framing.
   - Use the exact section headers and numbering shown in the template.
   - Cite specific filenames and line numbers when referenced in the context package.
   - Do not produce a "thinking" trace, internal monologue, or scratchpad in your output.
   ```
3. The full persona text for that role
4. `Produce your implementation plan following the template below.`
5. The planning template (from `~/.claude/code-review/templates/plan.md`)
6. The Full Context Package

### Spawn 4 Ollama agents in parallel via the Bash tool

Issue **one Bash-tool call** that fans out all 4 agents and waits for all to finish. The Bash call body:

```bash
DIR=$(mktemp -d)
cat > "$DIR/claude.txt" <<'CLAUDE_PROMPT_EOF'
[the assembled prompt for the claude persona]
CLAUDE_PROMPT_EOF
cat > "$DIR/implementer.txt" <<'IMPL_PROMPT_EOF'
[the assembled prompt for the implementer persona]
IMPL_PROMPT_EOF
cat > "$DIR/augment.txt" <<'AUG_PROMPT_EOF'
[the assembled prompt for the augment persona]
AUG_PROMPT_EOF
cat > "$DIR/researcher.txt" <<'RES_PROMPT_EOF'
[the assembled prompt for the researcher persona]
RES_PROMPT_EOF
~/.claude/scripts/run_local_agent.sh "$DIR/claude.txt"      "$DIR/claude.out"      claude      & PID1=$!
~/.claude/scripts/run_local_agent.sh "$DIR/implementer.txt" "$DIR/implementer.out" implementer & PID2=$!
~/.claude/scripts/run_local_agent.sh "$DIR/augment.txt"     "$DIR/augment.out"     augment     & PID3=$!
~/.claude/scripts/run_local_agent.sh "$DIR/researcher.txt"  "$DIR/researcher.out"  researcher  & PID4=$!
E1=0; E2=0; E3=0; E4=0
wait $PID1 || E1=$?
wait $PID2 || E2=$?
wait $PID3 || E3=$?
wait $PID4 || E4=$?
echo "::SUMMARY::"
printf 'claude exit=%d bytes=%d\n'      $E1 "$(wc -c < $DIR/claude.out      2>/dev/null || echo 0)"
printf 'implementer exit=%d bytes=%d\n' $E2 "$(wc -c < $DIR/implementer.out 2>/dev/null || echo 0)"
printf 'augment exit=%d bytes=%d\n'     $E3 "$(wc -c < $DIR/augment.out     2>/dev/null || echo 0)"
printf 'researcher exit=%d bytes=%d\n'  $E4 "$(wc -c < $DIR/researcher.out  2>/dev/null || echo 0)"
echo "DIR=$DIR"
```

### Parse the summary and apply per-agent retry/drop policy

For each agent reported:

- `exit=0 bytes>0` → success. Use the Read tool to read `$DIR/<agent>.out` and store via `review_store_artifact(session_id, "phase2/<agent>_plan", contents, { phase: 2, agent_name: "<agent>" })`.
- `exit=1` (retryable) → re-spawn that one agent only (a second Bash call with just one `run_local_agent.sh` invocation). On second `exit=0`, store the artifact. On second non-zero, **drop the agent**: do not store an artifact for that key, and note the drop in your internal state.
- `exit=2` (fatal: missing ollama, missing model, missing prompt file) → drop immediately, no retry. Note the cause.

If 0 agents succeed (catastrophic failure), abort the workflow with: `All 4 Phase 2 agents failed. Run setup_studio.sh, verify the model, and retry. Most recent error: <message from last run_local_agent.sh stderr>.`

If at least 1 agent succeeds, continue to Phase 2→3 transition. The broker manifest will reflect which artifacts are present.

After storing artifacts, clean up the tmp directory: run `rm -rf "$DIR"` via Bash.

Briefly inform the user: `Phase 2 complete: <N>/4 implementation plans collected (Ollama). Starting debate round.` where `<N>` is the count of successful agents.
```

- [ ] **Step 3: Verify the section is in place**

```bash
grep -A 2 "Phase 2: Independent Planning (4 Ollama agents" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md" | head -5
```

Expected: matches.

---

### Task 2.8: Rewrite code-review-local.md — Phase 2→3 transition (mostly unchanged)

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Phase 2→3 transition block)

The existing file's Phase 2→3 transition (normalize plans, build digests, store debate artifacts, evict stale) is correct as-is. The only adaptation needed is to handle the case where < 4 plans exist (some were dropped).

- [ ] **Step 1: Find the existing Phase 2→3 Transition section**

Look for: `### Phase 2→3 Transition (orchestrator)` followed by the `review_normalize_plans` call.

- [ ] **Step 2: Modify the `review_normalize_plans` call to be defensive about missing plans**

Edit the step that says "Call `review_normalize_plans` with the 4 Phase 2 plan outputs" to read:

```markdown
1. **Normalize plans**: Read the available plans from the blackboard via `review_read_artifact` with keys `phase2/claude_plan`, `phase2/implementer_plan`, `phase2/augment_plan`, `phase2/researcher_plan`. The result lists missing keys for any agents that were dropped in Phase 2. Pass only the present plans to `review_normalize_plans` as `plans: [{ agent_name, plan_text }, ...]` with `target_tokens_per_plan: 200`. Use the returned deltas directly.
```

- [ ] **Step 3: Modify the persona-digest step the same way**

Edit the step "Build persona digests" to pass only the personas for agents that successfully produced plans:

```markdown
2. **Build persona digests**: Call `review_build_persona_digests` with the persona texts for agents that produced plans (skip dropped agents) as `personas: [{ agent_name, persona_text }, ...]`.
```

- [ ] **Step 4: Verify**

```bash
grep -A 2 "Phase 2→3 Transition" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md"
```

Expected: heading is intact and the modified steps reference dropped-agent handling.

---

### Task 2.9: Rewrite code-review-local.md — Phase 3 (Ollama bash fan-out + drop policy)

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Phase 3 section)

The Phase 3 section needs the same Ollama treatment as Phase 2.

- [ ] **Step 1: Find the existing "Assemble and Spawn Debate Agents" section**

It currently says: `make 4 parallel Agent calls in one message`.

- [ ] **Step 2: Replace the assembly + spawn block with an Ollama fan-out**

Replace from `### Assemble and Spawn Debate Agents` through end of Phase 3 (before `## Phase 4:`) with:

```markdown
### Assemble and Spawn Debate Agents (4 Ollama agents in parallel)

Using the artifacts retrieved via the broker manifest, build a prompt per surviving agent. Each agent receives:

1. **Sub-agent guard** (prepend, identical text):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow.`
2. **Local-agent prompt prefix** (prepend, same as Phase 2)
3. The Persona Digest for that role
4. `You are responding to the debate prompt below. Treat the normalized plan delta packet as the board's current plan snapshot.`
5. The debate template (from `~/.claude/code-review/templates/debate.md`)
6. The shared Normalized Plan Delta Packet
7. The Slim Context Package

Issue one Bash-tool call that fans out all surviving agents (1 to 4) in parallel via `~/.claude/scripts/run_local_agent.sh`, using the same `&` + `wait` + summary pattern as Phase 2 (see Phase 2 section for the exact bash template). The only difference: process only the agents that have a `phase2/<agent>_plan` artifact.

### Parse the summary and apply per-agent retry/drop policy

Same policy as Phase 2:
- `exit=0 bytes>0` → success. Read `$DIR/<agent>.out`, store via `review_store_artifact(session_id, "phase3/<agent>_debate", contents, { phase: 3, agent_name: "<agent>" })`.
- `exit=1` → retry once. Drop on second failure.
- `exit=2` → drop immediately.

If 0 agents succeed (catastrophic failure), abort. If at least 1 succeeds, continue.

Cleanup: `rm -rf "$DIR"`.

Briefly inform the user: `Phase 3 complete: <N>/<expected> debate responses collected (Ollama). Synthesizing final recommendation.`
```

- [ ] **Step 3: Verify**

```bash
grep "Assemble and Spawn Debate Agents (4 Ollama" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md"
```

Expected: 1 match.

---

### Task 2.10: Rewrite code-review-local.md — Phase 3→4 transition

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Phase 3→4 transition block)

The existing Phase 3→4 transition (store debate outputs, evict stale, spawn broker, parse manifest) is largely correct.

- [ ] **Step 1: Modify the "Store debate outputs to blackboard" step**

Make it conditional on the agent having produced a debate output (some may have been dropped). Edit it to read:

```markdown
1. **Store debate outputs to blackboard**: For each agent that produced a debate output in Phase 3 (i.e., its slot was not dropped), call `review_store_artifact` with key `phase3/<agent>_debate`. Skip dropped slots.
```

- [ ] **Step 2: Verify the eviction calls remain unchanged**

The existing `review_clear_artifacts(session_id, "phase3/digest/")` and `review_clear_artifacts(session_id, "templates/debate")` are correct. No edit needed.

---

### Task 2.11: Rewrite code-review-local.md — Phase 4 (Synthesis Ollama)

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Phase 4 section)

In `/code-review-local`, synthesis runs on Ollama with a longer timeout (600s).

- [ ] **Step 1: Replace the "Assemble and Spawn Synthesis Agent" section**

Replace from `### Assemble and Spawn Synthesis Agent` through but NOT including `## Rules` with:

```markdown
### Assemble and Spawn Synthesis Agent (1 Ollama call)

Using the artifacts retrieved via the broker manifest, build the synthesis prompt:

1. **Local-agent prompt prefix** (prepend)
2. The synthesis template (from `~/.claude/code-review/templates/synthesis.md`)
3. The Normalized Plan Delta Packet from the blackboard
4. All available Phase 3 debate responses, labeled by agent name (skip dropped agents)
5. The Slim Context Package

Issue one Bash-tool call:

```bash
DIR=$(mktemp -d)
cat > "$DIR/synthesis.txt" <<'SYNTH_PROMPT_EOF'
[the assembled synthesis prompt]
SYNTH_PROMPT_EOF
~/.claude/scripts/run_local_agent.sh "$DIR/synthesis.txt" "$DIR/synthesis.out" synthesis 600
echo "exit=$?"
echo "DIR=$DIR"
```

If `exit=0`: Read `$DIR/synthesis.out`, present as the final Code Review Report.

If `exit=1`: retry once with the same prompt and a fresh `$DIR`. On second failure, abort with: `Synthesis failed after retry. The 4 debate outputs are stored in the blackboard at session_id <id>. Inspect via review_read_artifact and re-run /code-review-local once Ollama is recovered.`

If `exit=2`: abort immediately (model missing, ollama missing — same as pre-flight failure).

Cleanup: `rm -rf "$DIR"`.

After presenting the synthesis, ask: `Here is the board's recommendation. May I proceed with implementing the proposed changes?`

Wait for explicit approval before making any code edits.
```

- [ ] **Step 2: Verify**

```bash
grep "Assemble and Spawn Synthesis Agent (1 Ollama" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md"
```

Expected: 1 match.

---

### Task 2.12: Rewrite code-review-local.md — Rules section

**Files:**
- Modify: `multi_agent_local_studio/commands/code-review-local.md` (Rules section)

Update the Rules section to reflect the all-Ollama review-agent reality.

- [ ] **Step 1: Replace `### Parallelism`**

Find:
```
### Parallelism
- Phase 1 spawns 1 Retrieval Agent call.
- Phase 2 and Phase 3 must issue all 4 review Agent calls in a single message.
- Phase 2→3 and Phase 3→4 transitions each spawn 1 Phase Broker Agent call.
- Phase 4 is a single review Agent call.
- Total: 12 Agent calls across 4 phases (1 retrieval + 4 planning + 1 broker + 4 debate + 1 broker + 1 synthesis).
```

Replace with:
```
### Parallelism
- Phase 1 spawns 1 Retrieval Agent call (Claude).
- Phase 2 issues a single Bash-tool call that fans out all 4 Ollama review agents via `~/.claude/scripts/run_local_agent.sh` + shell `&`/`wait`.
- Phase 3 issues the same shape of Bash-tool call for surviving agents.
- Phase 2→3 and Phase 3→4 transitions each spawn 1 Phase Broker Agent call (Claude).
- Phase 4 issues a single Bash-tool call invoking 1 Ollama synthesis with timeout 600s.
- Total per run: 1 Claude retrieval + 2 Claude brokers + 4 Bash-tool calls (Phase 2 fan-out, Phase 3 fan-out, Phase 4, plus retries).
```

- [ ] **Step 2: Replace `### Agent taxonomy`**

Find the existing Agent taxonomy block and replace with:
```
### Agent taxonomy

- **Retrieval Agent** (Phase 1): MCP-enabled, disposable Claude context. Calls all MCP tools, returns structured JSON payload.
- **Phase Broker** (Phase 2→3, Phase 3→4): MCP-enabled (blackboard tools only), disposable Claude context. Validates artifact completeness, returns manifest-only JSON (~2KB). Does not return artifact content.
- **Review Agents** (Phases 2-4): Local Ollama (`qwen3.6:35b-a3b-coding-bf16`). Each invocation reads its prompt from a file, runs `ollama run`, writes cleaned output to a file. No MCP access. No file system access beyond the prompt file.
```

- [ ] **Step 3: Add a new `### Failure policy` block**

After the Agent taxonomy, add:
```
### Failure policy

- Per-agent failures (timeout, exit 1) trigger one retry with the same prompt.
- After a second failure, the agent slot is **dropped** — Phase 2 broker manifest reports the missing artifact, Phase 3 proceeds with N-1 voices, synthesis acknowledges the drop.
- Fatal errors (exit 2: ollama missing, model missing) drop immediately with no retry.
- If 0 of 4 agents succeed in Phase 2 or Phase 3, abort the workflow with a clear cause message.
- If synthesis fails twice, abort with the session_id so the user can recover the debate artifacts manually.
- This is the **drop-and-continue** policy. There is **no fallback to Claude** — that's the `/code-review-hybrid` variant. `/code-review-local` preserves the all-local guarantee even at the cost of a weaker review.
```

- [ ] **Step 4: Update `### Output` to mention the all-Ollama nature**

Find: `Do not show Phase 1 retrieval payload, Phase 2, or Phase 3 intermediate results unless the user asks.`

Replace with: `Do not show Phase 1 retrieval payload, Phase 2 plans, or Phase 3 debates unless the user asks. The final synthesis is produced by Ollama and may be more terse or more literal than the Claude variants — that is expected.`

- [ ] **Step 5: Verify**

```bash
grep -c "Failure policy\|all-local guarantee\|drop-and-continue" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md"
```

Expected: at least `3`.

---

### Task 2.13: Pre-flight on the Mac Studio (pull model, run setup_studio.sh)

**Files:** None — environment configuration only.

- [ ] **Step 1: Pull the model**

```bash
ollama pull qwen3.6:35b-a3b-coding-bf16
```

Expected: download completes (this can take ~20 minutes on first pull). Re-running is idempotent — second invocation says the model is already present.

- [ ] **Step 2: Verify the model is listed**

```bash
ollama list | grep qwen3.6:35b-a3b-coding-bf16
```

Expected: a row with the model name and size (~70GB).

- [ ] **Step 3: Run setup_studio.sh**

```bash
~/.claude/scripts/setup_studio.sh
```

Expected output: `[setup_studio] OK` followed by the env values. If the verification fails, inspect Ollama logs (`~/.ollama/logs/`).

- [ ] **Step 4: Verify the env**

```bash
launchctl getenv OLLAMA_NUM_PARALLEL
launchctl getenv OLLAMA_MAX_LOADED_MODELS
```

Expected: `4` and `1`.

---

### Task 2.14: Install /code-review-local.md to ~/.claude/commands/

**Files:**
- Create: `/Users/amoscoletti/.claude/commands/code-review-local.md` (synced from studio repo)

- [ ] **Step 1: Copy the orchestrator markdown**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md" \
   /Users/amoscoletti/.claude/commands/code-review-local.md
```

- [ ] **Step 2: Verify**

```bash
head -3 /Users/amoscoletti/.claude/commands/code-review-local.md
```

Expected: starts with `# Code Review Orchestrator (Local Ollama)`.

---

### Task 2.15: Smoke test /code-review-local on a tiny repo

**Files:** None — runtime verification.

- [ ] **Step 1: Pick or create a tiny test repo**

Use any small Python repo (e.g., `~/personal_dev/sandbox/` or any project with 2-5 source files). Have a tiny prospective change in mind, e.g., "Rename `helper()` to `format_value()` in `utils.py`."

- [ ] **Step 2: From inside the test repo, run the command**

In Claude Code in the test repo:
```
/code-review-local rename helper() to format_value() in utils.py
```

- [ ] **Step 3: Observe phase progression**

Expected console output (paraphrased):
```
Pre-flight: OK
Context gathered. Starting independent planning phase.
Phase 2 complete: 4/4 implementation plans collected (Ollama). Starting debate round.
Phase 3 complete: 4/4 debate responses collected (Ollama). Synthesizing final recommendation.
[final synthesis report]
Here is the board's recommendation. May I proceed with implementing the proposed changes?
```

- [ ] **Step 4: Spot-check synthesis quality**

Read the synthesis output. Verify:
- Has all the standard sections (Problem Analysis, Proposed Solution, etc.)
- Mentions specific file/line references from the test repo
- Reflects 4 distinct perspectives
- Is not gibberish

If quality is poor, note observations but proceed — quality will be tuned in subsequent iterations, not in this plan.

- [ ] **Step 5: Decline implementation**

Reply `no` to the implementation prompt. The orchestrator should not write any code.

---

### Task 2.16: Failure injection 1 — single agent failure → drop-and-continue

**Files:** None — runtime verification.

- [ ] **Step 1: Stub one agent's `ollama` invocation**

The cleanest reproducible injection: temporarily lower the timeout for one agent so it times out while others succeed. Edit the orchestrator markdown to change ONE specific run_local_agent.sh call (e.g., the `researcher`) to use timeout `5` instead of the default. The 5s timeout is too short for the 35B-MoE model to produce a full plan, so the researcher will fail.

In `~/.claude/commands/code-review-local.md`, find the Phase 2 fan-out:
```
~/.claude/scripts/run_local_agent.sh "$DIR/researcher.txt"  "$DIR/researcher.out"  researcher  & PID4=$!
```

Temporarily change to:
```
~/.claude/scripts/run_local_agent.sh "$DIR/researcher.txt"  "$DIR/researcher.out"  researcher  5 & PID4=$!
```

- [ ] **Step 2: Run the same /code-review-local request as Task 2.15**

- [ ] **Step 3: Observe the output**

Expected:
```
Phase 2 complete: 3/4 implementation plans collected (Ollama). Starting debate round.
```

The researcher slot fails twice (5s timeout, then retried at 5s, fails again), gets dropped. Phase 3 proceeds with 3 voices. Phase 4 synthesis acknowledges the drop.

- [ ] **Step 4: Revert the timeout change**

Restore the line to the original (no `5` timeout argument).

- [ ] **Step 5: Re-run /code-review-local to confirm 4/4 succeeds again**

Expected: `Phase 2 complete: 4/4 implementation plans collected (Ollama).`

---

### Task 2.17: Stage 2 commit

**Files:** All staged in `multi_agent_local_studio`.

- [ ] **Step 1: Stage all changes**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
git add -A
git status --short
```

Expected: all the new files staged. No untracked files in the index.

- [ ] **Step 2: Initial commit**

```bash
git commit -m "$(cat <<'EOF'
feat: initial /code-review-local with Ollama review-agent harness

Mac Studio M3 Ultra 256GB variant of the multi-agent code review workflow.
Review agents (Phase 2/3/4, 9 calls total) execute on qwen3.6:35b-a3b-coding-bf16
via run_local_agent.sh with shell &/wait fan-out. Retrieval agent and phase
brokers continue on Claude.

- run_local_agent.sh: prompt-file → cleaned-output-file primitive
- setup_studio.sh: idempotent OLLAMA_NUM_PARALLEL=4 + restart
- /code-review-local: drop-and-continue per-agent failure policy
- Pre-flight checks for OLLAMA_NUM_PARALLEL and pulled model
EOF
)"
```

---

## Stage 3 — `/code-review-hybrid`

Author the hybrid command in `multi_agent`. It derives from `/code-review-local` with two changes: Phase 4 synthesis runs on Claude (not Ollama), and per-agent failure falls back to Claude (not drop).

### Task 3.1: Author multi_agent/commands/code-review-hybrid.md

**Files:**
- Create: `multi_agent/commands/code-review-hybrid.md` (derive from local with explicit diffs)

- [ ] **Step 1: Copy /code-review-local.md as the starting point**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-local.md" \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-hybrid.md"
```

- [ ] **Step 2: Update the header**

Edit the new file. Replace:
```
# Code Review Orchestrator (Local Ollama)
```
with:
```
# Code Review Orchestrator (Hybrid: Ollama + Claude)
```

Replace the description sentence:
```
You are the orchestrator for a multi-agent code review and implementation planning workflow. Review agents (Phases 2/3/4) run on a local Ollama model; the retrieval agent and phase brokers run on Claude.
```
with:
```
You are the orchestrator for a multi-agent code review and implementation planning workflow. Phase 2 plans and Phase 3 debates (8 calls) run on a local Ollama model; Phase 4 synthesis runs on Claude. The retrieval agent and phase brokers also run on Claude. On per-agent Ollama failure (after one retry), this command falls back to Claude for that one slot — preserving a complete 4-voice phase.
```

- [ ] **Step 3: Update Pre-Flight Check (same as local — no changes)**

The pre-flight section is identical to local. Leave it.

- [ ] **Step 4: Replace per-agent retry/drop blocks (Phase 2 and Phase 3) with retry/Claude-fallback**

Find both occurrences of:
```
- `exit=1` (retryable) → re-spawn that one agent only (a second Bash call with just one `run_local_agent.sh` invocation). On second `exit=0`, store the artifact. On second non-zero, **drop the agent**: do not store an artifact for that key, and note the drop in your internal state.
- `exit=2` (fatal: missing ollama, missing model, missing prompt file) → drop immediately, no retry. Note the cause.
```

Replace each with:
```
- `exit=1` (retryable) → re-spawn that one agent only via the same Bash-tool pattern. On second `exit=0`, store the artifact. On second non-zero, **fall back to Claude**: spawn one Claude `Agent` call with `subagent_type: "general-purpose"`, description `"<agent> code plan (fallback)"` or `"<agent> code debate (fallback)"`, and the same prompt **without** the local-agent prompt prefix (Claude doesn't need it). Store the Claude output to the same blackboard key as if Ollama had succeeded.
- `exit=2` (fatal) → fall back to Claude immediately, no Ollama retry. Same fallback pattern.
```

- [ ] **Step 5: Replace Phase 4 (Synthesis) with the Claude version**

Find the entire `### Assemble and Spawn Synthesis Agent (1 Ollama call)` block and replace with:

```markdown
### Assemble and Spawn Synthesis Agent (1 Claude call)

Using the artifacts retrieved via the broker manifest, build the synthesis prompt:

1. The synthesis template (from `~/.claude/code-review/templates/synthesis.md`)
2. The Normalized Plan Delta Packet from the blackboard
3. All available Phase 3 debate responses, labeled by agent name. Note: some may have been Claude-fallback outputs — that's fine, the format is uniform.
4. The Slim Context Package

Spawn 1 Claude `Agent` call with `subagent_type: "general-purpose"` and description `"Hybrid synthesis"`.

Present the synthesis result directly to the user as the final Code Review Report.

After presenting, ask: `Here is the board's recommendation. May I proceed with implementing the proposed changes?`

Wait for explicit approval before making any code edits.
```

- [ ] **Step 6: Update the Rules → Failure policy section**

Find:
```
### Failure policy
- ...
- This is the **drop-and-continue** policy. There is **no fallback to Claude** — that's the `/code-review-hybrid` variant. `/code-review-local` preserves the all-local guarantee even at the cost of a weaker review.
```

Replace the failure policy block entirely with:
```
### Failure policy

- Per-agent failures (timeout, exit 1) trigger one retry with the same prompt via Ollama.
- After a second failure (or a fatal exit 2), the agent slot **falls back to Claude**: a single `Agent` call with `subagent_type: "general-purpose"` and the same prompt minus the local-agent prefix. The Claude output is stored to the same blackboard key. Synthesis consumes a uniform 4-voice set regardless of which model produced each.
- If Ollama is entirely unavailable (e.g., daemon down), Phase 2 and Phase 3 will produce 4 Claude fallbacks each — the workflow degrades gracefully to behavior similar to `/code-review`.
- Synthesis (Phase 4) runs on Claude. It does not need Ollama and is unaffected by Ollama failures.
- This is the **fall-back-to-Claude** policy. The hybrid command name reflects that it accepts mixed-model output by design.
```

- [ ] **Step 7: Update Parallelism section**

In the `### Parallelism` block, change the bullet about Phase 4:

Find: `- Phase 4 issues a single Bash-tool call invoking 1 Ollama synthesis with timeout 600s.`

Replace with: `- Phase 4 spawns 1 Claude Agent call (synthesis).`

- [ ] **Step 8: Update Agent taxonomy**

Find: `- **Review Agents** (Phases 2-4): Local Ollama ...`

Replace with:
```
- **Review Agents** (Phases 2-3): Local Ollama (`qwen3.6:35b-a3b-coding-bf16`) by default. On per-agent failure, fall back to a single Claude `Agent` call. Stateless — receive all context in their prompt.
- **Synthesis Agent** (Phase 4): Claude `Agent`. Consumes 4 debate outputs (mixed local/Claude as produced by Phase 3 fallback path).
```

- [ ] **Step 9: Verify**

```bash
grep -c "fall-back-to-Claude\|Hybrid synthesis\|Hybrid: Ollama + Claude" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-hybrid.md"
```

Expected: at least `3`.

---

### Task 3.2: Install /code-review-hybrid.md and copy prompts

**Files:**
- Create: `~/.claude/commands/code-review-hybrid.md`
- Create: `multi_agent/code-review/prompts/phase1-retrieval-agent.md`
- Create: `multi_agent/code-review/prompts/phase-broker.md`

- [ ] **Step 1: Install the orchestrator**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-hybrid.md" \
   /Users/amoscoletti/.claude/commands/code-review-hybrid.md
```

- [ ] **Step 2: Copy prompts into the multi_agent source repo for self-containment**

```bash
mkdir -p "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts"
cp /Users/amoscoletti/.claude/code-review/prompts/phase1-retrieval-agent.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/phase1-retrieval-agent.md"
cp /Users/amoscoletti/.claude/code-review/prompts/phase-broker.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/phase-broker.md"
```

- [ ] **Step 3: Verify**

```bash
ls /Users/amoscoletti/.claude/commands/code-review-hybrid.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/"
```

Expected: 1 command file, 2 prompt files.

---

### Task 3.3: Smoke test /code-review-hybrid

**Files:** None — runtime verification.

- [ ] **Step 1: Run on the same tiny test repo as Task 2.15**

In Claude Code:
```
/code-review-hybrid rename helper() to format_value() in utils.py
```

- [ ] **Step 2: Observe phase progression**

Expected:
```
Pre-flight: OK
Context gathered. Starting independent planning phase.
Phase 2 complete: 4/4 implementation plans collected (Ollama). Starting debate round.
Phase 3 complete: 4/4 debate responses collected (Ollama). Synthesizing final recommendation.
[final synthesis report — produced by Claude]
```

The synthesis output should be noticeably more polished than Task 2.15's all-local synthesis.

- [ ] **Step 3: Decline implementation**

---

### Task 3.4: Failure injection 2 — single agent → fallback to Claude

**Files:** None — runtime verification.

- [ ] **Step 1: Lower one agent's timeout in /code-review-hybrid.md (same as Task 2.16)**

Edit `~/.claude/commands/code-review-hybrid.md`. In Phase 2 fan-out, change `researcher`'s timeout to `5`.

- [ ] **Step 2: Run /code-review-hybrid**

- [ ] **Step 3: Observe**

Expected:
```
Phase 2 complete: 4/4 implementation plans collected (Ollama+Claude fallback). Starting debate round.
```

The orchestrator should explicitly mention the fallback in its progress message. The researcher slot's plan was produced by Claude; the other 3 by Ollama.

- [ ] **Step 4: Revert the timeout change**

Restore the original timeout (no `5` argument).

---

### Task 3.5: Stage 3 commit

**Files:** All staged in `multi_agent`.

- [ ] **Step 1: Stage and commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review-hybrid.md code-review/prompts/
git commit -m "$(cat <<'EOF'
feat: add /code-review-hybrid command (8 Ollama + 1 Claude synthesis)

Derives the harness pattern from /code-review-local but runs Phase 4 synthesis
on Claude. Per-agent Ollama failure falls back to Claude for that slot,
preserving a complete 4-voice phase. Adds prompts/{phase1-retrieval-agent,
phase-broker}.md to the source repo for self-contained installs.
EOF
)"
```

---

## Stage 4 — Upgrade `/code-review` (replace existing)

Rewrite `multi_agent/commands/code-review.md` with the new harness pattern. All 9 review agents run on Claude. No Ollama, no local-agent prefix.

### Task 4.1: Rewrite multi_agent/commands/code-review.md

**Files:**
- Modify: `multi_agent/commands/code-review.md`

- [ ] **Step 1: Use /code-review-hybrid.md as the starting point**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-hybrid.md" \
   /tmp/code-review-new.md
```

- [ ] **Step 2: Update the header**

In `/tmp/code-review-new.md`:

Replace:
```
# Code Review Orchestrator (Hybrid: Ollama + Claude)
```
with:
```
# Code Review Orchestrator
```

Replace the description sentence:
```
You are the orchestrator for a multi-agent code review and implementation planning workflow. Phase 2 plans and Phase 3 debates (8 calls) run on a local Ollama model; Phase 4 synthesis runs on Claude. The retrieval agent and phase brokers also run on Claude. On per-agent Ollama failure (after one retry), this command falls back to Claude for that one slot — preserving a complete 4-voice phase.
```
with:
```
You are the orchestrator for a multi-agent code review and implementation planning workflow. All review agents (Phases 2, 3, 4), the retrieval agent, and the phase brokers run on Claude via the Agent tool. The harness uses a blackboard artifact store with Phase Broker agents to shed dead-weight tokens at phase boundaries, and offloads context summarization, plan normalization, and persona digestion to the review-context MCP server's LLM tools. Execute the following 4-phase process on the user's request. Do not skip phases. Do not ask clarifying questions unless a missing path or file makes progress impossible.
```

- [ ] **Step 3: Remove the Pre-Flight Check section**

There is no Ollama dependency in this command. Remove the entire `## Pre-Flight Check` section (from its heading through the next `---` separator).

- [ ] **Step 4: Replace Phase 2 with Claude Agent calls**

Replace the Phase 2 section (`## Phase 2: Independent Planning`) — including the bash fan-out — with:

```markdown
## Phase 2: Independent Planning (4 Claude agents in parallel)

Reuse the planning template, persona texts, and the Full Context Package from Phase 1 (held by the orchestrator and stored to blackboard).

Make 4 parallel `Agent` calls in one message, each using `subagent_type: "general-purpose"`.

Each agent receives:

1. **Sub-agent guard** (prepend, identical text):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow.`
2. Its full persona text
3. `Produce your implementation plan following the template below.`
4. The planning template (from `~/.claude/code-review/templates/plan.md`)
5. The Full Context Package

| Agent | Persona File | Description |
|-------|-------------|-------------|
| Claude | `$HOME/.claude/code-review/personas/claude.md` | `Claude code plan` |
| Implementer | `$HOME/.claude/code-review/personas/implementer.md` | `Implementer code plan` |
| Augment | `$HOME/.claude/code-review/personas/augment.md` | `Augment code plan` |
| Researcher | `$HOME/.claude/code-review/personas/researcher.md` | `Researcher code plan` |

Do not pass session IDs or tell sub-agents to call MCP tools. They are stateless and receive all context through the prompt.

Collect all 4 results.

### Store Plan Outputs to Blackboard

Store each plan output to the blackboard via `review_store_artifact` with keys `phase2/<agent>_plan` and metadata `{ phase: 2, agent_name: "<agent>" }`. All 4 calls in parallel. If any store fails, hold the plan in context (current behavior).

If a Claude `Agent` call fails: retry once. If it fails again, drop that agent slot — Phase 3 will proceed with N-1 voices.

Briefly inform the user: `Phase 2 complete: 4 independent implementation plans collected. Starting debate round.`
```

- [ ] **Step 5: Replace Phase 3 the same way**

Replace `### Assemble and Spawn Debate Agents` with the Claude version:

```markdown
### Assemble and Spawn Debate Agents (4 Claude agents in parallel)

Make 4 parallel `Agent` calls in one message. Each agent receives:

1. **Sub-agent guard** (same as Phase 2)
2. Its Persona Digest (from `review_build_persona_digests` output)
3. `You are responding to the debate prompt below. Treat the normalized plan delta packet as the board's current plan snapshot.`
4. The debate template
5. The shared Normalized Plan Delta Packet
6. The Slim Context Package

Per-agent failure policy: retry once. On second failure, drop that slot.

Collect all responses. Store to blackboard via `review_store_artifact` with keys `phase3/<agent>_debate`.

Briefly inform the user: `Phase 3 complete: <N> debate responses finished. Synthesizing final recommendation.`
```

- [ ] **Step 6: Replace Phase 4 (Synthesis Claude — already Claude in hybrid; just rename description)**

Find the `### Assemble and Spawn Synthesis Agent (1 Claude call)` block. Update the inner description from `"Hybrid synthesis"` to `"Synthesis"`. Otherwise unchanged.

- [ ] **Step 7: Update Rules sections**

`### Parallelism` — replace with:
```
### Parallelism

- Phase 1 spawns 1 Retrieval Agent call (Claude).
- Phase 2 issues 4 parallel Agent calls (Claude) in a single message.
- Phase 2→3 transition spawns 1 Phase Broker Agent call (Claude).
- Phase 3 issues 4 parallel Agent calls (Claude) in a single message.
- Phase 3→4 transition spawns 1 Phase Broker Agent call (Claude).
- Phase 4 spawns 1 synthesis Agent call (Claude).
- Total: 12 Claude Agent calls + 6 MCP-tool calls per run.
```

`### Agent taxonomy` — replace with:
```
### Agent taxonomy

- **Retrieval Agent** (Phase 1): MCP-enabled, disposable Claude context.
- **Phase Broker** (Phase 2→3, Phase 3→4): MCP-enabled (blackboard tools only), disposable Claude context. Returns manifest-only JSON.
- **Review Agents** (Phases 2-4): Stateless Claude `Agent` calls. Receive all context embedded in their prompt by the orchestrator. Do not call MCP tools, do not read files.
```

`### Failure policy` — replace with:
```
### Failure policy

- Per-agent Claude `Agent` failures (Agent tool error) trigger one retry.
- After a second failure, the agent slot is dropped.
- A 2-agent review is still valuable. Do not abort the workflow on individual failures.
```

- [ ] **Step 8: Move the file into place**

```bash
mv /tmp/code-review-new.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

This replaces the existing `multi_agent/commands/code-review.md`.

- [ ] **Step 9: Verify**

```bash
grep -c "Hybrid\|Ollama\|run_local_agent" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected: `0`. The new `/code-review` should have no Ollama references.

```bash
grep -c "Phase Broker\|review_store_artifact\|review_normalize_plans" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected: at least `3`. The harness pattern is intact.

---

### Task 4.2: Update multi_agent/CLAUDE.md (3-command taxonomy)

**Files:**
- Modify: `multi_agent/CLAUDE.md`

- [ ] **Step 1: Find the Available Workflows table**

```bash
grep -n "Available Workflows" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/CLAUDE.md"
```

- [ ] **Step 2: Replace the Code Review row(s) with three rows**

Find the table. Replace any rows mentioning `Code Review Board` and `Code Review Board (LLM-Assisted)` with these three:

```markdown
| Code Review Board | `/code-review` | 4 Claude review agents + 1 Claude retrieval + 2 Claude brokers | 4 (context, plan, debate, synthesis) |
| Code Review Board (Hybrid) | `/code-review-hybrid` | 4×2 Ollama plans/debates + 1 Claude synthesis + 1 Claude retrieval + 2 Claude brokers | 4 |
| Code Review Board (Local) | `/code-review-local` | 4×2 Ollama plans/debates + 1 Ollama synthesis + 1 Claude retrieval + 2 Claude brokers | 4 (in `multi_agent_local_studio` repo) |
```

- [ ] **Step 3: Verify**

```bash
grep -c "/code-review-local\|/code-review-hybrid\|/code-review " \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/CLAUDE.md"
```

Expected: at least `3`.

---

### Task 4.3: Install /code-review.md and migrate spec

**Files:**
- Modify: `~/.claude/commands/code-review.md`
- Create: `multi_agent/docs/superpowers/specs/2026-04-29-multi-agent-orchestrator-refactor-design.md`

- [ ] **Step 1: Install the new orchestrator**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md" \
   /Users/amoscoletti/.claude/commands/code-review.md
```

- [ ] **Step 2: Migrate the design spec to multi_agent for durability**

```bash
mkdir -p "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs"
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local/docs/superpowers/specs/2026-04-29-multi-agent-orchestrator-refactor-design.md" \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/2026-04-29-multi-agent-orchestrator-refactor-design.md"
```

- [ ] **Step 3: Migrate any other historical specs from multi_agent_local**

```bash
cp -n "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local/docs/superpowers/specs/"*.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/" 2>/dev/null || true
ls "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/"
```

Expected: 3 spec files (2026-04-21, 2026-04-22, 2026-04-29).

---

### Task 4.4: Smoke test the upgraded /code-review

**Files:** None — runtime verification.

- [ ] **Step 1: Run on the same tiny test repo**

In Claude Code:
```
/code-review rename helper() to format_value() in utils.py
```

- [ ] **Step 2: Observe phase progression**

Expected:
```
Context gathered. Starting independent planning phase.
Phase 2 complete: 4 independent implementation plans collected. Starting debate round.
Phase 3 complete: 4 debate responses finished. Synthesizing final recommendation.
[final synthesis report]
```

- [ ] **Step 3: Verify the harness is engaged (artifact-store activity)**

In a separate terminal during the run:
```bash
# Trigger the MCP tool manually via Claude Code or curl-style introspection
# Easier: after the command finishes, ask Claude to call review_status
```

Have Claude call `mcp__review-context__review_status` and check the response. The session's artifact count should be > 0 (artifacts were stored and partially evicted during the run).

- [ ] **Step 4: Compare quality vs pre-Stage-4 baseline**

If you ran `/code-review` in Stage 1 verification (Task 1.7 Step 3) on the same prompt, compare outputs. They should be similar quality. The harness is structural, not directly visible to the user — Phase 4 synthesis is the only output, and it should look the same shape.

- [ ] **Step 5: Decline implementation**

---

### Task 4.5: Stage 4 commit

**Files:** All staged in `multi_agent`.

- [ ] **Step 1: Stage and commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review.md CLAUDE.md docs/superpowers/specs/
git commit -m "$(cat <<'EOF'
feat: upgrade /code-review with Phase Broker harness pattern

Replaces the older inline /code-review with the broker + artifact store +
LLM-powered MCP tools pattern previously only in /code-review-local. All
review agents remain on Claude. No behavior change visible in the final
synthesis output; the change is structural — token-savings via blackboard
eviction at phase boundaries.

- Adopt review_store_artifact / review_read_artifact / review_clear_artifacts
- Adopt review_normalize_plans / review_build_persona_digests
- Spawn Phase Broker agents at 2→3 and 3→4 transitions
- Update CLAUDE.md with 3-command taxonomy (code-review, hybrid, local)
- Migrate design specs to multi_agent/docs/superpowers/specs/
EOF
)"
```

---

## Stage 5 — Cleanup (gated)

After all three commands smoke-tested OK, retire `multi_agent_local`.

### Task 5.1: Final all-three-commands verification

**Files:** None — runtime verification.

- [ ] **Step 1: Run each command on the same prompt against the same tiny test repo**

```
/code-review rename helper() to format_value() in utils.py
/code-review-hybrid rename helper() to format_value() in utils.py
/code-review-local rename helper() to format_value() in utils.py
```

Each should complete and produce a synthesis report. Decline implementation each time.

- [ ] **Step 2: Verify the three reports are coherent**

All three should reach roughly the same recommendation (rename the function), differing only in writing style and depth. If `/code-review-local` produces nonsense or `/code-review-hybrid` produces a fundamentally different recommendation than the other two, investigate before proceeding.

- [ ] **Step 3: Verify rollback paths are documented**

Confirm the spec's rollback table is accurate:
- Stage 1 reversible by removing allow entries + `rm` files
- Stages 2/3 reversible by `rm` from `~/.claude/commands/`
- Stage 4 reversible by `git revert` in `multi_agent`

---

### Task 5.2: Manual confirmation gate before delete

**Files:** None — user gate.

- [ ] **Step 1: Pause and ask the user explicitly**

Print to the user:
```
All three commands smoke-tested OK:
  /code-review            (Claude — new harness)
  /code-review-hybrid     (8 Ollama + 1 Claude)
  /code-review-local      (all Ollama)

The multi_agent_local repo has been promoted into multi_agent + multi_agent_local_studio.
Specs and harness reference content are preserved in multi_agent/docs/superpowers/specs/.

Ready to delete multi_agent_local? This propagates across iCloud sync.
Type 'y' to delete, anything else to skip.
```

- [ ] **Step 2: Wait for user input.**

If `y`: proceed to Task 5.3.
If anything else: stop. The user can delete manually later.

---

### Task 5.3: Delete multi_agent_local (irreversible across cloud sync)

**Files:**
- Delete: `multi_agent_local/` (entire directory)

- [ ] **Step 1: Triple-check the path**

```bash
ls -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local" \
   && echo "EXISTS"
ls -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" \
   && echo "STUDIO EXISTS (do NOT delete this one)"
```

Expected: both paths print `EXISTS` (we delete the first, keep the second).

- [ ] **Step 2: Delete**

```bash
rm -rf "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local"
```

- [ ] **Step 3: Verify**

```bash
test ! -e "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local" \
   && echo "DELETED OK"
test -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" \
   && echo "STUDIO INTACT"
```

Expected: `DELETED OK` and `STUDIO INTACT`.

---

## Self-Review Notes

Spec coverage: every section of the spec has at least one task implementing it.
- §Architecture & File Layout → Task 2.1, 2.2, 4.3 (spec migration)
- §Three Orchestrators → Tasks 2.6-2.12 (local), 3.1 (hybrid), 4.1 (Claude)
- §Local-Ollama Bash Harness → Tasks 1.5 (script), 2.7/2.9/2.11 (orchestrator integration), 1.6 (concurrency setup)
- §Infrastructure Deltas → Tasks 1.2, 1.3, 1.4
- §Testing & Rollout → Tasks 1.7, 2.15-2.16, 3.3-3.4, 4.4, 5.1
- §Decision Log → encoded in the implementation choices (e.g., D5 failure policy split shows up in Task 2.12 vs Task 3.1 Step 4)

Type/name consistency: `run_local_agent.sh` signature `(prompt_file, output_file, agent_name, [timeout])` is consistent across Tasks 1.5, 2.7, 2.9, 2.11. Blackboard keys `phase2/<agent>_plan` and `phase3/<agent>_debate` are consistent across all three orchestrator authoring tasks.
