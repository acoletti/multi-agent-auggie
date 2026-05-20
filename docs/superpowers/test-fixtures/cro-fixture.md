# /code-review-ollama Test Fixture

Synthetic small Python project + offline-mode validator stub for testing `/code-review-ollama` end-to-end and the `verify_cro_run.sh`/`compare_cro_vs_cr.sh` validators offline.

## Setup (creates the fixture from scratch)

```bash
mkdir -p /tmp/cro_test_fixture/tests
cd /tmp/cro_test_fixture
git init -q && git config user.email "test@test.local" && git config user.name "Test"

cat > pyproject.toml <<'EOF'
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
EOF

cat > app.py <<'EOF'
def divide(a, b):
    """Divide a by b. Returns the quotient."""
    return a / b   # GAP: no validation that b != 0; raises ZeroDivisionError silently

def normalize(name):
    """Lowercase and strip a name."""
    return name.lower().strip()   # GAP: no validation that name is a string; AttributeError on None

if __name__ == "__main__":
    print(divide(10, 2))
    print(normalize("  Hello  "))
EOF

cat > tests/test_app.py <<'EOF'
from app import divide, normalize

def test_divide_basic():
    assert divide(10, 2) == 5

def test_normalize_basic():
    assert normalize("  Hello  ") == "hello"
EOF

git add -A && git commit -q -m "initial: synthetic fixture with input-validation gaps"
```

Verify pytest works:

```bash
cd /tmp/cro_test_fixture && pytest -x 2>&1 | tail -3
```

Expected: `2 passed`.

## Snapshot (pre-populating verifier stubs for offline tests)

The validator script `verify_cro_run.sh --offline <session_id>` reads from `/tmp/cro_meta_verification.<session_id>.json` instead of the live MCP blackboard. Create stubs to exercise the validator without launching a real `ollama launch claude` session.

### Synthetic ollama-launch session

```bash
SID="cro-test-fixture-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID.json" <<'JSON'
{
  "schema_version": 1,
  "command": "/code-review-ollama",
  "launch_mode": "ollama",
  "ollama_version": "0.22.1",
  "claude_code_version": "2.1.126",
  "anthropic_base_url": "http://localhost:11434",
  "backing_model": {
    "name": "qwen3.6:35b-a3b-coding-bf16",
    "parameter_size": "35B",
    "quantization": "bf16",
    "num_ctx": 262144,
    "num_ctx_source": "model_info.qwen3_5_moe.context_length"
  },
  "phases": {
    "phase1_retrieval": { "status": "ok", "session_id": "fixture-2026-05-03" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok" }
  },
  "token_budgets_applied": { "planning": 12000, "debate": 6000, "synthesis": 6000 },
  "broker_fallbacks": { "phase2_3": 0, "phase3_4": 0 },
  "model_swaps_detected": 0,
  "preflight_warnings": [],
  "timestamp": "2026-05-03T12:34:56Z"
}
JSON
```

### Synthetic anthropic-launch session (for cross-mode parity)

```bash
SID_AN="cro-test-fixture-anthropic-2026-05-03"
cat > "/tmp/cro_meta_verification.$SID_AN.json" <<'JSON'
{
  "schema_version": 1,
  "command": "/code-review",
  "launch_mode": "anthropic",
  "ollama_version": null,
  "claude_code_version": "2.1.126",
  "anthropic_base_url": null,
  "backing_model": null,
  "phases": {
    "phase1_retrieval": { "status": "ok", "session_id": "fixture-anthropic-2026-05-03" },
    "phase2_plans": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase3_debates": {
      "expected": ["claude","implementer","augment","researcher"],
      "produced": ["claude","implementer","augment","researcher"],
      "failed":   []
    },
    "phase4_synthesis": { "status": "ok" }
  },
  "token_budgets_applied": null,
  "timestamp": "2026-05-03T12:34:56Z"
}
JSON
```

## Invocation

### Real /code-review-ollama run (requires Ollama-launched Claude Code)

```bash
# In a fresh terminal:
ollama launch claude --model qwen3.6:35b-a3b-coding-bf16
# In the launched Claude Code session, navigate to /tmp/cro_test_fixture and run:
/code-review-ollama Review app.py for input validation gaps and propose tests for any edge cases the current tests miss.
```

