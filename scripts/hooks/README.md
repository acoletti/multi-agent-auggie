# Hooks — Doc-First Retry Contract

Mechanical enforcement against the **#1 production-agent failure mode**: brute-force retry loops on failing commands.

## The Problem

LLM coding agents fail in a specific shape — *"the most common production incident is not a model giving the wrong answer; it is an agent that decides to retry, and retry, and retry"* ([TrueFoundry, 2026](https://www.truefoundry.com/blog/rate-limiting-ai-agents-preventing-llm-api-exhaustion)).

The pathology has a name in the research literature: **"retry loops"** ([PIVOT paper, arxiv 2605.11225](https://arxiv.org/html/2605.11225v1)) — *"when a tool call fails, agents retry the same query rather than pivoting to a fundamentally different strategy."* The root cause is that the same context that produced a failing command produces the next attempt. Without an external signal forcing a state change (new docs, a different strategy), each retry samples from the same distribution that just failed.

## The Contract (enforced by `failure-tracker.py`)

| Same-command-prefix failures (rolling 30 min window) | Action |
|---|---|
| **0–1** (noise tolerance) | Allow silently |
| **2** (pivot signal) | **NUDGE** — inject context recommending Context7 → Tavily → playwright-cli, but allow the retry |
| **3–4** (loop pathology) | **BLOCK** — stderr → model, exit 2. Model must consult docs before next attempt. |
| **≥5** (stagnation) | **HARD ESCALATE** — stop, surface to user. Manual intervention required. |

**Scope:** the 2/3/5 ladder is enforced on the **launch-process bucket only** (PreToolUse:launch-process → `decide()`). Failures on save-file/str-replace-editor are recorded into a separate "edit bucket" for observability — the per-(tool, path) failure count accumulates in the JSONL — but `decide()` is never called against that bucket. See "What this does NOT do" below.

### Tool-Priority Order (when the hook fires)

1. **Context7** — `mcp__plugin_context7_context7__resolve-library-id` → `__query-docs`. Version-specific official library/framework/SDK docs. **First.**
2. **Tavily** — `mcp__tavily-mcp__tavily_search` (search_depth=advanced). Blog posts, RFCs, advisories, error-message context. **Second.**
3. **playwright-cli** — `launch-process playwright-cli open <url>`. JS-gated / auth-walled / SPA pages Tavily cannot crawl. **Last (most expensive).**

This mirrors the Researcher guard from commit `82f3d15`.

## Research basis for the thresholds

The 2/3/5 numbers are not arbitrary — they sit at the convergence point of independent empirical sources:

| Source | Recommended retry cap |
|---|---|
| [Princeton NLP / RankSquire orchestration matrix](https://ranksquire.com/2026/04/21/ai-agents-orchestration-2026/) | 2–3 max; escalate after 3 |
| [Reflexion paper](https://arxiv.org/abs/2303.11366) / [SurePrompts guide](https://sureprompts.com/blog/reflexion-prompting-guide) | k=3 or k=5 mandatory |
| [Fast.io retry patterns](https://fast.io/resources/ai-agent-retry-patterns/) | 3–5 retries, then circuit breaker |
| [CRITICTOOL benchmark (EMNLP 2025)](https://aclanthology.org/2025.emnlp-main.1355.pdf) | Weights `skip/finish` 0.45 vs `retry` 0.05 — skip is **9× more valuable** than retry |
| [ICSE 2026 test repair](https://arxiv.org/html/2605.01471v1) | 6–7 retries with classification; without it, 113 sequential fruitless retries observed |
| [PALADIN ICLR 2026](https://arxiv.org/pdf/2509.25238) | Execution-level robustness is the central unsolved challenge; reactive call-level fixes are insufficient |

Why **2** is the pivot trigger (not 1, not 3):

- **1 failure = noise** (transient network/lock/timeout). Forcing doc lookup here inflates cost on legitimate transients.
- **2 failures = signal.** Two identical-context attempts produced identical-context errors. Empirical P(3rd attempt succeeds with no new info) is near-zero (PIVOT).
- **3 failures = enforcement.** Block until a strategy pivot is observed.
- **5 failures = hard stop.** Matches the maximum k in the Reflexion/Fastio/Princeton band.

## How to enable

The script is deployed to `~/.augment/scripts/hooks/failure-tracker.py` by `scripts/install.sh`. To activate the hooks, you must opt in **per-project** (recommended) or **globally** by adding the hooks block to your settings.

### Per-project (recommended)

Inside any repo where you run Auggie / Augment Code, add the contents of `settings.example.json` to that repo's `.augment/settings.json`:

```bash
# from inside the target repo:
mkdir -p .augment
cp ~/.augment/scripts/hooks/settings.example.json .augment/settings.json
# (or merge into an existing .augment/settings.json by hand)
```

Then add `.augment/.failure-tracker/` to that repo's `.gitignore` (the tracker writes per-session log files there):

```bash
echo ".augment/.failure-tracker/" >> .gitignore
```

### Globally (every Auggie session, all repos)

Add the hooks block to `~/.augment/settings.json` instead. Convenient but heavier — every launch-process command across every repo passes through the hook.

## Behaviour verification

You can dry-run the hook manually to confirm it works. Note that under Auggie, tool failure is signaled on `PostToolUse` via a non-empty `tool_error` field — there is no separate `PostToolUseFailure` event.

```bash
# Simulate three failures of "npm run dev":
for i in 1 2 3; do
  echo '{"hook_event_name":"PostToolUse","tool_name":"launch-process","tool_input":{"command":"npm run dev"},"tool_error":"exit 1","tool_response":{"exit_code":1,"stderr":"E"}}' \
    | AUGMENT_PROJECT_DIR=/tmp/test AUGMENT_CONVERSATION_ID=demo \
      ~/.augment/scripts/hooks/failure-tracker.py
done

# Now simulate the PreToolUse that should be blocked:
echo '{"hook_event_name":"PreToolUse","tool_name":"launch-process","tool_input":{"command":"npm run dev"}}' \
  | AUGMENT_PROJECT_DIR=/tmp/test AUGMENT_CONVERSATION_ID=demo \
    ~/.augment/scripts/hooks/failure-tracker.py
echo "exit=$?"   # expect: exit=2 with a multi-line block message on stderr
```

## Tunables (top of `failure-tracker.py`)

| Name | Default | Effect |
|---|---|---|
| `NUDGE_AT` | 2 | First failure count that triggers the inline recommendation |
| `BLOCK_AT` | 3 | First failure count that returns exit-2 with the doc-first guidance |
| `ESCALATE_AT` | 5 | First failure count that returns exit-2 with the hard-stop message |
| `WINDOW_MIN` | 30 | Rolling-window minutes used when counting failures |
| `PREFIX_TOKENS` | 2 | Number of leading non-flag tokens that define "the same command" — controls how aggressively variants collapse together |

If you need a stricter or looser policy in a specific repo, copy `failure-tracker.py` into that repo's `.augment/scripts/hooks/` and tune the constants — the hook resolves the script path via `${AUGMENT_PROJECT_DIR}` first.

## What this does NOT do

- **Does not block tools other than `launch-process`** — `matcher: "launch-process"` is the only registered scope for the enforcing `decide()` boundary. MCP retrieval calls (Context7, Tavily, etc.) are unaffected.
- **Does not enforce the 2/3/5 ladder on save-file/str-replace-editor** — the edit bucket records per-(tool, path) failures into the JSONL for observability, and the PostToolUse:save-file|str-replace-editor matcher runs the file-scoped `py_compile`/JSON validator (which can emit `decision:"block"` to round-trip syntax errors). But the rolling 2/3/5 threshold is not checked against the edit bucket — PreToolUse on file writes would be a pre-commit gate that contradicts the propose-then-validate model. Edits use Phase 2.N's user gate and Phase 2.N.5 standards-validator inside `/code-review-implement`, and the PostToolUse syntax-validator outside it.
- **Does not enforce that the doc lookup actually happened** — the block message *recommends* Context7/Tavily/playwright-cli but cannot mechanically verify the agent obeyed. After a block, the agent's next launch-process attempt may proceed; if it fails *again*, the count keeps rising and the next block fires immediately.
- **Does not retry for the agent** — this is a gate, not a circuit breaker. The agent is still responsible for the recovery action.
- **Does not survive across Auggie sessions for the same workspace** — sessions get their own tracker file. Within a session, the tracker persists through context compaction.
- **Does not understand command semantics** — `npm run dev` and `npm test` are treated as different prefixes, even if they're failing for the same upstream reason. The prefix collapser (first 2 non-flag tokens) is intentionally coarse — false-merges are more costly than false-splits.
