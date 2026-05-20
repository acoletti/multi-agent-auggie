#!/usr/bin/env bash
# Pre-trial state validator for cr-mode-comparison.
#
# Args:
#   $1 = mode  (A|B|C|D)
#   $2 = sid   (e.g. cr-eval-A-trial1)
#
# Behavior:
#   - Validates target file SHA, deployment freshness, lockfile state,
#     sid uniqueness. Mode-B branch additionally verifies the cross-repo
#     studio working copy.
#   - On exit 0: writes /tmp/cr_eval/${sid}/started.txt with epoch seconds.
#   - Idempotent.
#
# Exit:
#   0 = ready
#   1 = drift (deployment, fixture, target SHA)
#   2 = collision (sid already used, stale lock, missing repo)
#
# Sister scripts: verify_cro_run.sh, compare_cro_vs_cr.sh, preflight_cro.sh

set -uo pipefail

REPO="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
EXPECTED_TARGET_SHA="26683296356fd0c49da6fd1c043c1e6163d9e4911ae52e164cf80c2242052210"
TARGET_FILE="tests/cr_eval_target.py"
LOCK_FILE="/tmp/code-review-ollama.lock"
TRIAL_DIR_BASE="/tmp/cr_eval"

usage() {
    echo "Usage: $0 <A|B|C|D> <session_id>" >&2
    exit 2
}

[[ $# -eq 2 ]] || usage
MODE="$1"
SID="$2"

[[ "$MODE" =~ ^[ABCD]$ ]] || { echo "preflight: mode must be A, B, C, or D (got $MODE)" >&2; exit 2; }
[[ "$SID" =~ ^cr-eval-[ABCD]-(trial[123]|smoketest-[A-Za-z0-9]+)$ ]] || {
    echo "preflight: sid must match cr-eval-<MODE>-trial<N> or cr-eval-<MODE>-smoketest-<TAG> (got $SID)" >&2
    exit 2
}

cd "$REPO" || { echo "preflight: cannot cd to $REPO" >&2; exit 2; }

# Check 1: target file SHA
actual_sha="$(shasum -a 256 "$TARGET_FILE" 2>/dev/null | awk '{print $1}')"
if [[ -z "$actual_sha" ]]; then
    echo "preflight[$SID]: target file $TARGET_FILE not readable" >&2
    exit 1
fi
if [[ "$actual_sha" != "$EXPECTED_TARGET_SHA" ]]; then
    echo "preflight[$SID]: target SHA mismatch — expected $EXPECTED_TARGET_SHA got $actual_sha" >&2
    echo "  This usually means tests/cr_eval_target.py was edited or re-generated. Restore from git." >&2
    exit 1
fi

# Check 2: deployment freshness for the four command files
for f in code-review.md code-review-ollama.md code-review-hybrid.md code-review-local.md; do
    if ! diff -q "commands/$f" "$HOME/.claude/commands/$f" >/dev/null 2>&1; then
        echo "preflight[$SID]: deployment drift on commands/$f vs ~/.claude/commands/$f" >&2
        echo "  Run: rsync -av --include='code-review*.md' --include='editorial-review.md' --exclude='*' commands/ ~/.claude/commands/" >&2
        exit 1
    fi
done

# Check 3: deployment freshness for retrieval-agent + strip-contract prompts
for f in phase1-retrieval-agent.md local-agent-strip-contract.md; do
    if ! diff -q "code-review/prompts/$f" "$HOME/.claude/code-review/prompts/$f" >/dev/null 2>&1; then
        echo "preflight[$SID]: deployment drift on code-review/prompts/$f vs ~/.claude/code-review/prompts/$f" >&2
        echo "  Run: rsync -av code-review/ ~/.claude/code-review/" >&2
        exit 1
    fi
done

# Check 4: stale CRO lockfile
if [[ -f "$LOCK_FILE" ]]; then
    held_pid="$(cat "$LOCK_FILE" 2>/dev/null || echo unknown)"
    if [[ "$held_pid" =~ ^[0-9]+$ ]] && kill -0 "$held_pid" 2>/dev/null; then
        echo "preflight[$SID]: lockfile $LOCK_FILE held by live PID $held_pid — concurrent trial running?" >&2
        exit 2
    fi
    echo "preflight[$SID]: stale lockfile from PID $held_pid — removing" >&2
    rm -f "$LOCK_FILE"
fi

# Check 5: sid uniqueness — does /tmp/cr_eval/${sid}/ already exist with captured artifacts?
trial_dir="$TRIAL_DIR_BASE/$SID"
if [[ -f "$trial_dir/synthesis.md" ]] && [[ -s "$trial_dir/synthesis.md" ]]; then
    echo "preflight[$SID]: trial directory $trial_dir already has captured artifacts" >&2
    echo "  This sid was used in a previous trial. Delete the directory or pick a different sid." >&2
    exit 2
fi

# Check 6: mode-B cross-repo sync (only for mode B)
if [[ "$MODE" == "B" ]]; then
    studio="$HOME/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
    [[ -d "$studio" ]] || studio="$HOME/multi_agent_local_studio"
    if [[ ! -d "$studio" ]]; then
        echo "preflight[$SID]: mode B requires multi_agent_local_studio repo, not found at \$HOME or iCloud path" >&2
        exit 2
    fi
    for f in commands/code-review-local.md code-review/prompts/phase1-retrieval-agent.md code-review/prompts/local-agent-strip-contract.md; do
        if ! diff -q "$f" "$studio/$f" >/dev/null 2>&1; then
            echo "preflight[$SID]: mode-B cross-repo drift on $f vs $studio/$f" >&2
            echo "  Run: cp $f \"$studio/$f\" && commit in studio repo" >&2
            exit 1
        fi
    done
fi

# All checks passed — write started.txt
mkdir -p "$trial_dir"
date +%s > "$trial_dir/started.txt"

# Echo exact run command for the operator
target_relpath="$TARGET_FILE"
case "$MODE" in
    A) cmd="/code-review-ollama Review tests/cr_eval_target.py with requested_session_id=$SID — find security, production-readiness, code-quality, and library-usage issues; suggest concrete fixes." ;;
    B) cmd="/code-review-local Review tests/cr_eval_target.py with requested_session_id=$SID — find security, production-readiness, code-quality, and library-usage issues; suggest concrete fixes."  ;;
    C) cmd="/code-review Review tests/cr_eval_target.py with requested_session_id=$SID — find security, production-readiness, code-quality, and library-usage issues; suggest concrete fixes." ;;
    D) cmd="/code-review Review tests/cr_eval_target.py with requested_session_id=$SID — find security, production-readiness, code-quality, and library-usage issues; suggest concrete fixes." ;;
esac

cat <<EOF
preflight[$SID]: OK
  mode:        $MODE
  target:      $TARGET_FILE (sha $actual_sha)
  trial_dir:   $trial_dir
  start_epoch: $(cat "$trial_dir/started.txt")

Operator: open the correct shell for mode $MODE, then in Claude Code run:

  $cmd

EOF
exit 0
