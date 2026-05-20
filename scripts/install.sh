#!/usr/bin/env bash
# install.sh — sync the multi-agent command suite to ~/.augment/ on any machine.
#
# Copies the following from this repo into ~/.augment/ (Auggie CLI / Augment Code):
#   - commands/*-augment.md         → ~/.augment/commands/   (only -augment variants)
#   - agents/*.md                   → ~/.augment/agents/     (Auggie subagent definitions)
#   - code-review/                  → ~/.augment/code-review/   (entire tree, incl. corpus)
#   - editorial-review/             → ~/.augment/editorial-review/
#   - research/                     → ~/.augment/research/
#   - implement/                    → ~/.augment/implement/
#   - scripts/hooks/                → ~/.augment/scripts/hooks/  (doc-first failure-tracker hook)
#   - docs/global-AGENTS.md         → ~/.augment/rules/multi-agent-workflows.md  (per-file rule)
#
# Does NOT copy: project-root CLAUDE.md, AGENTS.md, README.md, scripts/cr_eval_*, tests/,
# or the original (non -augment) commands/*.md files. Those are repo-development / legacy
# artifacts, not deployed content.
#
# Rules-file strategy: docs/global-AGENTS.md becomes a standalone per-file rule at
# ~/.augment/rules/multi-agent-workflows.md. Augment Code loads every *.md in ~/.augment/rules/
# as a global rule — no sentinel merge required (per-file isolation is the native model).
# Use --no-rules to skip installing the rule file.
#
# Usage:
#   ./scripts/install.sh                # interactive: previews, then asks before copying
#   ./scripts/install.sh --yes          # non-interactive: skip confirmation
#   ./scripts/install.sh --dry-run      # show what would be copied; copy nothing
#   ./scripts/install.sh --backup       # back up existing ~/.augment/ before overwriting
#   ./scripts/install.sh --no-corpus    # skip the 23 MB code-review/code-inference/ corpus
#   ./scripts/install.sh --no-hooks     # skip scripts/hooks/ (failure-tracker)
#   ./scripts/install.sh --no-rules     # skip the ~/.augment/rules/ install
#   ./scripts/install.sh --skip-tests   # bypass hook contract tests (not recommended)
#   ./scripts/install.sh --target DIR   # install into DIR instead of ~/.augment/
#   ./scripts/install.sh --help

set -euo pipefail

DRY_RUN=0
ASSUME_YES=0
DO_BACKUP=0
SKIP_CORPUS=0
SKIP_HOOKS=0
SKIP_RULES=0
SKIP_TESTS=0
TARGET="${HOME}/.augment"

usage() {
  # Print the comment-block usage notice (lines 2..first blank-comment-line).
  awk '
    NR==1 { next }
    /^[^#]/ { exit }
    { sub(/^# ?/, ""); print }
  ' "$0"
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)    DRY_RUN=1 ;;
    --yes|-y)     ASSUME_YES=1 ;;
    --backup)     DO_BACKUP=1 ;;
    --no-corpus)  SKIP_CORPUS=1 ;;
    --no-hooks)      SKIP_HOOKS=1 ;;
    --no-rules)      SKIP_RULES=1 ;;
    --no-claude-md)  SKIP_RULES=1 ;;  # back-compat alias
    --skip-tests)    SKIP_TESTS=1 ;;
    --target)        shift; TARGET="$1" ;;
    --help|-h)    usage ;;
    *)            echo "Unknown flag: $1" >&2; echo "Run with --help for usage." >&2; exit 2 ;;
  esac
  shift
done

# Resolve REPO_ROOT as the parent directory of this script (script lives in scripts/).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Sanity check: confirm REPO_ROOT looks like the multi-agent-auggie repo.
for required in commands code-review editorial-review agents; do
  if [ ! -d "${REPO_ROOT}/${required}" ]; then
    echo "Error: ${REPO_ROOT} doesn't look like the multi-agent-auggie repo (missing ${required}/)." >&2
    echo "Run this script from inside the cloned repo." >&2
    exit 1
  fi
done

# rsync is required.
if ! command -v rsync >/dev/null 2>&1; then
  echo "Error: rsync not found in PATH. Install rsync and retry." >&2
  echo "  macOS:  brew install rsync  (the system rsync also works)" >&2
  echo "  Debian: sudo apt-get install rsync" >&2
  exit 1
fi

# Build the rsync flag set.
# --info=stats1,name1 requires rsync 3.1+ (macOS ships rsync 2.x from OpenBSD).
# Detect version and fall back to --verbose for older rsync.
RSYNC_MAJOR=$(rsync --version 2>/dev/null | awk 'NR==1{split($3,v,"."); print v[1]}')
RSYNC_FLAGS="-a"                    # archive
RSYNC_FLAGS="${RSYNC_FLAGS} --human-readable"
RSYNC_FLAGS="${RSYNC_FLAGS} --exclude=__pycache__ --exclude=*.pyc --exclude=.DS_Store"
if [ ${DRY_RUN} -eq 1 ]; then
  RSYNC_FLAGS="${RSYNC_FLAGS} --dry-run --itemize-changes"
