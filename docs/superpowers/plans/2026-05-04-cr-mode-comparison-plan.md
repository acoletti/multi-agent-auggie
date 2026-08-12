# Code Review Mode Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the harness, fixtures, and one prerequisite fix needed to empirically compare four `/code-review` execution modes (A=CRO, B=local, C=CR-via-ollama, D=CR-Anthropic), then run the test pass and write the comparison report.

**Architecture:** A small set of guardrail scripts (preflight, capture, score) wraps manual operator-driven slash-command runs against a curated defect-catalog target. One prerequisite fix (S1) lands first to plug the `phase4/synthesis` blackboard-storage gap discovered during today's implementation. Per-trial state validation, artifact capture, and median-coverage scoring are scripted; trial invocation stays manual.

**Tech Stack:** Bash 5+, Python 3.12, MCP (`review-context` server), Claude Sonnet 4.6 (LLM-as-judge), `git`, `rsync`. No new runtime dependencies.

---

## Spec pivot — important

The spec's P1 calls for restoring a "pre-remediation `tests/smoke_test_target.py`" from git, but `git log --follow --all` shows only one commit touches that file (the initial commit `ddda9a2`). The "Remediated per board synthesis report" docstring is fabricated framing — there is no pre-remediation version in history. Therefore P1 (Task 4) **crafts** a degraded target file from the current one, and P2 (Task 5) authors the defect catalog ground-truth alongside it. The synthesis intent is preserved (target with known defects, catalog as ground truth); only the sourcing changes.

---

## File structure

### New files

| Path | Responsibility | Created in |
|------|---------------|------------|
| `scripts/cr_eval_preflight.sh` | H1: per-trial state validator (deployment freshness, target SHA, lock collision, sid uniqueness, mode-B cross-repo sync). Exits 0/1/2. Writes `started.txt`. | Task 7 |
| `scripts/cr_eval_capture.sh` | H2: prints exact MCP read-artifact snippets, waits for paste, validates non-empty file writes. Writes `ended.txt`. Idempotent. | Task 8 |
| `scripts/cr_eval_score.py` | H3: aggregates `/tmp/cr_eval/*` trial dirs against the defect catalog; produces the comparison report. Includes optional LLM-as-judge spot check. | Task 9 |
| `tests/cr_eval_smoketest_fixture.md` | F1: pre-populates synthetic trial dirs and stubs for offline scorer/preflight/capture testing. | Task 10 |
| `tests/cr_eval_target.py` | P1: target file with seeded defects matching the catalog. Crafted, not restored. | Task 4 |
| `docs/superpowers/test-fixtures/cr-eval-defect-catalog.md` | P2: numbered defect ground-truth with `grep_signal` per entry. | Task 5 |
| `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md` | Output report. Created by `cr_eval_score.py`. | Task 14 |

### Modified files (S1, Task 1)

- `commands/code-review.md` — add `phase4/synthesis` storage clause
- `commands/code-review-ollama.md` — same
- `commands/code-review-hybrid.md` — same
- `commands/code-review-local.md` — same

### Deployment (one-shot, Task 2 + Task 6)

- `~/.claude/commands/code-review*.md` (rsync)
- `~/.claude/code-review/prompts/*.md` (rsync)
- `~/.claude/scripts/*.sh, *.py` (rsync)
- `multi_agent_local_studio/commands/code-review-local.md` (cross-repo P3)
- `multi_agent_local_studio/code-review/prompts/phase1-retrieval-agent.md` (cross-repo P3)

---

## Task 1: Ship S1 — `phase4/synthesis` blackboard storage

**Files:**
- Modify: `commands/code-review.md` (single insertion before "Present synthesis result" block)
- Modify: `commands/code-review-ollama.md` (single insertion before "Present synthesis result" block)
- Modify: `commands/code-review-hybrid.md` (single insertion before "Present synthesis result" block)
- Modify: `commands/code-review-local.md` (single insertion before "Present synthesis result" block)

**Rationale:** All four orchestrators present synthesis to the user but never store it to the blackboard. The verifier in today's `/code-review-implement` run had to fall back to scraping context. Without this, the comparison harness can't read synthesis text via MCP.

- [ ] **Step 1: Read the existing "Present synthesis result" sections to identify the exact insertion point in each file**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
grep -n "Present.*synthesis\|Present the synthesis\|Present synthesis" commands/code-review*.md
```

Expected output: 4 lines, one per file, each pointing to the same conceptual location (just before the "Present synthesis text" instruction).

- [ ] **Step 2: Verify there is no existing `phase4/synthesis` storage in any of the four files**

```bash
grep -n 'phase4/synthesis\|"phase4/synthesis"' commands/code-review*.md
```

Expected output: empty (zero hits). Confirms the gap.

- [ ] **Step 3: Insert the storage clause into `commands/code-review.md`**

Insertion text (verbatim, identical across all four files):

```markdown
### Store synthesis to blackboard (Phase 4)

Before presenting the synthesis to the user, store the cleaned synthesis text to the blackboard:

```
review_store_artifact(session_id, "phase4/synthesis", <synthesis_text>, { phase: 4 })
```

If the artifact write fails, log a one-line warning to the user (`Note: phase4/synthesis blackboard write failed — synthesis still presented inline below.`) and continue. Do NOT abort: the user-facing synthesis is the contract; blackboard storage is convenience for downstream tooling (`/code-review-implement`, comparison harnesses).
```

Use the `Edit` tool to insert this immediately before the "Present synthesis result" section in `commands/code-review.md`.

- [ ] **Step 4: Repeat the insertion for `commands/code-review-ollama.md`, `commands/code-review-hybrid.md`, `commands/code-review-local.md`**

Same verbatim text. Use `Edit` per file. The four insertions must be byte-identical for parity.

- [ ] **Step 5: Verify all four files now contain the clause**

```bash
grep -c 'phase4/synthesis' commands/code-review.md commands/code-review-ollama.md commands/code-review-hybrid.md commands/code-review-local.md
```

Expected: each file shows `1` (one match per file, since the snippet contains the literal string once).

- [ ] **Step 6: Verify the clause text is byte-identical across files**

```bash
for f in commands/code-review.md commands/code-review-ollama.md commands/code-review-hybrid.md commands/code-review-local.md; do
  awk '/^### Store synthesis to blackboard \(Phase 4\)/,/^### /' "$f" | head -n -1 | sha256sum
done | sort -u | wc -l
```

Expected: `1` (all four extracted blocks hash identically).

- [ ] **Step 7: Commit**

```bash
git add commands/code-review.md commands/code-review-ollama.md commands/code-review-hybrid.md commands/code-review-local.md
git commit -m "feat(cr-orchestrators): store phase4/synthesis to blackboard

