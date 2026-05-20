# /code-review-implement Test Fixture

Synthetic small Python project + pre-populated review-context session for end-to-end testing of the three `/code-review-implement` variants (Claude / Hybrid / Local).

## Setup (creates the fixture from scratch)

```bash
mkdir -p /tmp/cri_test_fixture/tests
cd /tmp/cri_test_fixture
git init -q && git config user.email "test@test.local" && git config user.name "Test"

cat > requirements.txt <<'EOF'
mutagen
xxhash
EOF

cat > pyproject.toml <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
EOF

cat > app.py <<'EOF'
def add(a, b):
    """Add two numbers."""
    return a + b

def main():
    print(add(1, 2))

if __name__ == "__main__":
    main()
EOF

cat > tests/test_app.py <<'EOF'
from app import add

def test_add_positive():
    assert add(2, 3) == 5

def test_add_negative():
    assert add(-1, -1) == -2
EOF

git add -A && git commit -q -m "initial: synthetic fixture"
```

Verify pytest works:

```bash
cd /tmp/cri_test_fixture && pytest -x 2>&1 | tail -3
```

Expected: `2 passed`.

## Pre-populating the synthesis session

Have Claude (in any session) call these MCP tools to seed the synthetic synthesis:

```
mcp__review-context__review_index_directory(directory="/tmp/cri_test_fixture")
mcp__review-context__review_save_session(session_id="test-fixture-synthesis-2026-05-01")
mcp__review-context__review_store_artifact(
  session_id="test-fixture-synthesis-2026-05-01",
  artifact_key="phase4/synthesis",
  artifact_value="<the synthesis markdown below>"
)
mcp__review-context__review_save_session(session_id="test-fixture-synthesis-2026-05-01")
```

The double `review_save_session` ensures the artifact persists with the session (requires the artifact-persistence fix in `review-context-mcp` commit `41c3970`, which needs Claude Code to be restarted to take effect).

### Synthesis content

Store this markdown as the value of the `phase4/synthesis` artifact:

```markdown
### 1. Executive Summary
**straightforward implementation**. Synthetic test fixture for /code-review-implement smoke testing. Two changes: add a multiply() function and corresponding tests.

### 2. Consensus Findings
- A multiply() function would be useful

### 4. Implementation Roadmap
| Step | File(s) | Change Description | Advocated By | Risk Level |
|------|---------|-------------------|--------------|------------|
| 1 | app.py | Add multiply() function returning a*b | claude | low |
| 2 | tests/test_app.py | Add test_multiply test cases | claude | low |

### 5. Code Changes Required
- File: app.py — Modify — Add a multiply(a, b) function that returns a * b
- File: tests/test_app.py — Modify — Add test_multiply_positive and test_multiply_zero test cases

### 6. Testing Requirements
- Unit Tests: test_multiply_positive(), test_multiply_zero()
- Integration Tests: none
- Manual Verification: pytest -x passes
- Regression Concerns: existing add tests must still pass

### 9. Open Questions
No blocking questions — ready to implement.
```

## Reset between variant runs

```bash
cd /tmp/cri_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-implement/test-fixture-synthesis-2026-05-01 2>/dev/null || true
```

## Expected outcome (any of the 3 variants)

- 2 commits land on a `code-review-implement/test-fixture-synthesis-2026-05-01` branch
- `multiply()` function added to `app.py`
- 2 new tests added to `tests/test_app.py`
- `pytest -x` returns `4 passed` (2 add + 2 multiply)
- The implementer session_id `implement-test-fixture-synthesis-2026-05-01` is resumable
- `mcp__review-context__review_read_artifact` for `phase1/verified_plan`, `phase2/unit_1_diff`, `phase4/unit_1_commit_sha` returns non-null content matching the run

## Variant-specific verification

**`/code-review-implement` (Claude)**: model_used="claude-via-agent" in phase2 artifacts. Phase 2 should be fast (~5-15s per unit) since Claude has direct Edit/Write tool access.

**`/code-review-implement-hybrid` (Ollama + Claude fallback)**: model_used="qwen3.6:35b-a3b-coding-bf16" in phase2 artifacts (or "claude (fallback)" if Ollama failed). Phase 2 will be slower (~30-90s per unit) due to Ollama generation time.

**`/code-review-implement-local` (Ollama, all-local)**: same as hybrid except the Claude fallback path requires explicit `y/n` confirmation. Failure injection (e.g., `--test-cmd "pytest --bogus-flag"` to force test failure) should exercise the all-local-guarantee gate.

## Failure injection cheatsheet

To exercise the per-unit failure gate without breaking real tests:

```bash
# Force Phase 2 timeout on Ollama (hybrid/local):
# Edit ~/.claude/commands/code-review-implement-hybrid.md temporarily,
# replace `run_local_agent.sh "$DIR/unit_<N>.txt" "$DIR/unit_<N>.out" implementer 600`
# with a timeout=5. Re-run, observe gate. Revert when done.

# Force Phase 3 test failure:
# Pass --test-cmd "false" to make every test run return exit 1.
```

## Why a fixture exists

The three implementer commands operate on real workspaces and make real commits. The fixture isolates testing so the safety properties (lockfile, branch hygiene, rollback) can be exercised without polluting any actual project. Reuse the fixture across iterations of the implementer commands.
