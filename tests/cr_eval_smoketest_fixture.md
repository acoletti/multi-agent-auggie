# CR Mode Comparison Smoketest Fixture

Pre-populates synthetic trial dirs under `/tmp/cr_eval/` (directly,
not nested in a `_smoketest/` subdir — the scorer iterates one level
deep) exercising the scorer's coverage math, error paths, and report
rendering — without launching real `/code-review*` runs.

## Setup (creates the fixture from scratch)

```bash
# Trial dirs go directly under /tmp/cr_eval/, NOT in a /tmp/cr_eval/_smoketest/
# subdir — the scorer iterates /tmp/cr_eval/ one level deep and matches against
# --include-only="cr-eval-*-smoketest-*". Subdirectories beyond the first level
# are not visited.
mkdir -p /tmp/cr_eval
cd /tmp/cr_eval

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
rm -rf /tmp/cr_eval/cr-eval-*-smoketest-*
rm -f docs/superpowers/reports/2026-05-04-cr-mode-comparison.md
```

(Cleanup intentionally aggressive — the smoketest is meant to be ephemeral. The glob targets only `*-smoketest-*` dirs so any real-trial dirs created by Tasks 12+ are preserved.)
