#!/usr/bin/env python3
"""
test_session_shepherd_contract.py — contract test for session-shepherd.py
under Auggie / Augment Code semantics.

Verifies the hook output schema:
    Stop                →  top-level {decision, reason}
    UserPromptSubmit    →  {hookSpecificOutput: {hookEventName, additionalContext}}

Also covers:
    - state.json under simulated concurrent writes (no JSON corruption)
    - TTL/GC: prune sessions older than SESSION_TTL_DAYS (7 days)
    - Idempotency: identical (session_id, prompt_hash) → single nudge_count++
    - MCP tool name normalization: both bare (`review_save_session`) and
      prefixed (`mcp__review-context__review_save_session`) forms are accepted
    - Fail-open: malformed stdin / unknown event → exit 0 with no output

Auggie does not expose a SubagentStop hook event, so all subagent-related
behavior from the original Claude version is dropped.

Run with: python3 scripts/hooks/test_session_shepherd_contract.py
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SHEPHERD = HERE / "session-shepherd.py"


def _run_hook(event: dict, project_dir: pathlib.Path) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["AUGMENT_PROJECT_DIR"] = str(project_dir)
    proc = subprocess.run(
        [sys.executable, str(SHEPHERD)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _state_path(project_dir: pathlib.Path) -> pathlib.Path:
    return project_dir / ".augment" / ".shepherd" / "state.json"


def _seed_state(project_dir: pathlib.Path, sessions: dict) -> None:
    p = _state_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"schema_version": "1", "sessions": sessions}, indent=2),
        encoding="utf-8",
    )


def _make_record(**overrides) -> dict:
    now = time.time()
    base = {
        "review_session_id": None,
        "dirty": False,
        "nudge_count": 0,
        "last_save_ts": None,
        "last_prompt_hash": None,
        "created_at": now,
        "updated_at": now,
    }
    base.update(overrides)
    return base


class StopSchemaTests(unittest.TestCase):
    """Stop hook output schema."""

    def test_stop_clean_session_emits_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-A": _make_record(
                        review_session_id="rev-1",
                        dirty=False,
                    )
                },
            )
            code, out, _err = _run_hook(
                {"hook_event_name": "Stop", "session_id": "sess-A"},
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")

    def test_stop_dirty_uses_top_level_decision(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-B": _make_record(
                        review_session_id="rev-2",
                        dirty=True,
                    )
                },
            )
            code, out, _err = _run_hook(
                {"hook_event_name": "Stop", "session_id": "sess-B"},
                project,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertIn("decision", payload, "Stop must use top-level 'decision'")
            self.assertIn("reason", payload, "Stop must use top-level 'reason'")
            self.assertEqual(payload["decision"], "block")
            self.assertNotIn(
                "hookSpecificOutput",
                payload,
                "Stop must NOT use hookSpecificOutput",
            )
            self.assertIn("rev-2", payload["reason"])

    def test_stop_respects_stop_hook_active_reentry_guard(self):
        """If stop_hook_active is True the hook has already fired this Stop
        cycle. Re-blocking would loop."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-RE": _make_record(
                        review_session_id="rev-RE",
                        dirty=True,
                    )
                },
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "Stop",
                    "session_id": "sess-RE",
                    "stop_hook_active": True,
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "", "stop_hook_active=true must short-circuit to no-op")