elif [ "${RSYNC_MAJOR}" -ge 3 ] 2>/dev/null; then
  RSYNC_FLAGS="${RSYNC_FLAGS} --info=stats1,name1"
else
  RSYNC_FLAGS="${RSYNC_FLAGS} --verbose"
fi

CORPUS_EXCLUDE=""
if [ ${SKIP_CORPUS} -eq 1 ]; then
  CORPUS_EXCLUDE="--exclude=code-inference"
fi

echo "multi-agent-auggie install"
echo "──────────────────────────"
echo "  Source:   ${REPO_ROOT}"
echo "  Target:   ${TARGET}"
echo "  Dry run:  $([ ${DRY_RUN} -eq 1 ] && echo yes || echo no)"
echo "  Backup:   $([ ${DO_BACKUP} -eq 1 ] && echo yes || echo no)"
echo "  Corpus:   $([ ${SKIP_CORPUS} -eq 1 ] && echo SKIP || echo include)"
echo "  Hooks:    $([ ${SKIP_HOOKS} -eq 1 ] && echo SKIP || echo include)"
echo "  Rules:    $([ ${SKIP_RULES} -eq 1 ] && echo SKIP || echo 'install multi-agent-workflows.md')"
echo ""

# Show planned operations.
echo "Will sync:"
echo "  commands/*-augment.md    → ${TARGET}/commands/  (only -augment variants)"
echo "  agents/*.md              → ${TARGET}/agents/    (Auggie subagent definitions)"
echo "  code-review/             → ${TARGET}/code-review/   $([ ${SKIP_CORPUS} -eq 1 ] && echo '(excluding code-inference/)' || echo "(including code-inference/, ~$(du -sh "${REPO_ROOT}/code-review/code-inference" 2>/dev/null | cut -f1))")"
echo "  editorial-review/        → ${TARGET}/editorial-review/"
if [ -d "${REPO_ROOT}/research" ]; then
  echo "  research/                → ${TARGET}/research/"
fi
if [ -d "${REPO_ROOT}/implement" ]; then
  echo "  implement/               → ${TARGET}/implement/"
fi
if [ ${SKIP_HOOKS} -eq 0 ]; then
  echo "  scripts/hooks/           → ${TARGET}/scripts/hooks/ (failure-tracker — opt-in via ${TARGET}/settings.json)"
fi
if [ ${SKIP_RULES} -eq 0 ]; then
  echo "  docs/global-AGENTS.md    → ${TARGET}/rules/multi-agent-workflows.md (per-file rule)"
fi
echo ""

# Hook contract tests — gate deployment so a regressed hook never ships.
# Skipped when --no-hooks (nothing to gate), --dry-run (no deploy), or --skip-tests.
if [ ${SKIP_HOOKS} -eq 0 ] && [ ${SKIP_TESTS} -eq 0 ] && [ ${DRY_RUN} -eq 0 ]; then
  echo "Running hook contract tests…"
  if ! python3 "${REPO_ROOT}/scripts/hooks/test_failure_tracker_contract.py" >/dev/null 2>&1 \
     || ! python3 "${REPO_ROOT}/scripts/hooks/test_session_shepherd_contract.py" >/dev/null 2>&1; then
    echo "Error: hook contract tests failed. Re-run them directly to see output:" >&2
    echo "  python3 scripts/hooks/test_failure_tracker_contract.py" >&2
    echo "  python3 scripts/hooks/test_session_shepherd_contract.py" >&2
    echo "Use --skip-tests to bypass (not recommended) or --no-hooks to skip hook deployment." >&2
    exit 1
  fi
  echo "  ok"
  echo ""
fi

# Confirmation gate.
if [ ${DRY_RUN} -eq 0 ] && [ ${ASSUME_YES} -eq 0 ]; then
  printf "Proceed? [y/N] "
  read -r REPLY </dev/tty
  case "${REPLY}" in
    y|Y|yes|YES) ;;
    *) echo "Aborted."; exit 0 ;;
  esac
fi

# Backup existing target if requested.
if [ ${DO_BACKUP} -eq 1 ] && [ ${DRY_RUN} -eq 0 ] && [ -d "${TARGET}" ]; then
  TS="$(date +%Y%m%d-%H%M%S)"
  BACKUP_PATH="${TARGET}.bak.${TS}"
  echo ""
  echo "Backing up ${TARGET} → ${BACKUP_PATH}"
  cp -a "${TARGET}" "${BACKUP_PATH}"
fi

# Ensure target directories exist.
if [ ${DRY_RUN} -eq 0 ]; then
  mkdir -p "${TARGET}/commands"
  mkdir -p "${TARGET}/agents"
  mkdir -p "${TARGET}/code-review"
  mkdir -p "${TARGET}/editorial-review"
  if [ ${SKIP_HOOKS} -eq 0 ]; then
    mkdir -p "${TARGET}/scripts/hooks"
  fi
  if [ ${SKIP_RULES} -eq 0 ]; then
    mkdir -p "${TARGET}/rules"
  fi
