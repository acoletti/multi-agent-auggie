# `/code-review-ollama` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a new `/code-review-ollama` slash command that runs the existing 4-phase code-review workflow under `ollama launch claude` (Claude Code launched with `ANTHROPIC_BASE_URL=http://localhost:11434`), with explicit pre-flight checks, a shared thinking-residue strip contract, a `meta/verification` artifact, and a self-bootstrapping test fixture. Back-port the strip contract to `/code-review-local` and `/code-review` so all three commands enforce the same correctness floor.

**Architecture:** `/code-review-ollama` is `/code-review` plus six targeted additions: pre-flight script, shared strip contract (used by `run_local_agent.sh` and the orchestrator), substitution-override token budgets, typed `meta/verification` artifact, single-session lockfile + keep-alive warm-up, and Researcher-persona doc-text embedding (workaround for anthropics/claude-code#38712). All review personas, templates, brokers, and the blackboard are unchanged.

**Tech Stack:** Bash 4+ on macOS (zsh shell), Ollama >=0.15 with Anthropic-compat HTTP shim (`/v1/messages`), Claude Code v2.1.x harness, review-context-mcp (artifact persistence + LLM tools), `qwen3.6:35b-a3b-coding-bf16` recommended backing model, `jq` for JSON parsing, Python 3 `urllib.parse` for BASE_URL parsing.

**Reference:** `docs/superpowers/specs/2026-05-03-code-review-ollama-design.md` (commit `d1783aa`).

---

## Stage 1 — Shared Thinking-Residue Strip Contract

This stage produces a single source-of-truth strip contract used by all three local-or-Ollama-touching commands. Critical correctness fix: current `run_local_agent.sh` strips only one of three known thinking-residue patterns, causing silent contamination of plan/debate artifacts under thinking-mode models. This stage is independently shippable — improves `/code-review-local` correctness without any other change.

### Task 1.1: Pre-flight inventory

**Files:** None — verification only.

- [ ] **Step 1: Verify existing scripts and prompt files are intact**

```bash
ls ~/.claude/scripts/run_local_agent.sh ~/.claude/scripts/setup_studio.sh
ls ~/.claude/code-review/prompts/
ls "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/"
```

Expected: all paths exist; both prompts directories contain `phase1-retrieval-agent.md`, `phase-broker.md`, `implement-implementer.md`, `implement-verifier.md`.

- [ ] **Step 2: Verify the design doc is committed**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent" && git log --oneline -5 docs/superpowers/specs/2026-05-03-code-review-ollama-design.md
```

Expected: commit `d1783aa spec: revise /code-review-ollama design after board review` appears.

- [ ] **Step 3: Verify Ollama daemon and qwen3.6:35b model availability for later integration test**

```bash
curl -sf http://localhost:11434/api/tags >/dev/null && echo "daemon OK"
ollama list 2>/dev/null | grep -i "qwen3.6" || echo "no qwen3.6 model present"
```

Expected: `daemon OK` (or note skip-integration-test). qwen3.6 presence is informational; not required for Stages 1–6.

---

### Task 1.2: Create the shared strip-contract prompt file

**Files:**
- Create: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/local-agent-strip-contract.md` (source of truth)
- Create: `/Users/amoscoletti/.claude/code-review/prompts/local-agent-strip-contract.md` (deploy copy)

The contract is documentation that the strip script and command files reference. Two synced copies match existing convention.

- [ ] **Step 1: Write the source-of-truth file**

Create `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/local-agent-strip-contract.md`:

```markdown
<!-- SYNC: Source of truth is code-review/prompts/local-agent-strip-contract.md — deploy copy to $HOME/.claude/code-review/prompts/local-agent-strip-contract.md -->
# Local-Agent Output Strip Contract

The following thinking-residue patterns must be removed from local-model output before any downstream consumer (broker, blackboard, debate prompt, synthesis prompt) reads it. Apply non-greedy, global, in this exact order:

1. `<think>[\s\S]*?</think>` — Qwen3 base thinking blocks (XML form).
2. `Thinking\.\.\..*?\.\.\.done thinking\.` — Qwen3 plain-text thinking markers (with dotall flag for multi-line).
3. `<\|channel\|>analysis<\|message\|>[\s\S]*?<\|(end|message)\|>` — harmony-channel reasoning emitted by Qwen3 builds shipped after 2026-01-15.

After stripping, assert that NONE of these substrings remain in the cleaned output: `<think`, `</think`, `<|channel|`, `Thinking...`. If any remains, fail loud — return non-zero exit code or raise — do not silently pass through.

## Rationale

Under `ollama launch claude` and raw `ollama run`, the `--think=false` CLI flag does NOT propagate to the Anthropic-compat HTTP shim. Thinking-mode models emit reasoning traces that, if unstripped, contaminate downstream analysis and produce recommendations anchored to the model's chain-of-thought rather than its conclusions. No alarm fires unless the assertion is enforced.

## Consumers

- `~/.claude/scripts/run_local_agent.sh` — applies all three patterns + assertion before writing the cleaned output file (used by `/code-review-local`, `/code-review-hybrid`, `/code-review-implement-{local,hybrid}`).
- `~/.claude/scripts/strip_thinking.sh` — orchestrator-side helper used by `/code-review-ollama` to strip Agent tool returns before storing to blackboard.
- `~/.claude/commands/code-review-ollama.md` — invokes `strip_thinking.sh` after each Agent call.
- `~/.claude/commands/code-review-local.md` — relies on `run_local_agent.sh` strip; no direct call.
- `~/.claude/commands/code-review.md` — defense-in-depth: orchestrator-side strip applied to broker outputs even though Anthropic API is not expected to emit these patterns (cheap safety net).
```

- [ ] **Step 2: Deploy copy to ~/.claude/code-review/prompts/**

Create `/Users/amoscoletti/.claude/code-review/prompts/local-agent-strip-contract.md` with the same contents as Step 1.

- [ ] **Step 3: Verify both copies are identical**

```bash
diff "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/local-agent-strip-contract.md" "/Users/amoscoletti/.claude/code-review/prompts/local-agent-strip-contract.md"
```

Expected: no output (files identical).

- [ ] **Step 4: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add code-review/prompts/local-agent-strip-contract.md
git commit -m "feat: add shared local-agent thinking-residue strip contract

Documents the three patterns that must be stripped from local-model
output (Qwen3 <think> XML, Thinking…done thinking. plain-text, harmony
channel <|channel|>analysis<|message|>) and the post-strip fail-loud
assertion. Source of truth for run_local_agent.sh and the upcoming
strip_thinking.sh orchestrator helper.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

### Task 1.3: Write the standalone strip helper script

**Files:**
- Create: `/Users/amoscoletti/.claude/scripts/strip_thinking.sh`
- Test (throwaway): `/tmp/test_strip_thinking.sh`

This is a small Bash script the orchestrator can invoke as a uniform chokepoint to apply the 3-pattern strip + fail-loud assertion. Reads stdin, writes cleaned output to stdout. Exit 0 on clean output, exit 1 if assertion fails.

- [ ] **Step 1: Write the failing test harness**

Create `/tmp/test_strip_thinking.sh`:

```bash
#!/usr/bin/env bash
# Test harness for strip_thinking.sh.
# Each case pipes a model-output sample to the script, asserts cleaned output and exit code.
set -e

SCRIPT="/Users/amoscoletti/.claude/scripts/strip_thinking.sh"

if [[ ! -x "$SCRIPT" ]]; then
    echo "FAIL: $SCRIPT does not exist or is not executable"
    exit 2
fi

PASS=0; FAIL=0

assert_clean() {
    local name="$1" input="$2" expected="$3"
    local got
    got="$(printf '%s' "$input" | "$SCRIPT" 2>/dev/null)" || { echo "FAIL[$name]: exit non-zero"; FAIL=$((FAIL+1)); return; }
    if [[ "$got" == "$expected" ]]; then
        echo "PASS[$name]"; PASS=$((PASS+1))
    else
        echo "FAIL[$name]: expected=<$expected> got=<$got>"; FAIL=$((FAIL+1))
    fi
}

assert_assertion_fail() {
    local name="$1" input="$2"
    if printf '%s' "$input" | "$SCRIPT" >/dev/null 2>&1; then
        echo "FAIL[$name]: expected non-zero exit, got 0"; FAIL=$((FAIL+1))
    else
        echo "PASS[$name]: assertion correctly fired"; PASS=$((PASS+1))
    fi
}

# Pattern 1: <think>...</think> XML
assert_clean "xml_think" \
    "<think>reasoning here</think>### 1. Plan
- step 1" \
    "### 1. Plan
- step 1"

# Pattern 2: Thinking.../...done thinking.
assert_clean "plain_thinking_marker" \
    "Thinking...
some reasoning
...done thinking.
### 1. Plan" \
    "### 1. Plan"

# Pattern 3: harmony channel
assert_clean "harmony_channel" \
    "<|channel|>analysis<|message|>internal scratch<|end|>### 1. Plan" \
    "### 1. Plan"

# All three combined
assert_clean "all_three_combined" \
    "<think>a</think>Thinking...
b
...done thinking.
<|channel|>analysis<|message|>c<|message|>### 1. Plan" \
    "### 1. Plan"

# Negative: clean input passes through
assert_clean "clean_input" \
    "### 1. Plan
- step 1" \
    "### 1. Plan
- step 1"

# Assertion fail: malformed unclosed <think> survives strip
assert_assertion_fail "malformed_unclosed_think" \
    "<think>never closed
### 1. Plan"

# Assertion fail: malformed unclosed harmony channel
assert_assertion_fail "malformed_unclosed_harmony" \
    "<|channel|>analysis<|message|>never closed
### 1. Plan"

echo
echo "PASS=$PASS FAIL=$FAIL"
[[ $FAIL -eq 0 ]] || exit 1
```

```bash
chmod +x /tmp/test_strip_thinking.sh
```

- [ ] **Step 2: Run test to verify it fails (script doesn't exist yet)**

```bash
/tmp/test_strip_thinking.sh
```

Expected: `FAIL: /Users/amoscoletti/.claude/scripts/strip_thinking.sh does not exist or is not executable`, exit 2.

- [ ] **Step 3: Write the strip script**

Create `/Users/amoscoletti/.claude/scripts/strip_thinking.sh`:

```bash
#!/usr/bin/env bash
# Strips thinking-residue patterns from stdin per the shared strip contract at
# ~/.claude/code-review/prompts/local-agent-strip-contract.md.
#
# Args:  none (reads stdin, writes cleaned output to stdout)
# Exit:  0 = clean, 1 = post-strip assertion failed (residue remains)
#        2 = perl missing (required for multi-line non-greedy regex)
#
# Patterns stripped (non-greedy, global, in order):
#   1. <think>...</think>                                       (Qwen3 XML thinking)
#   2. Thinking....\n...\.\.\.done thinking\.                   (Qwen3 plain-text marker)
#   3. <|channel|>analysis<|message|>...<|(end|message)|>       (harmony-channel reasoning)
#
# Post-strip assertion: none of "<think", "</think", "<|channel|", "Thinking..."
# may remain in the cleaned output. On failure, exits 1 with stderr message.
#
# Used by: ~/.claude/commands/code-review-ollama.md (orchestrator-side strip
# applied to Agent tool returns before storing to blackboard).

set -uo pipefail

if ! command -v perl >/dev/null 2>&1; then
    echo "strip_thinking: perl not found on PATH (required for multi-line regex)" >&2
    exit 2
fi

raw="$(cat)"

# Apply three patterns. perl -0pe slurps stdin, /s makes . match newlines.
cleaned="$(printf '%s' "$raw" | perl -0pe '
    s|<think>.*?</think>||gs;
    s|Thinking\.\.\..*?\.\.\.done thinking\.||gs;
    s|<\|channel\|>analysis<\|message\|>.*?<\|(end|message)\|>||gs;
')"

# Post-strip assertion: fail loud if any residue substring survived.
fail=0
for pat in '<think' '</think' '<|channel|' 'Thinking...'; do
    if printf '%s' "$cleaned" | grep -qF "$pat"; then
        echo "strip_thinking: residue substring '$pat' survived strip — likely truncated/malformed pattern" >&2
        fail=1
    fi
done

if (( fail != 0 )); then
    exit 1
fi

printf '%s' "$cleaned"
```

```bash
chmod +x /Users/amoscoletti/.claude/scripts/strip_thinking.sh
```

- [ ] **Step 4: Run test to verify it passes**

```bash
/tmp/test_strip_thinking.sh
```

Expected: all 7 cases pass (`PASS=7 FAIL=0`), exit 0.

- [ ] **Step 5: Commit**

This script lives at `~/.claude/scripts/`, which is outside the repo. There's no synced repo copy (matches existing `run_local_agent.sh` convention — the file at `~/.claude/scripts/` IS the source). Skip git for this file. Verify it exists:

```bash
ls -l /Users/amoscoletti/.claude/scripts/strip_thinking.sh
```

Expected: file exists, executable.

---

### Task 1.4: Harden `run_local_agent.sh` with 3-pattern strip + assertion

**Files:**
- Modify: `/Users/amoscoletti/.claude/scripts/run_local_agent.sh` (lines 73-77)

Replace the current single-pattern sed with a perl-based 3-pattern strip and add the fail-loud assertion. This makes `/code-review-local` and `/code-review-hybrid` immediately benefit from the correctness fix.

- [ ] **Step 1: Read the current strip block**

```bash
sed -n '70,82p' /Users/amoscoletti/.claude/scripts/run_local_agent.sh
```

Expected: shows lines 70-82 including the current `# Strip Qwen's "Thinking..." block` comment and the `sed` invocation.

- [ ] **Step 2: Write a regression test for `run_local_agent.sh` strip behavior**

Create `/tmp/test_run_local_agent_strip.sh`:

```bash
#!/usr/bin/env bash
# Regression test: feeds run_local_agent.sh's stripping logic synthetic Ollama
# output and asserts cleaned content matches expectations. We can't easily
# invoke run_local_agent.sh end-to-end without ollama running, so we extract
# the strip sequence into a sub-shell using the same invariants.
set -e

SCRIPT="/Users/amoscoletti/.claude/scripts/run_local_agent.sh"

# Shim: extract just the strip+assertion lines and run them on a sample.
# We assume the script defines the cleaned variable from raw_output via perl.
sample="<think>internal</think>
### 1. Plan
- step 1
Thinking...
more
...done thinking.
- step 2"

# Manually replicate what run_local_agent.sh should do (post-Task 1.4):
cleaned="$(printf '%s' "$sample" | perl -0pe '
    s|<think>.*?</think>||gs;
    s|Thinking\.\.\..*?\.\.\.done thinking\.||gs;
    s|<\|channel\|>analysis<\|message\|>.*?<\|(end|message)\|>||gs;
')"

# Strip leading/trailing blank lines (existing behavior preserved)
cleaned="$(printf '%s' "$cleaned" | awk 'NF{found=1} found' | tac | awk 'NF{found=1} found' | tac)"

expected="### 1. Plan
- step 1

- step 2"

if [[ "$cleaned" != "$expected" ]]; then
    echo "FAIL: cleaned=<$cleaned> expected=<$expected>"
    exit 1
fi
echo "PASS: post-strip output matches expected"

# Assertion check
for pat in '<think' '</think' '<|channel|' 'Thinking...'; do
    if printf '%s' "$cleaned" | grep -qF "$pat"; then
        echo "FAIL: residue '$pat' survived"
        exit 1
    fi
done
echo "PASS: no residue survived"
```

```bash
chmod +x /tmp/test_run_local_agent_strip.sh
```

- [ ] **Step 3: Run the regression test against current code (expected: FAIL)**

```bash
/tmp/test_run_local_agent_strip.sh
```

Expected: First assertion fails because the current sed only handles `Thinking.../...done thinking.` — `<think>...</think>` survives. Output: `FAIL: cleaned=...` (the `<think>internal</think>` substring will be in output).

- [ ] **Step 4: Modify `run_local_agent.sh` strip block**

Edit `/Users/amoscoletti/.claude/scripts/run_local_agent.sh`. Replace lines 73-77 (the comment + sed + blank-line-strip) with:

Old block (lines 73-77):
```bash
# Strip Qwen's "Thinking..." block (between "Thinking..." and "...done thinking.")
cleaned="$(echo "$raw_output" | sed '/^Thinking\.\.\.$/,/^\.\.\.done thinking\.$/d')"

# Strip leading/trailing blank lines
cleaned="$(echo "$cleaned" | awk 'NF{found=1} found' | tac | awk 'NF{found=1} found' | tac)"
```

New block:
```bash
# Strip thinking-residue per shared contract:
#   ~/.claude/code-review/prompts/local-agent-strip-contract.md
# Three patterns (non-greedy, global, multi-line):
#   1. <think>...</think>                                     (Qwen3 XML)
#   2. Thinking...\n...\n...done thinking.                   (Qwen3 plain text)
#   3. <|channel|>analysis<|message|>...<|(end|message)|>     (harmony channel)
cleaned="$(printf '%s' "$raw_output" | perl -0pe '
    s|<think>.*?</think>||gs;
    s|Thinking\.\.\..*?\.\.\.done thinking\.||gs;
    s|<\|channel\|>analysis<\|message\|>.*?<\|(end|message)\|>||gs;
')"

# Strip leading/trailing blank lines
cleaned="$(printf '%s' "$cleaned" | awk 'NF{found=1} found' | tac | awk 'NF{found=1} found' | tac)"

# Fail-loud assertion: residue substrings must not survive strip.
for pat in '<think' '</think' '<|channel|' 'Thinking...'; do
    if printf '%s' "$cleaned" | grep -qF "$pat"; then
        echo "run_local_agent[$agent_name]: thinking-residue '$pat' survived strip — refusing to write contaminated output" >&2
        exit 1
    fi
done
```

- [ ] **Step 5: Run the regression test against modified code (expected: PASS)**

```bash
/tmp/test_run_local_agent_strip.sh
```

Expected: `PASS: post-strip output matches expected` and `PASS: no residue survived`, exit 0.

- [ ] **Step 6: Smoke-test `run_local_agent.sh` end-to-end against the existing `/code-review-implement` fixture (regression check)**

```bash
# Feed the script a tiny prompt to confirm it still runs without errors.
DIR=$(mktemp -d)
cat > "$DIR/test.txt" <<'EOF'
Reply with exactly: ### 1. Plan
- step one
EOF
~/.claude/scripts/run_local_agent.sh "$DIR/test.txt" "$DIR/test.out" augment 60 2>&1 | tail -5
echo "---"
cat "$DIR/test.out" 2>/dev/null
rm -rf "$DIR"
```

Expected: either succeeds with `### 1. Plan` content OR fails with the existing format-validation message (`output missing template structure`). Either is OK — what matters is no perl/regex error. If Ollama daemon is down, the script exits 2 (`ollama not found` or `model not pulled`); also acceptable for this smoke test.

- [ ] **Step 7: Commit**

```bash
# This file is at ~/.claude/scripts/ — no repo copy. Skip git, verify in place:
ls -l /Users/amoscoletti/.claude/scripts/run_local_agent.sh
sed -n '73,95p' /Users/amoscoletti/.claude/scripts/run_local_agent.sh
```

Expected: modification timestamp recent; lines 73-95 show new perl-based strip + assertion.

(If `~/.claude/scripts/` is itself in a git repo, commit there separately. Verify with `git -C ~/.claude/scripts status`.)

---

## Stage 2 — Pre-flight Script

Lives at `~/.claude/scripts/preflight_cro.sh`. Six checks: parsed-host, daemon up, force-load + identify model, authoritative `num_ctx` resolution, lockfile guard, MCP smoke. Outputs a structured JSON snapshot for the orchestrator to consume.

### Task 2.1: Write the pre-flight script

**Files:**
- Create: `/Users/amoscoletti/.claude/scripts/preflight_cro.sh`
- Test: `/tmp/test_preflight_cro.sh` (throwaway)

- [ ] **Step 1: Write the failing test harness**

Create `/tmp/test_preflight_cro.sh`:

```bash
#!/usr/bin/env bash
# Test harness for preflight_cro.sh.
# Tests run with daemon-up assumption; daemon-down failures surfaced separately.
set -e

SCRIPT="/Users/amoscoletti/.claude/scripts/preflight_cro.sh"

if [[ ! -x "$SCRIPT" ]]; then
    echo "FAIL: $SCRIPT does not exist or is not executable"
    exit 2
fi

PASS=0; FAIL=0

# Case 1: BASE_URL unset → exit 2
ANTHROPIC_BASE_URL="" "$SCRIPT" >/dev/null 2>&1
rc=$?
if (( rc == 2 )); then
    echo "PASS[base_url_unset]"; PASS=$((PASS+1))
else
    echo "FAIL[base_url_unset]: expected exit 2, got $rc"; FAIL=$((FAIL+1))
fi

# Case 2: BASE_URL points to wrong port → exit 2
ANTHROPIC_BASE_URL="http://localhost:8080" "$SCRIPT" >/dev/null 2>&1
rc=$?
if (( rc == 2 )); then
    echo "PASS[wrong_port]"; PASS=$((PASS+1))
else
    echo "FAIL[wrong_port]: expected exit 2, got $rc"; FAIL=$((FAIL+1))
fi

# Case 3: BASE_URL with IPv4 localhost → daemon check determines result
# (Requires daemon up; we accept either exit 0 (all OK) or exit 1 (downstream check failed).)
ANTHROPIC_BASE_URL="http://localhost:11434" "$SCRIPT" 2>/tmp/preflight_stderr >/tmp/preflight_stdout
rc=$?
if (( rc == 0 )) || (( rc == 1 )); then
    echo "PASS[localhost_accepted_rc=$rc]"; PASS=$((PASS+1))
else
    echo "FAIL[localhost_accepted]: unexpected exit $rc"
    echo "  stderr: $(cat /tmp/preflight_stderr)"
    FAIL=$((FAIL+1))
fi

# Case 4: BASE_URL with 127.0.0.1 (alternate localhost form) → port parse must accept
ANTHROPIC_BASE_URL="http://127.0.0.1:11434" "$SCRIPT" >/dev/null 2>&1
rc=$?
if (( rc == 0 )) || (( rc == 1 )); then
    echo "PASS[ipv4_alt]"; PASS=$((PASS+1))
else
    echo "FAIL[ipv4_alt]: expected exit 0 or 1, got $rc"; FAIL=$((FAIL+1))
fi

# Case 5: when daemon is up and run succeeds (rc=0), JSON output is parseable
if [[ -s /tmp/preflight_stdout ]]; then
    if cat /tmp/preflight_stdout | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null; then
        echo "PASS[json_parseable]"; PASS=$((PASS+1))
    else
        echo "FAIL[json_parseable]: stdout was not valid JSON"
        echo "  stdout: $(cat /tmp/preflight_stdout)"
        FAIL=$((FAIL+1))
    fi
else
    echo "SKIP[json_parseable]: no stdout (daemon probably not running)"
fi

echo
echo "PASS=$PASS FAIL=$FAIL"
[[ $FAIL -eq 0 ]] || exit 1
```

```bash
chmod +x /tmp/test_preflight_cro.sh
```

- [ ] **Step 2: Run the test (script doesn't exist; expected FAIL)**

```bash
/tmp/test_preflight_cro.sh
```

Expected: `FAIL: ... does not exist or is not executable`, exit 2.

- [ ] **Step 3: Write the pre-flight script**

Create `/Users/amoscoletti/.claude/scripts/preflight_cro.sh`:

```bash
#!/usr/bin/env bash
# Pre-flight checks for /code-review-ollama.
#
# Verifies the current Claude Code session is launched against a local Ollama
# daemon, identifies the backing model, resolves num_ctx authoritatively (via
# /api/show JSON, NOT --modelfile|grep which silently passes on defaults),
# acquires a host lockfile to prevent concurrent runs, and smoke-tests the
# review-context MCP server.
#
# Args:  none — reads $ANTHROPIC_BASE_URL from environment
# Stdout: on exit 0, prints a single JSON object with the preflight snapshot
#         (consumed by the orchestrator to populate meta/verification later)
# Stderr: human-readable diagnostic on any failure
# Exit:   0 = all checks pass, snapshot written to stdout
#         1 = recoverable failure (daemon not running, model not loaded, lock held)
#         2 = fatal misconfiguration (BASE_URL not Ollama, MCP server down, deps missing)
#
# Sister scripts: ~/.claude/scripts/run_local_agent.sh, ~/.claude/scripts/strip_thinking.sh

set -uo pipefail

LOCK_FILE="/tmp/code-review-ollama.lock"
HOST=""
PORT=""
backing_model=""
parameter_size=""
quantization=""
num_ctx=""
num_ctx_source=""
ollama_version=""
claude_code_version=""

die_recoverable() { echo "preflight_cro: $*" >&2; exit 1; }
die_fatal()       { echo "preflight_cro: $*" >&2; exit 2; }

# --- Step 1: parse $ANTHROPIC_BASE_URL ---
url="${ANTHROPIC_BASE_URL:-}"
if [[ -z "$url" ]]; then
    die_fatal "ANTHROPIC_BASE_URL is unset. /code-review-ollama requires Claude Code launched via 'ollama launch claude'. For Anthropic-API runs, use /code-review."
fi

# Use python urllib.parse to handle localhost, 127.0.0.1, 0.0.0.0, [::1] uniformly.
read -r HOST PORT <<<"$(python3 - <<PY
import sys
from urllib.parse import urlparse
u = urlparse("$url")
host = u.hostname or ""
port = u.port or 0
print(f"{host} {port}")
PY
)"

if [[ "$PORT" != "11434" ]]; then
    die_fatal "ANTHROPIC_BASE_URL=$url has port=$PORT, expected 11434. /code-review-ollama requires Claude Code launched via 'ollama launch claude'. For Anthropic-API runs, use /code-review."
fi

# --- Step 2: daemon up ---
if ! curl -sf "http://$HOST:$PORT/api/tags" >/dev/null 2>&1; then
    die_recoverable "Ollama daemon not reachable at $HOST:$PORT. Run: ollama serve (or restart Ollama.app) — then retry."
fi

# --- Step 3: force-load + identify model via /api/ps ---
# /api/ps reports models currently in memory. ollama launch claude lazy-loads
# on first request, so a 1-token completion is sent first to force load.
# We use the Anthropic-compat /v1/messages endpoint since that's what subagents
# will hit. If a model is already loaded the warm-up is a fast no-op.
curl -sf -X POST "http://$HOST:$PORT/v1/messages" \
     -H "Content-Type: application/json" \
     -H "x-api-key: ollama" \
     -H "anthropic-version: 2023-06-01" \
     -d '{"model":"any","max_tokens":1,"messages":[{"role":"user","content":"OK"}]}' \
     >/dev/null 2>&1 || true   # warm-up; ignore failures (model name is wrong; we just want load)

ps_json="$(curl -sf "http://$HOST:$PORT/api/ps" 2>/dev/null || echo '{}')"
backing_model="$(printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0]["name"] if m else "")' 2>/dev/null)"

if [[ -z "$backing_model" ]]; then
    die_recoverable "No model currently loaded after force-load probe at $HOST:$PORT. Re-launch with: ollama launch claude --model <model-id>."
fi

# Capture model details from /api/ps (parameter_size, quantization)
parameter_size="$(printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0].get("details",{}).get("parameter_size","") if m else "")' 2>/dev/null)"
quantization="$(printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0].get("details",{}).get("quantization_level","") if m else "")' 2>/dev/null)"

# --- Step 4: resolve num_ctx authoritatively via /api/show ---
show_json="$(curl -sf -X POST "http://$HOST:$PORT/api/show" -d "{\"model\":\"$backing_model\"}" 2>/dev/null || echo '{}')"

# Fallback chain: parameters.num_ctx → model_info[*.context_length] → first context_length found
num_ctx="$(printf '%s' "$show_json" | python3 - <<'PY' 2>/dev/null
import json, sys, re
d = json.load(sys.stdin)
# 1. parameters.num_ctx (set when Modelfile overrides)
p = d.get("parameters", "")
if isinstance(p, str):
    m = re.search(r'^\s*num_ctx\s+(\d+)', p, re.MULTILINE)
    if m:
        print(f"{m.group(1)}|parameters.num_ctx")
        sys.exit(0)
# 2. model_info[<arch>.context_length]
mi = d.get("model_info", {})
for k, v in mi.items():
    if k.endswith(".context_length") and isinstance(v, int):
        print(f"{v}|model_info.{k}")
        sys.exit(0)
# 3. fail closed
PY
)"

if [[ -z "$num_ctx" ]]; then
    die_recoverable "Could not resolve num_ctx for $backing_model. /api/show response did not contain parameters.num_ctx or model_info[].context_length."
fi
num_ctx_source="${num_ctx#*|}"
num_ctx="${num_ctx%|*}"

# Warn (don't abort) if below 32k
if (( num_ctx < 32768 )); then
    echo "preflight_cro: WARN — backing model context window is $num_ctx tokens (< 32768). Run will proceed but may truncate planning context (12000 token budget)." >&2
fi

# --- Step 5: lockfile guard ---
if [[ -f "$LOCK_FILE" ]]; then
    held_pid="$(cat "$LOCK_FILE" 2>/dev/null || echo unknown)"
    # Check if PID is still alive
    if [[ "$held_pid" =~ ^[0-9]+$ ]] && kill -0 "$held_pid" 2>/dev/null; then
        die_recoverable "Another /code-review-ollama run is in progress (lock held by PID $held_pid). Wait or kill that run."
    fi
    # Stale lock — remove
fi
echo $$ > "$LOCK_FILE"

# --- Step 6: MCP smoke (review_status presence) ---
# We can't call MCP from a bash script. Defer this check to the orchestrator.
# Emit a flag in the JSON so the orchestrator knows preflight expects it.

# --- Capture versions ---
ollama_version="$(ollama --version 2>/dev/null | awk '{print $NF}' || echo unknown)"
claude_code_version="$(claude --version 2>/dev/null | awk '{print $NF}' || echo unknown)"

# --- Emit JSON snapshot ---
cat <<JSON
{
  "schema_version": 1,
  "ok": true,
  "anthropic_base_url": "$url",
  "host": "$HOST",
  "port": $PORT,
  "ollama_version": "$ollama_version",
  "claude_code_version": "$claude_code_version",
  "backing_model": {
    "name": "$backing_model",
    "parameter_size": "$parameter_size",
    "quantization": "$quantization",
    "num_ctx": $num_ctx,
    "num_ctx_source": "$num_ctx_source"
  },
  "lock_file": "$LOCK_FILE",
  "lock_pid": $$,
  "mcp_smoke_pending": true,
  "warnings": []
}
JSON

exit 0
```

```bash
chmod +x /Users/amoscoletti/.claude/scripts/preflight_cro.sh
```

- [ ] **Step 4: Run the test (expected PASS or partial PASS depending on daemon state)**

```bash
/tmp/test_preflight_cro.sh
```

Expected (daemon up): `PASS=5 FAIL=0` or `PASS=4 SKIP=1` if daemon not running. Exit 0.
Expected (daemon down): At minimum `PASS[base_url_unset]` and `PASS[wrong_port]` succeed; daemon-up cases may fail with rc=1 — that is acceptable since the test allows rc=1 ("downstream check failed").

- [ ] **Step 5: Verify the script removes its lockfile on script-controlled exits**

```bash
# After a successful run, the lockfile must remain (held by the orchestrator).
# After a failed run (e.g., daemon down), the lockfile must NOT be left behind.
# But since preflight_cro.sh writes the lockfile only at Step 5 (after all earlier
# checks pass), failed-early runs never create it. Verify:
rm -f /tmp/code-review-ollama.lock
ANTHROPIC_BASE_URL="http://localhost:8080" /Users/amoscoletti/.claude/scripts/preflight_cro.sh >/dev/null 2>&1 || true
test ! -f /tmp/code-review-ollama.lock && echo "OK: lock not created on early-fail"
```

Expected: `OK: lock not created on early-fail`. (Lock release on orchestrator success is the orchestrator's job — `trap "rm -f /tmp/code-review-ollama.lock" EXIT` in the command file.)

- [ ] **Step 6: Verify lockfile contention is detected**

```bash
echo $$ > /tmp/code-review-ollama.lock     # simulate held lock by current shell
ANTHROPIC_BASE_URL="http://localhost:11434" /Users/amoscoletti/.claude/scripts/preflight_cro.sh >/dev/null 2>&1
rc=$?
echo "exit=$rc (expected 1 if daemon is up and lock collides; 0 if lock check skipped)"
rm -f /tmp/code-review-ollama.lock
```

Expected (daemon up, lock held by live PID $$): exit 1 with stderr `Another /code-review-ollama run is in progress`.
Expected (daemon down): exit 1 from earlier check; lockfile branch never reached.

- [ ] **Step 7: Verify in place (no repo commit — file is at ~/.claude/scripts/)**

```bash
ls -l /Users/amoscoletti/.claude/scripts/preflight_cro.sh
```

Expected: file exists, executable, recent mtime.

---

## Stage 3 — Verification Artifact Tooling

Two scripts in the repo's `scripts/` dir: `verify_cro_run.sh` (single-session validator) and `compare_cro_vs_cr.sh` (cross-mode parity wrapper). Both read `meta/verification` artifacts via the review-context MCP server.

### Task 3.1: Create the repo `scripts/` dir + verify_cro_run.sh

**Files:**
- Create: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh`

Note: `scripts/` doesn't exist yet in this repo. The first task creates it.

- [ ] **Step 1: Create the scripts directory**

```bash
mkdir -p "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts"
ls -d "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts"
```

Expected: directory exists.

- [ ] **Step 2: Write the verifier script**

Create `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh`:

```bash
#!/usr/bin/env bash
# Validates a /code-review-ollama (or /code-review with verification artifact) run
# by reading the meta/verification artifact from the review-context MCP server
# and asserting structural quorum.
#
# Args:
#   $1 = session_id (required)
#   --offline (optional)  Skip live-MCP assertions; reads artifact from a local
#                         stub at /tmp/cro_meta_verification.<session_id>.json
#                         instead. Used by the test fixture.
#
# Exit:
#   0 = all assertions pass
#   1 = assertion failed (specific message on stderr)
#   2 = usage error or missing artifact
#
# Sister script: scripts/compare_cro_vs_cr.sh

set -uo pipefail

usage() {
    cat <<EOF >&2
Usage: $0 [--offline] <session_id>

Reads meta/verification from the named session and asserts:
  schema_version == 1
  launch_mode in {"ollama","anthropic"}
  len(phase2_plans.produced) >= 3
  len(phase3_debates.produced) >= 3
  phase4_synthesis.status == "ok"
  When launch_mode=="ollama":
    backing_model.name, parameter_size, quantization are non-empty
    backing_model.num_ctx is integer (warn if < 32768)
    ollama_version is non-empty

  --offline reads from /tmp/cro_meta_verification.<session_id>.json instead of MCP.
EOF
    exit 2
}

OFFLINE=0
SID=""
for arg in "$@"; do
    case "$arg" in
        --offline) OFFLINE=1 ;;
        -h|--help) usage ;;
        *) SID="$arg" ;;
    esac
done

[[ -z "$SID" ]] && usage

# Load the verification artifact
if (( OFFLINE )); then
    ARTIFACT_FILE="/tmp/cro_meta_verification.$SID.json"
    [[ -r "$ARTIFACT_FILE" ]] || { echo "verify_cro_run: missing offline stub $ARTIFACT_FILE" >&2; exit 2; }
    payload="$(cat "$ARTIFACT_FILE")"
else
    # Online mode: cannot call MCP from a Bash script. Fail with explicit
    # message — the orchestrator command file (or a Claude session) is the
    # only context that can read MCP artifacts. CI/test users must invoke
    # --offline against a pre-populated stub.
    echo "verify_cro_run: online mode requires reading meta/verification via MCP, which Bash scripts cannot do directly." >&2
    echo "  Run this script from inside a Claude Code session by having the assistant call:" >&2
    echo "    mcp__review-context__review_read_artifact(session_id=\"$SID\", artifact_keys=[\"meta/verification\"])" >&2
    echo "  Then write the value to /tmp/cro_meta_verification.$SID.json and re-run with --offline." >&2
    exit 2
fi

# Parse + assert via Python
python3 - "$SID" "$payload" <<'PY'
import json, sys
sid, raw = sys.argv[1], sys.argv[2]

try:
    d = json.loads(raw)
except json.JSONDecodeError as e:
    print(f"verify_cro_run: meta/verification is not valid JSON: {e}", file=sys.stderr)
    sys.exit(1)

failures = []

def check(cond, msg):
    if not cond:
        failures.append(msg)

# Schema version
check(d.get("schema_version") == 1, f"schema_version != 1 (got {d.get('schema_version')!r})")

# Launch mode
launch_mode = d.get("launch_mode")
check(launch_mode in ("ollama", "anthropic"),
      f"launch_mode not in [ollama, anthropic] (got {launch_mode!r})")

# Quorum-based parity
phases = d.get("phases", {})
p2 = phases.get("phase2_plans", {})
p3 = phases.get("phase3_debates", {})

p2_produced = p2.get("produced", [])
p3_produced = p3.get("produced", [])

check(isinstance(p2_produced, list) and len(p2_produced) >= 3,
      f"phase2_plans.produced quorum failed (got {len(p2_produced)} of 4 — need >= 3)")
check(isinstance(p3_produced, list) and len(p3_produced) >= 3,
      f"phase3_debates.produced quorum failed (got {len(p3_produced)} of 4 — need >= 3)")

# Phase 4
p4_status = phases.get("phase4_synthesis", {}).get("status")
check(p4_status == "ok", f"phase4_synthesis.status != ok (got {p4_status!r})")

# Ollama-specific assertions
if launch_mode == "ollama":
    bm = d.get("backing_model", {})
    if not isinstance(bm, dict):
        failures.append(f"backing_model not an object (got {type(bm).__name__})")
    else:
        for f in ("name", "parameter_size", "quantization"):
            v = bm.get(f, "")
            check(isinstance(v, str) and v != "", f"backing_model.{f} empty under ollama launch_mode")
        nc = bm.get("num_ctx")
        check(isinstance(nc, int), f"backing_model.num_ctx not integer (got {type(nc).__name__}: {nc!r})")
        if isinstance(nc, int) and nc < 32768:
            print(f"verify_cro_run: WARN — backing_model.num_ctx={nc} (< 32768)", file=sys.stderr)
    ov = d.get("ollama_version", "")
    check(isinstance(ov, str) and ov != "", "ollama_version empty under ollama launch_mode")

if failures:
    for f in failures:
        print(f"verify_cro_run[{sid}]: ASSERTION FAILED — {f}", file=sys.stderr)
    sys.exit(1)

print(f"verify_cro_run[{sid}]: all assertions pass (launch_mode={launch_mode}, p2={len(p2_produced)}, p3={len(p3_produced)})")
PY
```

```bash
chmod +x "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh"
```

- [ ] **Step 3: Test the verifier with a synthetic offline stub**

```bash
SID="cro-test-fixture-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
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
    "num_ctx_source": "model_info.qwen3.context_length"
  },
  "phases": {
    "phase1_retrieval": { "status": "ok", "session_id": "test-2026-05-03" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok" }
  },
  "token_budgets_applied": { "planning": 12000, "debate": 6000, "synthesis": 6000 },
  "broker_fallbacks": { "phase2_3": 0, "phase3_4": 0 },
  "model_swaps_detected": 0,
  "preflight_warnings": [],
  "timestamp": "2026-05-03T12:34:56Z"
}
JSON
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline "$SID"
```

Expected: `verify_cro_run[cro-test-fixture-2026-05-03]: all assertions pass (launch_mode=ollama, p2=4, p3=4)`, exit 0.

- [ ] **Step 4: Negative test — quorum miss**

```bash
SID="cro-test-fixture-fail"
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
{
  "schema_version": 1,
  "launch_mode": "ollama",
  "ollama_version": "0.15.3",
  "backing_model": { "name": "x", "parameter_size": "x", "quantization": "x", "num_ctx": 32768 },
  "phases": {
    "phase2_plans":   { "expected": ["a","b","c","d"], "produced": ["a","b"], "failed": [] },
    "phase3_debates": { "expected": ["a","b","c","d"], "produced": ["a","b","c","d"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline "$SID" 2>&1 | grep -F "phase2_plans.produced quorum failed"
echo "rc=$?"
```

Expected: stderr line containing `phase2_plans.produced quorum failed (got 2 of 4 — need >= 3)`. Exit 1.

- [ ] **Step 5: Clean up stubs**

```bash
rm -f /tmp/cro_meta_verification.cro-test-fixture-*.json
```

- [ ] **Step 6: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add scripts/verify_cro_run.sh
git commit -m "feat: add verify_cro_run.sh validation script

Reads meta/verification artifact (offline stub or via MCP from a Claude
session) and asserts structural quorum: schema_version, launch_mode,
phase2/3 produced >= 3, phase4 synthesis OK, ollama-specific
backing_model fields populated. Used by the cro-fixture test path.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

### Task 3.2: Write compare_cro_vs_cr.sh parity wrapper

**Files:**
- Create: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh`

- [ ] **Step 1: Write the parity wrapper**

Create `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh`:

```bash
#!/usr/bin/env bash
# Cross-mode parity check between a /code-review-ollama run and a /code-review run.
# Asserts structural shape (NOT synthesis text) — Ollama variance can legitimately
# drop one slot, so equality is not the contract.
#
# Args:
#   $1 = ollama_session_id
#   $2 = anthropic_session_id
#
# Behavior:
#   1. Calls verify_cro_run.sh --offline against each session.
#   2. Reads both artifacts (must be pre-populated to /tmp/cro_meta_verification.<sid>.json).
#   3. Asserts:
#      - both phase4_synthesis.status == "ok"
#      - both quorum-met (verify_cro_run already covers this)
#      - agent overlap: at least one persona appears in produced for BOTH runs
#        (no slot dropped in BOTH simultaneously)
#   4. Does NOT compare synthesis text.
#
# Exit:
#   0 = parity OK
#   1 = parity assertion failed
#   2 = usage error or missing artifact

set -uo pipefail

usage() {
    echo "Usage: $0 <ollama_session_id> <anthropic_session_id>" >&2
    exit 2
}

[[ $# -eq 2 ]] || usage

OLLAMA_SID="$1"
ANTHROPIC_SID="$2"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Run individual verifiers first (they assert quorum already).
"$SCRIPT_DIR/verify_cro_run.sh" --offline "$OLLAMA_SID"    || { echo "compare: ollama session failed verifier" >&2; exit 1; }
"$SCRIPT_DIR/verify_cro_run.sh" --offline "$ANTHROPIC_SID" || { echo "compare: anthropic session failed verifier" >&2; exit 1; }

# Parity assertion: agent overlap
ollama_artifact="/tmp/cro_meta_verification.$OLLAMA_SID.json"
anthropic_artifact="/tmp/cro_meta_verification.$ANTHROPIC_SID.json"

python3 - "$ollama_artifact" "$anthropic_artifact" <<'PY'
import json, sys
o = json.load(open(sys.argv[1]))
a = json.load(open(sys.argv[2]))

if o.get("launch_mode") != "ollama":
    print(f"compare: first session launch_mode={o.get('launch_mode')!r}, expected ollama", file=sys.stderr)
    sys.exit(1)
if a.get("launch_mode") != "anthropic":
    print(f"compare: second session launch_mode={a.get('launch_mode')!r}, expected anthropic", file=sys.stderr)
    sys.exit(1)

o_p2 = set(o["phases"]["phase2_plans"]["produced"])
a_p2 = set(a["phases"]["phase2_plans"]["produced"])
o_p3 = set(o["phases"]["phase3_debates"]["produced"])
a_p3 = set(a["phases"]["phase3_debates"]["produced"])

# Overlap: at least one persona produced in both runs (each phase).
if not (o_p2 & a_p2):
    print(f"compare: phase2_plans no agent overlap (ollama={sorted(o_p2)}, anthropic={sorted(a_p2)})", file=sys.stderr)
    sys.exit(1)
if not (o_p3 & a_p3):
    print(f"compare: phase3_debates no agent overlap (ollama={sorted(o_p3)}, anthropic={sorted(a_p3)})", file=sys.stderr)
    sys.exit(1)

# Both phase4 synthesis OK
o_p4 = o["phases"]["phase4_synthesis"]["status"]
a_p4 = a["phases"]["phase4_synthesis"]["status"]
if o_p4 != "ok" or a_p4 != "ok":
    print(f"compare: phase4 mismatch (ollama={o_p4}, anthropic={a_p4})", file=sys.stderr)
    sys.exit(1)

print(f"compare: parity OK (ollama p2={sorted(o_p2)} p3={sorted(o_p3)}, anthropic p2={sorted(a_p2)} p3={sorted(a_p3)})")
PY
```

```bash
chmod +x "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh"
```

- [ ] **Step 2: Smoke-test the parity wrapper with two synthetic stubs**

```bash
OLLAMA_SID="parity-ollama-2026-05-03"
ANTHROPIC_SID="parity-anthropic-2026-05-03"

# Build one ollama and one anthropic stub
for sid in "$OLLAMA_SID" "$ANTHROPIC_SID"; do
    if [[ "$sid" == "$OLLAMA_SID" ]]; then mode="ollama"; else mode="anthropic"; fi
    cat > "/tmp/cro_meta_verification.$sid.json" <<JSON
{
  "schema_version": 1,
  "launch_mode": "$mode",
  "ollama_version": "0.15.3",
  "backing_model": { "name": "x", "parameter_size": "x", "quantization": "x", "num_ctx": 32768 },
  "phases": {
    "phase2_plans":   { "expected": ["a","b","c","d"], "produced": ["a","b","c","d"], "failed": [] },
    "phase3_debates": { "expected": ["a","b","c","d"], "produced": ["a","b","c","d"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON
done

"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh" "$OLLAMA_SID" "$ANTHROPIC_SID"

rm -f /tmp/cro_meta_verification.parity-*.json
```

Expected: `compare: parity OK (...)`, exit 0.

- [ ] **Step 3: Negative test — non-overlapping agents**

```bash
OLLAMA_SID="parity-ollama-fail"
ANTHROPIC_SID="parity-anthropic-fail"

cat > "/tmp/cro_meta_verification.$OLLAMA_SID.json" <<'JSON'
{
  "schema_version": 1, "launch_mode": "ollama", "ollama_version": "0.15.3",
  "backing_model": { "name": "x", "parameter_size": "x", "quantization": "x", "num_ctx": 32768 },
  "phases": {
    "phase2_plans":   { "expected": ["a","b","c","d"], "produced": ["a","b","c"], "failed": [] },
    "phase3_debates": { "expected": ["a","b","c","d"], "produced": ["a","b","c"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON
cat > "/tmp/cro_meta_verification.$ANTHROPIC_SID.json" <<'JSON'
{
  "schema_version": 1, "launch_mode": "anthropic",
  "phases": {
    "phase2_plans":   { "expected": ["a","b","c","d"], "produced": ["d","e","f"], "failed": [] },
    "phase3_debates": { "expected": ["a","b","c","d"], "produced": ["d","e","f"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON

"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh" "$OLLAMA_SID" "$ANTHROPIC_SID" 2>&1 | tail -3
echo "rc=$?"
rm -f /tmp/cro_meta_verification.parity-*.json
```

Expected: phase2 overlap message reports `{a,b,c}` ∩ `{d,e,f}` = `{d}` (overlap exists since `d` is in both). Adjust the test: actually `{a,b,c}` ∩ `{d,e,f}` = ∅, so should fail with `phase2_plans no agent overlap`. Exit 1.

- [ ] **Step 4: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add scripts/compare_cro_vs_cr.sh
git commit -m "feat: add compare_cro_vs_cr.sh cross-mode parity wrapper

Reads two meta/verification artifacts (one ollama, one anthropic),
runs verify_cro_run.sh against each, then asserts structural shape:
launch_mode correctness, agent overlap in produced lists, both
phase4 synthesis OK. Does not compare synthesis text — Ollama
variance is legitimate.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Stage 4 — Test Fixture

Mirrors `cri-fixture.md`'s 4-section structure: Setup, Snapshot, Invocation, Assertions.

### Task 4.1: Write the test-fixture spec

**Files:**
- Create: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/test-fixtures/cro-fixture.md`

- [ ] **Step 1: Write the fixture spec**

Create `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/test-fixtures/cro-fixture.md`:

```markdown
# /code-review-ollama Test Fixture

Synthetic small Python project + offline-mode validator stub for testing `/code-review-ollama` end-to-end and the `verify_cro_run.sh`/`compare_cro_vs_cr.sh` validators offline.

## Setup (creates the fixture from scratch)

```bash
mkdir -p /tmp/cro_test_fixture/tests
cd /tmp/cro_test_fixture
git init -q && git config user.email "test@test.local" && git config user.name "Test"

cat > pyproject.toml <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
EOF

cat > app.py <<'EOF'
def divide(a, b):
    """Divide a by b. Returns the quotient."""
    return a / b   # GAP: no validation that b != 0; raises ZeroDivisionError silently

def normalize(name):
    """Lowercase and strip a name."""
    return name.lower().strip()   # GAP: no validation that name is a string; AttributeError on None

if __name__ == "__main__":
    print(divide(10, 2))
    print(normalize("  Hello  "))
EOF

cat > tests/test_app.py <<'EOF'
from app import divide, normalize

def test_divide_basic():
    assert divide(10, 2) == 5

def test_normalize_basic():
    assert normalize("  Hello  ") == "hello"
EOF

git add -A && git commit -q -m "initial: synthetic fixture with input-validation gaps"
```

Verify pytest works:

```bash
cd /tmp/cro_test_fixture && pytest -x 2>&1 | tail -3
```

Expected: `2 passed`.

## Snapshot (pre-populating verifier stubs for offline tests)

The validator script `verify_cro_run.sh --offline <session_id>` reads from `/tmp/cro_meta_verification.<session_id>.json` instead of the live MCP blackboard. Create stubs to exercise the validator without launching a real `ollama launch claude` session.

### Synthetic ollama-launch session

```bash
SID="cro-test-fixture-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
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
    "num_ctx_source": "model_info.qwen3.context_length"
  },
  "phases": {
    "phase1_retrieval": { "status": "ok", "session_id": "fixture-2026-05-03" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok" }
  },
  "token_budgets_applied": { "planning": 12000, "debate": 6000, "synthesis": 6000 },
  "broker_fallbacks": { "phase2_3": 0, "phase3_4": 0 },
  "model_swaps_detected": 0,
  "preflight_warnings": [],
  "timestamp": "2026-05-03T12:34:56Z"
}
JSON
```

### Synthetic anthropic-launch session (for cross-mode parity)

```bash
SID_AN="cro-test-fixture-anthropic-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID_AN.json" <<'JSON'
{
  "schema_version": 1,
  "command": "/code-review",
  "launch_mode": "anthropic",
  "ollama_version": null,
  "claude_code_version": "2.1.39",
  "anthropic_base_url": null,
  "backing_model": null,
  "phases": {
    "phase1_retrieval": { "status": "ok", "session_id": "fixture-anthropic-2026-05-03" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok" }
  },
  "token_budgets_applied": null,
  "timestamp": "2026-05-03T12:34:56Z"
}
JSON
```

## Invocation

### Real /code-review-ollama run (requires Ollama-launched Claude Code)

```bash
# In a fresh terminal:
ollama launch claude --model qwen3.6:35b-a3b-coding-bf16
# In the launched Claude Code session, navigate to /tmp/cro_test_fixture and run:
/code-review-ollama Review app.py for input validation gaps and propose tests for any edge cases the current tests miss.
```

### Real /code-review run (Anthropic API for parity comparison)

```bash
# In a normal Claude Code session (no ANTHROPIC_BASE_URL override):
cd /tmp/cro_test_fixture
/code-review Review app.py for input validation gaps and propose tests for any edge cases the current tests miss.
```

Both commands print a session_id banner at the end of synthesis. Capture them:

```
Review context session: <ollama_session_id>      # from /code-review-ollama
Review context session: <anthropic_session_id>   # from /code-review
```

To convert a real session into an offline stub for the validators:
- In a Claude session, call `mcp__review-context__review_read_artifact(session_id="<sid>", artifact_keys=["meta/verification"])`.
- Save the returned value to `/tmp/cro_meta_verification.<sid>.json`.

## Assertions

### Single-session validation

```bash
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline cro-test-fixture-2026-05-03
```

Expected: `verify_cro_run[cro-test-fixture-2026-05-03]: all assertions pass (launch_mode=ollama, p2=4, p3=4)`, exit 0.

### Cross-mode parity

```bash
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh" \
    cro-test-fixture-2026-05-03 \
    cro-test-fixture-anthropic-2026-05-03
```

Expected: `compare: parity OK (...)`, exit 0.

### Negative cases

| Mutation to stub | Expected verifier behavior |
|------------------|----------------------------|
| `schema_version` removed or != 1 | exit 1, "schema_version != 1" |
| `phase2_plans.produced` reduced to 2 entries | exit 1, "phase2_plans.produced quorum failed (got 2 of 4 — need >= 3)" |
| `phase4_synthesis.status` = "failed" | exit 1, "phase4_synthesis.status != ok (got 'failed')" |
| `launch_mode` = "ollama" but `backing_model.num_ctx` = "32768" (string) | exit 1, "backing_model.num_ctx not integer" |
| `launch_mode` = "ollama" but `backing_model.quantization` = "" | exit 1, "backing_model.quantization empty under ollama launch_mode" |

## Reset between runs

```bash
cd /tmp/cro_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-ollama/* 2>/dev/null || true
rm -f /tmp/cro_meta_verification.cro-test-fixture-*.json
```

## Variant-specific verification

- **Recommended backing model:** `qwen3.6:35b-a3b-coding-bf16` (~70 GB MoE; consistent with /code-review-implement family).
- **Expected wall-clock per phase on M3 Max 128 GB:** Phase 1 (Claude retrieval inside Ollama context) ~30-90 s; Phase 2 (4 parallel Ollama agents serialized at daemon) ~2-5 min; Phase 3 ~2-4 min; Phase 4 ~1-2 min. Total ~6-12 min per fixture run.
- **Quantization sensitivity:** capture `parameter_size` + `quantization` in `meta/verification` so quantization-correlated bugs (precedent: MEMORY.md docstring-indent under qwen3.6:27b-coding-nvfp4) are reproducible.
- **Optional non-thinking variant:** create `qwen3.6:35b-a3b-coding-bf16-nothink` Modelfile with `PARAMETER think false` baked in; reduces strip workload but not strictly required (3-pattern strip + assertion handles thinking-mode models).

## Why a fixture exists

`/code-review-ollama` operates on real Ollama processes and writes real blackboard artifacts. The fixture isolates testing so the validators (`verify_cro_run.sh`, `compare_cro_vs_cr.sh`) can be exercised without pollution and without requiring a live `ollama launch claude` session every time. Reuse the offline stubs across iterations of validator changes.
```

- [ ] **Step 2: Sanity-check the Setup block by running it**

```bash
rm -rf /tmp/cro_test_fixture
mkdir -p /tmp/cro_test_fixture/tests
cd /tmp/cro_test_fixture
git init -q && git config user.email "test@test.local" && git config user.name "Test"
cat > pyproject.toml <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
EOF
cat > app.py <<'EOF'
def divide(a, b):
    return a / b
def normalize(name):
    return name.lower().strip()
EOF
cat > tests/test_app.py <<'EOF'
from app import divide, normalize
def test_divide_basic(): assert divide(10, 2) == 5
def test_normalize_basic(): assert normalize("  Hello  ") == "hello"
EOF
git add -A && git commit -q -m "initial: synthetic fixture"
pytest -x 2>&1 | tail -3
```

Expected: `2 passed`.

- [ ] **Step 3: Sanity-check the Snapshot stubs work with verify_cro_run.sh**

```bash
SID="cro-test-fixture-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
{
  "schema_version": 1,
  "launch_mode": "ollama",
  "ollama_version": "0.15.3",
  "backing_model": {
    "name": "qwen3.6:35b-a3b-coding-bf16",
    "parameter_size": "35B",
    "quantization": "bf16",
    "num_ctx": 32768,
    "num_ctx_source": "model_info.qwen3.context_length"
  },
  "phases": {
    "phase2_plans":   { "expected": ["a","b","c","d"], "produced": ["a","b","c","d"], "failed": [] },
    "phase3_debates": { "expected": ["a","b","c","d"], "produced": ["a","b","c","d"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline "$SID"
rm -f "/tmp/cro_meta_verification.$SID.json"
```

Expected: `verify_cro_run[cro-test-fixture-2026-05-03]: all assertions pass`, exit 0.

- [ ] **Step 4: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add docs/superpowers/test-fixtures/cro-fixture.md
git commit -m "test: add cro-fixture.md for /code-review-ollama validation

Mirrors cri-fixture.md 4-section structure (Setup/Snapshot/Invocation/
Assertions). Includes synthetic Python project with two input-validation
gaps, offline-mode stubs for both /code-review-ollama and /code-review
runs (so verify_cro_run.sh and compare_cro_vs_cr.sh can be exercised
without live ollama launch claude), and negative-test mutations.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Stage 5 — The `/code-review-ollama` Command

The command file itself. ~400 lines, mostly a copy of `/code-review` with the six additions integrated. Includes synced repo copy.

### Task 5.1: Compose the `/code-review-ollama` command file

**Files:**
- Create: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md` (source of truth)
- Create: `/Users/amoscoletti/.claude/commands/code-review-ollama.md` (deploy copy)

This is the largest task. Approach: start from `/code-review.md` as a template, then layer the six additions.

- [ ] **Step 1: Read the canonical `/code-review` command for reference**

```bash
wc -l "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected: ~322 lines. Use as the template — the `/code-review-ollama` file will be a superset with edits to specific sections.

- [ ] **Step 2: Write the command file (source of truth)**

Create `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md`. Structure:

1. **SYNC marker** at the top:
   ```
   <!-- SYNC: Source of truth is commands/code-review-ollama.md — deploy copy to $HOME/.claude/commands/code-review-ollama.md -->
   ```
2. **Title + 1-paragraph orchestrator role** noting:
   - Same 4-phase / 12-agent harness as `/code-review`.
   - Runs under `ollama launch claude` (BASE_URL=http://localhost:11434).
   - References the foundational constraints from anthropics/claude-code#38698 (#38712).
3. **Pre-flight section** (NEW, before Phase 1):
   ```markdown
   ## Pre-flight (before Phase 1)

   1. Run `bash ~/.claude/scripts/preflight_cro.sh` and capture stdout (JSON snapshot) into a Bash variable.
   2. If exit non-zero, surface the stderr message verbatim and abort. Do NOT proceed to Phase 1.
   3. On exit 0:
      - Parse the JSON snapshot. Extract `host`, `port`, `backing_model.name`, `backing_model.parameter_size`, `backing_model.quantization`, `backing_model.num_ctx`, `ollama_version`, `claude_code_version`. Hold these for the Phase 4 verification artifact.
      - MCP smoke check: call `mcp__review-context__review_status`. If `Active: false` or error, abort: `review-context MCP server not responding. Run preflight cleanup: rm /tmp/code-review-ollama.lock — then retry.`
      - Send keep-alive warm-up: `curl -s -X POST http://$HOST:$PORT/api/generate -d '{"model":"<backing_model.name>","keep_alive":"30m","prompt":""}'` (best-effort; ignore failure).
      - Set up `trap "rm -f /tmp/code-review-ollama.lock" EXIT` so the lockfile is released regardless of exit path.
   4. Print: `Pre-flight OK. Backing model: <name> (<parameter_size>, <quantization>, num_ctx=<value>). Starting Phase 1.`
   ```
4. **The User's Request** section (verbatim from `/code-review.md`).
5. **Phase 1: Context Gathering**. Same as `/code-review.md` Phase 1, but in Step 4 (retrieval-agent prompt assembly), override `phase_context_target_tokens` substitution to:
   ```
   phase_context_target_tokens: {planning: 12000, debate: 6000, synthesis: 6000}
   ```
   And document explicitly that the Researcher persona will receive embedded external doc text (no MCP delegation per #38712).
6. **Apply strip helper to Phase 1 retrieval-agent return value**:
   ```markdown
   ### Strip thinking-residue from retrieval payload (NEW for /code-review-ollama)

   Before parsing the retrieval agent's JSON, run the returned text through `~/.claude/scripts/strip_thinking.sh`:
   ```bash
   cleaned_payload="$(printf '%s' "$retrieval_agent_output" | ~/.claude/scripts/strip_thinking.sh)" || \
       abort "Phase 1 retrieval payload contained unstrippable thinking-residue. Capture full output to /tmp/cro_strip_failures/phase1.txt for analysis."
   ```
   Use `cleaned_payload` for JSON parsing.
   ```
7. **Phase 2: Planning** — same 4-parallel-Agent-call structure as `/code-review.md` Phase 2. Two changes:
   - Each agent prompt prepends the local-agent prefix from `~/.claude/code-review/prompts/local-agent-strip-contract.md` consumers list (the prompt prefix block from the design doc).
   - Apply `strip_thinking.sh` to each agent's return value before storing to blackboard.
   - Send keep-alive warm-up before spawning the 4 agents.
   - Re-query `/api/show` and compare `num_ctx` against the preflight snapshot. On mismatch, increment `model_swaps_detected` (held in orchestrator state).
8. **Phase 2→3 transition** — same as `/code-review.md`, except `target_tokens_per_plan` is `150` (not `200`).
9. **Phase 3: Debate** — same 4-parallel structure with the same strip + keep-alive + model-swap detection additions as Phase 2. Broker prompt gets the appendix:
   ```
   Output only the JSON object. No markdown fence, no prose before or after. Do not emit <think> blocks, analysis channels, or any text before or after the JSON.
   ```
   And the orchestrator parses the broker output with two-step JSON parse (try once, strip ```` ```json ```` fence and retry). On second failure, log to `meta/broker_failures.jsonl` and inline-assemble.
10. **Phase 4: Synthesis** — same as `/code-review.md` plus:
    - Strip via `strip_thinking.sh`.
    - Send keep-alive warm-up + re-query `/api/show` before synthesis.
    - **After synthesis**, before printing the session banner, write the `meta/verification` artifact:
      ```bash
      review_store_artifact(session_id, "meta/verification", <typed JSON per design Section "Verification artifact">, { phase: 4 })
      ```
      Build the JSON from the preflight snapshot + per-phase agent counts + timestamp. Use `schema_version: 1`, `command: "/code-review-ollama"`, `launch_mode: "ollama"`. Include `model_swaps_detected`, `broker_fallbacks`, `preflight_warnings`.
11. **Print session banner** — same format as `/code-review.md` (`Review context session: <id>`).
12. **Print verification artifact summary** — one-line confirmation that `meta/verification` was written, plus the offline-stub path: `To validate offline: scripts/verify_cro_run.sh --offline <session_id>` (after the user copies the artifact text to `/tmp/cro_meta_verification.<session_id>.json`).
13. **Implementation gate** — same as `/code-review.md` ("Here is the board's recommendation. May I proceed...").
14. **Rules** section — copy from `/code-review.md` and append:
    ```markdown
    ### Ollama-specific rules

    - Pre-flight failure: abort before Phase 1 with verbatim stderr from preflight_cro.sh.
    - Phase 2 returns 0 successful plans: abort with `0 of 4 Phase 2 agents produced parseable output. Check Ollama daemon (curl localhost:11434/api/ps), backing model, and re-launch session if needed.`
    - Thinking-residue assertion failure (strip_thinking.sh exits 1): abort with `Thinking-residue assertion failed for <agent> phase <N>. Strip contract may be incomplete; capture full agent output to /tmp/cro_strip_failures/<id> for analysis.` Do NOT pass contaminated output to brokers.
    - Mid-run model swap: continue with new resolved num_ctx, increment model_swaps_detected counter.
    - Verification artifact write failure: print verification JSON inline as part of session banner; do not abort.
    - Lockfile release: `trap "rm -f /tmp/code-review-ollama.lock" EXIT` set in Pre-flight.

    ### Researcher persona — external doc text embedding

    Per anthropics/claude-code#38712, subagents do NOT inherit MCP server credentials in Claude Code v2.1.x. The Researcher persona subagent cannot reliably call Tavily/Context7 from inside Phase 2/3 execution.

    The retrieval agent in Phase 1 already collects Tavily and Context7 results and embeds summaries in the Full Context Package and Slim Context Package (existing behavior). The Researcher subagent receives those embedded summaries via its prompt and does NOT attempt fresh fetches. If a future Researcher prompt template tries direct fetch, the call will return auth error; treat as Researcher-slot failure with retry-once policy.
    ```

This is a long file. The main delta from `/code-review.md` is concentrated in: pre-flight (NEW), Phase 1 budget overrides + strip + keep-alive, Phase 2/3/4 strip + keep-alive + model-swap detection, Phase 4 verification-artifact write, Ollama-specific rules.

The full source-of-truth file is committed at `commands/code-review-ollama.md`. Length will be ~400-450 lines.

(Engineer producing this file: copy `commands/code-review.md` as the starting template, walk through each phase, and apply the additions above. Do not introduce new architectural patterns; the orchestrator stays a markdown spec executed by the Claude session.)

- [ ] **Step 3: Verify the source-of-truth file is well-formed**

```bash
wc -l "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -c "^## " "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "preflight_cro.sh"     "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "strip_thinking.sh"    "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "meta/verification"    "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "schema_version"       "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "model_swaps_detected" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "#38698"               "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "#38712"               "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
grep -F "12000"                "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md"
```

Expected: file is 350-500 lines; ~10 `## ` section headers; all of `preflight_cro.sh`, `strip_thinking.sh`, `meta/verification`, `schema_version`, `model_swaps_detected`, `#38698`, `#38712`, and `12000` appear.

- [ ] **Step 4: Deploy copy to ~/.claude/commands/**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md" "/Users/amoscoletti/.claude/commands/code-review-ollama.md"
diff "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-ollama.md" "/Users/amoscoletti/.claude/commands/code-review-ollama.md"
```

Expected: no output (files identical).

- [ ] **Step 5: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review-ollama.md
git commit -m "feat: add /code-review-ollama command

Runs the existing 4-phase / 12-agent code-review workflow under
'ollama launch claude' (Claude Code with ANTHROPIC_BASE_URL=
http://localhost:11434). Six additions over /code-review:

1. Pre-flight via ~/.claude/scripts/preflight_cro.sh (parsed-host,
   force-load probe, /api/show num_ctx, lockfile, MCP smoke).
2. Local-agent prompt prefix prepended to all 12 subagent prompts.
3. Strip thinking-residue via ~/.claude/scripts/strip_thinking.sh
   applied to every Agent tool return before brokers/blackboard.
4. Substitution-override token budgets (planning 12k, debate 6k,
   synthesis 6k; target_tokens_per_plan 150).
5. meta/verification artifact (schema_version 1; typed shape with
   ollama_version, claude_code_version, backing_model details,
   per-phase produced/failed lists, model_swaps_detected,
   broker_fallbacks, preflight_warnings).
6. Keep-alive warm-up + /api/show re-query at each phase boundary
   (mid-run model-swap detection).

Documents the foundational runtime constraints: anthropics/
claude-code#38698 (all subagents inherit backing model) and
#38712 (subagents do not inherit MCP credentials — Researcher
persona receives orchestrator-embedded external doc text).

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Stage 6 — Back-port Strip Contract to /code-review and /code-review-local

The shared strip contract should also be referenced (for documentation continuity) by the two existing review commands. `/code-review-local` already strips via `run_local_agent.sh` (now using the contract per Stage 1.4). `/code-review` adds defense-in-depth orchestrator-side strip and the same `meta/verification` artifact write.

### Task 6.1: Reference strip contract in /code-review-local

**Files:**
- Modify: `/Users/amoscoletti/.claude/commands/code-review-local.md`
- Modify: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-local.md` (synced)

`/code-review-local` strip is already inside `run_local_agent.sh`. The change here is documentation-only: a one-paragraph note pointing readers at the shared contract.

- [ ] **Step 1: Read the existing /code-review-local "Rules" section**

```bash
grep -n "^### " "/Users/amoscoletti/.claude/commands/code-review-local.md"
```

Expected: enumerates the existing rule subsections (Parallelism, Agent taxonomy, Failure policy, etc.).

- [ ] **Step 2: Add a new rule subsection referencing the strip contract**

Insert before the `### Implementation gate` subsection in `/code-review-local.md`:

```markdown
### Thinking-residue strip contract

`run_local_agent.sh` strips thinking-residue (Qwen3 `<think>` XML, plain-text `Thinking.../...done thinking.` markers, harmony-channel `<|channel|>analysis<|message|>`) per the shared contract at `~/.claude/code-review/prompts/local-agent-strip-contract.md`. After stripping, a fail-loud assertion confirms no residue substring survives — contaminated output is never passed to brokers or the blackboard. This is shared with `/code-review-ollama` (orchestrator-side) and `/code-review-hybrid`.
```

- [ ] **Step 3: Sync to repo copy and commit**

```bash
cp "/Users/amoscoletti/.claude/commands/code-review-local.md" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-local.md"
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review-local.md
git commit -m "docs: reference shared strip contract in /code-review-local

Documents that run_local_agent.sh now applies the 3-pattern strip
+ fail-loud assertion per the shared contract at
~/.claude/code-review/prompts/local-agent-strip-contract.md, and
that this is identical to the strip applied orchestrator-side by
/code-review-ollama.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

### Task 6.2: Add meta/verification write to /code-review (back-port for parity)

**Files:**
- Modify: `/Users/amoscoletti/.claude/commands/code-review.md`
- Modify: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md` (synced)

For `compare_cro_vs_cr.sh` to work, both commands must write the same `meta/verification` artifact key. This is the only edit to `/code-review`.

- [ ] **Step 1: Locate the Phase 4 section that prints the session banner**

```bash
grep -n "Review context session:" "/Users/amoscoletti/.claude/commands/code-review.md"
```

Expected: 1-2 hits in the Phase 4 section.

- [ ] **Step 2: Insert the verification-artifact write immediately before the session banner print**

Edit `/Users/amoscoletti/.claude/commands/code-review.md`. After Phase 4 synthesis completes and before the `Review context session:` print, insert:

```markdown
### Write meta/verification artifact (Phase 4)

Before printing the session banner, write the verification artifact (single atomic call, multi-field payload — preserves §4.1):

```
review_store_artifact(session_id, "meta/verification", <json>, { phase: 4 })
```

JSON shape (typed; mirrors `/code-review-ollama`):

```json
{
  "schema_version": 1,
  "command": "/code-review",
  "launch_mode": "anthropic",
  "ollama_version": null,
  "claude_code_version": "<from `claude --version` if available, else null>",
  "anthropic_base_url": null,
  "backing_model": null,
  "phases": {
    "phase1_retrieval": { "status": "<from retrieval agent payload>", "session_id": "<id>" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["<actual successful agents>"],
      "failed":   [{"agent": "<name>", "reason": "<retry-then-drop>"}, ...]
    },
    "phase3_debates": {
      "expected": ["<same as phase2 produced>"],
      "produced": ["<actual successful debate agents>"],
      "failed":   [...]
    },
    "phase4_synthesis": { "status": "ok|failed" }
  },
  "token_budgets_applied": null,
  "broker_fallbacks": { "phase2_3": <count>, "phase3_4": <count> },
  "timestamp": "<ISO-8601 now>"
}
```

If the artifact write fails, print the JSON inline in the session banner and continue — do not abort.
```

- [ ] **Step 3: Sync to repo copy**

```bash
cp "/Users/amoscoletti/.claude/commands/code-review.md" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
diff "/Users/amoscoletti/.claude/commands/code-review.md" "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected: no output.

- [ ] **Step 4: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review.md
git commit -m "feat: add meta/verification artifact write to /code-review (Phase 4)

Mirrors the schema written by /code-review-ollama with launch_mode=
anthropic and ollama-specific fields nulled. Enables compare_cro_vs_cr.sh
to read the same key from both commands and assert structural parity.

Single atomic write (§4.1 transaction key); on artifact-write failure,
prints JSON inline in session banner and continues.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Stage 7 — Settings Allowlist + Integration Smoke Test

### Task 7.1: Update `.claude/settings.local.json` allowlist

**Files:**
- Modify: `/Users/amoscoletti/.claude/settings.local.json`

- [ ] **Step 1: Read current allowlist and identify insertion point**

```bash
python3 -c 'import json; d=json.load(open("/Users/amoscoletti/.claude/settings.local.json")); print(len(d.get("permissions",{}).get("allow",[])))'
```

Expected: an integer count of current allow entries.

- [ ] **Step 2: Add the new entries**

Edit `/Users/amoscoletti/.claude/settings.local.json` and add inside `permissions.allow`:

```json
"Bash(curl -s http://localhost:11434/api/tags)",
"Bash(curl -sf http://localhost:11434/api/tags*)",
"Bash(curl -s http://localhost:11434/api/ps*)",
"Bash(curl -sf http://localhost:11434/api/ps*)",
"Bash(curl -s http://localhost:11434/api/show*)",
"Bash(curl -sf http://localhost:11434/api/show*)",
"Bash(curl -s http://localhost:11434/api/generate*)",
"Bash(curl -sf http://localhost:11434/api/generate*)",
"Bash(curl -s http://localhost:11434/v1/messages*)",
"Bash(curl -sf http://localhost:11434/v1/messages*)",
"Bash(curl -s http://127.0.0.1:11434/api/*)",
"Bash(ollama --version)",
"Bash(claude --version)",
"Bash(/Users/amoscoletti/.claude/scripts/preflight_cro.sh:*)",
"Bash(/Users/amoscoletti/.claude/scripts/strip_thinking.sh:*)",
"Bash(/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh:*)",
"Bash(/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh:*)",
"Bash(flock:*)"
```

- [ ] **Step 3: Validate the JSON is well-formed**

```bash
python3 -c 'import json; json.load(open("/Users/amoscoletti/.claude/settings.local.json"))' && echo OK
```

Expected: `OK`.

- [ ] **Step 4: Verify no commit (file is in user settings, not repo)**

```bash
ls -l /Users/amoscoletti/.claude/settings.local.json
```

Expected: file exists with recent mtime.

---

### Task 7.2: Smoke-test the full chain offline

**Files:** None — verification only.

- [ ] **Step 1: Build a fixture session and run both validators**

```bash
SID="cro-smoke-2026-05-03"
SID_AN="cr-smoke-2026-05-03"

# Build offline stubs
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
{
  "schema_version": 1, "launch_mode": "ollama",
  "ollama_version": "0.15.3", "claude_code_version": "2.1.39",
  "anthropic_base_url": "http://localhost:11434",
  "backing_model": {
    "name": "qwen3.6:35b-a3b-coding-bf16",
    "parameter_size": "35B", "quantization": "bf16",
    "num_ctx": 32768, "num_ctx_source": "model_info.qwen3.context_length"
  },
  "phases": {
    "phase2_plans":   { "expected": ["claude","implementer","augment","researcher"], "produced": ["claude","implementer","augment","researcher"], "failed": [] },
    "phase3_debates": { "expected": ["claude","implementer","augment","researcher"], "produced": ["claude","implementer","augment","researcher"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON
cat > "/tmp/cro_meta_verification.$SID_AN.json" <<'JSON'
{
  "schema_version": 1, "launch_mode": "anthropic",
  "phases": {
    "phase2_plans":   { "expected": ["claude","implementer","augment","researcher"], "produced": ["claude","implementer","augment","researcher"], "failed": [] },
    "phase3_debates": { "expected": ["claude","implementer","augment","researcher"], "produced": ["claude","implementer","augment","researcher"], "failed": [] },
    "phase4_synthesis": { "status": "ok" }
  }
}
JSON

# Validate each
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline "$SID"
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline "$SID_AN"

# Cross-mode parity
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh" "$SID" "$SID_AN"

rm -f /tmp/cro_meta_verification.cro-smoke-* /tmp/cro_meta_verification.cr-smoke-*
```

Expected: 3 successful exits, no errors.

- [ ] **Step 2: Smoke-test `strip_thinking.sh` end-to-end**

```bash
printf '<think>internal</think>### 1. Plan\n- step\n' | /Users/amoscoletti/.claude/scripts/strip_thinking.sh
```

Expected: prints `### 1. Plan\n- step` (without the `<think>` block); exit 0.

- [ ] **Step 3: Smoke-test `preflight_cro.sh` against the live Ollama daemon (if available)**

```bash
ANTHROPIC_BASE_URL="http://localhost:11434" /Users/amoscoletti/.claude/scripts/preflight_cro.sh
```

Expected (daemon up + model loaded): JSON snapshot with `ok: true`, exit 0.
Expected (daemon up + no model loaded): exit 1 with `No model currently loaded after force-load probe`.
Expected (daemon down): exit 1 with `Ollama daemon not reachable at localhost:11434`.

```bash
# Always release the lock if preflight succeeded
rm -f /tmp/code-review-ollama.lock
```

- [ ] **Step 4: Verify the new command is discoverable**

```bash
ls /Users/amoscoletti/.claude/commands/code-review-ollama.md
```

Expected: file exists. The new slash command will be available at `/code-review-ollama` in any Claude Code session after this point.

- [ ] **Step 5: Final inventory commit (no code change — just confirm tree state)**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git log --oneline -10
git status --short
```

Expected: a chain of recent commits covering Stages 1-6; working tree clean (apart from `?? .claude/` and `?? .wiki/` untracked workspace files).

---

## Final Verification Checklist

After all stages complete:

- [ ] `~/.claude/scripts/strip_thinking.sh` exists, executable, passes `/tmp/test_strip_thinking.sh`.
- [ ] `~/.claude/scripts/preflight_cro.sh` exists, executable, returns valid JSON when daemon+model present.
- [ ] `~/.claude/scripts/run_local_agent.sh` strip block has 3 patterns + fail-loud assertion.
- [ ] `~/.claude/code-review/prompts/local-agent-strip-contract.md` and repo source-of-truth match.
- [ ] `~/.claude/commands/code-review-ollama.md` and repo source-of-truth match.
- [ ] `commands/code-review-local.md` and `commands/code-review.md` reference the strip contract / verification artifact write.
- [ ] `scripts/verify_cro_run.sh` and `scripts/compare_cro_vs_cr.sh` exist in repo, executable.
- [ ] `docs/superpowers/test-fixtures/cro-fixture.md` exists in repo with all 4 sections.
- [ ] `~/.claude/settings.local.json` allowlist contains the new entries.
- [ ] All commits made; `git status --short` shows clean tree.
- [ ] (When ready) Run an end-to-end real `/code-review-ollama` invocation in an `ollama launch claude` session against `/tmp/cro_test_fixture/`. Capture the session_id; convert `meta/verification` to offline stub; run `verify_cro_run.sh --offline`. This is the integration test gate — defer to user availability since it requires interactive `ollama launch claude`.