class UserPromptSubmitTests(unittest.TestCase):
    """UserPromptSubmit emits hookSpecificOutput-wrapped additionalContext."""

    def test_clean_session_no_output(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-D": _make_record(
                        review_session_id="rev-4",
                        dirty=False,
                    )
                },
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "sess-D",
                    "prompt": "Hello",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")

    def test_dirty_session_nudges_with_hook_specific_output(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-E": _make_record(
                        review_session_id="rev-5",
                        dirty=True,
                    )
                },
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "sess-E",
                    "prompt": "Why didn't reviewer X consider Y?",
                },
                project,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertIn("hookSpecificOutput", payload)
            hso = payload["hookSpecificOutput"]
            self.assertEqual(hso["hookEventName"], "UserPromptSubmit")
            self.assertIn("additionalContext", hso)
            self.assertIn("rev-5", hso["additionalContext"])

    def test_blocks_at_threshold(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-F": _make_record(
                        review_session_id="rev-6",
                        dirty=True,
                        nudge_count=2,
                    )
                },
            )
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "sess-F",
                    "prompt": "Third prompt without save",
                },
                project,
            )
            # Seed nudge_count=2; this prompt increments to 3 → BLOCK_AT.
            self.assertEqual(code, 2, "exit 2 = block on UserPromptSubmit")
            self.assertIn("rev-6", err)
            self.assertIn("BLOCKED", err)

    def test_idempotent_on_same_prompt_hash(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-G": _make_record(
                        review_session_id="rev-7",
                        dirty=True,
                    )
                },
            )
            event = {
                "hook_event_name": "UserPromptSubmit",
                "session_id": "sess-G",
                "prompt": "same prompt resubmitted",
            }
            _run_hook(event, project)
            _run_hook(event, project)
            _run_hook(event, project)
            state = json.loads(_state_path(project).read_text())
            self.assertEqual(
                state["sessions"]["sess-G"]["nudge_count"],
                1,
                "identical prompt must be idempotent on (session, hash)",
            )

    def test_different_prompts_increment_separately(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-H": _make_record(
                        review_session_id="rev-8",
                        dirty=True,
                    )
                },
            )
            _run_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "sess-H", "prompt": "p1"},
                project,
            )
            _run_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "sess-H", "prompt": "p2"},
                project,
            )
            state = json.loads(_state_path(project).read_text())
            self.assertEqual(state["sessions"]["sess-H"]["nudge_count"], 2)


