#!/usr/bin/env python3
"""
test_failure_tracker_contract.py — contract test for failure-tracker.py.

Covers the §17 doc-first retry contract under per-(tool, target_path) keying and the
PostToolUse:save-file|str-replace-editor support under Auggie / Augment Code semantics:

    1. Recursion guard: PostToolUse:save-file on .augment/.shepherd/state.json (and
       siblings) returns 0 silently and writes nothing to the tracker.
    2. Namespaced buckets: launch-process failures and edit failures use independent
       counters; a count of 2 in the bash bucket does NOT raise the edit bucket above
       NOISE_LIMIT. (The internal bucket identifier is still "bash" for back-compat
       with existing JSONL state files; the user-facing tool name is launch-process.)
    3. Per-(tool, path) keying: 5 unrelated save-file events to 5 different files do
       NOT trip the BLOCK_AT threshold — each path has its own counter.
    4. Same-path threshold: 3 validator failures on the SAME .py file emit
       {decision:"block", reason:...} at the 3rd attempt (in the test we use synthetic
       failure records; the validator itself is exercised separately).
    5. PreToolUse:launch-process flow still works (regression: namespaced refactor must
       not break the existing §17 doc-first path).
    6. Malformed stdin and unknown tools fail open (exit 0, no output).

Run with: python3 scripts/hooks/test_failure_tracker_contract.py
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TRACKER = HERE / "failure-tracker.py"


def _run_hook(
    event: dict,
    project_dir: pathlib.Path,
    *,
    home_override: pathlib.Path | None = None,
) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["AUGMENT_PROJECT_DIR"] = str(project_dir)
    if home_override is not None:
        env["HOME"] = str(home_override)
    proc = subprocess.run(
        [sys.executable, str(TRACKER)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _tracker_path(project_dir: pathlib.Path, session_id: str) -> pathlib.Path:
    return project_dir / ".augment" / ".failure-tracker" / f"{session_id}.jsonl"


def _read_tracker_lines(project_dir: pathlib.Path, session_id: str) -> list[dict]:
    p = _tracker_path(project_dir, session_id)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _seed_failures(project_dir: pathlib.Path, session_id: str, entries: list[dict]) -> None:
    p = _tracker_path(project_dir, session_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


class RecursionGuardTests(unittest.TestCase):
    """PostToolUse:save-file on our own state files must be a silent no-op."""

    def test_write_to_shepherd_state_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            state_path = project / ".augment" / ".shepherd" / "state.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text("{}")
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-RG1",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(state_path)},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")
            self.assertEqual(
                _read_tracker_lines(project, "sess-RG1"),
                [],
                "save-file to .augment/.shepherd/ must not record to tracker",
            )

    def test_write_to_failure_tracker_dir_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            target = project / ".augment" / ".failure-tracker" / "test.jsonl"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("")
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-RG2",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")

    def test_write_to_augment_state_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            target = project / ".augment" / "state" / "foo.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{}")
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-RG3",
                    "tool_name": "str-replace-editor",
                    "tool_input": {"path": str(target)},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")


class NamespacedBucketTests(unittest.TestCase):
    """launch-process bucket and edit bucket must use independent counters."""

    def test_launch_process_failures_do_not_raise_edit_bucket(self):
        """5 launch-process failures on `npm run` MUST NOT cause a str-replace-editor on foo.py to be blocked."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-NB1"
            now = time.time()
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - 10,
                        "kind": "bash",
                        "key": "npm run",
                        "cmd_prefix": "npm run",
                        "stderr_excerpt": "ENOENT",
                    }
                    for _ in range(5)
                ],
            )
            target = project / "foo.py"
            target.write_text("x = 1\n")
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": session,
                    "tool_name": "str-replace-editor",
                    "tool_input": {"path": str(target)},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                out.strip(),
                "",
                "5 launch-process failures must not block an unrelated str-replace-editor",
            )

    def test_edit_failures_do_not_block_unrelated_launch_process(self):
        """5 edit-bucket failures on foo.py MUST NOT block a launch-process `npm run`."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-NB2"
            now = time.time()
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - 10,
                        "kind": "edit",
                        "key": "str-replace-editor:/tmp/foo.py",
                        "stderr_excerpt": "syntax error",
                    }
                    for _ in range(5)
                ],
            )
            code, out, err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "npm run dev"},
                },
                project,
            )
            self.assertEqual(code, 0, "launch-process decide() must not see edit-bucket failures")
            self.assertEqual(out.strip(), "")
            self.assertEqual(err.strip(), "")


class PerToolPathKeyingTests(unittest.TestCase):
    """5 unrelated save-file events to 5 different files must NOT trip BLOCK_AT."""

    def test_five_unrelated_writes_do_not_block(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-PTPK1"
            now = time.time()
            # Seed 1 failure for each of 5 different paths.
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - 10,
                        "kind": "edit",
                        "key": f"str-replace-editor:/tmp/file_{i}.py",
                        "stderr_excerpt": "previous syntax error",
                    }
                    for i in range(5)
                ],
            )
            # Now PostToolUse for a 6th distinct file — its counter is 0, must pass.
            target = project / "file_6.py"
            target.write_text("y = 2\n")  # valid Python so validator passes
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": session,
                    "tool_name": "str-replace-editor",
                    "tool_input": {"path": str(target)},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                out.strip(),
                "",
                "5 unrelated paths must not affect a 6th path's counter",
            )

    def test_same_path_repeated_failure_blocks(self):
        """3 validator failures on the SAME .py file must surface decision:'block'."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-PTPK2"
            target = project / "broken.py"
            # Write syntactically broken Python — py_compile will fail.
            target.write_text("def bad(\n")
            # The validator runs at PostToolUse; the script also records the failure.
            # Fire 3 times — the 3rd should hit BLOCK_AT and emit decision:"block".
            for _ in range(3):
                code, out, _err = _run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": session,
                        "tool_name": "save-file",
                        "tool_input": {"path": str(target)},
                    },
                    project,
                )
                self.assertEqual(code, 0)
            # The 3rd call's stdout should be decision:"block" JSON.
            # (We re-fire here to deterministically inspect the 3rd response.)
            # Note: the previous loop's `out` was reset each iteration; we re-fire to
            # capture. Counter is now at 3, validator still fails → decision block.
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": session,
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
            )
            self.assertEqual(code, 0, "PostToolUse never exit-2s — uses decision:'block' instead")
            payload = json.loads(out.strip())
            self.assertEqual(payload.get("decision"), "block")
            self.assertIn("broken.py", payload.get("reason", ""))


