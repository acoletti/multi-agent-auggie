#!/usr/bin/env python3
"""
failure-tracker.py — Auggie / Augment Code hook for forcing doc-first retries on repeated tool failures.

Implements the doc-first retry contract distilled from 2026 production-agent research
(PALADIN ICLR 2026, PIVOT, CRITICTOOL EMNLP 2025, Princeton multi-agent orchestration,
Reflexion guides, TrueFoundry production data — see scripts/hooks/README.md):

    Failures of the same (tool, target_key)  →  Action
    -----------------------------------------------
    0–1 (noise window)                       allow silently
    2  (pivot signal)                        NUDGE: inject Context7/Tavily recommendation
    3–4 (loop pathology)                     BLOCK: stderr → model, exit 2
    ≥5 (stagnation)                          HARD ESCALATE: stop, surface to user, exit 2

Per-(tool, target_key) counter keying (added 2026-05-16 per coding-standards.md §17 + §18):
    launch-process     → key = cmd_prefix (first 2 non-flag tokens, e.g. "npm run")
    save-file          → key = "save-file:<absolute_path>"
    str-replace-editor → key = "str-replace-editor:<absolute_path>"

This keying prevents 5 unrelated edits to foo.py from tripping the §17 threshold against
a launch-process command counter (the failure mode flagged in the Implementer debate).
Counters are namespaced by tool, so a launch-process retry budget and a save-file retry
budget on the same path do not alias.

Tool-priority order injected in the diagnostic message mirrors the production Researcher
guard from commit 82f3d15:
    1. Context7      — version-specific official library/framework docs (no rate-limit cost)
    2. Tavily        — blog posts, RFCs, advisories, error-message lookups
    3. playwright-cli — JS-gated / auth-walled / SPA pages Tavily cannot crawl

INVOKE FROM .augment/settings.json — see scripts/hooks/settings.example.json.
Listens on two hook events, dispatching internally:
    PreToolUse:launch-process                       → decide allow/nudge/block/escalate
                                                       (launch-process bucket)
    PostToolUse:launch-process                      → if tool_error is non-empty, append
                                                       failure to tracker (launch-process bucket)
    PostToolUse:save-file|str-replace-editor        → if tool_error is non-empty, record edit
                                                       failure; otherwise run an optional
                                                       file-scoped validator + edit-bucket
                                                       tracking. On validator failure emits
                                                       {decision:"block", reason:...} per the
                                                       Augment Code hooks PostToolUse decision
                                                       schema (the only documented channel that
                                                       round-trips structured feedback to the
                                                       model).

INPUT (stdin):  JSON event payload from Auggie / Augment Code:
                {"tool_name": "...", "tool_input": {...},
                 "tool_output": "..." (PostToolUse only),
                 "tool_error":  "..." (PostToolUse only, present on failure)}
                Hook event name and session id arrive via env vars
                (AUGMENT_HOOK_EVENT, AUGMENT_CONVERSATION_ID).
OUTPUT (stdout): JSON for nudges (PreToolUse) or {decision:"block", reason:...} (PostToolUse).
OUTPUT (stderr): diagnostic message — shown to the model on exit 2 (block).
EXIT CODES:
    0  allow / nudge / pass (success)
    2  hard block (PreToolUse:launch-process escalate path only; PostToolUse uses decision:block)

TRACKER LOCATION: $AUGMENT_PROJECT_DIR/.augment/.failure-tracker/<conversation_or_cwd_hash>.jsonl
PATH-BASED RECURSION GUARDS (PostToolUse only): skip when target path matches
.augment/.shepherd/, .augment/.failure-tracker/, .augment/state/, or any **/*.jsonl under
.augment/. The matcher field in settings.example.json is regex on tool_name only —
path exclusion lives here.
Self-contained: Python 3 stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

# ──────────────────────────── Tunables ────────────────────────────
NOISE_LIMIT = 1     # failures tolerated silently
NUDGE_AT = 2        # injected-context warning fires at this count
BLOCK_AT = 3        # block fires at this count (exit 2 for launch-process; decision:block for PostToolUse)
ESCALATE_AT = 5     # hard stop fires at this count
WINDOW_MIN = 30     # only count failures in the past N minutes (rolling window)
STDERR_KEEP = 300   # bytes of stderr to retain per failure for the diagnostic message
PREFIX_TOKENS = 2   # number of leading non-flag tokens that define "the same command"

EDIT_TOOLS = ("save-file", "str-replace-editor")
# Path-recursion guards for PostToolUse:save-file|str-replace-editor. Any path whose
# normalized absolute form contains one of these path-segments is treated as a hook-state
# write and skipped — never tracked, never validated. This is defense-in-depth at the
# script layer because Auggie / Augment Code matchers are regex on tool_name only.
RECURSION_PATH_SEGMENTS = (
    "/.augment/.shepherd/",
    "/.augment/.failure-tracker/",
    "/.augment/state/",
)

# Lockfile path for /code-review-implement-augment workflow detection. When the
# orchestrator is running a /code-review-implement-augment session, the Phase 2.N.5
# standards-validator agent (spec compliance) and Phase 3.N test runner (project tests)
# own validation. This hook would otherwise double-fire: hook validates .py syntax →
# standards-validator checks spec → tests run. The hook adds ~0 value inside the
# workflow and risks aliasing the launch-process-bucket pytest counter across Phase 2.N
# implementer + Phase 3.N test runner. Lockfile signal is exact: created by
# /code-review-implement-augment Phase 0 step 6
# (commands/code-review-implement-augment.md), removed on EXIT trap.
IMPLEMENT_LOCKFILE_DIR = pathlib.Path.home() / ".cache" / "code-review-implement-augment"

# File extensions the PostToolUse:save-file|str-replace-editor validator inspects. Other
# extensions return 0 (validator-skip). Keep this set TINY — the 30s timeout is for
# file-scoped commands only; multi-file or whole-project type-check is out of scope.
VALIDATOR_EXTS = (".py", ".json")


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except Exception:
        return 0  # malformed input — fail open

    event_name = (
        os.environ.get("AUGMENT_HOOK_EVENT")
        or event.get("hook_event_name")
        or ""
    )
    tool_name = event.get("tool_name") or ""

    bucket = _tool_bucket(tool_name)
    if bucket is None:
        return 0  # tool not tracked

    project_dir = os.environ.get("AUGMENT_PROJECT_DIR") or os.getcwd()

    # Skip when inside /code-review-implement — Phase 2.N.5 + Phase 3.N own validation.
    # See module docstring + IMPLEMENT_LOCKFILE_DIR constant for rationale.
    if _is_inside_implement_workflow(project_dir):
        return 0

    tracker_dir = pathlib.Path(project_dir) / ".augment" / ".failure-tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)
    session_id = (
        os.environ.get("AUGMENT_CONVERSATION_ID")
        or event.get("session_id")
        or hashlib.sha256(project_dir.encode()).hexdigest()[:16]
    )
    tracker = tracker_dir / f"{session_id}.jsonl"

    if bucket == "bash":
        return _handle_launch_process(tracker, event, event_name)
    if bucket == "edit":
        return _handle_edit(tracker, event, event_name, project_dir)

    return 0


def _tool_bucket(tool_name: str) -> str | None:
    if tool_name == "launch-process":
        return "bash"
    if tool_name in EDIT_TOOLS:
        return "edit"
    return None


def _is_inside_implement_workflow(project_dir: str) -> bool:
    """Return True if a live `/code-review-implement-augment` lockfile exists for this workspace.

    Lockfile path:  ~/.cache/code-review-implement-augment/<sha256(project_dir)[:16]>.lock
    Created by:     commands/code-review-implement-augment.md Phase 0 step 6
    Lifetime:       shell trap removes it on EXIT/INT/TERM

    A STALE lockfile (PID is not alive) does NOT count as in-workflow — Auggie's
    PostToolUse hook should still validate normal-session writes even if a previous
    `/code-review-implement-augment` crashed mid-run. The next pre-flight cleans up the
    stale file.
    """
    if not project_dir:
        return False
    try:
        workspace_hash = hashlib.sha256(project_dir.encode()).hexdigest()[:16]
        lockfile = IMPLEMENT_LOCKFILE_DIR / f"{workspace_hash}.lock"
        if not lockfile.exists():
            return False
        pid_str = lockfile.read_text(encoding="utf-8").strip()
        if not pid_str.isdigit():
            return False
        pid = int(pid_str)
        try:
            os.kill(pid, 0)  # signal 0 = liveness probe, does not actually kill
        except (OSError, ProcessLookupError):
            return False
        return True
    except Exception:
        return False


# ────────────────────── launch-process bucket (existing §17 contract) ──────────────────────

def _handle_launch_process(tracker: pathlib.Path, event: dict, event_name: str) -> int:
    cmd = ((event.get("tool_input") or {}).get("command")) or ""
    prefix = extract_prefix(cmd)
    if not prefix:
        return 0
    key = prefix  # launch-process counter key is the command prefix

    if event_name == "PostToolUse":
        # Auggie signals tool failure via a non-empty `tool_error` field in the
        # PostToolUse stdin payload. There is no separate PostToolUseFailure event.
        tool_error = (event.get("tool_error") or "").strip()
        if tool_error:
            record_failure(tracker, event, key, kind="bash")
        return 0

    if event_name == "PreToolUse":
        return decide(tracker, key, kind="bash")

    return 0


def extract_prefix(cmd: str) -> str:
    """Take the first PREFIX_TOKENS non-flag tokens — the "what command is this".

    Strips leading env-var assignments (`FOO=bar cmd ...`), `sudo`, and stops at the
    first flag (`-x` / `--foo`). Examples:
        "npm run dev --watch"          → "npm run"
        "pytest -x tests/foo.py"        → "pytest"
        "FOO=1 cargo run --bin server"  → "cargo run"
        "BAR=2 python -m pytest"        → "python"
    """
    if not cmd:
        return ""
    tokens: list[str] = []
    for raw in cmd.split():
        if "=" in raw and raw.split("=", 1)[0].replace("_", "").isalnum():
            continue
        if raw in ("sudo", "&&", "||", ";", "|"):
            continue
        if raw.startswith("-"):
            break
        tokens.append(raw)
        if len(tokens) >= PREFIX_TOKENS:
            break
    return " ".join(tokens)


# ────────────────────── Edit bucket (save-file|str-replace-editor) ──────────────────────

def _handle_edit(
    tracker: pathlib.Path, event: dict, event_name: str, project_dir: str
) -> int:
    """PostToolUse on save-file/str-replace-editor: optional file-scoped validator + edit-bucket tracking.

    Recursion guard: if the touched path is one of our own state files
    (.augment/.shepherd/, .augment/.failure-tracker/, .augment/state/), return 0 silently —
    never track, never validate.

    On successful PostToolUse (empty tool_error): run a lightweight syntax check on the
    touched file (Python via py_compile, JSON via json.loads). On syntax failure, emit
    {decision:"block", reason:...} so the model gets a structured fix-request.

    On PostToolUse failure (non-empty tool_error): record to edit bucket; the next
    save-file/str-replace-editor on the same path triggers decide() at the PreToolUse
    boundary — but PreToolUse:save-file|str-replace-editor is NOT registered (would
    hard-block writes, which contradicts the propose-then-validate model). So the
    edit-bucket counter is currently advisory only; consult it via observability.
    """
    target_path = _extract_target_path(event)
    if not target_path:
        return 0
    if _is_recursion_path(target_path):
        return 0  # never track or validate our own state writes

    key = f"{event.get('tool_name') or 'edit'}:{target_path}"

    if event_name == "PostToolUse":
        tool_error = (event.get("tool_error") or "").strip()
        if tool_error:
            # The write itself failed at the tool level — record to edit bucket.
            record_failure(tracker, event, key, kind="edit")
            return 0

        # The write succeeded at the tool level — now validate. On validator failure,
        # surface to model AND record to the edit bucket for retry-loop detection.
        validator_error = _run_file_validator(target_path)
        if validator_error:
            record_failure(
                tracker,
                _synthesize_failure_event(event, validator_error),
                key,
                kind="edit",
            )
            # PostToolUse cannot prevent the write — file is already on disk. We use
            # decision:"block" + reason to round-trip the error to the model on the
            # next turn (per the Auggie / Augment Code hooks PostToolUse decision schema).
            print(
                json.dumps(
                    {
                        "decision": "block",
                        "reason": (
                            f"Validator detected an issue with {target_path} after "
                            f"{event.get('tool_name') or 'edit'}: {validator_error}\n\n"
                            "Re-open the file, fix the issue, and re-apply the change. "
                            "If the validator continues to fail, consult Context7 for the "
                            "language/framework docs before retrying (§17.2 priority order)."
                        ),
                    }
                )
            )
        return 0

    return 0


def _extract_target_path(event: dict) -> str | None:
    """Pull the absolute path of the file the save-file/str-replace-editor targeted.

    Auggie tool inputs use `path` (save-file, str-replace-editor, view). Fall back to
    `file_path` for legacy/test fixtures. Normalize to an absolute path so the
    recursion-guard comparison and the validator both see the same string.
    """
    tool_input = event.get("tool_input") or {}
    raw = tool_input.get("path") or tool_input.get("file_path") or ""
    if not raw:
        return None
    try:
        return str(pathlib.Path(raw).resolve())
    except Exception:
        return raw


def _is_recursion_path(target_path: str) -> bool:
    """Defense-in-depth: skip save-file/str-replace-editor on our own state files.

    The matcher field in settings.example.json is regex on tool_name only — we cannot
    exclude paths there. The synthesis (§VII Risk Mitigation, Claude debate) flagged
    hook recursion as the single largest P1 risk; this is the script-side guard.
    """
    if not target_path:
        return True
    norm = target_path.replace(os.sep, "/")
    return any(seg in norm for seg in RECURSION_PATH_SEGMENTS)


def _run_file_validator(target_path: str) -> str | None:
    """Run a fast, file-scoped syntax check. Returns an error string on failure, None on pass.

    Out of scope: multi-file lint, project type-check, test slice. Those run as
    Phase 3.N test gates in /code-review-implement, not here. Keep this <1s typical.
    """
    path = pathlib.Path(target_path)
    if not path.exists():
        return None  # file vanished between the edit tool call and PostToolUse — no-op
    ext = path.suffix.lower()
    if ext not in VALIDATOR_EXTS:
        return None
    try:
        if ext == ".py":
            # py_compile is a stdlib syntax check; ~50–150ms typical for single file.
            result = subprocess.run(
                [sys.executable, "-m", "py_compile", str(path)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                return (result.stderr or result.stdout or "py_compile failed").strip()[:400]
            return None
        if ext == ".json":
            with path.open(encoding="utf-8") as f:
                json.load(f)
            return None
    except subprocess.TimeoutExpired:
        return f"Validator timed out (>10s) on {path.name} — file may be too large for file-scoped check."
    except json.JSONDecodeError as e:
        return f"JSON parse error in {path.name}: {e}"
    except Exception as e:
        # Fail-open: validator errors don't block.
        return None
    return None


def _synthesize_failure_event(orig: dict, error: str) -> dict:
    """Build a synthetic event for record_failure() when the validator (not the tool) failed."""
    return {
        **orig,
        "tool_error": error,
    }


# ──────────────────────────── Shared persistence + decision ────────────────────────────

def record_failure(
    tracker: pathlib.Path, event: dict, key: str, *, kind: str
) -> None:
    # Auggie passes failure detail via the top-level `tool_error` string. Legacy
    # fixtures used a `tool_response` dict with stderr/error/exit_code keys; both
    # are accepted so we don't lose audit data from older event sources.
    tool_error = event.get("tool_error")
    resp = event.get("tool_response") or {}
    stderr_raw = (
        tool_error
        if isinstance(tool_error, str) and tool_error
        else (resp.get("stderr") or resp.get("error") or "")
    )
    stderr = (stderr_raw or "")[:STDERR_KEEP]
    # Auggie's PostToolUse payload has no exit_code; a non-empty `tool_error`
    # is the failure signal. We synthesize exit_code=1 in that case so the
    # `_has_meaningful_failure_signal` check counts the entry.
    if isinstance(tool_error, str) and tool_error:
        exit_code: int | None = 1
    else:
        exit_code = resp.get("exit_code")
    entry = {
        "ts": time.time(),
        "kind": kind,
        "key": key,
        "tool": event.get("tool_name") or "",
        # launch-process back-compat fields (older tracker JSONLs use these names):
        "cmd_prefix": key if kind == "bash" else None,
        "cmd_full": (
            ((event.get("tool_input") or {}).get("command") or "")[:500]
            if kind == "bash"
            else None
        ),
        "exit_code": exit_code,
        "stderr_excerpt": stderr,
    }
    with tracker.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _has_meaningful_failure_signal(entry: dict) -> bool:
    """Empirical observation 2026-05-16: hook harnesses occasionally fire
    PostToolUse failure events with no populated payload (exit_code is None
    AND stderr_excerpt is empty). Treating those as countable failures causes
    spurious 2/3/5-ladder enforcement on commands that may have succeeded or
    whose failure mode the harness did not surface. Counting only entries
    with at least one piece of failure evidence keeps the contract grounded
    in observable failures."""
    if entry.get("exit_code") not in (None, 0):
        return True
    stderr = (entry.get("stderr_excerpt") or "").strip()
    return bool(stderr)


def decide(tracker: pathlib.Path, key: str, *, kind: str) -> int:
    """Allow / nudge / block / escalate based on rolling failure count for (kind, key).

    Only counts entries with a meaningful failure signal — see
    `_has_meaningful_failure_signal`. This guards against the harness noise
    pattern where the PostToolUse failure payload arrives unpopulated."""
    if not tracker.exists():
        return 0
    cutoff = time.time() - WINDOW_MIN * 60
    failures: list[dict] = []
    with tracker.open(encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except Exception:
                continue
            # Match on `key` (new format) OR `cmd_prefix` (legacy bash-only format).
            entry_key = entry.get("key") or entry.get("cmd_prefix")
            entry_kind = entry.get("kind") or ("bash" if entry.get("cmd_prefix") else None)
            if (
                entry_key == key
                and entry_kind == kind
                and entry.get("ts", 0) >= cutoff
                and _has_meaningful_failure_signal(entry)
            ):
                failures.append(entry)

    count = len(failures)
    if count <= NOISE_LIMIT:
        return 0

    last = failures[-1] if failures else {}
    err_snippet = (last.get("stderr_excerpt") or "").strip()[:200]
    library = guess_library(key) if kind == "bash" else "language/framework"

    if count >= ESCALATE_AT:
        print(
            f"HARD STOP: {kind} target '{key}' has failed {count} times in the last "
            f"{WINDOW_MIN} minutes. 5-failure cap reached. Surface the full failure log "
            f"to the user — manual intervention required. Do NOT retry without explicit "
            f"user guidance.\n\nLast error excerpt:\n{err_snippet}",
            file=sys.stderr,
        )
        return 2

    if count >= BLOCK_AT:
        print(
            f"RETRY BLOCKED: {kind} target '{key}' has failed {count} times in the last "
            f"{WINDOW_MIN} minutes (research-derived doc-first contract — see "
            f"~/.augment/scripts/hooks/README.md).\n"
            f"\n"
            f"Before the next attempt, consult docs in PRIORITY ORDER:\n"
            f"  1. Context7  — mcp__plugin_context7_context7__resolve-library-id "
            f"(libraryName: '{library}'), then mcp__plugin_context7_context7__query-docs\n"
            f"     with a focused topic. Best for documented library/framework/SDK behavior.\n"
            f"  2. Tavily    — mcp__tavily-mcp__tavily_search (query: the error message; "
            f"search_depth=advanced). Best for blogs, RFCs, advisories, error-message context.\n"
            f"  3. playwright-cli — launch-process 'playwright-cli open <url> ; snapshot ; close'. "
            f"Only for JS-gated / auth-walled / SPA docs Tavily cannot crawl.\n"
            f"\n"
            f"Last error excerpt:\n{err_snippet}\n"
            f"\n"
            f"After consulting docs, either (a) retry with a corrected command, or (b) PIVOT "
            f"to a different command/strategy entirely. The goal is to break the retry loop, "
            f"not persist with the same approach.",
            file=sys.stderr,
        )
        return 2

    # NUDGE_AT: inject context, do not block.
    nudge = (
        f"NUDGE: {kind} target '{key}' has failed {count} times in the last {WINDOW_MIN} "
        f"minutes. Strongly recommend consulting Context7 (libraryName: '{library}') or "
        f"mcp__tavily-mcp__tavily_search for the error BEFORE retrying. The 3rd attempt "
        f"without new information has historically near-zero P(success) — pivot to a "
        f"different strategy instead.\n"
        f"Last error: {err_snippet[:150]}"
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "additionalContext": nudge,
                }
            }
        )
    )
    return 0


def guess_library(prefix: str) -> str:
    """Best-effort library/ecosystem name for the Context7 suggestion."""
    if not prefix:
        return ""
    first = prefix.split()[0]
    mapping = {
        "npm": "npm",
        "yarn": "yarn",
        "pnpm": "pnpm",
        "node": "node.js",
        "tsc": "typescript",
        "tsx": "typescript",
        "next": "next.js",
        "vite": "vite",
        "pytest": "pytest",
        "python": "python",
        "python3": "python",
        "uv": "uv",
        "poetry": "poetry",
        "pip": "pip",
        "cargo": "rust",
        "rustc": "rust",
        "go": "go",
        "gofmt": "go",
        "supabase": "supabase",
        "psql": "postgresql",
        "make": "make",
        "cmake": "cmake",
        "docker": "docker",
        "kubectl": "kubernetes",
        "gh": "github cli",
        "git": "git",
    }
    return mapping.get(first, first)


if __name__ == "__main__":
    sys.exit(main())