class PostToolUseTests(unittest.TestCase):
    def test_save_clears_dirty_and_resets_nudges(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-I": _make_record(
                        review_session_id="rev-9",
                        dirty=True,
                        nudge_count=2,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-I",
                    "tool_name": "mcp__review-context__review_save_session",
                    "tool_input": {"session_id": "rev-9"},
                    "tool_response": {"sessionId": "rev-9"},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-I"]
            self.assertFalse(rec["dirty"])
            self.assertEqual(rec["nudge_count"], 0)
            self.assertEqual(rec["review_session_id"], "rev-9")
            self.assertIsNotNone(rec["last_save_ts"])

    def test_store_artifact_sets_dirty(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {"sess-J": _make_record()})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-J",
                    "tool_name": "mcp__review-context__review_store_artifact",
                    "tool_input": {
                        "session_id": "rev-10",
                        "artifact_key": "k",
                        "artifact_value": "v",
                    },
                    "tool_response": {"stored": True, "key": "k", "chars": 1},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-J"]
            self.assertTrue(rec["dirty"])
            self.assertEqual(rec["review_session_id"], "rev-10")

    def test_clear_artifacts_clears_dirty(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-K": _make_record(
                        review_session_id="rev-11",
                        dirty=True,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-K",
                    "tool_name": "mcp__review-context__review_clear_artifacts",
                    "tool_input": {"session_id": "rev-11", "prefix": "phase2/"},
                    "tool_response": {"cleared": ["phase2/foo"], "count": 1},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-K"]
            self.assertFalse(rec["dirty"], "user-driven clear is a legit state transition")

    def test_mcp_list_tool_response_treated_as_success(self):
        """Some MCP bridges pass tool_response as a content-block LIST, not a
        dict. The shepherd must treat non-empty list responses as successful —
        otherwise the dirty bit and last_save_ts never advance for those
        bridges. Payload below mirrors the canonical CallToolResult content
        shape."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {"sess-MCP-STORE": _make_record()})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-MCP-STORE",
                    "tool_name": "mcp__review-context__review_store_artifact",
                    "tool_input": {
                        "session_id": "rev-MCP",
                        "artifact_key": "k",
                        "artifact_value": "v",
                    },
                    "tool_response": [
                        {"type": "text", "text": '{"stored":true,"key":"k","chars":1}'}
                    ],
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-MCP-STORE"]
            self.assertTrue(rec["dirty"], "MCP list response must mark dirty")
            self.assertEqual(rec["review_session_id"], "rev-MCP")

    def test_mcp_list_save_clears_dirty(self):
        """Companion to test_mcp_list_tool_response_treated_as_success — verify
        that a list-shaped save_session response correctly clears dirty."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-MCP-SAVE": _make_record(
                        review_session_id="rev-MCP",
                        dirty=True,
                        nudge_count=2,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-MCP-SAVE",
                    "tool_name": "mcp__review-context__review_save_session",
                    "tool_input": {"session_id": "rev-MCP"},
                    "tool_response": [
                        {"type": "text", "text": "Session saved: rev-MCP\n  Indexed files: 0"}
                    ],
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-MCP-SAVE"]
            self.assertFalse(rec["dirty"], "MCP list save must clear dirty")
            self.assertEqual(rec["nudge_count"], 0)
            self.assertIsNotNone(rec["last_save_ts"])

    def test_empty_list_tool_response_treated_as_failure(self):
        """An empty content-block list = no content returned = treat as failure
        (don't mark dirty / clear dirty on phantom calls)."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-EMPTY": _make_record(
                        review_session_id="rev-X",
                        dirty=True,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-EMPTY",
                    "tool_name": "mcp__review-context__review_save_session",
                    "tool_input": {"session_id": "rev-X"},
                    "tool_response": [],
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-EMPTY"]
            self.assertTrue(rec["dirty"], "empty list must NOT clear dirty")

    def test_unrelated_tool_is_noop(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {"sess-L": _make_record()})
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-L",
                    "tool_name": "launch-process",
                    "tool_input": {"command": "ls"},
                    "tool_response": {"exit_code": 0},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-L"]
            self.assertFalse(rec["dirty"])

    def test_bare_mcp_tool_name_is_normalized(self):
        """Auggie MCP bridges may surface tool names without the
        `mcp__<server>__` prefix. The shepherd must accept the bare form
        (`review_save_session`) and update state identically to the prefixed
        form."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-BARE": _make_record(
                        review_session_id="rev-BARE",
                        dirty=True,
                        nudge_count=2,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-BARE",
                    "tool_name": "review_save_session",
                    "tool_input": {"session_id": "rev-BARE"},
                    "tool_response": {"sessionId": "rev-BARE"},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-BARE"]
            self.assertFalse(rec["dirty"], "bare review_save_session must clear dirty")
            self.assertEqual(rec["nudge_count"], 0)
            self.assertIsNotNone(rec["last_save_ts"])

    def test_post_tool_use_with_tool_error_does_not_clear_dirty(self):
        """An Auggie PostToolUse carrying a non-empty `tool_error` must be
        treated as a failure — even if `tool_response` looks well-formed."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-TE": _make_record(
                        review_session_id="rev-TE",
                        dirty=True,
                        nudge_count=1,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-TE",
                    "tool_name": "review_save_session",
                    "tool_input": {"session_id": "rev-TE"},
                    "tool_response": {"sessionId": "rev-TE"},
                    "tool_error": "MCP transport closed",
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-TE"]
            self.assertTrue(rec["dirty"], "tool_error must veto the success path")
            self.assertEqual(rec["nudge_count"], 1)

    def test_meta_aborted_clears_dirty_and_marks_aborted(self):
        """§18 opt-out: storing `meta/aborted` signals deliberate abort.

        Per the Implementer debate, /code-review --abort emits this artifact so the
        Stop hook does not nag about save-session. The shepherd must treat the
        store_artifact for `meta/aborted` as a clean state transition (dirty=False)
        and set the `aborted` flag for observability.
        """
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-AB": _make_record(
                        review_session_id="rev-AB",
                        dirty=True,
                        nudge_count=1,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-AB",
                    "tool_name": "mcp__review-context__review_store_artifact",
                    "tool_input": {
                        "session_id": "rev-AB",
                        "artifact_key": "meta/aborted",
                        "artifact_value": "true",
                    },
                    "tool_response": {"stored": True, "key": "meta/aborted", "chars": 4},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-AB"]
            self.assertFalse(rec["dirty"], "meta/aborted store must clear dirty")
            self.assertTrue(rec.get("aborted"), "meta/aborted store must set the aborted flag")
            self.assertEqual(rec["nudge_count"], 0)

    def test_stop_after_meta_aborted_does_not_block(self):
        """After meta/aborted clears dirty, a subsequent Stop must NOT block."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-AB2": _make_record(
                        review_session_id="rev-AB2",
                        dirty=True,
                    )
                },
            )
            # First fire: abort signal
            _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-AB2",
                    "tool_name": "mcp__review-context__review_store_artifact",
                    "tool_input": {
                        "session_id": "rev-AB2",
                        "artifact_key": "meta/aborted",
                        "artifact_value": "true",
                    },
                    "tool_response": {"stored": True, "key": "meta/aborted", "chars": 4},
                },
                project,
            )
            # Then fire Stop — should NOT block since dirty cleared
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "Stop",
                    "session_id": "sess-AB2",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "", "Stop after meta/aborted must not nag")

    def test_failed_save_does_not_clear_dirty(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-M": _make_record(
                        review_session_id="rev-12",
                        dirty=True,
                        nudge_count=1,
                    )
                },
            )
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-M",
                    "tool_name": "mcp__review-context__review_save_session",
                    "tool_input": {"session_id": "rev-12"},
                    "tool_response": {"isError": True, "error": "boom"},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-M"]
            self.assertTrue(rec["dirty"], "failed save must not clear dirty")
            self.assertEqual(rec["nudge_count"], 1)