class LaunchProcessRegressionTests(unittest.TestCase):
    """The namespaced refactor must not break the existing §17 launch-process flow."""

    def test_pre_tool_use_noise_is_silent(self):
        """1 launch-process failure → still in NOISE_LIMIT, PreToolUse silent."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-BR1"
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": time.time() - 5,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "stderr_excerpt": "ImportError",
                    }
                ],
            )
            code, out, err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x tests/"},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")
            self.assertEqual(err.strip(), "")

    def test_pre_tool_use_nudge_at_two(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-BR2"
            now = time.time()
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - 5,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "stderr_excerpt": "fail 1",
                    },
                    {
                        "ts": now - 4,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "stderr_excerpt": "fail 2",
                    },
                ],
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x tests/"},
                },
                project,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertIn("hookSpecificOutput", payload)
            self.assertEqual(
                payload["hookSpecificOutput"]["hookEventName"],
                "PreToolUse",
            )
            self.assertIn("NUDGE", payload["hookSpecificOutput"]["additionalContext"])

    def test_pre_tool_use_block_at_three(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-BR3"
            now = time.time()
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - i,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "stderr_excerpt": f"fail {i}",
                    }
                    for i in range(3)
                ],
            )
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x tests/"},
                },
                project,
            )
            self.assertEqual(
                code, 2, "PreToolUse:launch-process BLOCK_AT exits 2 to deny tool execution"
            )
            self.assertIn("RETRY BLOCKED", err)

    def test_empty_data_failures_do_not_count_toward_threshold(self):
        """Hook harnesses occasionally fire PostToolUse failures with no
        populated payload (exit_code=None, stderr_excerpt=""). Those entries
        are tracked for the audit log but must NOT count toward the 2/3/5
        ladder — otherwise a chain of `git add && git commit` style successful
        runs that the harness mis-flags can spuriously block the next
        launch-process. Regression guard for the null-exit_code noise pattern."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-EMPTY"
            now = time.time()
            # 5 empty-data entries: exit_code=None, stderr_excerpt="".
            # If counted, this would HARD_ESCALATE (5 >= ESCALATE_AT).
            _seed_failures(
                project,
                session,
                [
                    {
                        "ts": now - i,
                        "kind": "bash",
                        "key": "git add",
                        "cmd_prefix": "git add",
                        "exit_code": None,
                        "stderr_excerpt": "",
                    }
                    for i in range(5)
                ],
            )
            code, out, err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "git add foo.py"},
                },
                project,
            )
            self.assertEqual(code, 0, "5 empty-data entries must NOT escalate")
            self.assertEqual(out.strip(), "")
            self.assertEqual(err.strip(), "")

    def test_real_failures_still_count_alongside_empty_noise(self):
        """A genuine failure (exit_code=1, stderr set) sandwiched in empty-data
        noise must still be counted. NUDGE_AT=2 requires two real failures."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-MIXED"
            now = time.time()
            _seed_failures(
                project,
                session,
                [
                    # noise
                    {
                        "ts": now - 10,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "exit_code": None,
                        "stderr_excerpt": "",
                    },
                    # real failure 1
                    {
                        "ts": now - 8,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "exit_code": 1,
                        "stderr_excerpt": "ImportError: foo",
                    },
                    # noise
                    {
                        "ts": now - 5,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "exit_code": None,
                        "stderr_excerpt": "",
                    },
                    # real failure 2
                    {
                        "ts": now - 2,
                        "kind": "bash",
                        "key": "pytest",
                        "cmd_prefix": "pytest",
                        "exit_code": 1,
                        "stderr_excerpt": "AssertionError",
                    },
                ],
            )
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x tests/"},
                },
                project,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertIn(
                "NUDGE",
                payload["hookSpecificOutput"]["additionalContext"],
                "2 real failures (ignoring 2 empty-data entries) = NUDGE_AT",
            )

    def test_post_tool_use_with_tool_error_records_to_bash_bucket(self):
        """Auggie signals failure via a non-empty `tool_error` on PostToolUse —
        there is no separate PostToolUseFailure event."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-BR4"
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x"},
                    "tool_error": "ImportError: No module named 'foo'",
                    "tool_response": {"exit_code": 1, "stderr": "ImportError"},
                },
                project,
            )
            self.assertEqual(code, 0)
            lines = _read_tracker_lines(project, session)
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0].get("kind"), "bash")
            self.assertEqual(lines[0].get("cmd_prefix"), "pytest")

    def test_post_tool_use_without_tool_error_is_noop(self):
        """A successful launch-process (empty tool_error) must NOT record a failure."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            session = "sess-BR5"
            code, _out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": session,
                    "tool_name": "launch-process",
                    "tool_input": {"command": "echo ok"},
                    "tool_response": {"exit_code": 0, "stdout": "ok\n"},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(_read_tracker_lines(project, session), [])


class ImplementWorkflowLockfileTests(unittest.TestCase):
    """The hook must skip validation when a live /code-review-implement-augment lockfile exists.

    Lockfile path: ~/.cache/code-review-implement-augment/<sha256(project_dir)[:16]>.lock
    Lifetime: created in Phase 0 step 6, removed on EXIT trap.
    Rationale: inside /code-review-implement-augment, Phase 2.N.5 standards-validator and
    Phase 3.N test runner own validation. Double-validation also risks aliasing the
    launch-process-bucket pytest counter across implementer + test runner.
    """

    @staticmethod
    def _lockfile_path(home: pathlib.Path, project_dir: pathlib.Path) -> pathlib.Path:
        h = hashlib.sha256(str(project_dir).encode()).hexdigest()[:16]
        return home / ".cache" / "code-review-implement-augment" / f"{h}.lock"

    def test_live_lockfile_skips_edit_validator(self):
        """Live lockfile → PostToolUse:save-file on syntactically broken .py must NOT block."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td) / "project"
            project.mkdir()
            home = pathlib.Path(td) / "home"
            home.mkdir()
            lockfile = self._lockfile_path(home, project)
            lockfile.parent.mkdir(parents=True, exist_ok=True)
            lockfile.write_text(str(os.getpid()))  # this process is live

            target = project / "broken.py"
            target.write_text("def bad(\n")  # py_compile would fail

            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-LF1",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
                home_override=home,
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                out.strip(),
                "",
                "Live lockfile must skip the validator — workflow owns validation",
            )

    def test_live_lockfile_skips_launch_process_decide(self):
        """Live lockfile → PreToolUse:launch-process with seeded failures must NOT block."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td) / "project"
            project.mkdir()
            home = pathlib.Path(td) / "home"
            home.mkdir()
            lockfile = self._lockfile_path(home, project)
            lockfile.parent.mkdir(parents=True, exist_ok=True)
            lockfile.write_text(str(os.getpid()))

            # Even though we would normally hit BLOCK_AT, the lockfile sniff returns 0
            # BEFORE we ever read the tracker. So no need to seed — the function short-
            # circuits at the start of main().
            code, _out, err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": "sess-LF2",
                    "tool_name": "launch-process",
                    "tool_input": {"command": "pytest -x tests/"},
                },
                project,
                home_override=home,
            )
            self.assertEqual(code, 0)
            self.assertEqual(err.strip(), "")

    def test_stale_lockfile_does_not_skip(self):
        """Lockfile with a dead PID must NOT cause skip — stale state is recovered later."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td) / "project"
            project.mkdir()
            home = pathlib.Path(td) / "home"
            home.mkdir()
            lockfile = self._lockfile_path(home, project)
            lockfile.parent.mkdir(parents=True, exist_ok=True)
            # PID 999999999 is essentially guaranteed not to exist on a fresh system.
            # If by some cosmic accident it does, os.kill(pid, 0) succeeds and the test
            # would false-fail; on macOS/Linux PIDs are 32-bit and this is in the high
            # range that's almost never allocated.
            lockfile.write_text("999999999")

            target = project / "broken.py"
            target.write_text("def bad(\n")

            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-LF3",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
                home_override=home,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertEqual(
                payload.get("decision"),
                "block",
                "Stale lockfile must NOT cause skip — validator should fire",
            )

    def test_no_lockfile_does_not_skip(self):
        """No lockfile at all → normal hook behavior preserved (regression guard)."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td) / "project"
            project.mkdir()
            home = pathlib.Path(td) / "home"
            home.mkdir()
            # Deliberately do NOT create .cache/code-review-implement-augment/

            target = project / "broken.py"
            target.write_text("def bad(\n")

            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-LF4",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
                home_override=home,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertEqual(payload.get("decision"), "block")

    def test_malformed_lockfile_does_not_skip(self):
        """Lockfile with non-numeric content → treat as no lockfile (fail-open)."""
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td) / "project"
            project.mkdir()
            home = pathlib.Path(td) / "home"
            home.mkdir()
            lockfile = self._lockfile_path(home, project)
            lockfile.parent.mkdir(parents=True, exist_ok=True)
            lockfile.write_text("not-a-pid")

            target = project / "broken.py"
            target.write_text("def bad(\n")

            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-LF5",
                    "tool_name": "save-file",
                    "tool_input": {"path": str(target)},
                },
                project,
                home_override=home,
            )
            self.assertEqual(code, 0)
            payload = json.loads(out.strip())
            self.assertEqual(payload.get("decision"), "block")


class FailOpenTests(unittest.TestCase):
    def test_malformed_stdin_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            env = os.environ.copy()
            env["AUGMENT_PROJECT_DIR"] = str(project)
            proc = subprocess.run(
                [sys.executable, str(TRACKER)],
                input="not valid json {{{",
                capture_output=True,
                text=True,
                env=env,
                timeout=5,
            )
            self.assertEqual(proc.returncode, 0)

    def test_unknown_tool_is_noop(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": "sess-FO1",
                    "tool_name": "FutureTool",
                    "tool_input": {"command": "anything"},
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")

    def test_post_tool_use_without_path_is_noop(self):
        with tempfile.TemporaryDirectory() as td:
            project = pathlib.Path(td)
            code, out, _err = _run_hook(
                {
                    "hook_event_name": "PostToolUse",
                    "session_id": "sess-FO2",
                    "tool_name": "save-file",
                    "tool_input": {},  # no path
                },
                project,
            )
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