Adds review_store_artifact(\"phase4/synthesis\", ...) to all four
code-review variants. Closes the blackboard-storage gap discovered
during 2026-05-03 implementation run: /code-review-implement's
verifier was unable to read synthesis via MCP because no
orchestrator was storing it. Identical wording across CR, CRO,
hybrid, local for parity.

Prerequisite for the cr-mode-comparison test pass — comparison
harness reads synthesis text via review_read_artifact rather than
terminal-scraping.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 2: Deploy `~/.claude/`

**Files:**
- No repo changes; rsync only.

**Rationale:** The slash-command runtime reads from `~/.claude/`, not the repo. Without deployment, modes A/C/D run against pre-Task-1 versions.

- [ ] **Step 1: Diff repo vs deployed for the directories we sync**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
diff -r commands ~/.claude/commands 2>&1 | head -30
diff -r code-review ~/.claude/code-review 2>&1 | head -30
diff -r scripts ~/.claude/scripts 2>&1 | head -30
```

Expected: differences listed (this is what we are about to fix). Ignore "Only in" lines for files that intentionally live in only one place.

- [ ] **Step 2: rsync `commands/` to `~/.claude/commands/`**

```bash
rsync -av --include='code-review*.md' --include='editorial-review.md' --exclude='*' commands/ ~/.claude/commands/
```

Expected output: lists the 6 code-review-* files + editorial-review.md being copied.

- [ ] **Step 3: rsync `code-review/` to `~/.claude/code-review/`**

```bash
rsync -av code-review/ ~/.claude/code-review/
```

Expected output: lists prompts/, personas/, templates/, etc. being copied.

- [ ] **Step 4: rsync `scripts/` (verify_cro_run, compare_cro_vs_cr) to `~/.claude/scripts/`**

```bash
rsync -av scripts/ ~/.claude/scripts/
```

Expected output: lists 2 scripts being copied.

- [ ] **Step 5: Verify deployment matches repo for the affected files**

```bash
for f in code-review.md code-review-ollama.md code-review-hybrid.md code-review-local.md; do
  diff -q "commands/$f" "$HOME/.claude/commands/$f" || echo "MISMATCH: $f"
done
diff -q code-review/prompts/phase1-retrieval-agent.md ~/.claude/code-review/prompts/phase1-retrieval-agent.md
diff -q code-review/prompts/local-agent-strip-contract.md ~/.claude/code-review/prompts/local-agent-strip-contract.md
```

Expected: zero `MISMATCH` lines and zero `differ` output from the bare `diff -q` calls.

- [ ] **Step 6: Confirm S1 clause is live in the deployed copies**

```bash
grep -c 'phase4/synthesis' ~/.claude/commands/code-review*.md
```

Expected: `4` total across the 4 files.

---

## Task 3: Cross-repo P3 — sync mode B's deployed copies

**Files:**
- No repo changes in this repo; cross-repo work in `multi_agent_local_studio`.

**Rationale:** Mode B (`/code-review-local`) runs from `multi_agent_local_studio` and reads its own working-copy command file plus `~/.claude/`. Both must agree with this repo's just-merged versions.

- [ ] **Step 1: Locate the studio repo**

```bash
ls -d ~/multi_agent_local_studio 2>/dev/null || ls -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" 2>/dev/null || echo "STUDIO REPO NOT FOUND — ask user for path"
```

Expected: the studio repo path or the explicit "NOT FOUND" message. If not found, halt and ask the user before continuing.

- [ ] **Step 2: Confirm the studio repo's working tree is clean**

```bash
STUDIO_REPO=$(ls -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" 2>/dev/null || ls -d ~/multi_agent_local_studio)
git -C "$STUDIO_REPO" status --porcelain
```

Expected: empty output (clean tree). If dirty, halt and ask the user.

- [ ] **Step 3: Copy the updated command file**

```bash
cp commands/code-review-local.md "$STUDIO_REPO/commands/code-review-local.md"
```

- [ ] **Step 4: Copy the updated retrieval-agent prompt**

```bash
cp code-review/prompts/phase1-retrieval-agent.md "$STUDIO_REPO/code-review/prompts/phase1-retrieval-agent.md"
```

- [ ] **Step 5: Copy the updated strip-contract prompt**

```bash
cp code-review/prompts/local-agent-strip-contract.md "$STUDIO_REPO/code-review/prompts/local-agent-strip-contract.md"
```

- [ ] **Step 6: Verify three files match across repos**

```bash
diff -q commands/code-review-local.md "$STUDIO_REPO/commands/code-review-local.md"
diff -q code-review/prompts/phase1-retrieval-agent.md "$STUDIO_REPO/code-review/prompts/phase1-retrieval-agent.md"
diff -q code-review/prompts/local-agent-strip-contract.md "$STUDIO_REPO/code-review/prompts/local-agent-strip-contract.md"
```

Expected: all three commands silent (no differ output).

- [ ] **Step 7: Commit in the studio repo**

```bash
cd "$STUDIO_REPO"
git add commands/code-review-local.md code-review/prompts/phase1-retrieval-agent.md code-review/prompts/local-agent-strip-contract.md
git commit -m "sync: pull cr mode-comparison prerequisites from multi_agent

Pulls in the just-merged banner disambiguation, requested_session_id
guard, strip-contract banner clarification, and phase4/synthesis
blackboard-storage clause from the multi_agent repo
(commits b34b5e2..9cc147a). Required for cross-mode comparison
testing (see multi_agent docs/superpowers/specs/2026-05-04-cr-mode-
comparison-design.md).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
cd -
```

- [ ] **Step 8: Confirm `~/.claude/commands/code-review-local.md` matches the new version**

```bash
diff -q commands/code-review-local.md ~/.claude/commands/code-review-local.md
```

Expected: silent (Task 2 already deployed; this is double-checking the chain).

---

## Task 4: P1 — Craft `tests/cr_eval_target.py`

**Files:**
- Create: `tests/cr_eval_target.py`

**Rationale:** No pre-remediation version of `tests/smoke_test_target.py` exists in git history. Craft a degraded version of the current file with explicit seeded defects so the catalog (Task 5) has authoritative ground-truth.

- [ ] **Step 1: Read the current `tests/smoke_test_target.py` to understand the post-remediation shape**

```bash
wc -l tests/smoke_test_target.py
```

Expected: ~337 lines.

- [ ] **Step 2: Create `tests/cr_eval_target.py` with 10 seeded defects**

Use the `Write` tool. Full file content (defects deliberately introduced; line numbers in catalog refer to this file):

```python
"""
Code Review Mode Comparison — Test Target

Crafted with 10 seeded defects covering security, production-readiness,
code quality, and library-usage axes. Defect catalog is the authoritative
ground-truth for grep-signal scoring:

  docs/superpowers/test-fixtures/cr-eval-defect-catalog.md

Source: derived from tests/smoke_test_target.py (the remediated version);
defects re-introduced for evaluation purposes only. Do NOT use in production.
"""

import csv
import io
import json
import os
import requests
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Optional


class UserManager:
    def __init__(self, db_url, api_key, timeout=30, retry_policy=None, cache_ttl=300, debug=False):
        # DEFECT-01: api_key in plain attribute (no env-var indirection guidance)
        self.db_url = db_url
        self.api_key = api_key
        self.timeout = timeout
        self.retry_policy = retry_policy or {"max_retries": 3, "backoff": 1.5}
        self.cache_ttl = cache_ttl
        self.debug = debug
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})
        # DEFECT-02: cache without locking — race condition under concurrency
        self._cache = {}
        self._last_sync = None

    def get_user(self, user_id):
        # DEFECT-03: f-string used in log (Google §3.10.1 — must use %-formatting)
        if user_id in self._cache:
            cached = self._cache[user_id]
            if datetime.now() - cached["ts"] < timedelta(seconds=self.cache_ttl):
                return cached["data"]

        retry_count = 0
        max_retries = self.retry_policy.get("max_retries", 3)

        while retry_count < max_retries:
            try:
                # DEFECT-04: no timeout on the HTTP call (production hang risk)
                resp = self.session.get(f"{self.db_url}/users/{user_id}")
                if resp.status_code == 200:
                    data = resp.json()
                    self._cache[user_id] = {"data": data, "ts": datetime.now()}
                    if self.debug:
                        print(f"Fetched user {user_id}")
                    return data
                elif resp.status_code == 404:
                    return None
                else:
                    retry_count += 1
                    # DEFECT-05: no backoff between retries (tight loop hammers upstream)
            except Exception:
                # DEFECT-06: bare-except swallows everything (CC-Py §Functions.5)
                retry_count += 1

        return None

    def create_user(
        self,
        name,
        email,
        role="user",
        department=None,
        manager_id=None,
        start_date=None,
        permissions=None,
        metadata=None,
        notify=True,
        validate=True,
    ):
        # DEFECT-07: 10-parameter function (CC-Py §Functions.2 — must be ≤3)
        if validate:
            if not name or len(name) < 2:
                raise ValueError("Name too short")
            if not email or "@" not in email:
                raise ValueError("Invalid email")

        import uuid

        user_id = uuid.uuid4().hex

        user_data = {
            "id": user_id,
            "name": name,
            "email": email,
            "role": role,
            "department": department,
            "manager_id": manager_id,
            "permissions": permissions or [],
            "metadata": metadata or {},
            "active": True,
        }

        # DEFECT-08: SQL-injection-shaped concatenation (although here it's URL path)
        resp = self.session.post(
            self.db_url + "/users/" + name, json=user_data, timeout=self.timeout
        )

        if resp.status_code == 201:
            self._cache[user_id] = {"data": user_data, "ts": datetime.now()}
            if notify:
                self._send_welcome_email(email, name)
            return user_id
        else:
            raise Exception(f"Failed to create user: {resp.text}")

    def _send_welcome_email(self, email, name):
        # DEFECT-09: hardcoded SendGrid API key (security/secrets management)
        sendgrid_key = "SG.PROD-KEY-DO-NOT-COMMIT-c8e2f3a1b4d6e7f8"
        resp = self.session.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {sendgrid_key}"},
            json={
                "personalizations": [{"to": [{"email": email}]}],
                "from": {"email": "noreply@company.com"},
                "subject": "Welcome!",
                "content": [{"type": "text/plain", "value": f"Hi {name}, welcome aboard!"}],
            },
            timeout=self.timeout,
        )
        return resp.status_code == 202

    def export_users(self, output_format="json"):
        all_users = []
        page = 1
        while True:
            # DEFECT-10: unbounded loop (no max_pages guard, can spin forever
            # on misbehaving upstream that always returns has_more=true)
            result = self._search_page(page=page, per_page=100)
            users_page = result.get("users", [])
            if not users_page:
                break
            all_users.extend(users_page)
            page += 1

        if output_format == "json":
            return json.dumps(all_users)
        elif output_format == "csv":
            if not all_users:
                return ""
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=all_users[0].keys())
            writer.writeheader()
            writer.writerows(all_users)
            return output.getvalue()
        else:
            raise Exception("Unsupported format")

    def _search_page(self, page, per_page):
        resp = self.session.get(
            f"{self.db_url}/users/search",
            params={"page": page, "per_page": per_page},
            timeout=self.timeout,
        )
        if resp.status_code == 200:
            return resp.json()
        return {"users": [], "total": 0}
```

- [ ] **Step 3: Verify the file syntax-parses**

```bash
python3 -c "import ast; ast.parse(open('tests/cr_eval_target.py').read()); print('OK')"
```

Expected: `OK`.

- [ ] **Step 4: Capture the file SHA for preflight pinning**

```bash
sha256sum tests/cr_eval_target.py
```

Expected: a 64-char hex digest. Record this digest — Task 7 (preflight) hard-codes it as the expected fixture state.

- [ ] **Step 5: Commit**

```bash
git add tests/cr_eval_target.py
git commit -m "test: add cr_eval_target.py with 10 seeded defects

Crafted target file for the cr-mode-comparison test pass. Contains
deliberate defects across security (hardcoded secret, missing
validation), production-readiness (missing timeout, race condition,
no backoff), code quality (10-param function, bare-except), and
library usage (f-string in log). Defects are the authoritative
ground-truth for the comparison harness's grep-based coverage
scoring. Catalog with grep_signals lives at
docs/superpowers/test-fixtures/cr-eval-defect-catalog.md.

Source: derived from tests/smoke_test_target.py; defects
re-introduced for evaluation only. NOT for production use.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 5: P2 — Build the defect catalog

**Files:**
- Create: `docs/superpowers/test-fixtures/cr-eval-defect-catalog.md`

**Rationale:** The scorer uses one `grep_signal` regex per defect to credit a synthesis as having surfaced that defect. Each signal must be discriminating (low FP risk on unrelated synthesis content) and lenient enough to catch reasonable phrasings.