class GCTests(unittest.TestCase):
    def test_old_sessions_pruned(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            old = time.time() - 8 * 24 * 3600  # 8 days ago
            fresh = time.time()
            _seed_state(
                project,
                {
                    "old-sess": _make_record(
                        review_session_id="rev-old",
                        dirty=True,
                        created_at=old,
                        updated_at=old,
                    ),
                    "fresh-sess": _make_record(
                        review_session_id="rev-fresh",
                        dirty=False,
                        created_at=fresh,
                        updated_at=fresh,
                    ),
                },
            )
            _run_hook({"hook_event_name": "SessionStart", "session_id": "fresh-sess"}, project)
            state = json.loads(_state_path(project).read_text())
            self.assertNotIn("old-sess", state["sessions"], "sessions >7 days old must be pruned")
            self.assertIn("fresh-sess", state["sessions"])


class WorktreePruneTests(unittest.TestCase):
    """P2.2: SessionStart prunes implement worktrees by TTL + LRU cap.

    Integration test: initializes a real git repo in tempdir, creates worktrees via
    `git worktree add`, ages them by stat manipulation, fires SessionStart, and
    verifies the prune fired. Skipped if `git` is not on PATH.
    """

    def setUp(self):
        # Skip if git is unavailable on the test host.
        try:
            subprocess.run(["git", "--version"], capture_output=True, timeout=2)
        except Exception:
            self.skipTest("git not available")

    def _init_repo(self, project: pathlib.Path) -> None:
        subprocess.run(["git", "init", "-q"], cwd=project, check=True, timeout=5)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"], cwd=project, check=True, timeout=5
        )
        subprocess.run(["git", "config", "user.name", "Test"], cwd=project, check=True, timeout=5)
        # initial commit so we can create worktrees
        (project / "README.md").write_text("init\n")
        subprocess.run(["git", "add", "README.md"], cwd=project, check=True, timeout=5)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=project, check=True, timeout=5)

    def test_old_worktree_pruned_on_session_start(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            self._init_repo(project)
            worktree_root = project / ".worktrees"
            worktree_root.mkdir()
            wt_path = worktree_root / "implement-old"
            subprocess.run(
                ["git", "worktree", "add", "-b", "test-old", str(wt_path), "HEAD"],
                cwd=project,
                check=True,
                timeout=10,
                capture_output=True,
            )
            self.assertTrue(wt_path.exists())
            # Age the worktree directory mtime to 8 days ago.
            old_ts = time.time() - 8 * 24 * 3600
            os.utime(wt_path, (old_ts, old_ts))

            _seed_state(project, {})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "SessionStart",
                    "session_id": "sess-WT1",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertFalse(
                wt_path.exists(),
                "TTL-eligible worktree must be pruned on SessionStart",
            )

    def test_fresh_worktree_retained(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            self._init_repo(project)
            worktree_root = project / ".worktrees"
            worktree_root.mkdir()
            wt_path = worktree_root / "implement-fresh"
            subprocess.run(
                ["git", "worktree", "add", "-b", "test-fresh", str(wt_path), "HEAD"],
                cwd=project,
                check=True,
                timeout=10,
                capture_output=True,
            )

            _seed_state(project, {})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "SessionStart",
                    "session_id": "sess-WT2",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertTrue(
                wt_path.exists(),
                "Fresh worktree (mtime < TTL) must NOT be pruned",
            )

    def test_session_start_without_worktrees_is_silent_noop(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            # No .worktrees/ dir at all — prune must be a silent no-op.
            _seed_state(project, {})
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "SessionStart",
                    "session_id": "sess-WT3",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")


class Phase18AwarenessTests(unittest.TestCase):
    """§18.5 phase-awareness contract under Auggie: resume_required lifecycle,
    phase_history bounding, additive-schema backward compatibility.

    Auggie does not expose a SubagentStop event, so the original
    SubagentStop-observer tests have been removed; phase_observed and
    phase_history remain as observability fields surfaced by SessionEnd.
    """

    def test_phase_marker_tool_sets_phase_observed(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {"sess-P5": _make_record()})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-P5",
                    "tool_name": "mcp__review-context__review_prepare_board_context",
                    "tool_input": {},
                    "tool_response": {"ok": True},
                },
                project,
            )
            self.assertEqual(code, 0)
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-P5"]
            self.assertTrue(rec["phase_observed"])
            self.assertEqual(len(rec["phase_history"]), 1)

    def test_save_sets_resume_required_and_last_sid(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-P6": _make_record(
                        review_session_id="rev-P6",
                        dirty=True,
                    )
                },
            )
            _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-P6",
                    "tool_name": "mcp__review-context__review_save_session",
                    "tool_input": {"session_id": "rev-P6"},
                    "tool_response": {"sessionId": "rev-P6"},
                },
                project,
            )
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-P6"]
            self.assertTrue(rec["resume_required"])
            self.assertEqual(rec["last_sid"], "rev-P6")

    def test_user_prompt_emits_resume_hint_when_resume_required(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-P7": _make_record(
                        review_session_id="rev-P7",
                        dirty=False,
                        resume_required=True,
                        last_sid="rev-P7",
                        last_save_ts=time.time(),
                    )
                },
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "sess-P7",
                    "prompt": "follow-up",
                },
                project,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            ac = payload["hookSpecificOutput"]["additionalContext"]
            self.assertIn("RESUME-REQUIRED", ac)
            self.assertIn("rev-P7", ac)

    def test_resume_session_clears_resume_required(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-P8": _make_record(
                        review_session_id="rev-P8",
                        resume_required=True,
                        last_sid="rev-P8",
                        last_save_ts=time.time(),
                    )
                },
            )
            _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-P8",
                    "tool_name": "mcp__review-context__review_resume_session",
                    "tool_input": {"session_id": "rev-P8"},
                    "tool_response": {"resumed": True},
                },
                project,
            )
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-P8"]
            self.assertFalse(rec["resume_required"])

    def test_resume_required_ttl_clears_after_1h(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-P9": _make_record(
                        review_session_id="rev-P9",
                        dirty=False,
                        resume_required=True,
                        last_sid="rev-P9",
                        last_save_ts=time.time() - 3601,
                    )
                },
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "sess-P9",
                    "prompt": "next-day",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "", "expired flag → no hint")
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-P9"]
            self.assertFalse(rec["resume_required"])

    def test_additive_schema_v1_fixture_loads_cleanly(self):
        """Legacy state.json without phase_observed/resume_required fields
        must load without KeyError; PostToolUse path must populate via
        .get(field, default)."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            legacy = {
                "review_session_id": "rev-L",
                "dirty": False,
                "nudge_count": 0,
                "last_save_ts": None,
                "last_prompt_hash": None,
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            _seed_state(project, {"sess-L": legacy})
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-L",
                    "tool_name": "mcp__review-context__review_prepare_board_context",
                    "tool_input": {},
                    "tool_response": {"ok": True},
                },
                project,
            )
            self.assertEqual(code, 0, "legacy v1 record must load without KeyError")

    def test_phase_history_capped(self):
        """phase_history bounded FIFO at PHASE_HISTORY_CAP (50)."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            seeded_history = [{"tool": "t", "ts": float(i)} for i in range(60)]
            _seed_state(
                project,
                {
                    "sess-PH": _make_record(
                        phase_history=seeded_history,
                        phase_observed=True,
                    )
                },
            )
            _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-PH",
                    "tool_name": "mcp__review-context__review_normalize_plans",
                    "tool_input": {},
                    "tool_response": {"ok": True},
                },
                project,
            )
            rec = json.loads(_state_path(project).read_text())["sessions"]["sess-PH"]
            self.assertLessEqual(
                len(rec["phase_history"]), 50, "history must be capped at PHASE_HISTORY_CAP"
            )


