#!/usr/bin/env bash
# <!-- SYNC: Source of truth is scripts/preflight_cro.sh — deploy copy to $HOME/.claude/scripts/preflight_cro.sh -->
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
read -r HOST PORT <<<"$(python3 - "$url" <<'PY'
import sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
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

# --- Step 3: detect or force-load Ollama model via /api/ps ---
# /api/ps reports models currently in memory. `ollama launch claude --model X`
# wires the Anthropic-compat shim to model X but does NOT force the model into
# memory until the first inference call. Earlier versions of this script tried
# a /v1/messages warm-up with `model:"any"` hoping the shim would route it to
# the launched model — empirically that fails (the shim rejects unknown model
# names silently, leaving the model unloaded).
#
# Strategies, tried in order, until /api/ps reports a loaded model:
#   1. Already loaded? (user pre-warmed manually — best path)
#   2. $OLLAMA_LAUNCH_MODEL env var set? Force-load via Ollama-native /api/generate
#      (most reliable: bypasses the Anthropic-compat shim).
#   3. Anthropic-style warm-up with common Claude model names — the shim may
#      route any of these to the launched model.
#   4. Give up with an actionable error (not the misleading "re-launch" message
#      that the user already did).

probe_loaded_model() {
    local ps_json
    ps_json="$(curl -sf "http://$HOST:$PORT/api/ps" 2>/dev/null || echo '{}')"
    printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0]["name"] if m else "")' 2>/dev/null
}

backing_model="$(probe_loaded_model)"

# Strategy 2: native /api/generate force-load using $OLLAMA_LAUNCH_MODEL
if [[ -z "$backing_model" && -n "${OLLAMA_LAUNCH_MODEL:-}" ]]; then
    curl -sf -X POST "http://$HOST:$PORT/api/generate" \
         -H "Content-Type: application/json" \
         -d "{\"model\":\"$OLLAMA_LAUNCH_MODEL\",\"prompt\":\"OK\",\"stream\":false,\"keep_alive\":\"5m\"}" \
         >/dev/null 2>&1 || true
    sleep 1
    backing_model="$(probe_loaded_model)"
fi

# Strategy 3: Anthropic-style warm-up with plausible Claude model names
if [[ -z "$backing_model" ]]; then
    for warmup_model in "claude-sonnet-4-6" "claude-3-5-sonnet" "claude-3-haiku" "claude"; do
        curl -sf -X POST "http://$HOST:$PORT/v1/messages" \
             -H "Content-Type: application/json" \
             -H "x-api-key: ollama" \
             -H "anthropic-version: 2023-06-01" \
             -d "{\"model\":\"$warmup_model\",\"max_tokens\":1,\"messages\":[{\"role\":\"user\",\"content\":\"OK\"}]}" \
             >/dev/null 2>&1 || true
        sleep 1
        backing_model="$(probe_loaded_model)"
        if [[ -n "$backing_model" ]]; then
            break
        fi
    done
fi

# Re-fetch full /api/ps for downstream parameter_size/quantization extraction
ps_json="$(curl -sf "http://$HOST:$PORT/api/ps" 2>/dev/null || echo '{}')"

if [[ -z "$backing_model" ]]; then
    die_recoverable "Could not detect or warm-load any Ollama model at $HOST:$PORT.

  /api/ps is empty after warm-up attempts. Two recovery paths:

  (a) Pre-warm the model manually before launching Claude Code:
      curl -X POST http://$HOST:$PORT/api/generate \\
        -H 'Content-Type: application/json' \\
        -d '{\"model\":\"<model-name>\",\"prompt\":\"hi\",\"stream\":false,\"keep_alive\":\"5m\"}'
      Then verify: curl -s http://$HOST:$PORT/api/ps | python3 -m json.tool

  (b) Set OLLAMA_LAUNCH_MODEL before launching:
      export OLLAMA_LAUNCH_MODEL=<model-name>
      ollama launch claude --model <model-name>

  Then re-run /code-review-ollama."
fi

# Capture model details from /api/ps (parameter_size, quantization)
parameter_size="$(printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0].get("details",{}).get("parameter_size","") if m else "")' 2>/dev/null)"
quantization="$(printf '%s' "$ps_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d.get("models",[]); print(m[0].get("details",{}).get("quantization_level","") if m else "")' 2>/dev/null)"

# --- Step 4: resolve num_ctx authoritatively via /api/show ---
show_json_file="$(mktemp)"
trap "rm -f '$show_json_file'" RETURN
curl -sf -X POST "http://$HOST:$PORT/api/show" -d "{\"model\":\"$backing_model\"}" >"$show_json_file" 2>/dev/null || echo '{}' >"$show_json_file"

# Fallback chain: parameters.num_ctx → model_info[*.context_length]
num_ctx_combined="$(python3 - "$show_json_file" <<'PY' 2>/dev/null
import json, sys, re
d = json.load(open(sys.argv[1]))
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
rm -f "$show_json_file"

if [[ -z "$num_ctx_combined" ]]; then
    die_recoverable "Could not resolve num_ctx for $backing_model. /api/show response did not contain parameters.num_ctx or model_info[].context_length."
fi
num_ctx_source="${num_ctx_combined#*|}"
num_ctx="${num_ctx_combined%|*}"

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
claude_code_version="$(claude --version 2>/dev/null | awk '{print $1}' || echo unknown)"

# --- Emit human-readable status line BEFORE JSON snapshot (for orchestrator) ---
# This line is what the orchestrator reads to confirm preflight succeeded; the
# JSON below is captured separately for the Phase 4 verification artifact. Per
# audit spec (commit b5c606e) §V P2: keeps the orchestrator out of JSON-parsing
# prose, reducing shell-mode cognitive load before retrieval-agent dispatch.
echo "Pre-flight OK. Backing model: $backing_model ($parameter_size, $quantization, num_ctx=$num_ctx). Starting Phase 1."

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
