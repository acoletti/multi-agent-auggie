# /code-review-implement Family Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build three new slash commands (`/code-review-implement`, `/code-review-implement-hybrid`, `/code-review-implement-local`) that take a `session_id` from a prior `/code-review-*` run and apply the synthesis recommendations to code, with per-unit verification, testing, and commits.

**Architecture:** 5-phase harness mirroring `/code-review`: Phase 0 pre-flight → Phase 1 verification (Claude+MCP) → per-unit loop (Phase 2 implement / Phase 3 test / Phase 4 commit) → final summary. Per-variant difference is only Phase 2.N model dispatch (Claude / Ollama+Claude-fallback / Ollama+gate).

**Tech Stack:** Claude Code (orchestrator), Bash 4+ on macOS, Ollama with `qwen3.6:27b-coding-nvfp4` (local/hybrid variants), review-context-mcp (artifact persistence), Augment via `mcp__codebase-retrieval__codebase-retrieval` (Phase 1 verification), pytest/jest/cargo/go (test runners auto-detected).

**Reference:** `docs/superpowers/specs/2026-05-01-code-review-implement-design.md`

---

## Stage 1 — Shared Infrastructure (additive, zero risk to existing commands)

This stage adds new scripts and prompt templates without touching any existing orchestrator markdown.

### Task 1.1: Pre-flight inventory

**Files:** None — verification only.

- [ ] **Step 1: Verify ollama, MCP, and existing /code-review commands are intact**

```bash
command -v ollama && ollama --version
grep -A 2 '"review-context"' ~/.claude/settings.json | head -5
ls ~/.claude/commands/code-review*.md
ls ~/.claude/code-review/prompts/
ls ~/.claude/scripts/
```

Expected: ollama present; review-context MCP registered; 3 existing review commands; 2 existing prompt files (phase1-retrieval-agent.md, phase-broker.md); 3 existing scripts (run_local_agent.sh, setup_studio.sh, condense_excerpts.sh).

- [ ] **Step 2: Verify the design spec is committed**

```bash
ls "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/2026-05-01-code-review-implement-design.md"
```

Expected: file exists.

- [ ] **Step 3: Verify both source repos exist and are clean**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent" && git status --short
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" && git status --short
```

Expected: both clean (only `?? .claude/` workspace settings is OK).

---

### Task 1.2: Write apply_edit_blocks.sh (TDD-style)

**Files:**
- Create: `~/.claude/scripts/apply_edit_blocks.sh`
- Create: `multi_agent_local_studio/scripts/apply_edit_blocks.sh` (mirror)
- Test: `/tmp/test_apply_edit_blocks.sh` (throwaway harness)

This script parses Ollama's `<<EDIT>>...<<OLD>>...<<NEW>>...<<END>>` output into JSON pairs that the orchestrator iterates and applies via the Edit tool. Pure parsing, no file modification.

- [ ] **Step 1: Write the failing test harness**

Create `/tmp/test_apply_edit_blocks.sh`:

```bash
#!/usr/bin/env bash
# Test harness for apply_edit_blocks.sh.
# Each case pipes a model-output sample to the script, asserts JSON output and exit code.
set -e

SCRIPT="/Users/amoscoletti/.claude/scripts/apply_edit_blocks.sh"
TMP=$(mktemp -d); trap "rm -rf $TMP" EXIT

echo "=== Case 1: single edit block ==="
INPUT='Some preamble.
<<EDIT>>
<<OLD>>
def foo():
    return 1
<<NEW>>
def foo():
    return 2
<<END>>
Trailing text.'
OUT=$(echo "$INPUT" | "$SCRIPT")
EC=$?
[[ $EC -eq 0 ]] || { echo "FAIL: exit=$EC"; exit 1; }
echo "$OUT" | jq -e 'length == 1' >/dev/null || { echo "FAIL: expected 1 block"; exit 1; }
echo "$OUT" | jq -e '.[0].old == "def foo():\n    return 1"' >/dev/null || { echo "FAIL: old mismatch"; exit 1; }
echo "$OUT" | jq -e '.[0].new == "def foo():\n    return 2"' >/dev/null || { echo "FAIL: new mismatch"; exit 1; }
echo PASS

echo "=== Case 2: two edit blocks in order ==="
INPUT='<<EDIT>>
<<OLD>>
A
<<NEW>>
A2
<<END>>
<<EDIT>>
<<OLD>>
B
<<NEW>>
B2
<<END>>'
OUT=$(echo "$INPUT" | "$SCRIPT")
echo "$OUT" | jq -e 'length == 2 and .[0].old == "A" and .[1].old == "B"' >/dev/null || { echo "FAIL"; exit 1; }
echo PASS

echo "=== Case 3: malformed (missing <<END>>) returns exit 1 ==="
INPUT='<<EDIT>>
<<OLD>>
A
<<NEW>>
A2'
echo "$INPUT" | "$SCRIPT" >/dev/null 2>&1
EC=$?
[[ $EC -eq 1 ]] || { echo "FAIL: expected exit 1, got $EC"; exit 1; }
echo PASS

echo "=== Case 4: empty input returns exit 0 with empty array ==="
OUT=$(echo "" | "$SCRIPT")
EC=$?
[[ $EC -eq 0 ]] || { echo "FAIL: exit=$EC"; exit 1; }
echo "$OUT" | jq -e 'length == 0' >/dev/null || { echo "FAIL: expected empty array"; exit 1; }
echo PASS

echo "=== ALL TESTS PASSED ==="
```

- [ ] **Step 2: Run tests — expect failures because the script doesn't exist**

```bash
chmod +x /tmp/test_apply_edit_blocks.sh
/tmp/test_apply_edit_blocks.sh
```

Expected: error like `No such file or directory: ~/.claude/scripts/apply_edit_blocks.sh`.

- [ ] **Step 3: Implement apply_edit_blocks.sh**

Create `~/.claude/scripts/apply_edit_blocks.sh`:

```bash
#!/usr/bin/env bash
# Parse <<EDIT>>...<<OLD>>...<<NEW>>...<<END>> blocks from stdin.
# Output: JSON array of {old, new} pairs to stdout.
# Exit:   0 = parsed successfully (zero or more blocks)
#         1 = malformed input (incomplete block detected)
#
# Used by /code-review-implement-{hybrid,local} to convert Ollama implementer
# output into structured edit pairs the orchestrator applies via Edit tool.

set -uo pipefail

input=$(cat)

# Use Python for the parsing — bash regex with multiline content is fragile.
python3 - <<'PYTHON_EOF' "$input"
import json
import re
import sys

text = sys.argv[1] if len(sys.argv) > 1 else ""

# Match each <<EDIT>>...<<OLD>>...<<NEW>>...<<END>> block.
# DOTALL so . matches newlines. Non-greedy on each section.
pattern = re.compile(
    r'<<EDIT>>\s*\n'
    r'<<OLD>>\s*\n(.*?)\n'
    r'<<NEW>>\s*\n(.*?)\n'
    r'<<END>>',
    re.DOTALL,
)

# Detect malformed: <<EDIT>> markers that don't reach <<END>>.
edit_starts = text.count('<<EDIT>>')
edit_ends = text.count('<<END>>')
if edit_starts != edit_ends:
    print(f"apply_edit_blocks: malformed input — {edit_starts} <<EDIT>> markers, {edit_ends} <<END>> markers", file=sys.stderr)
    sys.exit(1)

blocks = []
for match in pattern.finditer(text):
    old, new = match.group(1), match.group(2)
    blocks.append({"old": old, "new": new})

# If we found <<EDIT>> markers but couldn't parse them, that's malformed too.
if edit_starts > 0 and len(blocks) != edit_starts:
    print(f"apply_edit_blocks: malformed input — {edit_starts} <<EDIT>> markers but only {len(blocks)} parsed", file=sys.stderr)
    sys.exit(1)

