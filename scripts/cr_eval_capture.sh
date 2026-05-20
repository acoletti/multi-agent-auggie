#!/usr/bin/env bash
# Per-trial artifact capture for cr-mode-comparison.
#
# Args:
#   $1 = sid (e.g. cr-eval-A-trial1)
#
# Behavior:
#   1. Writes /tmp/cr_eval/${sid}/ended.txt on entry (passive wall-clock).
#   2. Prints the exact MCP read-artifact snippets the operator should
#      paste into the active Claude Code session.
#   3. Waits via `read -p` for the operator to confirm the files were written.
#   4. Validates that synthesis.md and meta_verification.json are non-empty.
#   5. Writes trial_meta.json with mode, trial number, target SHA,
#      deployed SHA (for the four command files), wall-clock seconds.
#
# Exit:
#   0 = capture complete, files validated
#   1 = files missing or zero bytes after operator confirmation
#   2 = sid format invalid

set -euo pipefail

REPO="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
TRIAL_DIR_BASE="/tmp/cr_eval"

usage() {
    echo "Usage: $0 <session_id>" >&2
    exit 2
}

[[ $# -eq 1 ]] || usage
SID="$1"

[[ "$SID" =~ ^cr-eval-[ABCD]-(trial[123]|smoketest-[A-Za-z0-9]+)$ ]] || {
    echo "capture: sid must match cr-eval-<MODE>-trial<N> or cr-eval-<MODE>-smoketest-<TAG> (got $SID)" >&2
    exit 2
}

# Derive mode + trial from sid
mode="$(echo "$SID" | sed -E 's/^cr-eval-([ABCD])-.*/\1/')"
trial="$(echo "$SID" | sed -E 's/^cr-eval-[ABCD]-(.*)$/\1/')"

trial_dir="$TRIAL_DIR_BASE/$SID"
mkdir -p "$trial_dir"
date +%s > "$trial_dir/ended.txt"

cat <<EOF

capture[$SID]: paste the following two snippets into the active Claude Code session, then return here.

──────────────── snippet 1 ────────────────
mcp__review-context__review_resume_session({ session_id: "$SID" })
mcp__review-context__review_read_artifact({
  session_id: "$SID",
  artifact_keys: ["meta/verification", "phase4/synthesis"]
})
───────────────────────────────────────────

After Claude returns the JSON payload, save the values to:

  $trial_dir/meta_verification.json
  $trial_dir/synthesis.md

Hint: ask Claude to execute these as bash file writes:

──────────────── snippet 2 ────────────────
After the read_artifact call returns, write the values:
  - meta/verification (JSON value, including outer braces) → $trial_dir/meta_verification.json
  - phase4/synthesis (Markdown text)                       → $trial_dir/synthesis.md
───────────────────────────────────────────

EOF

read -r -p "Press ENTER once both files have been written, or Ctrl-C to abort: " _

# Validation
errors=()
if [[ ! -s "$trial_dir/meta_verification.json" ]]; then
    errors+=("meta_verification.json missing or empty")
fi
if [[ ! -s "$trial_dir/synthesis.md" ]]; then
    errors+=("synthesis.md missing or empty")
fi

# Detect placeholder marker for missing artifacts
if grep -q "ARTIFACT MISSING" "$trial_dir/synthesis.md" 2>/dev/null; then
    echo "capture[$SID]: WARN — synthesis.md contains ARTIFACT MISSING placeholder; trial will be marked invalid by scorer" >&2
fi

if [[ ${#errors[@]} -gt 0 ]]; then
    for e in "${errors[@]}"; do
        echo "capture[$SID]: $e" >&2
    done
    exit 1
fi

# JSON validity check on meta_verification
if ! python3 -c "import json,sys; json.load(open('$trial_dir/meta_verification.json'))" 2>/dev/null; then
    echo "capture[$SID]: meta_verification.json is not valid JSON" >&2
    exit 1
fi

# trial_meta.json
target_sha="$(cd "$REPO" && shasum -a 256 tests/cr_eval_target.py 2>/dev/null | awk '{print $1}')"
cmd_sha="$(cd "$REPO" && shasum -a 256 commands/code-review*.md 2>/dev/null | shasum -a 256 | awk '{print $1}')"
started="$(cat "$trial_dir/started.txt" 2>/dev/null || echo 0)"
ended="$(cat "$trial_dir/ended.txt")"
elapsed=$((ended - started))

cat > "$trial_dir/trial_meta.json" <<META
{
  "sid": "$SID",
  "mode": "$mode",
  "trial": "$trial",
  "target_sha": "$target_sha",
  "deployed_command_files_sha": "$cmd_sha",
  "started_epoch": $started,
  "ended_epoch": $ended,
  "wall_clock_seconds": $elapsed
}
META

echo "capture[$SID]: OK — files at $trial_dir/{meta_verification.json,synthesis.md,trial_meta.json,started.txt,ended.txt}"
echo "capture[$SID]: wall_clock_seconds=$elapsed"

# Orchestrator gate audit — auto-discovers parent JSONL, writes parent_violations.json, exits 1 on violation
echo "capture[$SID]: running orchestrator gate audit..."
if python3 "$REPO/scripts/inspect_parent_tools.py" --trial-dir "$trial_dir"; then
    audit_rc=0
else
    audit_rc=$?
fi
if [ $audit_rc -eq 0 ]; then
    echo "capture[$SID]: orchestrator gate audit PASSED"
elif [ $audit_rc -eq 1 ]; then
    echo "capture[$SID]: orchestrator gate audit FAILED — see $trial_dir/parent_violations.json" >&2
    echo "capture[$SID]: trial is invalid; re-run after addressing the violation" >&2
    exit 1
else
    echo "capture[$SID]: orchestrator gate audit ERROR (rc=$audit_rc) — audit tool failed; trial not invalidated" >&2
fi
exit 0
