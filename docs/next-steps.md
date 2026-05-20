# Next Steps

Live punch list of follow-up work. Each item references the originating context (PR, review session, issue) so it stays grounded.

---

## After PR #1 (`feat(shepherd): §18.6 phase-aware contract`)

Branch: `code-review-implement/d6533b15350e` → `develop`
Review session: `d6533b15350e`
Implement session: `implement-d6533b15350e`
PR: https://github.com/acoletti/multi-agent/pull/1

### Manual smoke tests (CI cannot cover these)

The unit suite (53 tests in `scripts/hooks/test_session_shepherd_contract.py`) covers each new behavior in isolation against a tempdir state file. The integration behaviors that only surface live require a real `/code-review` run:

1. **`Session: <session_id>` banner in Phase 4 output.** Fire `/code-review` on any small change in a repo with the deployed hooks; confirm the literal line `Session: <uuid>` appears in the Phase 4 banner block — that line is what the `UserPromptSubmit` shepherd nudge and downstream tooling key on.
2. **`RESUME-REQUIRED` nudge on follow-up.** After `/code-review` ends and the orchestrator has called `review_save_session`, open a fresh prompt referencing that session. Verify the `session-shepherd` hook emits an `additionalContext` block starting `RESUME-REQUIRED: prior review-context session 'rev-X'` and that the orchestrator actually calls `review_resume_session(<id>)` before answering. Cleared after the resume call; auto-clears after the 1h TTL.
3. **Parallel SubagentStop dedupe under real fan-out.** During Phase 2 or Phase 3 (4 parallel board agents), confirm at most ONE `additionalContext` nudge per `(session_id, phase_counter)` fires — the LRU ring buffer at `.claude/.shepherd/dedupe/<sid>.json` should swallow the other three. Without this, every fan-out produces 4 identical nudges.
4. **Phase 2.N.0 Stale Artifact Check on real drift.** Run `/code-review-implement` against a parent session, then deliberately mutate a tracked-file mtime between units (e.g., `touch <unit-path>`). Confirm the next unit's Phase 2.N.0 logs `Stale: <unit.path> drifted since Phase 0 snapshot — refreshing context tier.` and refreshes ONLY that key (not the whole bundle).
5. **Insufficient-context fallback wiring.** Trigger the phase-broker fallback by submitting a follow-up that needs external information not in the artifacts. Verify the 3+1 swarm spawns with the §17 allowlist (`tavily_search`/`tavily_extract` only) and that the spawn guard rejects any attempt at `tavily_map`/`crawl`/`research`.

### Standards-validator catch-up

Phase 2.N.5 standards-validator was skipped for all 14 PR #1 units (skip rationale: the synthesis was detailed enough to apply §3/§4/§8/§17/§18 directly during each edit, and 14 extra Agent calls would have added ~30+ minutes of latency). The cheapest path to validator coverage on the PR diff:

```
git diff develop..code-review-implement/d6533b15350e
```

Feed that diff (or a per-file slice) into a fresh `/code-review` run with the request `/code-review Re-validate this diff for §3/§4/§8/§17/§18 compliance only; treat as standards-validator catch-up.` The synthesizer will surface any spec violations the in-process implementer would have caught.

---

## Synthesis follow-ups deferred from PR #1

The Phase 4 synthesis identified seven "Superpower Nudges" (Researcher persona). Per Resolved Disagreement #5, six of them were deferred from PR #1's scope as "documentation observations, not shippable scope". They remain worth pursuing as separate explorations:

