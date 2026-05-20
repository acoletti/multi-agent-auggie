<!-- SYNC: Source of truth is code-review/prompts/local-agent-strip-contract.md — deploy copy to $HOME/.claude/code-review/prompts/local-agent-strip-contract.md -->
# Local-Agent Output Strip Contract

The following thinking-residue patterns must be removed from local-model output before any downstream consumer (broker, blackboard, debate prompt, synthesis prompt) reads it. Apply non-greedy, global, in this exact order:

1. `<think>[\s\S]*?</think>` — Qwen3 base thinking blocks (XML form).
2. `Thinking\.\.\..*?\.\.\.done thinking\.` — Qwen3 plain-text thinking markers (with dotall flag for multi-line).
3. `<\|channel\|>analysis<\|message\|>[\s\S]*?<\|(end|message)\|>` — harmony-channel reasoning emitted by Qwen3 builds shipped after 2026-01-15.

After stripping, assert that NONE of these substrings remain in the cleaned output: `<think`, `</think`, `<|channel|`, `Thinking...`. If any remains, fail loud — return non-zero exit code or raise — do not silently pass through.

## Fail-loud does not waive the end-of-run banner contract

When a strip-failure aborts a phase (Phase 1 retrieval, Phase 2/3 sub-agent, Phase 4 synthesis), orchestrator-side consumers MUST still print the end-of-run session banner — including the `<not saved — review_save_session failed>` fallback when `session_id` is null — and attempt the `meta/verification` artifact write before exiting. "Fail loud" means surface the error and exit non-zero; it does not mean skip the cross-cutting reporting contract that lets the user resume or inspect the run.

## Rationale

Under `ollama launch claude` and raw `ollama run`, the `--think=false` CLI flag does NOT propagate to the Anthropic-compat HTTP shim. Thinking-mode models emit reasoning traces that, if unstripped, contaminate downstream analysis and produce recommendations anchored to the model's chain-of-thought rather than its conclusions. No alarm fires unless the assertion is enforced.

## Consumers

- `~/.claude/scripts/run_local_agent.sh` — applies all three patterns + assertion before writing the cleaned output file (used by `/code-review-local`, `/code-review-hybrid`, `/code-review-implement-{local,hybrid}`).
- `~/.claude/scripts/strip_thinking.sh` — orchestrator-side helper used by `/code-review-ollama` to strip Agent tool returns before storing to blackboard.
- `~/.claude/commands/code-review-ollama.md` — invokes `strip_thinking.sh` after each Agent call.
- `~/.claude/commands/code-review-local.md` — relies on `run_local_agent.sh` strip; no direct call.
- `~/.claude/commands/code-review.md` — defense-in-depth: orchestrator-side strip applied to broker outputs even though Anthropic API is not expected to emit these patterns (cheap safety net).