### Real /code-review run (Anthropic API for parity comparison)

```bash
# In a normal Claude Code session (no ANTHROPIC_BASE_URL override):
cd /tmp/cro_test_fixture
/code-review Review app.py for input validation gaps and propose tests for any edge cases the current tests miss.
```

Both commands print a session_id banner at the end of synthesis. Capture them:

```
Review context session: <ollama_session_id>      # from /code-review-ollama
Review context session: <anthropic_session_id>   # from /code-review
```

To convert a real session into an offline stub for the validators:
- In a Claude session, call `mcp__review-context__review_read_artifact(session_id="<sid>", artifact_keys=["meta/verification"])`.
- Save the returned value to `/tmp/cro_meta_verification.<sid>.json`.

## Assertions

### Single-session validation

```bash
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/verify_cro_run.sh" --offline cro-test-fixture-2026-05-03
```

Expected: `verify_cro_run[cro-test-fixture-2026-05-03]: all assertions pass (launch_mode=ollama, p2=4, p3=4)`, exit 0.

### Cross-mode parity

```bash
"/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/scripts/compare_cro_vs_cr.sh" \
    cro-test-fixture-2026-05-03 \
    cro-test-fixture-anthropic-2026-05-03
```

Expected: `compare: parity OK (...)`, exit 0.

### Negative cases

| Mutation to stub | Expected verifier behavior |
|------------------|----------------------------|
| `schema_version` removed or != 1 | exit 1, "schema_version != 1" |
| `phase2_plans.produced` reduced to 2 entries | exit 1, "phase2_plans.produced quorum failed (got 2 of 4 — need >= 3)" |
| `phase4_synthesis.status` = "failed" | exit 1, "phase4_synthesis.status != ok (got 'failed')" |
| `launch_mode` = "ollama" but `backing_model.num_ctx` = "32768" (string) | exit 1, "backing_model.num_ctx not integer" |
| `launch_mode` = "ollama" but `backing_model.quantization` = "" | exit 1, "backing_model.quantization empty under ollama launch_mode" |

## Reset between runs

```bash
cd /tmp/cro_test_fixture
git checkout main 2>/dev/null || git checkout master
git branch -D code-review-ollama/* 2>/dev/null || true
rm -f /tmp/cro_meta_verification.cro-test-fixture-*.json
rm -f /tmp/code-review-ollama.lock
```

## Variant-specific verification

- **Recommended backing model:** `qwen3.6:35b-a3b-coding-bf16` (~70 GB MoE; consistent with /code-review-implement family).
- **Expected wall-clock per phase on M3 Max 128 GB:** Phase 1 (Claude retrieval inside Ollama context) ~30-90 s; Phase 2 (4 parallel Ollama agents serialized at daemon) ~2-5 min; Phase 3 ~2-4 min; Phase 4 ~1-2 min. Total ~6-12 min per fixture run.
- **Quantization sensitivity:** capture `parameter_size` + `quantization` in `meta/verification` so quantization-correlated bugs (precedent: MEMORY.md docstring-indent under qwen3.6:27b-coding-nvfp4) are reproducible.
- **Optional non-thinking variant:** create `qwen3.6:35b-a3b-coding-bf16-nothink` Modelfile with `PARAMETER think false` baked in; reduces strip workload but not strictly required (3-pattern strip + assertion handles thinking-mode models).
- **`/api/ps` may return empty `parameter_size` and `quantization`** for some models on Ollama 0.22.1+ (observed for `qwen3.6:35b-a3b-coding-bf16`). The validator's "non-empty" check will fail in offline mode unless the stub is hand-edited; in real CRO runs the orchestrator should fall back to extracting these from `/api/show` `details` if `/api/ps` `details` is empty.

## Why a fixture exists

`/code-review-ollama` operates on real Ollama processes and writes real blackboard artifacts. The fixture isolates testing so the validators (`verify_cro_run.sh`, `compare_cro_vs_cr.sh`) can be exercised without pollution and without requiring a live `ollama launch claude` session every time. Reuse the offline stubs across iterations of validator changes.