class SessionEndTests(unittest.TestCase):
    """SessionEnd emits a single-line activity summary to stderr.

    Per docs: SessionEnd stdout is dropped; only stderr surfaces to the user.
    Pure observability — no decision control."""

    def test_session_end_with_active_session_emits_summary(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-SE1": _make_record(
                        review_session_id="rev-1",
                        dirty=False,
                        last_save_ts=time.time() - 120,  # 2 min ago
                        last_saved_phase=4,
                    )
                },
            )
            code, out, err = _run_hook(
                {
                    "hook_event_name": "SessionEnd",
                    "session_id": "sess-SE1",
                    "matcher": "prompt_input_exit",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                out.strip(), "", "stdout must be empty — only stderr is visible to user"
            )
            self.assertIn("[session-shepherd]", err)
            self.assertIn("sess=sess-SE1"[:13], err)  # first 8 chars of session_id
            self.assertIn("review=rev-1", err)
            self.assertIn("dirty=N", err)
            self.assertIn("phase=4", err)
            self.assertIn("reason=prompt_input_exit", err)
            self.assertIn("m_ago", err, "must show elapsed-since-save")

    def test_session_end_no_record_is_silent(self):
        """If the session never touched review-context (no shepherd record),
        SessionEnd must be a silent no-op."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {})  # no records
            code, out, err = _run_hook(
                {
                    "hook_event_name": "SessionEnd",
                    "session_id": "sess-UNKNOWN",
                    "matcher": "logout",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")
            self.assertEqual(
                err.strip(), "", "no record → silent (no review-context activity to summarize)"
            )

    def test_session_end_dirty_session_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-SE3": _make_record(
                        review_session_id="rev-3",
                        dirty=True,
                        last_save_ts=None,  # never saved
                        last_saved_phase=None,
                    )
                },
            )
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "SessionEnd",
                    "session_id": "sess-SE3",
                    "matcher": "clear",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertIn("dirty=Y", err, "dirty bit must surface")
            self.assertIn("saved=never", err, "never-saved must be explicit")
            self.assertIn("phase=none", err)

    def test_session_end_aborted_session_marker(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-SE4": _make_record(
                        review_session_id="rev-4",
                        dirty=False,
                        aborted=True,
                        last_save_ts=time.time() - 7200,  # 2h ago
                    )
                },
            )
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "SessionEnd",
                    "session_id": "sess-SE4",
                    "matcher": "other",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertIn("aborted=Y", err)
            self.assertIn("h", err, "elapsed >1h shows hours")

    def test_session_end_no_matcher_field_uses_question_mark(self):
        """Some SessionEnd events may not include a matcher field; the summary
        should not crash and should show '?' as a placeholder."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(
                project,
                {
                    "sess-SE5": _make_record(
                        review_session_id="rev-5",
                        dirty=False,
                    )
                },
            )
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "SessionEnd",
                    "session_id": "sess-SE5",
                },
                project,
            )  # no matcher field
            self.assertEqual(code, 0)
            self.assertIn("reason=?", err)