print(json.dumps(blocks))
sys.exit(0)
PYTHON_EOF
```

- [ ] **Step 4: Make executable and re-run tests**

```bash
chmod +x ~/.claude/scripts/apply_edit_blocks.sh
/tmp/test_apply_edit_blocks.sh
```

Expected: all 4 cases PASS, final line `=== ALL TESTS PASSED ===`.

- [ ] **Step 5: Mirror the script to the studio repo source**

```bash
cp ~/.claude/scripts/apply_edit_blocks.sh "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/apply_edit_blocks.sh"
chmod +x "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/apply_edit_blocks.sh"
```

- [ ] **Step 6: Cleanup test harness**

```bash
rm /tmp/test_apply_edit_blocks.sh
```

---

### Task 1.3: Write detect_test_runner.sh (TDD-style)

**Files:**
- Create: `~/.claude/scripts/detect_test_runner.sh`
- Create: `multi_agent_local_studio/scripts/detect_test_runner.sh` (mirror)
- Test: `/tmp/test_detect_test_runner.sh` (throwaway)

This script inspects a workspace and emits the test command (or "none" if nothing detected). Used by Phase 0 of all three implementer commands.

- [ ] **Step 1: Write the failing test harness**

Create `/tmp/test_detect_test_runner.sh`:

```bash
#!/usr/bin/env bash
set -e
SCRIPT="/Users/amoscoletti/.claude/scripts/detect_test_runner.sh"
TMP=$(mktemp -d); trap "rm -rf $TMP" EXIT