fi

# 1. commands/*-augment.md — flat copy, only the -augment variants.
echo ""
echo "▸ Syncing commands/ (only -augment variants) ..."
# shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
rsync ${RSYNC_FLAGS} \
  --include='*-augment.md' --exclude='*' \
  "${REPO_ROOT}/commands/" "${TARGET}/commands/"

# 1b. agents/*.md — Auggie subagent definitions.
echo ""
echo "▸ Syncing agents/ ..."
# shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
rsync ${RSYNC_FLAGS} \
  --include='*.md' --exclude='*' \
  "${REPO_ROOT}/agents/" "${TARGET}/agents/"

# 2. code-review/ — whole tree, optionally excluding the corpus.
echo ""
echo "▸ Syncing code-review/ ..."
# shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS + CORPUS_EXCLUDE
rsync ${RSYNC_FLAGS} ${CORPUS_EXCLUDE} \
  "${REPO_ROOT}/code-review/" "${TARGET}/code-review/"

# 3. editorial-review/ — whole tree.
echo ""
echo "▸ Syncing editorial-review/ ..."
# shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
rsync ${RSYNC_FLAGS} \
  "${REPO_ROOT}/editorial-review/" "${TARGET}/editorial-review/"

# 4. research/ — whole tree (personas + templates for /research).
if [ -d "${REPO_ROOT}/research" ]; then
  echo ""
  echo "▸ Syncing research/ ..."
  # shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
  rsync ${RSYNC_FLAGS} \
    "${REPO_ROOT}/research/" "${TARGET}/research/"
fi

# 4b. implement/ — whole tree (personas + templates for /implement).
if [ -d "${REPO_ROOT}/implement" ]; then
  echo ""
  echo "▸ Syncing implement/ ..."
  # shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
  rsync ${RSYNC_FLAGS} \
    "${REPO_ROOT}/implement/" "${TARGET}/implement/"
fi

# 5. scripts/hooks/ — failure-tracker hook (opt-in via ~/.augment/settings.json).
if [ ${SKIP_HOOKS} -eq 0 ]; then
  echo ""
  echo "▸ Syncing scripts/hooks/ ..."
  # shellcheck disable=SC2086  # intentional word-splitting on RSYNC_FLAGS
  rsync ${RSYNC_FLAGS} \
    "${REPO_ROOT}/scripts/hooks/" "${TARGET}/scripts/hooks/"
fi

# 6. Rules — install docs/global-AGENTS.md as a standalone per-file rule.
#    Augment Code loads every *.md in ~/.augment/rules/ as a global rule (per-file isolation),
#    so no sentinel merge is required — we simply copy the file to its destination.
install_global_rules() {
  local src="${REPO_ROOT}/docs/global-AGENTS.md"
  local dst="${TARGET}/rules/multi-agent-workflows.md"

  if [ ! -f "${src}" ]; then
    echo "  [skip] docs/global-AGENTS.md not found in repo"
    return 0
  fi

  if [ "${DRY_RUN}" -eq 1 ]; then
    if [ ! -f "${dst}" ]; then
      echo "  [dry-run] Would create ${dst}"
    else
      echo "  [dry-run] Would overwrite ${dst}"
    fi
    return 0
  fi

  # Substitute the repo root placeholder before writing (parity with the legacy merge).
  sed "s|MULTI_AGENT_REPO_ROOT|${REPO_ROOT}|g" "${src}" > "${dst}"
  echo "  Installed ${dst}"
}

if [ ${SKIP_RULES} -eq 0 ]; then
  echo ""
  echo "▸ Installing global rule ..."
  install_global_rules
fi

echo ""
if [ ${DRY_RUN} -eq 1 ]; then
  echo "Dry run complete. No files were modified."
  echo "Re-run without --dry-run to apply."
else
  echo "Install complete."
  echo ""
  echo "Try one of:"
  echo "  In a fresh repo: /code-review-augment <describe a small change>"
  echo "  In a fresh repo: /editorial-review-augment <paste some prose>"
  echo "  In a fresh repo: /research-augment <a question>"
  echo "  In a fresh repo: /implement-augment <feature description>"
  echo ""
  echo "Deployed-copy paths (sanity check):"
  echo "  ${TARGET}/commands/code-review-augment.md"
  echo "  ${TARGET}/agents/ma-cr-architect.md"
  echo "  ${TARGET}/code-review/coding-standards.md"
  echo "  ${TARGET}/code-review/personas/standards-validator.md"
  if [ ${SKIP_RULES} -eq 0 ]; then
    echo "  ${TARGET}/rules/multi-agent-workflows.md  (per-file global rule)"
  fi
  if [ ${SKIP_HOOKS} -eq 0 ]; then
    echo "  ${TARGET}/scripts/hooks/failure-tracker.py"
    echo ""
    echo "To enable doc-first retry enforcement (Context7→Tavily→playwright-cli after 2 failures):"
    echo "  see ${TARGET}/scripts/hooks/README.md — opt-in via ${TARGET}/settings.json."
  fi
fi