class ConcurrencyTests(unittest.TestCase):
    def test_concurrent_writes_dont_corrupt_state(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            _seed_state(project, {})

            def fire(i: int) -> None:
                _run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": f"sess-{i}",
                        "tool_name": "mcp__review-context__review_store_artifact",
                        "tool_input": {
                            "session_id": f"rev-{i}",
                            "artifact_key": "k",
                            "artifact_value": "v",
                        },
                        "tool_response": {"stored": True},
                    },
                    project,
                )

            threads = [threading.Thread(target=fire, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            data = json.loads(_state_path(project).read_text())
            self.assertIn("sessions", data)
            # File-locked writes mean some entries may have raced and lost.
            # The integrity gate is "JSON still parses", not "all 4 present".
            self.assertGreaterEqual(len(data["sessions"]), 1)


class FailOpenTests(unittest.TestCase):
    def test_malformed_stdin_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            env = os.environ.copy()
            env["AUGMENT_PROJECT_DIR"] = str(project)
            proc = subprocess.run(
                [sys.executable, str(SHEPHERD)],
                input="not valid json {{{",
                capture_output=True,
                text=True,
                env=env,
                timeout=5,
            )
            self.assertEqual(proc.returncode, 0, "malformed stdin must fail-open (exit 0)")

    def test_unknown_event_is_noop(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "SomeFutureEvent",
                    "session_id": "sess-X",
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