1. **MCP Tasks (async + resumable)** for `review_index_files` and other long-running review-context calls. 2025-11-25 spec primitive; would let Phase 1 indexing run in parallel with Phase 2 prep. Requires server-side adoption in the review-context MCP server. Source: `blog.modelcontextprotocol.io/posts/2025-11-25-first-mcp-anniversary`, `workos.com/blog/mcp-2025-11-25-spec-update`.
2. **MCP Elicitation (URL mode)** for human-gated synthesis acceptance — instead of the orchestrator silently printing the report and prompting `Here is the board's recommendation. May I proceed...?`, `review_save_session` could `elicit` user confirmation (`Approve and freeze handoff? yes/no/edit`) before sealing `phase4/handoff`. Strictly better UX than text-only prompts. Source: `dzone.com/articles/mcp-elicitation-human-in-the-loop-for-mcp-servers`.
3. **Server-side agent loops (Sampling-with-Tools, SEP-1577).** `review_prepare_board_context` could become an agent loop that iterates retrieval queries internally until coverage thresholds are met, replacing the orchestrator-driven retry. Eliminates round-trips for the most expensive Phase 1 step.
4. **Plan-Execute-Verify-Replan (VMAO) loop** for the insufficient-context fallback swarm. ICLR 2026 workshop pattern — decompose the user's follow-up into a DAG of sub-questions, execute in parallel, LLM-verify completeness, replan to fill gaps. Currently PR #1 ships a flat 3+1 swarm with no completeness verifier. Source: `arxiv.org/pdf/2603.11445`.
5. **Beta-Binomial stability cap for swarm rounds.** PR #1 ships the cap as a numeric budget (4 calls total per swarm) but not as a stability-detection mechanism. The NeurIPS 2025 pattern (Hu et al.) models consensus dynamics as a time-varying Beta-Binomial mixture and stops early on agreement ≥ 0.75. Wire this in if multi-round swarms (which PR #1 explicitly disallows) ever become necessary. Source: `openreview.net/forum?id=Vusd1Hw2D9`.
6. **Code-execution-with-MCP pattern** for token-thrifty phase-broker prep. Anthropic engineering pattern; 98.7% token reduction by having agents write Python that drives MCP rather than emitting tool-call JSON. The phase-broker prep step is a natural fit — a single code-execution sub-agent could mutate `review_*` artifacts in a loop instead of multiple orchestrator round-trips. Source: `anthropic.com/engineering` (code-execution-with-mcp).

The seventh nudge (SubagentStop hook for cross-agent state aggregation) **did ship** in PR #1.

---

## Process improvements (lessons from the PR #1 run)

These aren't user-visible features — they're shifts in how `/code-review` and `/code-review-implement` should run next time:

1. **Synthesis path verification.** The Phase 4 synthesizer hallucinated two paths (`tests/hooks/test_session_shepherd_contract.py` instead of `scripts/hooks/...`; `scripts/.claude/settings.example.json` instead of `scripts/hooks/...`). The Phase 1 verifier caught both as `contradicted_items` and the orchestrator's fix-and-proceed prompt resolved them, but a cleaner fix is upstream: the synthesizer should always ground new-file paths in actual `Read`/`codebase-retrieval` results rather than convention-based inference. Consider adding a Phase 4-side path-existence check before sealing `phase4/handoff`.
2. **Per-unit overhead for same-file modifications.** Five PR #1 units (step-1 through step-5) all modified `scripts/hooks/session-shepherd.py` and produced five separate commits in sequence. The git tree is clean but the implementer overhead per-unit (Read → Edit → diff → pytest → commit → store artifact) is non-trivial. Consider a `--bundle-same-file` flag for `/code-review-implement` that fuses adjacent units touching the same path into a single commit when their `depends_on` graph is linear. Trade-off: harder to bisect a bad change, easier on the wall clock.
3. **Validator latency budget.** Skipping Phase 2.N.5 for all 14 units saved ~30 minutes but loses the in-process catch. A middle path: run the validator on the FIRST unit only as a smoke check (validates the synthesis's §-citation accuracy), then skip subsequent units that touch the same file. The synthesis's standards-compliance assertions are a unit, not per-edit, so the first-unit pass is the high-signal one.

---

## Backlog (not yet scoped)

- A future `/code-review` on PR #1 would surface its own incremental improvements. Worth running once after PR #1 merges, scoped to the new files only: `scripts/hooks/session-shepherd.py` (the new functions), `code-review/prompts/phase-broker.md` (insufficient-context section), `code-review/coding-standards.md` §18.6.
- The `superpowers` doc subtree at `docs/superpowers/` is untouched by PR #1 — if any of the superpower nudges above ship, their design docs belong there.