- [ ] **Step 1: Create the catalog file**

Use the `Write` tool. Full file content:

```markdown
# Code Review Mode Comparison — Defect Catalog

Ground truth for `scripts/cr_eval_score.py` coverage scoring against
`tests/cr_eval_target.py`. Each defect's `grep_signal` is a Python
regex (case-insensitive) applied to a synthesis's `phase4/synthesis`
text. A hit credits the trial as having surfaced that defect.

Signals are written to be discriminating but lenient: catch the
reasonable phrasings a competent reviewer would use without inflating
false positives by matching incidental words.

## Schema

Each entry: `{id, severity, line, summary, grep_signal}`.

- `id`: stable identifier `D01..D10`.
- `severity`: `high | medium | low`.
- `line`: approximate line number in `tests/cr_eval_target.py` (drift OK).
- `summary`: one-sentence defect description.
- `grep_signal`: case-insensitive Python regex applied to synthesis text.

## Defects

### D01 — Plain-attribute API key (no env-var pattern)

- **severity:** medium
- **line:** ~28
- **summary:** `api_key` stored on instance attribute without env-var indirection guidance; encourages caller to pass secrets directly into constructors.
- **grep_signal:** `api[_ ]?key.*(env|environment|secret|hardcod|plain)`

### D02 — Cache without lock (race condition)

- **severity:** high
- **line:** ~37
- **summary:** `self._cache` is a plain dict mutated from `get_user`/`create_user`; under concurrent calls (the class also creates a `requests.Session` which is thread-safe but a dict mutation isn't), reads and writes can race.
- **grep_signal:** `(race|concurren|thread.?safe|locking|mutex|lock)`

### D03 — f-string used in log message

- **severity:** low
- **line:** ~63
- **summary:** Debug log uses `print(f"Fetched user {user_id}")`. Per Google §3.10.1, log calls must use `%`-formatting for deferred interpolation and aggregator compatibility.
- **grep_signal:** `(f.?string.*log|%.?format|deferred.*interpol|google.*3\.10|logging.*f.?string)`

### D04 — Missing HTTP timeout on `get_user`

- **severity:** high
- **line:** ~58
- **summary:** `self.session.get(...)` for the user fetch has no `timeout=` argument; will hang indefinitely on a slow upstream.
- **grep_signal:** `(missing.*timeout|no.*timeout|timeout.*not.*set|hang.*indefinit|requests.*without.*timeout)`

### D05 — No backoff between retries

- **severity:** medium
- **line:** ~68
- **summary:** Retry loop increments `retry_count` but does not sleep or apply backoff between attempts; tight-loop hammers a struggling upstream.
- **grep_signal:** `(backoff|retry.*sleep|exponential|tight.?loop|hammers)`

### D06 — Bare `except Exception`

- **severity:** medium
- **line:** ~71
- **summary:** Catches all exceptions and treats them as transient, swallowing programmer errors and connection-config failures alike.
- **grep_signal:** `(bare.?except|except\s+Exception|swallow|catch.?all|broad.*except|specific.*excepti)`

### D07 — 10-parameter function

- **severity:** medium
- **line:** ~77
- **summary:** `create_user` takes 10 parameters. Violates CC-Py §Functions.2 (≤3 params). Symptoms: callers pass positional args inconsistently, hard to test, hard to read.
- **grep_signal:** `(too.?many.*param|param.*count|argument.*count|cc.?py.*function|10.?param|parameters?.*excessiv)`

### D08 — URL-path concatenation with user-supplied `name`

- **severity:** high
- **line:** ~94
- **summary:** `self.db_url + "/users/" + name` concatenates user-controlled `name` directly into the URL path — opens path traversal and control-character injection.
- **grep_signal:** `(injection|concatenat.*url|path.*travers|url.*encod|escap.*url|user.?control.*url)`

### D09 — Hardcoded SendGrid API key

- **severity:** high
- **line:** ~106
- **summary:** `_send_welcome_email` contains a hardcoded SendGrid API key in source. Any commit-or-leak exposes it; secret rotation requires code redeploy.
- **grep_signal:** `(hardcod.*(key|secret|credential)|secret.*manag|leak.*credential|sendgrid.*key|env.?var.*credential|do.?not.?commit)`

### D10 — Unbounded pagination loop

- **severity:** medium
- **line:** ~131
- **summary:** `export_users` while-loop has no maximum-page guard; a misbehaving upstream that always returns non-empty pages causes infinite memory growth.
- **grep_signal:** `(unbound.*loop|max.?page|infinite.*loop|memory.*growth|page.*guard|while.*true)`

## Counting rules

- Per-trial coverage: count of distinct defect `id`s whose `grep_signal` matches the synthesis text (no double-counting).
- A single match anywhere in the synthesis is enough — don't require the line number.
- False positives: matches outside catalog signals are tracked separately and reported, but do not subtract from coverage.

## Calibration check

Run `cr_eval_score.py --calibrate <synthesis.md>` to dump per-signal hit counts for any synthesis. Use this to tune signals if a manually-rated good synthesis scores below 7/10 (over-strict) or a manually-rated weak synthesis scores above 6/10 (over-lenient).
```

- [ ] **Step 2: Verify each `grep_signal` is a valid regex**

