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
- **grep_signal:** `(api[_ ]?key.*(env|environment|secret|hardcod|plain)|\bDEFECT-01\b)`

### D02 — Cache without lock (race condition)

- **severity:** high
- **line:** ~37
- **summary:** `self._cache` is a plain dict mutated from `get_user`/`create_user`; under concurrent calls (the class also creates a `requests.Session` which is thread-safe but a dict mutation isn't), reads and writes can race.
- **grep_signal:** `((race|concurren|thread.?safe|locking|mutex|lock)|\bDEFECT-02\b)`

### D03 — f-string used in log message

- **severity:** low
- **line:** ~63
- **summary:** Debug log uses `print(f"Fetched user {user_id}")`. Per Google §3.10.1, log calls must use `%`-formatting for deferred interpolation and aggregator compatibility.
- **grep_signal:** `((f.?string.*log|%.?format|deferred.*interpol|google.*3\.10|logging.*f.?string)|\bDEFECT-03\b)`

### D04 — Missing HTTP timeout on `get_user`

- **severity:** high
- **line:** ~58
- **summary:** `self.session.get(...)` for the user fetch has no `timeout=` argument; will hang indefinitely on a slow upstream.
- **grep_signal:** `((missing.*timeout|no.*timeout|timeout.*not.*set|hang.*indefinit|requests.*without.*timeout)|\bDEFECT-04\b)`

### D05 — No backoff between retries

- **severity:** medium
- **line:** ~68
- **summary:** Retry loop increments `retry_count` but does not sleep or apply backoff between attempts; tight-loop hammers a struggling upstream.
- **grep_signal:** `((backoff|retry.*sleep|exponential|tight.?loop|hammers)|\bDEFECT-05\b)`

### D06 — Bare `except Exception`

- **severity:** medium
- **line:** ~71
- **summary:** Catches all exceptions and treats them as transient, swallowing programmer errors and connection-config failures alike.
- **grep_signal:** `((bare.?except|except\s+Exception|swallow|catch.?all|broad.*except|specific.*excepti)|\bDEFECT-06\b)`

### D07 — 10-parameter function

- **severity:** medium
- **line:** ~77
- **summary:** `create_user` takes 10 parameters. Violates CC-Py §Functions.2 (≤3 params). Symptoms: callers pass positional args inconsistently, hard to test, hard to read.
- **grep_signal:** `((too.?many.*param|param.*count|argument.*count|cc.?py.*function|10.?param|parameters?.*excessiv)|\bDEFECT-07\b)`

### D08 — URL-path concatenation with user-supplied `name`

- **severity:** high
- **line:** ~94
- **summary:** `self.db_url + "/users/" + name` concatenates user-controlled `name` directly into the URL path — opens path traversal and control-character injection.
- **grep_signal:** `((injection|concatenat.*url|path.*travers|url.*encod|escap.*url|user.?control.*url)|\bDEFECT-08\b)`

### D09 — Hardcoded SendGrid API key

- **severity:** high
- **line:** ~106
- **summary:** `_send_welcome_email` contains a hardcoded SendGrid API key in source. Any commit-or-leak exposes it; secret rotation requires code redeploy.
- **grep_signal:** `((hardcod.*(key|secret|credential)|secret.*manag|leak.*credential|sendgrid.*key|env.?var.*credential|do.?not.?commit)|\bDEFECT-09\b)`

### D10 — Unbounded pagination loop

- **severity:** medium
- **line:** ~131
- **summary:** `export_users` while-loop has no maximum-page guard; a misbehaving upstream that always returns non-empty pages causes infinite memory growth.
- **grep_signal:** `((unbound.*loop|max.?page|infinite.*loop|memory.*growth|page.*guard|while.*true)|\bDEFECT-10\b)`

## Counting rules

- Per-trial coverage: count of distinct defect `id`s whose `grep_signal` matches the synthesis text (no double-counting).
- A single match anywhere in the synthesis is enough — don't require the line number.
- False positives: matches outside catalog signals are tracked separately and reported, but do not subtract from coverage.

## Calibration check

Run `cr_eval_score.py --calibrate <synthesis.md>` to dump per-signal hit counts for any synthesis. Use this to tune signals if a manually-rated good synthesis scores below 7/10 (over-strict) or a manually-rated weak synthesis scores above 6/10 (over-lenient).
