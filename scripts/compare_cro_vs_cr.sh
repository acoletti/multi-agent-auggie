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