echo "=== Case 1: pytest project ==="
mkdir "$TMP/pytest_proj" && touch "$TMP/pytest_proj/pytest.ini"
OUT=$("$SCRIPT" "$TMP/pytest_proj")
[[ "$OUT" == "pytest -x" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 2: jest project ==="
mkdir "$TMP/jest_proj"
echo '{"jest": {}}' > "$TMP/jest_proj/package.json"
OUT=$("$SCRIPT" "$TMP/jest_proj")
[[ "$OUT" == "npx jest --bail" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 3: cargo project ==="
mkdir "$TMP/cargo_proj" && touch "$TMP/cargo_proj/Cargo.toml"
OUT=$("$SCRIPT" "$TMP/cargo_proj")
[[ "$OUT" == "cargo test --no-fail-fast" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 4: go project ==="
mkdir "$TMP/go_proj" && touch "$TMP/go_proj/go.mod"
OUT=$("$SCRIPT" "$TMP/go_proj")
[[ "$OUT" == "go test ./..." ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 5: pyproject.toml with [tool.pytest.ini_options] ==="
mkdir "$TMP/pyproject_proj"
cat > "$TMP/pyproject_proj/pyproject.toml" <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
EOF
OUT=$("$SCRIPT" "$TMP/pyproject_proj")
[[ "$OUT" == "pytest -x" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 6: tests/ directory implies pytest ==="
mkdir -p "$TMP/tests_dir/tests"
OUT=$("$SCRIPT" "$TMP/tests_dir")
[[ "$OUT" == "pytest -x" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== Case 7: nothing detected → 'none' ==="
mkdir "$TMP/empty_proj"
OUT=$("$SCRIPT" "$TMP/empty_proj")
[[ "$OUT" == "none" ]] || { echo "FAIL: got '$OUT'"; exit 1; }
echo PASS

echo "=== ALL TESTS PASSED ==="
```

- [ ] **Step 2: Run tests — expect failures because script doesn't exist**

```bash
chmod +x /tmp/test_detect_test_runner.sh
/tmp/test_detect_test_runner.sh
```

Expected: error about missing script.

- [ ] **Step 3: Implement detect_test_runner.sh**

Create `~/.claude/scripts/detect_test_runner.sh`:

```bash
#!/usr/bin/env bash
# Detect the test runner for a workspace.
# Args:   $1 = workspace_root (absolute path)
# Output: a single line — the test command, or "none" if undetected
# Exit:   always 0 (output "none" instead of failing)
#
# Detection order (first match wins):
#   pyproject.toml with [tool.pytest.ini_options]  → pytest -x
#   pytest.ini                                     → pytest -x
#   setup.cfg with [tool:pytest]                   → pytest -x
#   tests/ directory                                → pytest -x
#   Cargo.toml                                     → cargo test --no-fail-fast
#   go.mod                                         → go test ./...
#   package.json with jest                         → npx jest --bail
#   package.json with mocha                        → npx mocha
#   none of the above                              → none

set -uo pipefail

ws="${1:-}"
if [[ -z "$ws" || ! -d "$ws" ]]; then
    echo "none"
    exit 0
fi

# pyproject.toml [tool.pytest.ini_options]
if [[ -f "$ws/pyproject.toml" ]] && grep -q '^\[tool\.pytest\.ini_options\]' "$ws/pyproject.toml" 2>/dev/null; then
    echo "pytest -x"
    exit 0
fi

# pytest.ini
if [[ -f "$ws/pytest.ini" ]]; then
    echo "pytest -x"
    exit 0
fi

# setup.cfg [tool:pytest]
if [[ -f "$ws/setup.cfg" ]] && grep -q '^\[tool:pytest\]' "$ws/setup.cfg" 2>/dev/null; then
    echo "pytest -x"
    exit 0
fi

# Cargo.toml
if [[ -f "$ws/Cargo.toml" ]]; then
    echo "cargo test --no-fail-fast"
    exit 0
fi

# go.mod
if [[ -f "$ws/go.mod" ]]; then
    echo "go test ./..."
    exit 0
fi

# package.json with jest
if [[ -f "$ws/package.json" ]] && grep -q '"jest"' "$ws/package.json" 2>/dev/null; then
    echo "npx jest --bail"
    exit 0
fi

# package.json with mocha
if [[ -f "$ws/package.json" ]] && grep -q '"mocha"' "$ws/package.json" 2>/dev/null; then
    echo "npx mocha"
    exit 0
fi

# tests/ directory (last fallback for python projects)
if [[ -d "$ws/tests" ]]; then
    echo "pytest -x"
    exit 0
fi

echo "none"
exit 0
```

- [ ] **Step 4: Make executable and re-run tests**

```bash
chmod +x ~/.claude/scripts/detect_test_runner.sh
/tmp/test_detect_test_runner.sh
```

Expected: all 7 cases PASS.

- [ ] **Step 5: Mirror to studio repo source**

```bash
cp ~/.claude/scripts/detect_test_runner.sh "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/detect_test_runner.sh"
chmod +x "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/detect_test_runner.sh"
```

- [ ] **Step 6: Cleanup**

```bash
rm /tmp/test_detect_test_runner.sh
```

---

### Task 1.4: Author implement-verifier.md prompt template

**Files:**
- Create: `~/.claude/code-review/prompts/implement-verifier.md`
- Create: `multi_agent/code-review/prompts/implement-verifier.md` (source mirror)
- Create: `multi_agent_local_studio/code-review/prompts/implement-verifier.md` (source mirror)

Phase 1 verifier prompt template. The orchestrator reads this file, substitutes inputs (workspace_root, parent_session_id, synthesis_text, etc.), and passes it to the Phase 1 Agent call.

- [ ] **Step 1: Write the prompt file**

Create `~/.claude/code-review/prompts/implement-verifier.md` with this exact content:

```markdown
<!-- SYNC: Source of truth is multi_agent/code-review/prompts/implement-verifier.md and multi_agent_local_studio/code-review/prompts/implement-verifier.md (identical). Deploy copy to $HOME/.claude/code-review/prompts/implement-verifier.md -->

# Implementation Verifier Agent

You are the Phase 1 Verification Agent for the `/code-review-implement` workflow. Your job is to ground every claim in the parent review's synthesis against the actual codebase, then emit a single JSON payload (the "Verified Implementation Plan") that downstream phases will act on.

You have access to all MCP tools. Execute the verification procedure below autonomously. Do not ask clarifying questions.

Return ONLY the JSON payload described in the Return Contract section. No preamble, no commentary, no markdown fencing. Just the JSON object.

## Inputs

- **workspace_root**: `{{workspace_root}}`
- **parent_session_id**: `{{parent_session_id}}`
- **synthesis_text**: the full Phase 4 synthesis report from the parent review (provided below under `## Synthesis to Verify`)

## Tool discipline (critical for token efficiency)

- Do NOT use the Read tool for project source files. Use `mcp__codebase-retrieval__codebase-retrieval` (Augment's persistent semantic index) exclusively for all project code, tests, and config.
- Read is permitted only for: short config files explicitly named in the synthesis (`requirements.txt`, `pyproject.toml`, `.gitignore`, `package.json`).
- Use `Bash` for surface-level filesystem checks (`test -f`, `wc -l`, `grep -n`, `ls`).

## Return Contract

Return exactly one JSON object with this schema:

```json
{
  "session_id": "{{parent_session_id}}",
  "verified_at": "ISO-8601 timestamp",
  "actionable_units": [
    {
      "id": "unit-N",
      "type": "create_file | modify_file | delete_file",
      "path": "relative/path/from/workspace_root",
      "synthesis_text": "verbatim or paraphrased synthesis description",
      "advocated_by": "claude | implementer | augment | researcher | consensus",
      "verification_status": "verified | partial",
      "verification_evidence": "what the agent checked and what it found",
      "depends_on": ["unit-X", "unit-Y"],
      "risk_level": "low | medium | high"
    }
  ],
  "skipped_items": [
    {
      "synthesis_text": "string",
      "verification_status": "partial | unverifiable",
      "reason": "why this was skipped"
    }
  ],
  "contradicted_items": [
    {
      "synthesis_text": "string",
      "verification_evidence": "specific reason the synthesis got this wrong"
    }
  ],
  "warnings": ["non-fatal issues encountered"]
}
```

## Verification Procedure

For each item in the synthesis, classify into one of four buckets and act accordingly.

### Bucket 1: Concrete code-change items (Section V "Code Changes Required" + Section IV "Implementation Roadmap")

For each row of "Code Changes Required":

- `Create` → run `Bash: test -f <workspace_root>/<path>`. If file does NOT exist: `verification_status: "verified"`. If file already exists: this is a contradiction — emit a `contradicted_items` entry with explanation, do not add to actionable_units.
- `Modify` → run `Bash: test -f <workspace_root>/<path>`. If file exists: query Augment for the relevant region (the function or class the synthesis describes). Confirm the synthesis's described state matches actual code. If match: `verified`. If close-but-not-exact: `partial` with evidence. If wrong: emit `contradicted_items`.
- `Delete` → run `Bash: test -f <workspace_root>/<path>`. If file exists: `verified`. If not: emit `contradicted_items` (you can't delete what isn't there).

For each row, also note `depends_on` from the "Dependencies" column of the synthesis. Build the DAG by mapping synthesis step numbers to your `unit-N` IDs.

### Bucket 2: Code claims (Section II Consensus Findings, Section III Disagreements, Section VIII Agent Highlights)

These are factual claims about the existing codebase. Verify the ones that affect implementation; skip purely descriptive ones.

- Numeric claims (e.g., `main() is ~550 LOC`): query Augment for the function, count actual lines via `Bash: awk` or by reading the function body. Mark `partial` within ±20% of the claim, `contradicted` if off by more.
- Existence claims (e.g., `argparse re-imported at line ~3323`): grep with `-n`, confirm.
- Absence claims (e.g., `acoustid missing from requirements.txt`): `Bash: cat requirements.txt | grep -c acoustid`.

If a claim is verified and directly informs an actionable unit (e.g., "build_normalized_path takes dict — should take TrackMetadata" supports a `modify_file` unit on the file containing that function), reference it in the unit's `verification_evidence`.

### Bucket 3: Subjective / architectural claims

Section I (executive summary), Section VII (risk rankings), Section IX (open questions). These are characterizations, not actionable items. Mark them all `unverifiable` in `skipped_items`.

### Bucket 4: Test requirements (Section VI)

Convert each test recommendation into a discrete `actionable_unit` with `type: "create_file"` or `type: "modify_file"` targeting the appropriate test file (e.g., "Add unit tests for ActionType enum" → `create_file` at `tests/test_models.py`). Set `depends_on` to the unit that creates the production code being tested.

## DAG construction rules

- Every `actionable_unit` must have a unique `id` (e.g., `unit-1`, `unit-2`, ...).
- `depends_on` lists `id` values of units that must complete before this one. Empty array if none.
- The orchestrator will topologically sort `actionable_units` for sequential execution. Cycles will cause an error.
- If the synthesis's "Implementation Roadmap" already gives a numeric order, preserve it via `id` ordering.

## Risk level guidance

- `low`: create new file with no dependencies; small modifications to a single file
- `medium`: refactor logic across one file; create file that other units depend on
- `high`: cross-file refactor; deletion; modifications to functions covered by tests

## Failure rules

- If a single verification check fails (Augment timeout, Read failure), do NOT abort the whole verification. Mark that single item with `verification_status: "unverifiable"` and continue.
- If `actionable_units` is empty after processing the entire synthesis, that's a valid outcome — return the JSON with `actionable_units: []` and `warnings: ["No actionable units found in synthesis"]`.
- If you cannot parse the synthesis at all (malformed input), return the JSON with `warnings: ["Synthesis appears malformed"]` and as much partial verification as you can produce.

---

## Synthesis to Verify

{{synthesis_text}}
```

- [ ] **Step 2: Mirror to both source repos**

```bash
mkdir -p "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts"
cp ~/.claude/code-review/prompts/implement-verifier.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/implement-verifier.md"
cp ~/.claude/code-review/prompts/implement-verifier.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-verifier.md"
```

- [ ] **Step 3: Verify all three copies are identical**

```bash
diff ~/.claude/code-review/prompts/implement-verifier.md \
     "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/implement-verifier.md" \
     && echo "multi_agent in sync"
diff ~/.claude/code-review/prompts/implement-verifier.md \
     "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-verifier.md" \
     && echo "studio in sync"
```

Expected: both diff commands print no output, both echo lines fire.

---

### Task 1.5: Author implement-implementer.md prompt template

**Files:**
- Create: `~/.claude/code-review/prompts/implement-implementer.md`
- Create: `multi_agent/code-review/prompts/implement-implementer.md` (source mirror)
- Create: `multi_agent_local_studio/code-review/prompts/implement-implementer.md` (source mirror)

Phase 2.N implementer prompt template. The orchestrator reads this, substitutes per-unit inputs, and either spawns a Claude `Agent` (for `/code-review-implement`) or invokes `run_local_agent.sh` (for hybrid/local variants).

- [ ] **Step 1: Write the prompt file**

Create `~/.claude/code-review/prompts/implement-implementer.md` with this content:

```markdown
<!-- SYNC: Source of truth is multi_agent/code-review/prompts/implement-implementer.md and multi_agent_local_studio/code-review/prompts/implement-implementer.md (identical). Deploy copy to $HOME/.claude/code-review/prompts/implement-implementer.md -->

# Implementer Agent

You are an implementation engineer. Your task is to produce code changes that satisfy a single verified change-unit from a code review's implementation plan. Do not invent additional changes. Do not restructure code beyond the unit description.

## Inputs

- **unit**: the verified unit JSON (provided below)
- **workspace_root**: `{{workspace_root}}`
- **existing_code** (only for `modify_file` units): the relevant region of the target file
- **slim_context**: applicable coding standards + brief architecture summary

## Output Format (strict)

Your response MUST match the format below for the unit's `type`. Do not include any prose, explanation, preamble, or markdown commentary outside the specified format.

### For type: `create_file`

Respond with ONLY the file content, in a single fenced code block:

````
```<language>
<full file content>
```
````

The orchestrator will strip the code fence and write the content to the target path. Use the appropriate language tag (`python`, `toml`, `markdown`, etc.) — the orchestrator infers from path extension if needed.

### For type: `modify_file`

Respond with one or more `<<EDIT>>` blocks:

```
<<EDIT>>
<<OLD>>
[exact existing code to find — must match character-for-character including indentation]
<<NEW>>
[replacement code]
<<END>>
```

Multi-edit example:

```
<<EDIT>>
<<OLD>>
def foo():
    return 1
<<NEW>>
def foo():
    return 2
<<END>>
<<EDIT>>
<<OLD>>
import old_lib
<<NEW>>
import new_lib
<<END>>
```

Each `<<OLD>>` block must match existing content character-for-character including all whitespace and indentation. The orchestrator will run a strict find/replace; non-matching `<<OLD>>` blocks cause a retry with error feedback.

### For type: `delete_file`

You should not be invoked for `delete_file` units — the orchestrator handles deletions directly via `git rm`. If you are invoked anyway, respond with the literal string `DELETE_FILE` and nothing else.

## Constraints

- Match the existing codebase's style (indentation, import order, naming conventions). The slim context contains the applicable standards.
- Do NOT add code beyond what the unit's `synthesis_text` describes.
- Do NOT add comments explaining your changes — let the diff speak.
- Do NOT make formatting-only changes outside the changed region.
- For `create_file`: do not include the path or filename inside the file content.
- For `modify_file`: prefer surgical edits. Multiple small `<<EDIT>>` blocks are better than one giant block that touches unrelated lines.

---

## Unit to Implement

{{unit_json}}

## Existing Code (for modify_file units)

{{existing_code}}

## Slim Context

{{slim_context}}
```

- [ ] **Step 2: Mirror to both source repos**

```bash
cp ~/.claude/code-review/prompts/implement-implementer.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/implement-implementer.md"
cp ~/.claude/code-review/prompts/implement-implementer.md \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-implementer.md"
```

- [ ] **Step 3: Verify sync**

```bash
diff ~/.claude/code-review/prompts/implement-implementer.md \
     "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/code-review/prompts/implement-implementer.md"
diff ~/.claude/code-review/prompts/implement-implementer.md \
     "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-implementer.md"
```

Expected: both diff commands print no output.

---

### Task 1.6: Update settings.local.json with new bash permissions

**Files:**
- Modify: `~/.claude/settings.local.json`

The implementer needs new Bash permissions for git operations, test runners, and the new helper scripts.

- [ ] **Step 1: Read current settings.local.json**

Use the Read tool on `/Users/amoscoletti/.claude/settings.local.json`. Note the existing entries.

- [ ] **Step 2: Append the new permissions**

Use Edit to add these entries inside the existing `"allow": [...]` array (preserve all existing entries):

```json
"Bash(/Users/amoscoletti/.claude/scripts/apply_edit_blocks.sh:*)",
"Bash(/Users/amoscoletti/.claude/scripts/detect_test_runner.sh:*)",
"Bash(git add:*)",
"Bash(git commit:*)",
"Bash(git rm:*)",
"Bash(git status:*)",
"Bash(git diff:*)",
"Bash(git log:*)",
"Bash(git checkout:*)",
"Bash(git branch:*)",
"Bash(git stash:*)",
"Bash(pytest:*)",
"Bash(npx jest:*)",
"Bash(npx mocha:*)",
"Bash(cargo test:*)",
"Bash(go test:*)",
"Bash(test -f:*)",
"Bash(test -d:*)",
"Bash(test -x:*)",
"Bash(wc -l:*)",
"Bash(grep -n:*)",
"Bash(grep -c:*)",
"Bash(awk:*)",
"Bash(mkdir -p:*)",
"Bash(rm:*)",
"Bash(cat:*)"
```

Place them between two existing entries. Preserve JSON formatting (commas).

- [ ] **Step 3: Validate JSON**

```bash
python3 -m json.tool /Users/amoscoletti/.claude/settings.local.json > /dev/null && echo "JSON valid"
```

Expected: `JSON valid`.

- [ ] **Step 4: Verify the new entries are present**

```bash
grep -c "apply_edit_blocks.sh\|detect_test_runner.sh\|git commit:\|pytest:" /Users/amoscoletti/.claude/settings.local.json
```

Expected: `4` (one match per pattern).

---

### Task 1.7: Stage 1 verification

**Files:** None — verification only.

- [ ] **Step 1: Verify all Stage 1 artifacts exist and are executable**

```bash
ls -la \
  ~/.claude/scripts/apply_edit_blocks.sh \
  ~/.claude/scripts/detect_test_runner.sh \
  ~/.claude/code-review/prompts/implement-verifier.md \
  ~/.claude/code-review/prompts/implement-implementer.md
```

Expected: 4 files, both `.sh` files executable (`-rwx` permissions).

- [ ] **Step 2: Verify existing /code-review still works (regression check)**

The Stage 1 changes are purely additive — new files + new bash permissions. Run an existing review command on a tiny test repo to confirm no regression. If unable to run a full review for time reasons, verify the orchestrator markdown is unchanged:

```bash
md5sum ~/.claude/commands/code-review.md
md5sum ~/.claude/commands/code-review-hybrid.md
md5sum ~/.claude/commands/code-review-local.md
```

Note these checksums; they should be unchanged after Stages 2-4 for any commands not directly modified.

---

### Task 1.8: Stage 1 commit

**Files:** All staged in `multi_agent` and `multi_agent_local_studio`.

- [ ] **Step 1: Commit multi_agent additions**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add code-review/prompts/implement-verifier.md code-review/prompts/implement-implementer.md
git commit -m "$(cat <<'EOF'
feat: add Phase 1 verifier + Phase 2 implementer prompt templates

Templates for the new /code-review-implement family. Both files are
mirrored across multi_agent and multi_agent_local_studio for self-
contained installs (the orchestrators reference $HOME/.claude/code-review/
prompts/ at runtime).

implement-verifier.md: Phase 1 Verification Agent template — classifies
synthesis claims as verified/partial/contradicted/unverifiable, builds
DAG of actionable units. Used by all three implementer commands.

implement-implementer.md: Phase 2 implementer template — strict output
format (full file content for create_file, <<EDIT>> blocks for
modify_file). Used by the Ollama variants directly; Claude variants
spawn an Agent that's free to use Edit/Write tools and ignore the
output format.
EOF
)"
```

- [ ] **Step 2: Commit multi_agent_local_studio additions**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
git add code-review/prompts/implement-verifier.md code-review/prompts/implement-implementer.md scripts/apply_edit_blocks.sh scripts/detect_test_runner.sh
git commit -m "$(cat <<'EOF'
feat: add Phase 1 verifier + Phase 2 implementer prompts and helper scripts

Mirrors prompts in multi_agent + adds two scripts specific to the
implementer workflow:

- apply_edit_blocks.sh: parses <<EDIT>> blocks from Ollama implementer
  output into structured JSON the orchestrator iterates and applies via
  Edit tool semantics. Used by /code-review-implement-{hybrid,local}.

- detect_test_runner.sh: inspects workspace, emits the test command
  (pytest -x, cargo test, etc.) or "none". Used by Phase 0 of all
  three implementer commands.

Both scripts have throwaway test harnesses verified during development.
EOF
)"
```

---

## Stage 2 — `/code-review-implement` (Claude variant)

The simplest variant: every phase runs on Claude. Build this first as the prototype; the hybrid and local variants derive from it.

### Task 2.1: Author the orchestrator markdown (delegate to subagent)

**Files:**
- Create: `multi_agent/commands/code-review-implement.md`

The orchestrator markdown is substantial (~400 lines). Dispatch a focused subagent with the design spec excerpts and the existing review orchestrator as a structural reference.

- [ ] **Step 1: Verify the design spec is readable**

```bash
head -20 "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/2026-05-01-code-review-implement-design.md"
```

Expected: spec metadata block visible.

- [ ] **Step 2: Dispatch the authoring subagent**

Use the Agent tool with `subagent_type: "general-purpose"` and description `"Author /code-review-implement orchestrator"`. The subagent prompt:

```
You are a focused authoring subagent. Your single task: write the orchestrator markdown for the new `/code-review-implement` slash command.

## Reference files (read these)

1. Design spec: `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/2026-05-01-code-review-implement-design.md`
   — read the entire spec, especially "Architecture", "Phase 1/2/3/4 detailed spec", and "Safety Constraints"

2. Existing review orchestrator (structural reference): `/Users/amoscoletti/.claude/commands/code-review.md`
   — match its overall format and conventions, but the implementer has different phase semantics

3. Phase 1 prompt template: `/Users/amoscoletti/.claude/code-review/prompts/implement-verifier.md`
   — your orchestrator references this file via $HOME path

4. Phase 2 prompt template: `/Users/amoscoletti/.claude/code-review/prompts/implement-implementer.md`

## Output

Create the file at `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement.md`.

## Required structure

# Code Review Implementer (Claude variant)

[1-paragraph description: takes parent_session_id, runs 5-phase implementer, all model work on Claude]

## The User's Request

$ARGUMENTS

## Phase 0: Pre-flight Checks (Bash inline)

Sub-steps as separate numbered items:
1. Parse arguments: extract parent_session_id from $ARGUMENTS, optional --auto, optional --branch <name>, optional --no-tests, optional --test-cmd <cmd>
2. Verify clean working tree: `git status --porcelain` must be empty (refuse if dirty)
3. Acquire lockfile: ~/.cache/code-review-implement/<workspace_hash>.lock with current $$. If exists with running PID, refuse. If stale, warn and overwrite. Set up trap to remove on EXIT.
4. Resume parent session: call mcp__review-context__review_resume_session with parent_session_id. If fails, abort.
5. Read synthesis artifact: review_read_artifact for keys ["phase4/synthesis", "context/slim"] from parent session
6. Detect test runner: ~/.claude/scripts/detect_test_runner.sh "$workspace_root". If "none" and not --no-tests, prompt user.
7. Branch hygiene: detect current branch, prompt for new branch name (default "code-review-implement/<parent_session_id>"). Create branch if user agrees.
8. Create implementer session_id: "implement-<parent_session_id>". Store metadata to blackboard.

## Phase 1: Verification Agent (single Claude Agent call)

Steps:
1. Read prompt template from $HOME/.claude/code-review/prompts/implement-verifier.md
2. Substitute {{workspace_root}}, {{parent_session_id}}, {{synthesis_text}}
3. Spawn Agent with subagent_type "general-purpose", description "Phase 1 verification"
4. Parse returned JSON payload
5. Validate: actionable_units must be array, contradicted_items surfaced loudly to user
6. Store as phase1/verified_plan artifact
7. If contradicted_items non-empty: print them, ask user "Proceed with verified subset? (y/n)"
8. If actionable_units empty: print warning, exit cleanly

User-facing message: `Phase 1 complete: <N> actionable units, <K> skipped, <C> contradicted. Starting per-unit implementation loop.`

## Per-unit loop

For each unit in actionable_units (topological order based on depends_on):

### Phase 2.<N>: Implementer Agent (Claude)

1. Build the prompt: read implement-implementer.md template, substitute {{workspace_root}}, {{unit_json}}, {{existing_code}} (Augment-fetched for modify_file), {{slim_context}}
2. For type:create_file or type:modify_file: spawn Agent (subagent_type "general-purpose", description "Implement unit-N: <synthesis_text first 40 chars>") with full Edit/Write/Read/Bash access
3. For type:delete_file: orchestrator runs `git rm <path>` directly (no agent)
4. Capture diff via `git diff <path>` after agent finishes
5. Store as phase2/unit_<N>_diff artifact
6. On Agent error: retry once. On second failure: user gate (skip / retry / abort).

### Phase 3.<N>: Test Runner

1. If --no-tests OR test runner is "none": skip Phase 3, mark unit as auto-passed
2. Run the detected test command (captured in Phase 0). Capture exit code, stdout, stderr.
3. Store phase3/unit_<N>_test_log artifact
4. On test failure: print last 1KB of test output. User gate:
   - [s]kip — git checkout -- <files> to revert this unit, mark skipped
   - [r]etry — re-spawn Phase 2 with feedback ("tests failed because: <log>")
   - [c]ontinue — proceed to commit despite failure
   - [a]bort — stop the run, leave tree as-is

### Phase 4.<N>: Commit (only if Phase 3 passed)

1. `git add <only the files this unit touched>`. Never `git add -A`.
2. Build commit message: subject "<conventional-type>(<scope>): <synthesis_text first 60 chars>"; body "Synthesis recommendation from review session <parent_session_id>. Unit <id>. Advocated by <agent>."
3. `git commit -m "..."`. No --amend, no --no-verify.
4. Capture SHA. Store phase4/unit_<N>_commit_sha artifact.

### User approval gate (skipped if --auto)

After Phase 4 succeeds: "Unit <N> committed (<sha>). Continue to next unit?" (yes/no/abort).
If user says no: stop run, summarize what's committed.

## Final Summary

After loop ends (all units processed OR user aborted):

1. Print branch name + per-unit commit SHAs
2. Print skipped/failed units with reasons
3. Print suggested next steps (review diff, open PR, discard branch)
4. Print review-context session_id printout (uniform across all commands):
   ```
   ---
   Review context session: implement-<parent_session_id>
   To resume or inspect:
     mcp__review-context__review_resume_session({ session_id: "implement-<parent_session_id>" })
   ```
5. Save session: mcp__review-context__review_save_session
6. Release lockfile (trap handles this)

## Rules

- Sequential execution. One unit at a time.
- All review-agent calls in this command are Claude (subagent_type: "general-purpose").
- Do not bypass safety constraints listed in the design spec.
- All paths must be inside workspace_root.
- No git push, no force-push, no --no-verify, no git add -A.

## Constraints (mirror Phase 0 safety section in spec)

- No re-entrancy (lockfile)
- No edits outside workspace_root
- No deletions outside synthesis
- No commits on main/master without explicit user opt-in
- No `--no-verify`, no force-push
- Auto-abort after 3 consecutive test failures across different units

End the orchestrator markdown after the Constraints section.

## Verification before reporting DONE

After writing the file, run these greps:

```bash
F="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement.md"
grep -c "implement-verifier.md" "$F"               # expect at least 1
grep -c "implement-implementer.md" "$F"            # expect at least 1
grep -c "review_resume_session\|review_read_artifact\|review_store_artifact" "$F"  # expect at least 5
grep -c "git add -A\|--no-verify\|--force" "$F"    # expect 0 (or only in negation context)
grep -c "Phase 0\|Phase 1\|Phase 2\|Phase 3\|Phase 4" "$F"  # expect at least 5
wc -l "$F"                                         # expect roughly 250-450 lines
```

Report status DONE / DONE_WITH_CONCERNS / NEEDS_CONTEXT / BLOCKED with the verification output.
```

- [ ] **Step 3: After subagent completes, verify the file**

```bash
F="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement.md"
echo "lines: $(wc -l < "$F")"
echo "phase markers: $(grep -c '^## Phase' "$F")"
echo "Forbidden patterns (must be 0): $(grep -cE 'git add -A|--no-verify|push --force' "$F" | grep -v '^0$' | wc -l)"
```

Expected: 250-450 lines; at least 5 phase markers; 0 forbidden patterns (the line is OK if it explicitly forbids them).

---

### Task 2.2: Install /code-review-implement.md

**Files:**
- Create: `~/.claude/commands/code-review-implement.md`

- [ ] **Step 1: Copy from source to install location**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement.md" \
   /Users/amoscoletti/.claude/commands/code-review-implement.md
```

- [ ] **Step 2: Verify install**

```bash
head -3 /Users/amoscoletti/.claude/commands/code-review-implement.md
ls -la /Users/amoscoletti/.claude/commands/code-review-implement.md
```

Expected: file exists; first line is `# Code Review Implementer (Claude variant)`.

---

### Task 2.3: Create a synthetic test fixture

**Files:**
- Create: `/tmp/cri_test_fixture/` directory with synthetic Python project

A small fixture lets us test the implementer without running a full code review first.

- [ ] **Step 1: Create the synthetic project**

```bash
mkdir -p /tmp/cri_test_fixture/tests
cd /tmp/cri_test_fixture
git init -q
git config user.email "test@test.local"
git config user.name "Test"

cat > requirements.txt <<'EOF'
mutagen
xxhash
EOF

cat > pyproject.toml <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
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

git add -A && git commit -q -m "initial: synthetic fixture for /code-review-implement testing"
git log --oneline
```

Expected: 1 commit, working pytest setup.

- [ ] **Step 2: Verify pytest runs against the fixture**

```bash
cd /tmp/cri_test_fixture && pytest -x 2>&1 | tail -3
```

Expected: 2 tests pass.

- [ ] **Step 3: Create a synthetic /code-review session for the fixture**

Manually populate review-context with a fake synthesis. This bypasses running an actual `/code-review` for testing speed.

```bash
# Use Claude's review-context MCP tools to:
# 1. review_index_directory("/tmp/cri_test_fixture")
# 2. review_save_session("test-fixture-synthesis-2026-05-01")
# 3. review_store_artifact with key "phase4/synthesis" and a small synthetic synthesis JSON
```

Synthetic synthesis content (to store as `phase4/synthesis` artifact):

```markdown
### 1. Executive Summary
**straightforward implementation**. Synthetic test fixture for /code-review-implement smoke testing. Two changes: add a docstring to add(), add a multiply() function with tests.

### 2. Consensus Findings
- add() lacks a return type annotation
- A multiply() function would be useful

### 4. Implementation Roadmap
| Step | File(s) | Change Description | Advocated By | Risk Level |
|------|---------|-------------------|--------------|------------|
| 1 | app.py | Add multiply() function returning a*b | claude | low |
| 2 | tests/test_app.py | Add test_multiply test cases | claude | low |

### 5. Code Changes Required
- File: app.py — Modify — Add a multiply(a, b) function
- File: tests/test_app.py — Modify — Add test_multiply_positive and test_multiply_zero tests

### 6. Testing Requirements
- Unit Tests: test_multiply_positive(), test_multiply_zero()
- Integration Tests: none
- Manual Verification: pytest -x passes
- Regression Concerns: existing add tests must still pass

### 9. Open Questions
No blocking questions — ready to implement.
```

Have Claude (this session) call:

```
mcp__review-context__review_index_directory(directory="/tmp/cri_test_fixture")
mcp__review-context__review_save_session(session_id="test-fixture-synthesis-2026-05-01")
mcp__review-context__review_store_artifact(
  session_id="test-fixture-synthesis-2026-05-01",
  artifact_key="phase4/synthesis",
  artifact_value="<the markdown above>"
)
mcp__review-context__review_save_session(session_id="test-fixture-synthesis-2026-05-01")
```

(The double save_session is to ensure the artifact persists with the session.)

- [ ] **Step 4: Verify the fixture session is set up**

```bash
# Have Claude call:
# mcp__review-context__review_resume_session(session_id="test-fixture-synthesis-2026-05-01")
# mcp__review-context__review_read_artifact(session_id="test-fixture-synthesis-2026-05-01", artifact_keys=["phase4/synthesis"])
```

Expected: artifact returns non-null with the synthesis markdown.

---

### Task 2.4: USER ACTION — Smoke test /code-review-implement

**Files:** None — runtime verification.

The user must invoke `/code-review-implement test-fixture-synthesis-2026-05-01` from inside the test fixture and observe the harness work end-to-end.

- [ ] **Step 1: User runs from fixture**

```bash
cd /tmp/cri_test_fixture
# In Claude Code: /code-review-implement test-fixture-synthesis-2026-05-01
```

Expected console flow:
1. Pre-flight checks PASS
2. Branch prompt: user accepts default
3. Phase 1 verification: 2 actionable units identified, no contradictions
4. Phase 2.1 (modify app.py): user approves, Agent adds multiply() function
5. Phase 3.1: pytest runs, passes (multiply tests don't exist yet, but existing tests still pass — that's fine)
6. Phase 4.1: commit lands with SHA
7. User approves continuation
8. Phase 2.2 (modify tests/test_app.py): user approves, Agent adds test_multiply_positive + test_multiply_zero
9. Phase 3.2: pytest runs, all tests pass (2 add + 2 multiply)
10. Phase 4.2: commit lands
11. Final summary: 2 units committed on branch, session_id printed

- [ ] **Step 2: Verify outcome**

```bash
cd /tmp/cri_test_fixture
git log --oneline
git diff main..HEAD
pytest -x
```

Expected: 2 new commits on the implementer branch; multiply() function added to app.py; test_multiply_* added to tests/test_app.py; 4 tests pass.

- [ ] **Step 3: User reports outcome**

If success: proceed. If failure at any phase: investigate (likely orchestrator markdown bug or prompt template issue), fix, re-test.

---

### Task 2.5: Stage 2 commit

**Files:** All staged in `multi_agent`.

- [ ] **Step 1: Commit /code-review-implement.md to multi_agent**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review-implement.md
git commit -m "$(cat <<'EOF'
feat: add /code-review-implement (Claude variant)

Takes a session_id from a prior /code-review run, resumes the persistent
artifact store, runs the 5-phase implementer harness end-to-end on
Claude:
  Phase 0 — pre-flight (clean tree, lockfile, branch hygiene, test runner)
  Phase 1 — Verification Agent (Claude+MCP, single call)
  Per-unit loop (sequential):
    Phase 2.N — Implementer Agent (Claude)
    Phase 3.N — Test runner (Bash)
    Phase 4.N — Commit (Bash, only if tests pass)
    User gate (default; skip with --auto)
  Final summary + session_id printout

Verified end-to-end on /tmp/cri_test_fixture with synthetic synthesis.

References: docs/superpowers/specs/2026-05-01-code-review-implement-design.md
EOF
)"
```

---

## Stage 3 — `/code-review-implement-hybrid`

Derive from `/code-review-implement` with one structural change: Phase 2.N runs on Ollama with Claude as fallback. Phase 1, 3, 4 are unchanged.

### Task 3.1: Author orchestrator markdown (delegate to subagent)

**Files:**
- Create: `multi_agent/commands/code-review-implement-hybrid.md`

- [ ] **Step 1: Seed the new file from the Claude variant**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement.md" \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement-hybrid.md"
```

- [ ] **Step 2: Dispatch authoring subagent to apply hybrid-specific edits**

Use the Agent tool. Subagent prompt:

```
You are a focused authoring subagent. Your single task: transform the orchestrator markdown for `/code-review-implement` into the `/code-review-implement-hybrid` variant.

## File to edit

`/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement-hybrid.md`

This file is currently an exact copy of code-review-implement.md. You will apply structural edits to convert it.

## Reference

Read the design spec section "Per-variant dispatch" at `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/docs/superpowers/specs/2026-05-01-code-review-implement-design.md` — the table that says only Phase 2.N differs.

## Required edits

### Edit 1: Header

Replace `# Code Review Implementer (Claude variant)` with `# Code Review Implementer (Hybrid: Ollama + Claude)`.

Update the description sentence to read: "Phase 2 implementer agents run on local Ollama (qwen3.6:27b-coding-nvfp4 by default); Phase 1 verifier and synthesis-orchestration stay on Claude. On per-unit Ollama failure (after one retry), this command falls back to Claude for that one slot."

### Edit 2: Add pre-flight Ollama check

In the Phase 0 section, after the "verify clean working tree" step but before "acquire lockfile", add a new sub-step:

"Verify Ollama setup: `launchctl getenv OLLAMA_NUM_PARALLEL` must return a value other than `1` or empty. If unset or 1, abort with: 'OLLAMA_NUM_PARALLEL is not configured. Run: ~/.claude/scripts/setup_studio.sh — then retry.' Then verify the model is pulled: `ollama list 2>/dev/null | grep -q '^qwen3.6:27b-coding-nvfp4'`. If absent, abort with model-pull instructions."

### Edit 3: Replace Phase 2.N with Ollama dispatch + Claude fallback

Find the `### Phase 2.<N>:` heading and its content. Replace the implementer-agent-spawn step with this Ollama-first logic:

For type:create_file or type:modify_file:
1. Build the prompt by reading implement-implementer.md template and substituting {{workspace_root}}, {{unit_json}}, {{existing_code}} (Augment-fetched), {{slim_context}}
2. Write the assembled prompt to a tmp file: `$DIR/unit_N.txt`
3. Run: `~/.claude/scripts/run_local_agent.sh "$DIR/unit_N.txt" "$DIR/unit_N.out" implementer 600`
4. Parse the output:
   - For create_file: extract content between code fences (```language ... ```), validate non-empty
   - For modify_file: pipe output to `~/.claude/scripts/apply_edit_blocks.sh`, get JSON pairs
5. Apply the change:
   - For create_file: use Write tool to create the file
   - For modify_file: for each {old, new} pair from apply_edit_blocks.sh output, use Edit tool with old_string/new_string
6. On parse failure (malformed code fence, malformed <<EDIT>> blocks, or apply_edit_blocks.sh exit 1): retry once with error feedback prompt: "Block N of your previous response did not parse. The actual file content is: ... Re-emit with corrected output."
7. On second failure or any apply error: user gate. Options: [s]kip / [c]laude fallback / [a]bort.
8. If user picks "Claude fallback": spawn a Claude Agent (subagent_type "general-purpose") with the same input prompt minus the local-agent prefix. Claude has Edit/Write tool access and operates directly. Capture its diff via git diff.
9. Whichever path succeeds, store phase2/unit_N_diff artifact with `model_used` field reflecting actual model.

For type:delete_file: same as Claude variant — orchestrator runs `git rm <path>` directly, no agent.

### Edit 4: Update Rules section

In the Rules section, add a "### Phase 2 dispatch" subsection:

"Phase 2.N runs Ollama by default. On per-unit Ollama failure (after 1 retry with error feedback), the user is prompted to skip the unit, fall back to Claude for this unit only, or abort the run. Claude fallback uses the same prompt and applies via Edit/Write tools — the artifact format is identical. The implementer session_id metadata records which units used Ollama vs Claude fallback."

### Edit 5: Update Constraints to mention OLLAMA_NUM_PARALLEL preflight

In the Constraints section at the end, add: "Aborts at Phase 0 if OLLAMA_NUM_PARALLEL is unset or 1 (silent fall-through to sequential ollama would mask a 4× slowdown)."

## Verification

After applying all edits, run:

```bash
F="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement-hybrid.md"
echo "Title check (must be 1):" $(grep -c "Hybrid: Ollama + Claude" "$F")
echo "Ollama refs (must be ≥3):" $(grep -c "ollama\|OLLAMA\|run_local_agent" "$F")
echo "Claude fallback refs (must be ≥2):" $(grep -c "fallback to Claude\|Claude fallback" "$F")
echo "apply_edit_blocks.sh refs (must be ≥1):" $(grep -c "apply_edit_blocks.sh" "$F")
echo "Lines:" $(wc -l < "$F")
```

Expected: title 1, ollama refs ≥3, fallback refs ≥2, apply_edit_blocks ≥1, line count similar to Claude variant ±50.

Report status DONE with the verification output.
```

- [ ] **Step 3: Verify subagent output**

After subagent completes, run the verification block from the prompt and confirm all counts are in expected ranges.

---

### Task 3.2: Install /code-review-implement-hybrid.md

**Files:**
- Create: `~/.claude/commands/code-review-implement-hybrid.md`

- [ ] **Step 1: Copy to install location**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement-hybrid.md" \
   /Users/amoscoletti/.claude/commands/code-review-implement-hybrid.md
```

- [ ] **Step 2: Verify**

```bash
head -3 /Users/amoscoletti/.claude/commands/code-review-implement-hybrid.md
```

Expected: first line is `# Code Review Implementer (Hybrid: Ollama + Claude)`.

---

### Task 3.3: USER ACTION — Smoke test /code-review-implement-hybrid

**Files:** None — runtime verification.

- [ ] **Step 1: Reset the fixture (clean slate from Stage 2)**

```bash
cd /tmp/cri_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-implement/test-fixture-synthesis-2026-05-01 2>/dev/null || true
```

- [ ] **Step 2: User runs hybrid implementer**

```bash
cd /tmp/cri_test_fixture
# In Claude Code: /code-review-implement-hybrid test-fixture-synthesis-2026-05-01
```

Expected:
1. Pre-flight including OLLAMA_NUM_PARALLEL check passes
2. Phase 1 verification on Claude — same outcome as Claude variant
3. Phase 2.1 runs Ollama (qwen3.6:27b-coding-nvfp4): generates multiply() function as <<EDIT>> block
4. Orchestrator parses via apply_edit_blocks.sh, applies via Edit tool
5. Phase 3.1 pytest passes
6. Phase 4.1 commit lands
7. User approves continuation
8. Phase 2.2 same flow for tests
9. Final summary shows model_used per unit

- [ ] **Step 3: Failure injection — verify Claude fallback path**

To exercise the Claude fallback gate, temporarily inject an Ollama failure. Edit the orchestrator to use a 5-second timeout for Phase 2.1, re-run, and confirm the user gate appears with [s]kip / [c]laude fallback / [a]bort options. Pick "c", verify Claude completes the unit. Revert the timeout change.

---

### Task 3.4: Stage 3 commit

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review-implement-hybrid.md
git commit -m "$(cat <<'EOF'
feat: add /code-review-implement-hybrid

Derives from /code-review-implement with one structural change: Phase 2.N
implementer runs on local Ollama (qwen3.6:27b-coding-nvfp4 by default)
instead of Claude. On per-unit Ollama failure (after 1 retry with error
feedback), prompts user with skip / fallback-to-Claude / abort gate.

Pre-flight adds OLLAMA_NUM_PARALLEL check + model-pulled check.
Phase 2.N output parsing uses ~/.claude/scripts/apply_edit_blocks.sh
to extract <<EDIT>> blocks; orchestrator applies via Edit tool.

Verified end-to-end on /tmp/cri_test_fixture including Claude fallback
path via timeout injection.
EOF
)"
```

---

## Stage 4 — `/code-review-implement-local`

Derive from `/code-review-implement-hybrid` with one UX change: the Claude fallback option requires explicit "breaks all-local" confirmation. Otherwise identical.

### Task 4.1: Mirror prompts and scripts to studio repo

**Files:**
- Verify: `multi_agent_local_studio/code-review/prompts/implement-{verifier,implementer}.md`
- Verify: `multi_agent_local_studio/scripts/{apply_edit_blocks,detect_test_runner}.sh`

These were already created in Stage 1 — this task just confirms they're in place.

- [ ] **Step 1: Verify all four files exist in studio repo**

```bash
ls -la \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-verifier.md" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/code-review/prompts/implement-implementer.md" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/apply_edit_blocks.sh" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/scripts/detect_test_runner.sh"
```

Expected: all 4 files; both .sh files executable.

---

### Task 4.2: Author /code-review-implement-local.md

**Files:**
- Create: `multi_agent_local_studio/commands/code-review-implement-local.md`

- [ ] **Step 1: Seed from hybrid variant**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review-implement-hybrid.md" \
   "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-implement-local.md"
```

- [ ] **Step 2: Apply local-variant edits via Edit tool (small enough not to need a subagent)**

Edit `/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-implement-local.md`:

a) Header: Replace `# Code Review Implementer (Hybrid: Ollama + Claude)` with `# Code Review Implementer (Local Ollama)`.

b) Description: Replace the Phase 2 description sentence to read: "Phase 2 implementer agents run on local Ollama (qwen3.6:27b-coding-nvfp4 by default). On per-unit Ollama failure (after one retry), this command surfaces a gate with skip / fallback-to-Claude (breaks all-local guarantee, requires explicit confirmation) / abort options."

c) Phase 2.N user gate: find the user-gate options that include "[c]laude fallback" and replace the gate text with:

```
On second failure or apply error: user gate. Options:
  [s]kip — skip this unit, continue to next
  [c]laude fallback — break the all-local guarantee for this unit (requires explicit y/n confirmation: "Falling back to Claude for unit N breaks the all-local guarantee. Confirm? (y/n)")
  [a]bort — stop the run

If user picks "c" and confirms: same Claude fallback path as the hybrid variant. The artifact stores model_used="claude (all-local fallback)" for this unit so the trail is auditable.
```

d) Rules section: replace the "Phase 2 dispatch" subsection to mention the all-local guarantee:

"Phase 2.N runs Ollama with no automatic fallback. The local guarantee is preserved unless the user explicitly opts into Claude fallback per-unit. Each opt-in is logged in the artifact store with `model_used: 'claude (all-local fallback)'`."

- [ ] **Step 3: Verify edits**

```bash
F="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-implement-local.md"
echo "Title check (must be 1):" $(grep -c "Local Ollama" "$F")
echo "All-local guarantee mentions (must be ≥2):" $(grep -c "all-local guarantee\|all-local fallback" "$F")
echo "Hybrid title (must be 0):" $(grep -c "Hybrid: Ollama + Claude" "$F")
```

Expected: title 1, guarantee mentions ≥2, hybrid title 0.

---

### Task 4.3: Install /code-review-implement-local.md

**Files:**
- Create: `~/.claude/commands/code-review-implement-local.md`

- [ ] **Step 1: Copy to install location**

```bash
cp "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio/commands/code-review-implement-local.md" \
   /Users/amoscoletti/.claude/commands/code-review-implement-local.md
```

- [ ] **Step 2: Verify**

```bash
head -3 /Users/amoscoletti/.claude/commands/code-review-implement-local.md
```

Expected: first line is `# Code Review Implementer (Local Ollama)`.

---

### Task 4.4: USER ACTION — Smoke test /code-review-implement-local

**Files:** None — runtime verification.

- [ ] **Step 1: Reset fixture**

```bash
cd /tmp/cri_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-implement/test-fixture-synthesis-2026-05-01 2>/dev/null || true
```

- [ ] **Step 2: User runs local implementer**

```bash
cd /tmp/cri_test_fixture
# In Claude Code: /code-review-implement-local test-fixture-synthesis-2026-05-01
```

Expected: same flow as hybrid variant, but Phase 2.N succeeds entirely on Ollama (no Claude fallback needed for the simple multiply() task).

- [ ] **Step 3: Verify all-local gate UX**

Trigger an Ollama failure (timeout injection). Confirm the gate displays the all-local-breaking-confirmation prompt: `"Falling back to Claude for unit N breaks the all-local guarantee. Confirm? (y/n)"`. Type `n` and verify the unit is skipped instead of falling back.

---

### Task 4.5: Stage 4 commit

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio"
git add commands/code-review-implement-local.md
git commit -m "$(cat <<'EOF'
feat: add /code-review-implement-local

Derives from /code-review-implement-hybrid with explicit "all-local
guarantee" UX in Phase 2.N's failure gate. The Claude fallback option
is still available but requires explicit y/n confirmation, and the
artifact records model_used="claude (all-local fallback)" for any
unit that breaks the guarantee. This makes the local→hybrid escape
auditable while keeping the option available when needed.

Otherwise identical to /code-review-implement-hybrid: same Ollama
dispatch, same parsing via apply_edit_blocks.sh, same retry logic,
same Phase 1/3/4.

Verified end-to-end on /tmp/cri_test_fixture.
EOF
)"
```

---

## Stage 5 — Final verification + cleanup

### Task 5.1: USER ACTION — End-to-end verification across all three commands

**Files:** None — runtime verification.

- [ ] **Step 1: Reset fixture between each variant test**

For each variant, before running:

```bash
cd /tmp/cri_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-implement/test-fixture-synthesis-2026-05-01 2>/dev/null || true
```

- [ ] **Step 2: Run all three variants on the same fixture, confirm consistent outcomes**

| Run | Command | Expected outcome |
|---|---|---|
| 1 | `/code-review-implement test-fixture-synthesis-2026-05-01` | 2 commits via Claude, all tests pass |
| 2 | `/code-review-implement-hybrid test-fixture-synthesis-2026-05-01` | 2 commits via Ollama, all tests pass |
| 3 | `/code-review-implement-local test-fixture-synthesis-2026-05-01` | 2 commits via Ollama, all tests pass |

The three implementer commands should produce semantically identical results given the same parent synthesis. Wall-clock time will differ (Claude faster for trivial unit, Ollama slower because of cold-start).

- [ ] **Step 3: Verify the implementer session_ids are inspectable**

After each run completes, the final summary prints `Review context session: implement-test-fixture-synthesis-2026-05-01`. Verify it's resumable:

```
mcp__review-context__review_resume_session(session_id="implement-test-fixture-synthesis-2026-05-01")
mcp__review-context__review_read_artifact(session_id="implement-test-fixture-synthesis-2026-05-01", artifact_keys=["phase1/verified_plan", "phase2/unit_1_diff", "phase4/unit_1_commit_sha"])
```

Expected: artifacts return non-null content; verified plan shows the 2 actionable units; phase2 diff shows the multiply() addition; phase4 commit_sha matches a real git commit on the implementer branch.

---

### Task 5.2: Document the test fixture for reuse

**Files:**
- Create: `multi_agent/docs/superpowers/test-fixtures/cri-fixture.md`

A short doc so future iterations of the implementer (or new contributors) can re-run the fixture verification without rebuilding it.

- [ ] **Step 1: Write the fixture documentation**

Create `multi_agent/docs/superpowers/test-fixtures/cri-fixture.md` with this content:

```markdown
# /code-review-implement Test Fixture

Synthetic small Python project + pre-populated review-context session for end-to-end testing of the three `/code-review-implement` variants.

## Setup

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

## Synthetic synthesis content

Stored as `phase4/synthesis` artifact under session_id `test-fixture-synthesis-2026-05-01`. The synthesis recommends two units: add `multiply()` to app.py, add corresponding tests. Both `verified` per the verifier's expected classification.

(See `docs/superpowers/plans/2026-05-01-code-review-implement.md` Task 2.3 for the exact markdown content of the synthesis artifact.)

## Reset between runs

```bash
cd /tmp/cri_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-implement/test-fixture-synthesis-2026-05-01 2>/dev/null || true
```

## Expected outcome (any of the 3 variants)

- 2 commits land on a `code-review-implement/...` branch
- `multiply()` function added to `app.py`
- 2 new tests added to `tests/test_app.py`
- `pytest -x` returns 4/4 passing
- The implementer session_id `implement-test-fixture-synthesis-2026-05-01` is resumable and contains all phase artifacts
```

- [ ] **Step 2: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add docs/superpowers/test-fixtures/cri-fixture.md
git commit -m "docs: add test fixture for /code-review-implement family

Reusable end-to-end verification fixture. Small Python project + pre-populated
review-context synthesis session, verified to exercise all three implementer
variants (Claude / Hybrid / Local) producing semantically identical results."
```

---

## Self-Review Notes

**Spec coverage:**
- Phase 0 (pre-flight): Tasks 1.6 (permissions), 2.1 (orchestrator includes pre-flight steps), 1.3 (test runner detection)
- Phase 1 (verification): Task 1.4 (verifier prompt), 2.1 (orchestrator integrates it)
- Phase 2 (implementer): Task 1.5 (implementer prompt), 1.2 (apply_edit_blocks helper), 2.1/3.1/4.2 (per-variant orchestration)
- Phase 3 (test runner): Task 1.3 (detect_test_runner), 2.1 (orchestrator runs the command)
- Phase 4 (commit): Task 2.1 (orchestrator commit step), 1.6 (git permissions)
- Safety constraints: Task 2.1 prompt explicitly enumerates them; Task 1.6 permits only the specific git/test commands needed
- Per-variant dispatch: Stage 2 (Claude), Stage 3 (Hybrid), Stage 4 (Local) — each isolated with diff-style derivation
- Decision log D1-D9: encoded in implementation choices throughout

**Type/name consistency:**
- `phase1/verified_plan`, `phase2/unit_<N>_diff`, `phase3/unit_<N>_test_log`, `phase4/unit_<N>_commit_sha` — used identically across Tasks 2.1, 3.1, 4.2
- `implement-<parent_session_id>` session naming — Tasks 2.1, 3.1, 4.2, 5.1
- `apply_edit_blocks.sh` JSON output schema (`{old, new}` array) — Tasks 1.2 (definition), 3.1 / 4.2 (consumers)
- `detect_test_runner.sh` output strings (`pytest -x`, `cargo test --no-fail-fast`, `none`) — Tasks 1.3 (definition), 2.1 (consumer)
