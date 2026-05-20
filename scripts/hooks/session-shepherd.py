#!/usr/bin/env python3
"""
session-shepherd.py — Auggie / Augment Code hook for keeping review-context
sessions and artifacts up-to-date across user turns.

Sibling of failure-tracker.py. Where failure-tracker enforces the §17
Doc-First Retry Contract on launch-process failures, this script enforces
the §18 Session Persistence Contract — post-Phase-4 session continuity for
the multi-agent code-review workflow.

Dispatches on hook event (from AUGMENT_HOOK_EVENT env var, with stdin
hook_event_name as a fallback):
    SessionStart       → probe auggie version (best-effort, soft warning only)
    UserPromptSubmit   → inject NUDGE/BLOCK if active review session has unsaved state
    Stop               → emit top-level {decision, reason} block if dirty
    PostToolUse        → clear dirty on successful review_save_session;
                         set dirty on review_store_artifact. MCP tool names
                         are matched both bare (e.g. `review_save_session`)
                         and prefixed (e.g. `mcp__review-context__review_save_session`)
                         to be robust against bridge variations.
    SessionEnd         → emit one-line activity summary to stderr (visible to
                         user on exit per docs; stdout is dropped). Silent if
                         the session never touched review-context. No
                         decision control — pure observability.

NUDGE_AT = 1: first dirty-post-board prompt gets a nudge.
BLOCK_AT = 3: third dirty-post-board prompt is blocked (UserPromptSubmit only).

State file: $AUGMENT_PROJECT_DIR/.augment/.shepherd/state.json
    {
      "schema_version": "1",
      "sessions": {
        "<auggie_conversation_id>": {
          "review_session_id": str | null,
          "dirty": bool,
          "nudge_count": int,
          "last_save_ts": float | null,
          "last_prompt_hash": str | null,
          "created_at": float,
          "updated_at": float
        }
      }
    }

Atomic writes guarded by fcntl.flock on a sibling .lock file (500ms timeout).
Idempotent on (conversation_id, prompt_hash): re-submitting the same
prompt does not double-count nudges. Sessions older than SESSION_TTL_DAYS
are pruned on every read (GC).

Hook output schema:
    Stop                →  top-level {decision: "block", reason: str}
    UserPromptSubmit    →  {hookSpecificOutput: {hookEventName, additionalContext}}
    SessionStart        →  stdout becomes additional context
    PostToolUse         →  exit 0, no stdout

Fail-open: every internal error → exit 0 with no output. A misbehaving
shepherd MUST NOT block the orchestrator.

Self-contained: Python 3 stdlib only.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

# ──────────────────────────── Tunables ────────────────────────────
SCHEMA_VERSION = "1"
NUDGE_AT = 1          # additionalContext nudge fires once dirty + new prompt
BLOCK_AT = 3          # exit-2 block fires at this count (UserPromptSubmit only)
SESSION_TTL_DAYS = 7  # state.json sessions older than this are pruned on read
LOCK_TIMEOUT_MS = 500 # max ms to wait for state-file lock
MIN_AUGGIE_VERSION = (0, 0, 0)  # soft floor — never warns today; raise once Auggie publishes a hook-schema floor
RESUME_REQUIRED_TTL_S = 3600  # resume_required nudge expires 1h after last save

# Worktree prune tunables (§18 + Implementer debate; SessionStart only):
WORKTREE_TTL_DAYS = 7        # implement worktrees idle longer than this are eligible for prune
WORKTREE_MAX_ACTIVE = 10     # hard cap on simultaneously-tracked implement worktrees; LRU eviction over this
WORKTREE_BASENAME = ".worktrees"
WORKTREE_IMPLEMENT_PREFIX = "implement-"

# Bare MCP tool names — the source of truth for matching. MCP bridges may
# expose tools either bare (`review_save_session`) or prefixed
# (`mcp__review-context__review_save_session`) depending on the harness; we
# normalize both forms via `_normalize_tool_name` before comparing.
TOOL_REVIEW_SAVE = "review_save_session"
TOOL_REVIEW_STORE = "review_store_artifact"
TOOL_REVIEW_CLEAR = "review_clear_artifacts"
TOOL_REVIEW_RESUME = "review_resume_session"

# §18.5 phase-marker tools: any PostToolUse for one of these marks a phase
# boundary on the session (phase_observed=True, phase_history append).
TOOL_REVIEW_PREPARE_BOARD = "review_prepare_board_context"
TOOL_REVIEW_NORMALIZE_PLANS = "review_normalize_plans"
TOOL_REVIEW_BUILD_DIGESTS = "review_build_persona_digests"
PHASE_MARKER_TOOLS = frozenset((
    TOOL_REVIEW_PREPARE_BOARD,
    TOOL_REVIEW_NORMALIZE_PLANS,
    TOOL_REVIEW_BUILD_DIGESTS,
))
PHASE_HISTORY_CAP = 50  # FIFO bound; long sessions never accumulate unbounded history


def _normalize_tool_name(name: str) -> str:
    """Strip an `mcp__<server>__` prefix to get the bare tool name.

    Auggie's MCP bridge may surface tool names either bare (`review_save_session`)
    or prefixed (`mcp__review-context__review_save_session`). Comparisons are
    done against bare names, so callers normalize first.
    """
    if name and name.startswith("mcp__"):
        parts = name.split("__", 2)
        if len(parts) == 3:
            return parts[2]
    return name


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
    project_dir = os.environ.get("AUGMENT_PROJECT_DIR") or os.getcwd()
    state_path = pathlib.Path(project_dir) / ".augment" / ".shepherd" / "state.json"
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        return 0

    session_id = (
        os.environ.get("AUGMENT_CONVERSATION_ID")
        or event.get("session_id")
        or hashlib.sha256(project_dir.encode()).hexdigest()[:16]
    )

    try:
        if event_name == "SessionStart":
            return _on_session_start(state_path, session_id)
        if event_name == "UserPromptSubmit":
            return _on_user_prompt_submit(state_path, session_id, event)
        if event_name == "Stop":
            return _on_stop(state_path, session_id, event)
        if event_name == "PostToolUse":
            return _on_post_tool_use(state_path, session_id, event)
        if event_name == "SessionEnd":
            return _on_session_end(state_path, session_id, event)
    except Exception:
        return 0

    return 0


# ──────────────────────────── Event handlers ────────────────────────────

def _on_session_start(state_path: pathlib.Path, session_id: str) -> int:
    version = _detect_auggie_version()
    if version and version < MIN_AUGGIE_VERSION:
        # stdout on SessionStart is treated as additional context.
        print(
            f"[session-shepherd] WARNING: auggie "
            f"{'.'.join(map(str, version))} < required "
            f"{'.'.join(map(str, MIN_AUGGIE_VERSION))}. Hook schema may be "
            f"out of date. Upgrade to silence this warning."
        )
    with _state_lock(state_path):
        state = _read_state(state_path)
        _gc_stale(state)
        state["sessions"].setdefault(session_id, _empty_session_record())
        _write_state(state_path, state)

    # Worktree prune runs OUTSIDE the state lock — calls git, which can be slow.
    # All prune output is silenced; we never fail-close on prune issues.
    project_dir = state_path.parent.parent.parent  # .augment/.shepherd/state.json → project root
    _prune_implement_worktrees(project_dir)
    return 0


def _on_user_prompt_submit(
    state_path: pathlib.Path, session_id: str, event: dict
) -> int:
    prompt = event.get("prompt") or event.get("user_prompt") or ""
    prompt_hash = (
        hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16] if prompt else None
    )

    with _state_lock(state_path):
        state = _read_state(state_path)
        _gc_stale(state)
        record = state["sessions"].get(session_id) or _empty_session_record()

        if not record.get("dirty"):
            # §18.5 resume-required nudge: after a successful review_save_session,
            # the next user prompt reminds the orchestrator to resume the prior
            # session before re-engaging MCP retrieval. Expires after
            # RESUME_REQUIRED_TTL_S so an unrelated next-day prompt isn't
            # confused. Cleared elsewhere by review_resume_session PostToolUse.
            resume_required = bool(record.get("resume_required"))
            last_save_ts = float(record.get("last_save_ts") or 0)
            if resume_required and (time.time() - last_save_ts) > RESUME_REQUIRED_TTL_S:
                record["resume_required"] = False
                resume_required = False
            record["last_prompt_hash"] = prompt_hash
            record["updated_at"] = time.time()
            state["sessions"][session_id] = record
            _write_state(state_path, state)

            if resume_required:
                resume_sid = (
                    record.get("last_sid")
                    or record.get("review_session_id")
                    or "<unknown>"
                )
                hint = (
                    f"RESUME-REQUIRED: prior review-context session "
                    f"'{resume_sid}' was saved on this turn-stream. Before "
                    f"answering, call mcp__review-context__review_resume_session("
                    f"{{session_id: '{resume_sid}'}}) and "
                    f"mcp__review-context__review_read_artifact for relevant "
                    f"keys rather than answering from residual context."
                )
                print(
                    json.dumps(
                        {
                            "hookSpecificOutput": {
                                "hookEventName": "UserPromptSubmit",
                                "additionalContext": hint,
                            }
                        }
                    )
                )
            return 0

        already_nudged_this_prompt = (
            prompt_hash is not None
            and record.get("last_prompt_hash") == prompt_hash
        )
        if not already_nudged_this_prompt:
            record["nudge_count"] = int(record.get("nudge_count") or 0) + 1
            record["last_prompt_hash"] = prompt_hash
            record["updated_at"] = time.time()
            state["sessions"][session_id] = record
            _write_state(state_path, state)

        nudge_count = int(record.get("nudge_count") or 0)
        review_sid = record.get("review_session_id") or "<unknown>"

    if nudge_count >= BLOCK_AT:
        msg = (
            f"BLOCKED: review-context session '{review_sid}' has unsaved state "
            f"after {nudge_count} prompts without persistence. Call "
            f"mcp__review-context__review_save_session({{session_id: '{review_sid}'}}) "
            f"NOW, then retry. The blackboard is only in MCP daemon RAM until you "
            f"save it — a daemon restart will silently drop everything from this run."
        )
        print(msg, file=sys.stderr)
        return 2

    if nudge_count >= NUDGE_AT:
        nudge = (
            f"NUDGE: active review-context session '{review_sid}' has unsaved "
            f"artifacts (dirty=true). Before answering this prompt, call "
            f"mcp__review-context__review_resume_session({{session_id: '{review_sid}'}}) "
            f"to re-bind the session, then re-engage MCP retrieval tools "
            f"(review_search_structured, codebase-retrieval, code-inference-query) "
            f"rather than answering from residual context. Persist any new artifacts "
            f"with mcp__review-context__review_store_artifact and finish with "
            f"mcp__review-context__review_save_session({{session_id: '{review_sid}'}})."
        )
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": nudge,
                    }
                }
            )
        )
    return 0


def _on_session_end(
    state_path: pathlib.Path, session_id: str, event: dict
) -> int:
    """Print a single-line activity summary to stderr at session end.

    Pure observability — SessionEnd has no decision control. stderr is shown
    to the user on exit; stdout is dropped. If there is no shepherd record for
    this Auggie conversation (the session never touched review-context), exit
    silently.

    Output format (one line):

      [session-shepherd] sess=<8> review=<id|none> dirty=<Y/N> saved=<duration>
        phase=<n|none> markers=<n> resume_required=<Y/N> [aborted] reason=<matcher>

    The matcher (event.matcher) is the SessionEnd reason as surfaced by
    Auggie (`clear` / `resume` / `logout` / `other`).
    """
    with _state_lock(state_path):
        state = _read_state(state_path)
        record = state["sessions"].get(session_id)

    if not record:
        return 0  # session never touched review-context — silent

    review_sid = record.get("review_session_id") or "none"
    dirty = "Y" if record.get("dirty") else "N"
    last_save_ts = record.get("last_save_ts")
    if last_save_ts:
        elapsed = int(time.time() - float(last_save_ts))
        if elapsed < 60:
            saved = f"{elapsed}s_ago"
        elif elapsed < 3600:
            saved = f"{elapsed // 60}m_ago"
        else:
            saved = f"{elapsed // 3600}h{(elapsed % 3600) // 60}m_ago"
    else:
        saved = "never"
    phase = record.get("last_saved_phase")
    phase_str = str(phase) if phase is not None else "none"
    markers = len(record.get("phase_history") or [])
    resume_required = "Y" if record.get("resume_required") else "N"
    aborted_marker = " aborted=Y" if record.get("aborted") else ""
    reason = event.get("matcher") or event.get("reason") or "?"

    short_sid = (session_id or "")[:8]
    print(
        f"[session-shepherd] sess={short_sid} review={review_sid} "
        f"dirty={dirty} saved={saved} phase={phase_str} markers={markers} "
        f"resume_required={resume_required}{aborted_marker} reason={reason}",
        file=sys.stderr,
    )
    return 0


def _on_stop(
    state_path: pathlib.Path, session_id: str, event: dict
) -> int:
    # Re-entry guard: if we already emitted a block this Stop cycle, exit 0 to
    # allow the next stop attempt — otherwise the agent can loop indefinitely
    # on the same block.
    if event.get("stop_hook_active"):
        return 0

    with _state_lock(state_path):
        state = _read_state(state_path)
        _gc_stale(state)
        record = state["sessions"].get(session_id) or {}

    if not record.get("dirty"):
        return 0

    review_sid = record.get("review_session_id") or "<unknown>"
    payload = {
        "decision": "block",
        "reason": (
            f"Session '{review_sid}' has unsaved review-context state. Call "
            f"mcp__review-context__review_save_session({{session_id: '{review_sid}'}}) "
            f"before yielding so phase artifacts persist to disk."
        ),
    }
    print(json.dumps(payload))
    return 0


def _on_post_tool_use(
    state_path: pathlib.Path, session_id: str, event: dict
) -> int:
    tool_name = _normalize_tool_name(event.get("tool_name") or "")
    tracked = (
        TOOL_REVIEW_SAVE,
        TOOL_REVIEW_STORE,
        TOOL_REVIEW_CLEAR,
        TOOL_REVIEW_RESUME,
    )
    if tool_name not in tracked and tool_name not in PHASE_MARKER_TOOLS:
        return 0

    if not _tool_succeeded(event):
        return 0

    with _state_lock(state_path):
        state = _read_state(state_path)
        _gc_stale(state)
        record = state["sessions"].setdefault(session_id, _empty_session_record())

        review_sid = _extract_review_session_id(event)
        if review_sid:
            record["review_session_id"] = review_sid

        if tool_name == TOOL_REVIEW_SAVE:
            record["dirty"] = False
            record["nudge_count"] = 0
            record["last_save_ts"] = time.time()
            # §18.5: mark resume-required so the next user prompt nudges the
            # orchestrator to call review_resume_session before re-engaging
            # MCP retrieval (rather than answering from residual context).
            record["resume_required"] = True
            if review_sid:
                record["last_sid"] = review_sid
            record["last_saved_phase"] = len(record.get("phase_history") or [])
        elif tool_name == TOOL_REVIEW_RESUME:
            # Clears the resume-required flag set by a prior save in this
            # session (or by a prior session whose save flag we inherited).
            record["resume_required"] = False
        elif tool_name in PHASE_MARKER_TOOLS:
            # Phase boundary observed (review_prepare_board_context Phase 1,
            # review_normalize_plans / review_build_persona_digests Phase 2→3).
            # Append to bounded phase_history and flip phase_observed; surfaced
            # by SessionEnd's one-line summary (markers=<n>) for observability.
            record["phase_observed"] = True
            history = list(record.get("phase_history") or [])
            history.append({"tool": tool_name, "ts": time.time()})
            if len(history) > PHASE_HISTORY_CAP:
                history = history[-PHASE_HISTORY_CAP:]
            record["phase_history"] = history
        elif tool_name == TOOL_REVIEW_STORE:
            # §18.1 contract opt-out: storing a `meta/aborted` artifact signals the
            # orchestrator deliberately aborted the run (e.g., /code-review --abort or
            # /code-review-implement --abort path). Treat as a clean state transition
            # so the Stop hook does not nag the user about save-session.
            tool_input = event.get("tool_input") or {}
            artifact_key = tool_input.get("artifact_key") or ""
            if artifact_key == "meta/aborted":
                record["dirty"] = False
                record["nudge_count"] = 0
                record["aborted"] = True
                record["last_save_ts"] = time.time()
            else:
                record["dirty"] = True
        elif tool_name == TOOL_REVIEW_CLEAR:
            # Explicit user-driven clears are legitimate state transitions,
            # not new dirty work — see Implementer debate §7.
            record["dirty"] = False

        record["updated_at"] = time.time()
        _write_state(state_path, state)
    return 0


# ──────────────────────────── State I/O ────────────────────────────

def _empty_session_record() -> dict:
    now = time.time()
    return {
        "review_session_id": None,
        "dirty": False,
        "nudge_count": 0,
        "last_save_ts": None,
        "last_prompt_hash": None,
        "aborted": False,
        # Additive §18 phase-awareness fields (SCHEMA_VERSION stays "1"; all
        # consumers MUST use .get(field, default) to tolerate legacy state files
        # written before these fields existed).
        "phase_observed": False,
        "phase_history": [],
        "resume_required": False,
        "last_sid": None,
        "last_saved_phase": None,
        "created_at": now,
        "updated_at": now,
    }


def _read_state(state_path: pathlib.Path) -> dict:
    if not state_path.exists():
        return {"schema_version": SCHEMA_VERSION, "sessions": {}}
    try:
        with state_path.open(encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "sessions" not in data:
            return {"schema_version": SCHEMA_VERSION, "sessions": {}}
        data.setdefault("schema_version", SCHEMA_VERSION)
        data.setdefault("sessions", {})
        return data
    except Exception:
        return {"schema_version": SCHEMA_VERSION, "sessions": {}}


def _write_state(state_path: pathlib.Path, state: dict) -> None:
    tmp = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, state_path)


class _state_lock:
    """Cross-process exclusive lock on a sibling .lock file.

    fcntl.flock with LOCK_NB + busy-wait so we can cap the wait at
    LOCK_TIMEOUT_MS. On timeout we proceed without the lock — fail-open
    is the contract; last-writer-wins is preferable to a stuck hook.
    """

    def __init__(self, state_path: pathlib.Path) -> None:
        self._lock_path = state_path.with_suffix(state_path.suffix + ".lock")
        self._fh = None

    def __enter__(self) -> "_state_lock":
        try:
            self._fh = self._lock_path.open("a+")
        except Exception:
            self._fh = None
            return self
        deadline = time.time() + LOCK_TIMEOUT_MS / 1000.0
        while True:
            try:
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except (BlockingIOError, OSError) as e:
                if isinstance(e, OSError) and e.errno not in (
                    errno.EAGAIN, errno.EWOULDBLOCK,
                ):
                    return self
                if time.time() >= deadline:
                    return self
                time.sleep(0.01)

    def __exit__(self, *exc: object) -> None:
        if self._fh is None:
            return
        try:
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            self._fh.close()
        except Exception:
            pass


def _gc_stale(state: dict) -> None:
    cutoff = time.time() - SESSION_TTL_DAYS * 24 * 3600
    sessions = state.get("sessions") or {}
    stale = [
        sid for sid, rec in sessions.items()
        if isinstance(rec, dict) and float(rec.get("updated_at") or 0) < cutoff
    ]
    for sid in stale:
        del sessions[sid]


def _prune_implement_worktrees(project_dir: pathlib.Path) -> None:
    """Prune stale `/code-review-implement` worktrees on SessionStart.

    Policy (§18, P2.2 from code-review synthesis 2026-05-16):
      - Walk `<project>/.worktrees/implement-*` directories.
      - Any directory older than WORKTREE_TTL_DAYS by mtime is eligible.
      - If more than WORKTREE_MAX_ACTIVE worktrees exist, LRU-evict the oldest
        until count <= cap.
      - For each prunable worktree, call `git worktree remove --force <path>`.
        --force is needed because the worktree may have untracked files (mid-run
        state from an aborted /code-review-implement).
      - All errors are swallowed; this is best-effort observability hygiene, not
        a load-bearing contract.

    Note: this does NOT touch the branch that the worktree was tracking — the
    branch stays. The user can `git branch -D` it manually if they want.
    """
    try:
        worktrees_root = project_dir / WORKTREE_BASENAME
        if not worktrees_root.is_dir():
            return

        # Enumerate implement-* worktrees with their mtime.
        candidates: list[tuple[pathlib.Path, float]] = []
        for child in worktrees_root.iterdir():
            if not child.is_dir() or not child.name.startswith(WORKTREE_IMPLEMENT_PREFIX):
                continue
            try:
                candidates.append((child, child.stat().st_mtime))
            except Exception:
                continue

        if not candidates:
            return

        now = time.time()
        ttl_cutoff = now - WORKTREE_TTL_DAYS * 24 * 3600

        # Two prune triggers, OR'd:
        #   (1) older than TTL
        #   (2) over the active cap (LRU eviction)
        to_prune: set[pathlib.Path] = set()
        for path, mtime in candidates:
            if mtime < ttl_cutoff:
                to_prune.add(path)
        if len(candidates) > WORKTREE_MAX_ACTIVE:
            # Sort oldest-first; prune until under cap.
            sorted_by_age = sorted(candidates, key=lambda pair: pair[1])
            overflow = len(candidates) - WORKTREE_MAX_ACTIVE
            for path, _mtime in sorted_by_age[:overflow]:
                to_prune.add(path)

        for path in to_prune:
            try:
                subprocess.run(
                    ["git", "worktree", "remove", "--force", str(path)],
                    capture_output=True, text=True, timeout=10,
                    cwd=str(project_dir),
                )
            except Exception:
                continue
    except Exception:
        return


# ──────────────────────────── Helpers ────────────────────────────

def _detect_auggie_version() -> tuple[int, int, int] | None:
    try:
        result = subprocess.run(
            ["auggie", "--version"],
            capture_output=True, text=True, timeout=2,
        )
        out = (result.stdout or result.stderr or "").strip()
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
        if not m:
            return None
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except Exception:
        return None


def _tool_succeeded(event: dict) -> bool:
    """Decide if a tool call should be treated as successful for state tracking.

    Auggie / Augment Code's primary success signal on PostToolUse is the
    `tool_error` field on the stdin event — a non-empty string means the tool
    call failed. When `tool_error` is absent or empty, fall back to inspecting
    `tool_response` (older / dict-shaped MCP bridges may surface failure as
    `{"error": ...}` or `{"isError": true}`; list-shaped MCP payloads are
    treated as success when non-empty; bare strings as success when non-blank).
    """
    tool_error = event.get("tool_error")
    if isinstance(tool_error, str) and tool_error.strip():
        return False

    tool_response = event.get("tool_response")
    if tool_response is None:
        # No response carried — but no error either. Treat as success so
        # built-in tools that don't echo a response still update state.
        return True
    if isinstance(tool_response, list):
        return len(tool_response) > 0
    if isinstance(tool_response, dict):
        if tool_response.get("error"):
            return False
        if tool_response.get("isError") is True:
            return False
        return True
    if isinstance(tool_response, str):
        return bool(tool_response.strip())
    return False


def _extract_review_session_id(event: dict) -> str | None:
    tool_input = event.get("tool_input") or {}
    sid = tool_input.get("session_id")
    if isinstance(sid, str) and sid:
        return sid
    return None


if __name__ == "__main__":
    sys.exit(main())
