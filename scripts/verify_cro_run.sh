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