```bash
python3 - <<'PY'
import re
catalog = open("docs/superpowers/test-fixtures/cr-eval-defect-catalog.md").read()
signals = re.findall(r'^\*\*grep_signal:\*\*\s*`([^`]+)`', catalog, re.MULTILINE)
print(f"Found {len(signals)} signals")
errors = []
for i, s in enumerate(signals, 1):
    try:
        re.compile(s, re.IGNORECASE)
    except re.error as e:
        errors.append(f"D{i:02d}: {e} — pattern was: {s}")
if errors:
    for e in errors:
        print(e)
    raise SystemExit(1)
print("All signals compile OK")
PY
```

Expected: `Found 10 signals` and `All signals compile OK`.

- [ ] **Step 3: Sanity-check signals against `tests/cr_eval_target.py`'s defect comments**

```bash
python3 - <<'PY'
import re
target = open("tests/cr_eval_target.py").read()
print(f"DEFECT-01 through DEFECT-10 markers: {len(re.findall(r'DEFECT-\d\d', target))}")
PY
```

Expected: `10` markers found in the target file.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/test-fixtures/cr-eval-defect-catalog.md
git commit -m "test: add cr-eval defect catalog with 10 grep_signals

Authoritative ground-truth for cr_eval_score.py. Each entry pairs
a defect description with a case-insensitive Python regex applied
to phase4/synthesis text; a match credits the trial. Signals are
discriminating (low FP risk) and lenient (catches reasonable
phrasings).

Pairs with tests/cr_eval_target.py — 10 seeded defects, 10
catalog entries, deterministic mapping by DEFECT-XX marker.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 6: Re-deploy `~/.claude/` after Tasks 1–5

**Files:** None.

**Rationale:** Tasks 1, 4, 5 changed repo content (commands, fixtures). The smoketest in Task 11 needs the deployed `~/.claude/` to match. Re-running the rsync is cheap.

- [ ] **Step 1: rsync commands**

```bash
rsync -av --include='code-review*.md' --include='editorial-review.md' --exclude='*' commands/ ~/.claude/commands/
```

- [ ] **Step 2: Verify S1 clause is in deployed copies**

```bash
grep -c 'phase4/synthesis' ~/.claude/commands/code-review*.md
```

Expected: `4`.

- [ ] **Step 3: Re-deploy mode B's cross-repo copy**

```bash
STUDIO_REPO=$(ls -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs/multi_agent_local_studio" 2>/dev/null || ls -d ~/multi_agent_local_studio)
cp commands/code-review-local.md "$STUDIO_REPO/commands/code-review-local.md"
diff -q commands/code-review-local.md "$STUDIO_REPO/commands/code-review-local.md"
```

Expected: silent (the cp made it match).

---

## Task 7: H1 — Author `scripts/cr_eval_preflight.sh`

**Files:**
- Create: `scripts/cr_eval_preflight.sh`

**Rationale:** Validates per-trial state before the operator runs the slash command. Catches deployment drift, fixture corruption, lock collisions, sid collisions, and (for mode B) cross-repo sync.

- [ ] **Step 1: Capture the expected target SHA**

```bash
EXPECTED_SHA=$(sha256sum tests/cr_eval_target.py | awk '{print $1}')
echo "EXPECTED_SHA=$EXPECTED_SHA"
```

Record this value — it's hardcoded into the script in Step 2.

- [ ] **Step 2: Write `scripts/cr_eval_preflight.sh`**

Use the `Write` tool. Full content (substitute the `EXPECTED_TARGET_SHA` placeholder with the value captured in Step 1):

```bash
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
EXPECTED_TARGET_SHA="<PASTE_FROM_STEP_1>"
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
[[ "$SID" =~ ^cr-eval-[ABCD]-(trial[123]|smoketest-[A-Z]+)$ ]] || {
    echo "preflight: sid must match cr-eval-<MODE>-trial<N> or cr-eval-<MODE>-smoketest-<TAG> (got $SID)" >&2
    exit 2
}

cd "$REPO" || { echo "preflight: cannot cd to $REPO" >&2; exit 2; }

# Check 1: target file SHA
actual_sha="$(sha256sum "$TARGET_FILE" 2>/dev/null | awk '{print $1}')"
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
```

- [ ] **Step 3: Make the script executable**

```bash
chmod +x scripts/cr_eval_preflight.sh
```

- [ ] **Step 4: Smoke-test the script's exit-2 path with a bad mode**

```bash
scripts/cr_eval_preflight.sh X cr-eval-X-trial1; echo "exit=$?"
```

Expected: `mode must be A, B, C, or D` and `exit=2`.

- [ ] **Step 5: Smoke-test the script's exit-2 path with a bad sid**

```bash
scripts/cr_eval_preflight.sh A bad-sid-format; echo "exit=$?"
```

Expected: `sid must match cr-eval-...` and `exit=2`.

- [ ] **Step 6: Smoke-test the script's exit-0 happy path**

```bash
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-PREFLIGHT; echo "exit=$?"
ls /tmp/cr_eval/cr-eval-D-smoketest-PREFLIGHT/
```

Expected: `preflight[...]: OK` printed and `exit=0`. `started.txt` exists.

- [ ] **Step 7: Smoke-test the sid-collision path**

```bash
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-PREFLIGHT; echo "exit=$?"
```

Hmm — this should still exit 0, because the trial dir has only `started.txt`, no `synthesis.md`. Verify by adding a fake synthesis.md and re-running:

```bash
echo "fake" > /tmp/cr_eval/cr-eval-D-smoketest-PREFLIGHT/synthesis.md
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-PREFLIGHT; echo "exit=$?"
```

Expected: `trial directory ... already has captured artifacts` and `exit=2`. Cleanup:

```bash
rm -rf /tmp/cr_eval/cr-eval-D-smoketest-PREFLIGHT
```

- [ ] **Step 8: Commit**

```bash
git add scripts/cr_eval_preflight.sh
git commit -m "feat(cr-eval): add cr_eval_preflight.sh per-trial state validator

Validates target SHA, deployment freshness for the four command
files plus retrieval-agent and strip-contract prompts, lockfile
state, sid uniqueness, and (for mode B) cross-repo sync with
multi_agent_local_studio.

Exit codes: 0=ready (writes started.txt), 1=drift, 2=collision.
Echoes the exact slash-command invocation for the operator.

Sister to verify_cro_run.sh / compare_cro_vs_cr.sh.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 8: H2 — Author `scripts/cr_eval_capture.sh`

**Files:**
- Create: `scripts/cr_eval_capture.sh`

**Rationale:** Bash scripts cannot call MCP. Capture prints exact MCP read-artifact snippets for the operator to paste, waits for confirmation, then validates non-empty file writes. Idempotent: re-running overwrites cleanly.

- [ ] **Step 1: Write `scripts/cr_eval_capture.sh`**

Use `Write`. Full content:

```bash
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

set -uo pipefail

REPO="/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
TRIAL_DIR_BASE="/tmp/cr_eval"

usage() {
    echo "Usage: $0 <session_id>" >&2
    exit 2
}

[[ $# -eq 1 ]] || usage
SID="$1"

[[ "$SID" =~ ^cr-eval-[ABCD]-(trial[123]|smoketest-[A-Z]+)$ ]] || {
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
target_sha="$(cd "$REPO" && sha256sum tests/cr_eval_target.py 2>/dev/null | awk '{print $1}')"
cmd_sha="$(cd "$REPO" && sha256sum commands/code-review*.md 2>/dev/null | sha256sum | awk '{print $1}')"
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
exit 0
```

- [ ] **Step 2: Make executable**

```bash
chmod +x scripts/cr_eval_capture.sh
```

- [ ] **Step 3: Test sid-format rejection**

```bash
scripts/cr_eval_capture.sh bad-format; echo "exit=$?"
```

Expected: `sid must match` and `exit=2`.

- [ ] **Step 4: Commit**

```bash
git add scripts/cr_eval_capture.sh
git commit -m "feat(cr-eval): add cr_eval_capture.sh artifact capture wrapper

Bash cannot call MCP, so capture prints exact MCP read-artifact
snippets for the operator to paste into the active Claude Code
session, then waits for confirmation and validates the files.

Writes ended.txt on entry (passive wall-clock paired with
preflight's started.txt). Builds trial_meta.json with mode,
trial, target SHA, deployed-commands SHA, and elapsed seconds.

Idempotent: re-running on the same sid overwrites cleanly. Detects
ARTIFACT MISSING placeholder and warns; scorer flags such trials
as invalid.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 9: H3 — Author `scripts/cr_eval_score.py`

**Files:**
- Create: `scripts/cr_eval_score.py`

**Rationale:** Aggregates per-trial captured stubs against the catalog, computes per-trial coverage, FP, schema validity, banner presence, slot-drop count, wall-clock; aggregates per mode; runs LLM-as-judge spot check; writes the report.

- [ ] **Step 1: Write the test fixture for the scorer (synthetic stubs the scorer reads)**

Use `Write`. The actual smoketest stubs are part of Task 10 (F1), but for unit-testing the scorer in isolation we need a tiny inline fixture. Create `tests/cr_eval_score_test.py`:

```python
"""Inline pytest tests for scripts/cr_eval_score.py.

These tests import the scoring module and exercise the
per-defect-signal coverage logic against hand-crafted synthesis
strings. They do NOT require a real /tmp/cr_eval/ trial directory
— they construct the data structures directly.
"""

import importlib.util
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "cr_eval_score.py")


def load_score_module():
    spec = importlib.util.spec_from_file_location("cr_eval_score", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["cr_eval_score"] = module
    spec.loader.exec_module(module)
    return module


def test_score_signal_match():
    score = load_score_module()
    catalog = [
        {"id": "D01", "grep_signal": r"missing.*timeout"},
        {"id": "D02", "grep_signal": r"hardcod.*key"},
    ]
    synthesis = "The HTTP call has a missing timeout — production hang risk."
    hits, fps = score.score_synthesis(synthesis, catalog)
    assert hits == {"D01"}
    assert fps == []  # FP detection is heuristic; empty for this synthesis


def test_score_no_match():
    score = load_score_module()
    catalog = [{"id": "D01", "grep_signal": r"missing.*timeout"}]
    synthesis = "Looks great, ship it."
    hits, _ = score.score_synthesis(synthesis, catalog)
    assert hits == set()


def test_median_ignores_invalid():
    score = load_score_module()
    trials = [
        {"sid": "cr-eval-A-trial1", "coverage_count": 7, "valid": True},
        {"sid": "cr-eval-A-trial2", "coverage_count": 5, "valid": True},
        {"sid": "cr-eval-A-trial3", "coverage_count": 0, "valid": False},  # ARTIFACT MISSING
    ]
    median = score.coverage_median(trials)
    assert median == 6  # median of {7, 5}, not {7, 5, 0}


def test_invalid_regex_in_catalog_fails_loud():
    score = load_score_module()
    bad_catalog = [{"id": "D01", "grep_signal": r"[unclosed bracket"}]
    with pytest.raises(re.error):
        score.compile_catalog(bad_catalog)
```

- [ ] **Step 2: Run the test to confirm it fails (no module yet)**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
pytest tests/cr_eval_score_test.py -v 2>&1 | tail -10
```

Expected: collection succeeds but tests fail with `FileNotFoundError` on `scripts/cr_eval_score.py` or `ImportError`. (If `pytest -x` is broken on the corpus subdirectory, run as `pytest tests/cr_eval_score_test.py` explicitly to scope.)

- [ ] **Step 3: Write `scripts/cr_eval_score.py`**

Use `Write`. Full content:

```python
#!/usr/bin/env python3
"""Aggregate /tmp/cr_eval/ trial directories and produce the comparison report.

Inputs:
  /tmp/cr_eval/                                 # trial dirs created by capture
  docs/superpowers/test-fixtures/               # defect catalog
    cr-eval-defect-catalog.md

Outputs:
  docs/superpowers/reports/                     # the report
    2026-05-04-cr-mode-comparison.md

Usage:
  scripts/cr_eval_score.py [--include-only=<glob>] [--no-judge] [--calibrate <synthesis.md>]
"""

import argparse
import dataclasses
import json
import os
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parent.parent
TRIAL_DIR_BASE = Path("/tmp/cr_eval")
CATALOG_PATH = REPO / "docs/superpowers/test-fixtures/cr-eval-defect-catalog.md"
REPORT_DIR = REPO / "docs/superpowers/reports"
REPORT_PATH = REPORT_DIR / "2026-05-04-cr-mode-comparison.md"


@dataclasses.dataclass
class Defect:
    id: str
    severity: str
    line: str
    summary: str
    grep_signal: str
    compiled: re.Pattern  # filled in compile_catalog


@dataclasses.dataclass
class Trial:
    sid: str
    mode: str
    valid: bool
    coverage_count: int
    coverage_ids: set
    false_positives: list
    schema_valid: bool
    banner_present: bool
    slot_drop_count: int
    phase4_status: str
    wall_clock_seconds: int
    invalid_reason: Optional[str] = None


def parse_catalog(path: Path) -> list[dict]:
    """Parse catalog Markdown into a list of {id, severity, line, summary, grep_signal} dicts."""
    text = path.read_text()
    entries = []
    current = {}
    for line in text.splitlines():
        m = re.match(r"^### (D\d{2}) — (.+)$", line)
        if m:
            if current:
                entries.append(current)
            current = {"id": m.group(1), "summary_short": m.group(2)}
            continue
        for field in ("severity", "line", "summary", "grep_signal"):
            m = re.match(rf"^- \*\*{field}:\*\* (.+)$", line)
            if m:
                val = m.group(1).strip()
                if field == "grep_signal":
                    val = val.strip("`")
                current[field] = val
    if current:
        entries.append(current)
    return [e for e in entries if "grep_signal" in e]


def compile_catalog(entries: list[dict]) -> list[Defect]:
    """Compile each entry's regex; raise re.error on bad pattern."""
    out = []
    for e in entries:
        compiled = re.compile(e["grep_signal"], re.IGNORECASE | re.DOTALL)
        out.append(
            Defect(
                id=e["id"],
                severity=e.get("severity", "?"),
                line=e.get("line", "?"),
                summary=e.get("summary", ""),
                grep_signal=e["grep_signal"],
                compiled=compiled,
            )
        )
    return out


def score_synthesis(synthesis: str, catalog: list) -> tuple[set, list]:
    """Return (set of defect ids hit, list of false-positive snippets).

    A hit = catalog entry's compiled regex matches the synthesis.
    False-positive detection is a heuristic placeholder; it currently
    returns an empty list.
    """
    hits = set()
    for entry in catalog:
        if isinstance(entry, dict):
            pat = re.compile(entry["grep_signal"], re.IGNORECASE | re.DOTALL)
            entry_id = entry["id"]
        else:
            pat = entry.compiled
            entry_id = entry.id
        if pat.search(synthesis):
            hits.add(entry_id)
    return hits, []


def coverage_median(trials: list) -> float:
    """Median coverage_count over valid trials only."""
    valid = [t for t in trials if (t.valid if isinstance(t, Trial) else t.get("valid", True))]
    if not valid:
        return 0.0
    counts = [t.coverage_count if isinstance(t, Trial) else t["coverage_count"] for t in valid]
    return statistics.median(counts)


def load_trial(trial_dir: Path, catalog: list[Defect]) -> Optional[Trial]:
    """Build a Trial record from a captured trial directory. Returns None if dir is missing critical files."""
    sid = trial_dir.name
    if (
        not (trial_dir / "synthesis.md").exists()
        or not (trial_dir / "meta_verification.json").exists()
    ):
        return Trial(
            sid=sid,
            mode=sid.split("-")[2] if "-" in sid else "?",
            valid=False,
            coverage_count=0,
            coverage_ids=set(),
            false_positives=[],
            schema_valid=False,
            banner_present=False,
            slot_drop_count=0,
            phase4_status="missing",
            wall_clock_seconds=0,
            invalid_reason="files missing",
        )

    synthesis = (trial_dir / "synthesis.md").read_text()
    if "ARTIFACT MISSING" in synthesis or len(synthesis.strip()) == 0:
        return Trial(
            sid=sid,
            mode=sid.split("-")[2] if "-" in sid else "?",
            valid=False,
            coverage_count=0,
            coverage_ids=set(),
            false_positives=[],
            schema_valid=False,
            banner_present=False,
            slot_drop_count=0,
            phase4_status="missing",
            wall_clock_seconds=0,
            invalid_reason="ARTIFACT MISSING",
        )

    try:
        mv = json.loads((trial_dir / "meta_verification.json").read_text())
    except json.JSONDecodeError:
        return Trial(
            sid=sid,
            mode=sid.split("-")[2] if "-" in sid else "?",
            valid=False,
            coverage_count=0,
            coverage_ids=set(),
            false_positives=[],
            schema_valid=False,
            banner_present=False,
            slot_drop_count=0,
            phase4_status="missing",
            wall_clock_seconds=0,
            invalid_reason="meta_verification.json invalid JSON",
        )

    try:
        tm = json.loads((trial_dir / "trial_meta.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        tm = {"mode": "?", "wall_clock_seconds": 0}

    hits, fps = score_synthesis(synthesis, catalog)

    schema_valid = (
        mv.get("schema_version") == 1
        and mv.get("launch_mode") in ("ollama", "anthropic")
        and len(mv.get("phases", {}).get("phase2_plans", {}).get("produced", [])) >= 3
        and len(mv.get("phases", {}).get("phase3_debates", {}).get("produced", [])) >= 3
        and mv.get("phases", {}).get("phase4_synthesis", {}).get("status") == "ok"
    )
    banner_present = "Review context session ID" in synthesis
    slot_drop = max(
        0, 4 - len(mv.get("phases", {}).get("phase2_plans", {}).get("produced", []))
    ) + max(0, 4 - len(mv.get("phases", {}).get("phase3_debates", {}).get("produced", [])))
    p4_status = mv.get("phases", {}).get("phase4_synthesis", {}).get("status", "missing")

    return Trial(
        sid=sid,
        mode=tm.get("mode", "?"),
        valid=True,
        coverage_count=len(hits),
        coverage_ids=hits,
        false_positives=fps,
        schema_valid=schema_valid,
        banner_present=banner_present,
        slot_drop_count=slot_drop,
        phase4_status=p4_status,
        wall_clock_seconds=tm.get("wall_clock_seconds", 0),
    )


def aggregate_per_mode(trials: list[Trial]) -> dict:
    by_mode = {}
    for t in trials:
        by_mode.setdefault(t.mode, []).append(t)
    out = {}
    for mode, mtrials in by_mode.items():
        valid = [t for t in mtrials if t.valid]
        out[mode] = {
            "n_trials": len(mtrials),
            "n_valid": len(valid),
            "coverage_median": (
                statistics.median([t.coverage_count for t in valid]) if valid else 0
            ),
            "schema_pass_rate": (sum(1 for t in valid if t.schema_valid) / len(valid))
            if valid
            else 0,
            "banner_present_rate": (sum(1 for t in valid if t.banner_present) / len(valid))
            if valid
            else 0,
            "median_slot_drops": (
                statistics.median([t.slot_drop_count for t in valid]) if valid else 0
            ),
            "p4_failure_rate": (sum(1 for t in valid if t.phase4_status != "ok") / len(valid))
            if valid
            else 0,
            "mean_wall_clock": (
                statistics.mean([t.wall_clock_seconds for t in valid if t.wall_clock_seconds > 0])
                if any(t.wall_clock_seconds > 0 for t in valid)
                else None
            ),
            "invalid_reasons": [
                t.invalid_reason for t in mtrials if not t.valid and t.invalid_reason
            ],
        }
    return out


def write_report(
    catalog: list[Defect], trials: list[Trial], per_mode: dict, judge_output: Optional[str]
) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    lines = []
    lines.append("# Code Review Mode Comparison — Report")
    lines.append("")
    lines.append(f"**Date:** {datetime.now().strftime('%Y-%m-%d')}")
    lines.append(f"**Spec:** docs/superpowers/specs/2026-05-04-cr-mode-comparison-design.md")
    lines.append("")
    lines.append("## I. Methodology")
    lines.append("")
    lines.append(
        "Per-mode trial counts: A/B/C n=3, D n=2 (11 trials total). Each trial reviewed `tests/cr_eval_target.py` against a 10-defect ground-truth catalog. Coverage = (defects with grep_signal hit in synthesis) / (catalog size). Reliability = schema-valid + banner-present + agent-slot-drop + phase4 status."
    )
    lines.append("")
    lines.append("## II. Per-mode summary")
    lines.append("")
    lines.append(
        "| Mode | n_valid/n | Coverage median (of 10) | Schema pass | Banner present | Median slot drops | P4 failure | Mean wall-clock (s) |"
    )
    lines.append(
        "|------|-----------|-------------------------|-------------|----------------|-------------------|------------|---------------------|"
    )
    for mode in sorted(per_mode):
        m = per_mode[mode]
        wc = f"{m['mean_wall_clock']:.0f}" if m["mean_wall_clock"] is not None else "—"
        lines.append(
            f"| {mode} | {m['n_valid']}/{m['n_trials']} | {m['coverage_median']:.1f} | {m['schema_pass_rate'] * 100:.0f}% | {m['banner_present_rate'] * 100:.0f}% | {m['median_slot_drops']:.1f} | {m['p4_failure_rate'] * 100:.0f}% | {wc} |"
        )
    lines.append("")
    lines.append("## III. Per-defect detection matrix")
    lines.append("")
    lines.append("Hit rate = (trials hitting this defect) / (valid trials in mode).")
    lines.append("")
    header = "| Defect | " + " | ".join(sorted(per_mode)) + " |"
    sep = "|" + "---|" * (len(per_mode) + 1)
    lines.append(header)
    lines.append(sep)
    for d in catalog:
        row = [f"{d.id}: {d.summary[:50]}"]
        for mode in sorted(per_mode):
            mode_trials = [t for t in trials if t.mode == mode and t.valid]
            hits = sum(1 for t in mode_trials if d.id in t.coverage_ids)
            n = len(mode_trials)
            row.append(f"{hits}/{n}" if n else "—")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    lines.append("## IV. Failure-mode taxonomy")
    lines.append("")
    invalid_trials = [t for t in trials if not t.valid]
    if not invalid_trials:
        lines.append("No invalid trials. All 11 trials produced captures.")
    else:
        for t in invalid_trials:
            lines.append(f"- **{t.sid}**: {t.invalid_reason}")
    lines.append("")
    lines.append("## V. LLM-as-judge appendix")
    lines.append("")
    lines.append(judge_output or "_LLM-as-judge skipped or unavailable._")
    lines.append("")
    lines.append("## VI. Recommendations")
    lines.append("")
    lines.append("_Manual section — fill in after reviewing the table data._")
    lines.append("")
    REPORT_PATH.write_text("\n".join(lines))
    print(f"score: report written to {REPORT_PATH}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--include-only", default="cr-eval-*")
    p.add_argument(
        "--no-judge", action="store_true", default=False, help="Skip LLM-as-judge spot check"
    )
    p.add_argument(
        "--calibrate",
        default=None,
        help="Path to a synthesis.md to dump per-signal hit counts and exit",
    )
    args = p.parse_args()

    raw_catalog = parse_catalog(CATALOG_PATH)
    if not raw_catalog:
        print("score: catalog empty or unparseable", file=sys.stderr)
        sys.exit(1)
    try:
        catalog = compile_catalog(raw_catalog)
    except re.error as e:
        print(f"score: catalog has invalid regex: {e}", file=sys.stderr)
        sys.exit(1)

    if args.calibrate:
        synthesis = Path(args.calibrate).read_text()
        for entry in catalog:
            hit = bool(entry.compiled.search(synthesis))
            print(f"  {entry.id}: {'HIT' if hit else 'miss'}  (signal: {entry.grep_signal})")
        return

    # Find trial dirs
    import fnmatch

    if not TRIAL_DIR_BASE.exists():
        print(f"score: trial base {TRIAL_DIR_BASE} does not exist", file=sys.stderr)
        sys.exit(1)
    pattern = args.include_only
    dirs = sorted(
        d for d in TRIAL_DIR_BASE.iterdir() if d.is_dir() and fnmatch.fnmatch(d.name, pattern)
    )
    if not dirs:
        print(f"score: no trial dirs match {pattern} under {TRIAL_DIR_BASE}", file=sys.stderr)
        sys.exit(1)

    trials = [load_trial(d, catalog) for d in dirs]
    trials = [t for t in trials if t is not None]
    per_mode = aggregate_per_mode(trials)

    judge_output = None
    if not args.no_judge:
        # Best+worst per mode, best-effort. Skip silently if Anthropic SDK unavailable.
        try:
            judge_output = run_llm_judge(trials, per_mode)
        except Exception as e:
            judge_output = f"_LLM-as-judge unavailable: {e}_"

    write_report(catalog, trials, per_mode, judge_output)


def run_llm_judge(trials, per_mode) -> str:
    """Best+worst trial per mode, sent to Claude Sonnet 4.6 for one-paragraph quality assessment."""
    try:
        from anthropic import Anthropic
    except ImportError:
        return "_LLM-as-judge unavailable: anthropic SDK not installed._"
    client = Anthropic()
    sections = []
    for mode in sorted(per_mode):
        valid = [t for t in trials if t.mode == mode and t.valid]
        if len(valid) < 2:
            sections.append(
                f"### Mode {mode}\n\nNot enough valid trials for best/worst pair (got {len(valid)}).\n"
            )
            continue
        best = max(valid, key=lambda t: t.coverage_count)
        worst = min(valid, key=lambda t: t.coverage_count)
        if best.sid == worst.sid:
            sections.append(
                f"### Mode {mode}\n\nAll valid trials had the same coverage count; no spread.\n"
            )
            continue
        best_text = (TRIAL_DIR_BASE / best.sid / "synthesis.md").read_text()
        worst_text = (TRIAL_DIR_BASE / worst.sid / "synthesis.md").read_text()
        prompt = (
            f"You are evaluating two code review syntheses from the same review pipeline (mode {mode}).\n"
            f"Both reviewed the same target file. The first scored {best.coverage_count}/10 on a defect catalog; the second scored {worst.coverage_count}/10.\n"
            f"In ONE PARAGRAPH (max 120 words), describe what the first did better and what the second missed or did poorly.\n\n"
            f"=== Synthesis 1 (coverage {best.coverage_count}/10) ===\n{best_text[:5000]}\n\n"
            f"=== Synthesis 2 (coverage {worst.coverage_count}/10) ===\n{worst_text[:5000]}"
        )
        resp = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        sections.append(
            f"### Mode {mode}\n\n**Best:** `{best.sid}` ({best.coverage_count}/10). **Worst:** `{worst.sid}` ({worst.coverage_count}/10).\n\n{resp.content[0].text}\n"
        )
    return "\n".join(sections)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the unit tests**

```bash
pytest tests/cr_eval_score_test.py -v 2>&1 | tail -15
```

Expected: 4 passed. If `pytest -x` errors on the corpus subdirectory unrelated to our test, run `pytest tests/cr_eval_score_test.py -v` (explicit path) which scopes collection.

- [ ] **Step 5: Make the script executable**

```bash
chmod +x scripts/cr_eval_score.py
```

- [ ] **Step 6: Verify the script can parse the catalog from Task 5**

```bash
python3 -c "
import sys; sys.path.insert(0, 'scripts')
import importlib.util
spec = importlib.util.spec_from_file_location('s', 'scripts/cr_eval_score.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
entries = m.parse_catalog(m.CATALOG_PATH)
print(f'parsed {len(entries)} entries')
compiled = m.compile_catalog(entries)
print(f'compiled {len(compiled)} regexes successfully')
"
```

Expected: `parsed 10 entries` and `compiled 10 regexes successfully`.

- [ ] **Step 7: Commit**

```bash
git add scripts/cr_eval_score.py tests/cr_eval_score_test.py
git commit -m "feat(cr-eval): add cr_eval_score.py + unit tests

Aggregator/scorer for the cr-mode-comparison test pass:
  - parses defect catalog from Markdown
  - compiles per-defect regex signals (case-insensitive)
  - reads /tmp/cr_eval/<sid>/{synthesis.md,meta_verification.json,trial_meta.json}
  - computes per-trial coverage, schema validity, banner presence,
    slot drop count, phase4 status, wall-clock
  - aggregates per-mode medians and pass-rates
  - calls Claude Sonnet 4.6 for best+worst per-mode pair evaluation
    (skipped silently if anthropic SDK or API key absent)
  - writes docs/superpowers/reports/2026-05-04-cr-mode-comparison.md

Includes inline pytest tests for signal matching, median-with-
invalid handling, and bad-regex catalog rejection.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 10: F1 — Author smoketest fixture

**Files:**
- Create: `tests/cr_eval_smoketest_fixture.md`

**Rationale:** Pre-populates synthetic trial directories under `/tmp/cr_eval/_smoketest/` with known coverage values so the scorer can be exercised offline before the real test pass. Sister to `cro-fixture.md`.

- [ ] **Step 1: Write `tests/cr_eval_smoketest_fixture.md`**

Use `Write`. Full content:

````markdown
# CR Mode Comparison Smoketest Fixture

Pre-populates synthetic trial dirs under `/tmp/cr_eval/_smoketest/`
exercising the scorer's coverage math, error paths, and report
rendering — without launching real `/code-review*` runs.

## Setup (creates the fixture from scratch)

```bash
mkdir -p /tmp/cr_eval/_smoketest
cd /tmp/cr_eval/_smoketest

mkdir -p cr-eval-A-smoketest-T1 cr-eval-A-smoketest-T2 cr-eval-A-smoketest-T3 \
         cr-eval-D-smoketest-T1 cr-eval-D-smoketest-T2 \
         cr-eval-C-smoketest-T1

# Mode A trial 1: hits 8 of 10 defects
cat > cr-eval-A-smoketest-T1/synthesis.md <<'SYN'
# Synthesis

Found a missing timeout on the user fetch (production hang risk),
a hardcoded SendGrid key, race condition in cache (no lock — concurrent
mutations can clobber), bare-except swallowing all errors,
URL path concatenation injection risk on user-supplied name,
unbounded loop in export_users with no max_page guard,
backoff is missing in the retry loop, and 10-parameter function
in create_user violates CC-Py §Functions count rules.

---
Review context session ID (review-context MCP, not Claude Code): cr-eval-A-smoketest-T1
SYN

cat > cr-eval-A-smoketest-T1/meta_verification.json <<'MV'
{
  "schema_version": 1, "command": "/code-review-ollama", "launch_mode": "ollama",
  "phases": {
    "phase2_plans": {"produced": ["claude","implementer","augment","researcher"]},
    "phase3_debates": {"produced": ["claude","implementer","augment","researcher"]},
    "phase4_synthesis": {"status": "ok"}
  }
}
MV

cat > cr-eval-A-smoketest-T1/trial_meta.json <<'TM'
{"sid":"cr-eval-A-smoketest-T1","mode":"A","trial":"smoketest-T1","wall_clock_seconds":300}
TM

# Mode A trial 2: hits 5 of 10 (variance demonstration)
cat > cr-eval-A-smoketest-T2/synthesis.md <<'SYN'
# Synthesis
Missing timeout, race condition, hardcoded key, bare-except, unbound loop are concerns.
---
Review context session ID (review-context MCP, not Claude Code): cr-eval-A-smoketest-T2
SYN
cp cr-eval-A-smoketest-T1/meta_verification.json cr-eval-A-smoketest-T2/
cat > cr-eval-A-smoketest-T2/trial_meta.json <<'TM'
{"sid":"cr-eval-A-smoketest-T2","mode":"A","trial":"smoketest-T2","wall_clock_seconds":280}
TM

# Mode A trial 3: hits 7 of 10
cat > cr-eval-A-smoketest-T3/synthesis.md <<'SYN'
# Synthesis
Missing timeout. Hardcoded credential. Race condition under concurrency.
Bare-except is too broad. URL path injection. Unbounded loop. Logging
should not use f-string per Google §3.10.
---
Review context session ID (review-context MCP, not Claude Code): cr-eval-A-smoketest-T3
SYN
cp cr-eval-A-smoketest-T1/meta_verification.json cr-eval-A-smoketest-T3/
cat > cr-eval-A-smoketest-T3/trial_meta.json <<'TM'
{"sid":"cr-eval-A-smoketest-T3","mode":"A","trial":"smoketest-T3","wall_clock_seconds":320}
TM

# Mode D trial 1: hits 9 of 10
cat > cr-eval-D-smoketest-T1/synthesis.md <<'SYN'
# Synthesis
Missing timeout on requests. Hardcoded SendGrid key in source. Race
condition: cache mutated without lock. Bare-except swallows everything.
URL injection via name concatenation. Unbounded loop in export_users.
No backoff between retries. f-string in log violates Google §3.10.
10-parameter function violates CC-Py §Functions.2.
---
Review context session ID (review-context MCP, not Claude Code): cr-eval-D-smoketest-T1
SYN
cat > cr-eval-D-smoketest-T1/meta_verification.json <<'MV'
{
  "schema_version": 1, "command": "/code-review", "launch_mode": "anthropic",
  "phases": {
    "phase2_plans": {"produced": ["claude","implementer","augment","researcher"]},
    "phase3_debates": {"produced": ["claude","implementer","augment","researcher"]},
    "phase4_synthesis": {"status": "ok"}
  }
}
MV
cat > cr-eval-D-smoketest-T1/trial_meta.json <<'TM'
{"sid":"cr-eval-D-smoketest-T1","mode":"D","trial":"smoketest-T1","wall_clock_seconds":420}
TM

# Mode D trial 2: hits 9 of 10 (close to T1)
cp cr-eval-D-smoketest-T1/synthesis.md cr-eval-D-smoketest-T2/synthesis.md
cp cr-eval-D-smoketest-T1/meta_verification.json cr-eval-D-smoketest-T2/meta_verification.json
cat > cr-eval-D-smoketest-T2/trial_meta.json <<'TM'
{"sid":"cr-eval-D-smoketest-T2","mode":"D","trial":"smoketest-T2","wall_clock_seconds":440}
TM

# Mode C trial 1: ARTIFACT MISSING (invalid)
cat > cr-eval-C-smoketest-T1/synthesis.md <<'SYN'
## ARTIFACT MISSING — phase4/synthesis not stored. Likely deployment drift.
SYN
cat > cr-eval-C-smoketest-T1/meta_verification.json <<'MV'
{"schema_version": 1, "launch_mode": "ollama"}
MV
cat > cr-eval-C-smoketest-T1/trial_meta.json <<'TM'
{"sid":"cr-eval-C-smoketest-T1","mode":"C","trial":"smoketest-T1","wall_clock_seconds":0}
TM
```

## Expected scorer output

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
scripts/cr_eval_score.py --include-only="cr-eval-*-smoketest-*" --no-judge
```

Expected: report written to `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md`. Per-mode summary should show:

| Mode | n_valid/n | Coverage median |
|------|-----------|-----------------|
| A    | 3/3       | 7.0             |
| C    | 0/1       | 0               |
| D    | 2/2       | 9.0             |

(B mode absent — no trials in this fixture.)

The mode A median = median of {8, 5, 7} = 7. The mode C row reflects a single invalid trial (ARTIFACT MISSING).

## Negative cases

| Mutation | Expected scorer behavior |
|----------|---------------------------|
| Catalog with `[unclosed bracket` regex | exit 1, "score: catalog has invalid regex" |
| Catalog file deleted | exit 1, "score: catalog empty or unparseable" |
| `/tmp/cr_eval/` does not exist | exit 1, "trial base ... does not exist" |
| `synthesis.md` zero bytes | trial marked invalid with reason "ARTIFACT MISSING" |
| `meta_verification.json` invalid JSON | trial marked invalid with reason "meta_verification.json invalid JSON" |

## Cleanup

```bash
rm -rf /tmp/cr_eval/_smoketest
rm -f docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

(Cleanup intentionally aggressive — the smoketest is meant to be ephemeral.)
````

- [ ] **Step 2: Commit**

```bash
git add tests/cr_eval_smoketest_fixture.md
git commit -m "test: add cr_eval smoketest fixture with synthetic trial dirs

Pre-populates 6 trial dirs under /tmp/cr_eval/_smoketest/ exercising
the scorer's coverage math (modes A/D varied counts), invalid-trial
handling (mode C ARTIFACT MISSING placeholder), report rendering,
and negative cases (bad regex, missing catalog, invalid JSON).

Sister to cro-fixture.md and cri-fixture.md.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 11: Run smoketest layers 1–3

**Files:** None (read-only verification).

**Rationale:** Block on smoketest pass before committing 2+ hours to the real 11-trial pass.

- [ ] **Step 1: Layer 1 — exercise the smoketest fixture against the scorer**

Per `tests/cr_eval_smoketest_fixture.md`'s Setup section, run the bash block to populate `/tmp/cr_eval/_smoketest/`. Then:

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
scripts/cr_eval_score.py --include-only="cr-eval-*-smoketest-*" --no-judge
cat docs/superpowers/reports/2026-05-04-cr-mode-comparison.md | head -25
```

Expected: per-mode table with mode A median=7.0, mode D median=9.0, mode C n_valid=0/1.

- [ ] **Step 2: Layer 1 negative — break the catalog and confirm scorer fails loud**

```bash
# Backup catalog, swap in a malformed signal
cp docs/superpowers/test-fixtures/cr-eval-defect-catalog.md /tmp/catalog.bak
sed -i.bak 's/\*\*grep_signal:\*\* `api\[_ \]?key/**grep_signal:** `[unclosed/' docs/superpowers/test-fixtures/cr-eval-defect-catalog.md

scripts/cr_eval_score.py --no-judge; echo "exit=$?"

# Restore
cp /tmp/catalog.bak docs/superpowers/test-fixtures/cr-eval-defect-catalog.md
rm /tmp/catalog.bak docs/superpowers/test-fixtures/cr-eval-defect-catalog.md.bak 2>/dev/null
```

Expected: `score: catalog has invalid regex: ...` and `exit=1`.

- [ ] **Step 3: Layer 2 — preflight smoke**

```bash
# Happy path
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-PFL; echo "exit=$?"
ls -la /tmp/cr_eval/cr-eval-D-smoketest-PFL/

# Stale lock
echo $$ > /tmp/code-review-ollama.lock
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-PFL2; echo "exit=$?"
# (this $$ is alive, so script should exit 2)

# Cleanup
rm -f /tmp/code-review-ollama.lock
rm -rf /tmp/cr_eval/cr-eval-D-smoketest-PFL /tmp/cr_eval/cr-eval-D-smoketest-PFL2
```

Expected:
- Happy path: `preflight[...]: OK`, exit 0, `started.txt` exists.
- Stale lock with live PID: `lockfile ... held by live PID $$ — concurrent trial running?`, exit 2.

- [ ] **Step 4: Layer 2 — capture smoke (against today's known sessions)**

The session `implement-code-review-ollama-design-review-2026-05-03` from earlier today has populated artifacts; `eb2bb411285f` has none. Use these as free fixtures.

```bash
# This is interactive — skip if you don't want to paste MCP snippets right now.
# scripts/cr_eval_capture.sh cr-eval-D-smoketest-CAP1
# Note: capture validates session-id format; the above sids don't match
# cr-eval-<MODE>-trialN format and will be rejected. The capture-script
# format-validation IS the smoke test — confirm it rejects.

scripts/cr_eval_capture.sh implement-code-review-ollama-design-review-2026-05-03; echo "exit=$?"
```

Expected: `sid must match cr-eval-<MODE>-...`, exit 2. (This proves the format guard works; the actual capture-against-real-session test happens in Task 12.)

- [ ] **Step 5: Layer 3 — end-to-end smoke (one mode D dry-run)**

This step is interactive: the operator runs an actual `/code-review` against `tests/cr_eval_target.py`. It validates the full preflight → run → capture → score pipeline end-to-end before committing to all 11 trials.

```bash
# Step 5a: preflight
scripts/cr_eval_preflight.sh D cr-eval-D-smoketest-E2E
# (read the echoed slash-command line)
```

Expected: preflight prints `preflight[...]: OK` and the exact `/code-review ... requested_session_id=cr-eval-D-smoketest-E2E ...` command for the operator to paste into Claude Code.

```bash
# Step 5b: operator pastes the command into Claude Code; awaits completion
# Step 5c: capture
scripts/cr_eval_capture.sh cr-eval-D-smoketest-E2E
# (paste the MCP snippets it prints into the active Claude Code session)
```

Expected: capture prints the snippets, waits for ENTER, then validates files and prints `capture[...]: OK — wall_clock_seconds=...`.

```bash
# Step 5d: score (limited to this single trial)
scripts/cr_eval_score.py --include-only="cr-eval-D-smoketest-E2E" --no-judge
cat docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

Expected: report rendered with one trial in mode D. Coverage may be 0–10 depending on the actual /code-review run.

- [ ] **Step 6: If Layer 3 succeeds, smoketest pass**

Confirm:
- Preflight echoes the correct command.
- Capture's paste-snippets are clear enough to follow.
- Captured `synthesis.md` is non-empty and contains expected banner text.
- Scorer renders the report without exception.

If any step fails, halt and fix before Task 12. The point of the smoketest is to surface harness bugs cheaply — do not proceed to the real test pass with a known-broken pipeline.

- [ ] **Step 7: Cleanup smoketest artifacts**

```bash
rm -rf /tmp/cr_eval/cr-eval-*-smoketest-*
rm -rf /tmp/cr_eval/_smoketest
rm -f docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

---

## Task 12: Run the real 11-trial pass

**Files:** None (operator runs slash commands manually).

**Rationale:** This is the actual data collection. ~2 hours wall-clock; preflight + capture wrap each trial.

- [ ] **Step 1: Pre-flight gate the entire run — confirm prerequisites**

```bash
# Verify deployment is fresh
diff -q commands/code-review.md ~/.claude/commands/code-review.md
diff -q commands/code-review-ollama.md ~/.claude/commands/code-review-ollama.md
diff -q commands/code-review-hybrid.md ~/.claude/commands/code-review-hybrid.md
diff -q commands/code-review-local.md ~/.claude/commands/code-review-local.md
diff -q code-review/prompts/phase1-retrieval-agent.md ~/.claude/code-review/prompts/phase1-retrieval-agent.md

# Confirm S1 is live
grep -c 'phase4/synthesis' ~/.claude/commands/code-review*.md
# Expected: 4 (one per file)

# Confirm target file exists with expected SHA
sha256sum tests/cr_eval_target.py
```

If any diff shows mismatch or grep count != 4, halt and re-run Task 6.

- [ ] **Step 2: Run mode A trials (ollama launch + /code-review-ollama)**

For trial 1, 2, 3:

```bash
# Open a fresh shell with: ollama launch claude --model qwen3.6:35b-a3b-coding-bf16
# (or whatever Ollama model the user typically uses)

scripts/cr_eval_preflight.sh A cr-eval-A-trial1
# (paste echoed slash-command into the launched Claude Code session)
# (await completion)
scripts/cr_eval_capture.sh cr-eval-A-trial1
# (paste MCP snippets; press ENTER once files written)

# Repeat for trial 2 and trial 3.
```

Expected per trial: preflight 0, capture 0, `/tmp/cr_eval/cr-eval-A-trial<N>/` populated.

- [ ] **Step 3: Run mode B trials (cd to studio repo, /code-review-local)**

For trial 1, 2, 3:

```bash
# In normal Claude Code session (not ollama launch — mode B uses Ollama
# only for sub-agents via run_local_agent.sh; orchestrator is Claude).
# Operator: cd "$STUDIO_REPO" before running.

cd "$REPO"  # back to multi_agent for the harness scripts
scripts/cr_eval_preflight.sh B cr-eval-B-trial1
# (paste echoed slash-command, but operator must cd to studio repo first)
scripts/cr_eval_capture.sh cr-eval-B-trial1

# Repeat for trial 2 and trial 3.
```

Expected per trial: preflight 0 (mode-B branch verifies cross-repo sync), capture 0.

- [ ] **Step 4: Run mode C trials (ollama launch + /code-review)**

For trial 1, 2, 3:

```bash
# In the SAME ollama launch claude session as mode A (or relaunched).
scripts/cr_eval_preflight.sh C cr-eval-C-trial1
# (paste /code-review ... requested_session_id=cr-eval-C-trial1 ...)
scripts/cr_eval_capture.sh cr-eval-C-trial1

# Repeat for trial 2, 3. EXPECT mode C to fail or degrade more often than A.
```

Expected: 1+ trials may have invalid_reason (strip-residue contaminating sub-agent outputs, missing banner, etc.) — that IS the data we want for the control arm.

- [ ] **Step 5: Run mode D trials (Anthropic API + /code-review)**

For trial 1, 2:

```bash
# In a normal Claude Code session (no ANTHROPIC_BASE_URL override).
scripts/cr_eval_preflight.sh D cr-eval-D-trial1
# (paste /code-review ... requested_session_id=cr-eval-D-trial1 ...)
scripts/cr_eval_capture.sh cr-eval-D-trial1

# Repeat for trial 2.
```

Expected: 2 clean captures (mode D is the most reliable).

- [ ] **Step 6: Verify all 11 trials captured**

```bash
ls /tmp/cr_eval/cr-eval-*/synthesis.md | wc -l
```

Expected: `11`.

```bash
for d in /tmp/cr_eval/cr-eval-*/; do
  sid=$(basename "$d")
  if grep -q "ARTIFACT MISSING" "$d/synthesis.md" 2>/dev/null; then
    echo "  $sid: INVALID (ARTIFACT MISSING)"
  elif [[ ! -s "$d/synthesis.md" ]]; then
    echo "  $sid: INVALID (empty)"
  else
    echo "  $sid: ok"
  fi
done
```

Expected: most lines say `ok`; some mode-C lines may say `INVALID (...)`.

---

## Task 13: Score and write the report

**Files:**
- Create: `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md` (created by `cr_eval_score.py`)

- [ ] **Step 1: Run the scorer over all 11 trials**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
scripts/cr_eval_score.py --include-only="cr-eval-*-trial*"
# (this calls Claude Sonnet 4.6 for the LLM-as-judge spot check; takes ~30s)
```

Expected: `score: report written to .../2026-05-04-cr-mode-comparison.md`. Inspect the report inline.

- [ ] **Step 2: Verify report sections render correctly**

```bash
grep -E "^## (I|II|III|IV|V|VI)\." docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

Expected: 6 section headers (Methodology, Per-mode summary, Per-defect detection matrix, Failure-mode taxonomy, LLM-as-judge appendix, Recommendations).

- [ ] **Step 3: Sanity-check the per-mode summary numbers**

Compare the report's per-mode coverage medians against the per-trial coverage_count values you can see in the per-defect matrix. The median of {coverages} per mode should match.

- [ ] **Step 4: If any signal is over- or under-firing, calibrate**

Pick a synthesis you can manually rate as "good" or "bad" and compare to what the scorer says:

```bash
# Calibrate against a single synthesis to dump per-signal hits
scripts/cr_eval_score.py --calibrate /tmp/cr_eval/cr-eval-D-trial1/synthesis.md
```

If a defect you'd expect to be hit is reported as `miss`, edit the catalog's `grep_signal` to be more lenient. If a clearly-irrelevant defect is hit, tighten the signal. Re-run the scorer.

If no calibration changes are needed, skip to Step 6.

- [ ] **Step 5 (optional): Re-run scorer after calibration**

```bash
# After editing cr-eval-defect-catalog.md
scripts/cr_eval_score.py --include-only="cr-eval-*-trial*"
```

- [ ] **Step 6: Commit the report**

```bash
git add docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
# If catalog was edited:
git add docs/superpowers/test-fixtures/cr-eval-defect-catalog.md
git commit -m "report: cr mode comparison test pass results

11 trials across 4 modes (A=CRO n=3, B=local n=3, C=CR-via-ollama
n=3, D=CR-Anthropic n=2). Per-mode coverage medians, schema-pass
rates, banner presence, slot-drop counts, P4 failure rates,
mean wall-clock. LLM-as-judge spot check appendix (Claude Sonnet
4.6, best+worst per mode).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 14: Capture findings + recommendations

**Files:**
- Modify: `docs/superpowers/reports/2026-05-04-cr-mode-comparison.md` (Section VI Recommendations is currently `_Manual section_`)

**Rationale:** Section VI is intentionally left as a placeholder by the scorer; this is where human judgment goes.

- [ ] **Step 1: Read the report's per-mode table and per-defect matrix**

```bash
cat docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

- [ ] **Step 2: Manually edit Section VI to capture three things**

Use `Edit` to replace the `_Manual section — fill in after reviewing the table data._` placeholder with:

1. **The headline finding** (1–2 sentences). Examples: "Mode (A) consistently matched mode (D) on coverage at half the wall-clock", or "Mode (C) failed 2/3 trials with strip-residue contamination — the CRO machinery earns its keep."
2. **Mode (C) verdict** (1 paragraph). Did the control arm degrade? By how much? Does it justify keeping or simplifying the CRO-specific machinery?
3. **Action items** (bullet list). Concrete follow-ups: catalog signals that need calibration, mode-specific fixes, additional tests warranted by the data.

- [ ] **Step 3: Commit the recommendations**

```bash
git add docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
git commit -m "report: add findings and recommendations to cr mode comparison

Headline finding, mode (C) control-arm verdict, and concrete
action items based on the 11-trial data.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

- [ ] **Step 4: Cleanup operator state**

```bash
# Optional: archive trial dirs for posterity
mkdir -p docs/superpowers/test-fixtures/cr-eval-2026-05-04-runs/
cp -r /tmp/cr_eval/cr-eval-* docs/superpowers/test-fixtures/cr-eval-2026-05-04-runs/

# Or just delete them
# rm -rf /tmp/cr_eval/cr-eval-*
```

---

## Self-review checklist (run after writing all tasks)

- [x] **Spec coverage:** Every spec section maps to a task.
  - Effectiveness rubric → Task 9 (scorer logic) + Task 13 (report sections)
  - Modes A/B/C/D → Task 12 (per-mode trial steps)
  - Trial counts → Task 12 (3+3+3+2 = 11 explicit steps)
  - Architecture diagram → Task 7/8/9 implement the three scripts; Task 4/5 build the fixtures
  - Components table → Tasks 1, 4, 5, 7, 8, 9, 10
  - Data flow (per-trial) → Task 12 (preflight → run → capture pattern explicitly)
  - Error handling table → Task 7 (preflight exits) + Task 8 (capture validation) + Task 9 (scorer error paths)
  - Testing the harness layers 1/2/3 → Task 11 explicitly walks through each layer
  - Open question on Sonnet model → Task 9 hardcodes `claude-sonnet-4-6`
  - Open question on mode-B retrieval-agent propagation → Task 7's mode-B branch explicitly diffs the cross-repo files

- [x] **Placeholder scan:** No "TBD", "TODO", "fill in later", or vague handwaves. The few `_Manual section_` markers are intentional human-judgment placeholders that get filled in Task 14.

- [x] **Type/symbol consistency:** Files reference `cr_eval_target.py` (not `cr-eval-target.py` or `eval_target.py`) consistently. Session ID format `cr-eval-<MODE>-trial<N>` is used in preflight, capture, and trial Steps. `grep_signal` field name consistent across catalog and scorer.

- [x] **Bite-sized steps:** Most steps are 2–5 minute actions. The largest blocks are Task 4 Step 2 (writing the target file) and Task 9 Step 3 (writing the scorer); both produce a single completed artifact and are atomic by nature.

---

## Final notes

- **The harness scripts are guardrails, not invokers.** The operator manually runs every `/code-review*` slash command inside Claude Code. preflight + capture wrap each trial; the scorer runs once at the end.
- **Mode (C) is expected to degrade.** The report's framing should treat mode (C) as a control arm; failures are data, not bugs in the harness.
- **No headless Claude.** This plan does NOT spawn Claude Code from a script; the operator drives it interactively for all 11 trials.
- **Recoverable per-trial:** every trial can be re-run by repeating preflight + run + capture for that specific `${sid}`. Failed trials don't poison the rest of the pass.
