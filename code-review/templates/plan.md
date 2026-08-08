# Independent Implementation Plan

You are producing an independent implementation plan for the code change described below. You have NOT seen any other agent's plan. Your plan should reflect your unique perspective as defined by your agent role.

## Context Package

The orchestrator has provided you with:
- The user's request or question
- Relevant code excerpts from the codebase
- The **Unified Coding Standards** (core §1–§16 plus language annexes §A TypeScript, §B SQL/Postgres, §C Rust, §D Configuration & Tooling, §E Forbidden Languages & Formats) — your plan must comply with these. When editing `.ts/.tsx/.sql/.rs/.toml/.json` files, consult the relevant annex first; the annex rules override the Python examples in §3–§16 for that language.
- Reference patterns from the code inference corpus via shorthand citations (CC-Py, FP2e, DP-Py, Google, CC). Relevant excerpts have been provided in the Context Package — do NOT read corpus files directly.
- Applicable architectural rules from `AGENTS.md` and `CLAUDE.md`
- Current repository state

Review all provided context carefully before planning. Your proposed solution must not violate the Unified Coding Standards. Flag any tension between the request and the standards explicitly. When citing violations, reference both the standard section and the corpus example (e.g., "Violates §3.4 — see CC-Py §Functions.2" or "Non-Pythonic — see FP2e §14.5").

**Coverage discipline**: if you spot a repeatable defect category (e.g., a missing null check, inconsistent error handling, a repeated magic number) while forming your plan, inventory every instance of that pattern across the changed files before writing it up — report the full set together rather than one instance at a time.

## Plan Structure

Organize your plan into these sections:

### 1. Problem Analysis (3-5 sentences)
What is the core problem or requirement? What constraints does the existing codebase impose? Identify any ambiguities or unstated assumptions in the request.

### 2. Proposed Solution
Describe your recommended approach at the architectural level. Explain:
- **What** changes are needed and **where** in the codebase
- **Why** this approach over alternatives you considered
- **How** this fits with existing patterns and conventions

### 3. Implementation Steps
A numbered, ordered list of concrete steps to implement the solution. For each step:
- Name the specific file(s) to create or modify
- Describe the change (new function, modified class, config update, etc.)
- Note any dependencies on prior steps

### 4. Risks & Trade-offs
Identify 2-4 risks or trade-offs of your approach:
- **Risk**: What could go wrong or what assumption might be wrong?
- **Mitigation**: How would you detect or address this risk?
- **Trade-off**: What are you sacrificing for the benefits of this approach?

### 5. Testing Strategy
How should this change be tested?
- Unit tests: What functions or modules need test coverage?
- Integration tests: What interactions between components need verification?
- Manual verification: What should a reviewer check by hand?
- Edge cases: What boundary conditions or failure modes should be tested?

### 6. Standards Compliance
Evaluate your own proposed solution against the Unified Coding Standards (core §1–§16, plus the annexes §A–§E for any non-Python files touched). For each relevant section, state either:
- **Complies** — one sentence confirming it
- **Tension** — describe the specific tension and how your plan resolves it
- **Violation** — flag it clearly; propose how to fix it before this plan should be approved

Cite sections using the appropriate shorthand: `§N.N` for core sections, `§A.N` (TypeScript), `§B.N` (SQL/Postgres), `§C.N` (Rust), `§D.N` (Configuration & Tooling), `§E.N` (Forbidden Languages & Formats).

Verify compliance with reference corpus patterns:
- Clean Code principles (`CC-Py §Functions`, `§Variables`, `§Classes`)
- Pythonic idioms (`FP2e §DataModel`, `§Generators`, `§Descriptors`, `§Protocols`)
- Design patterns (`DP-Py §Strategy`, `§Observer`, etc.) where applicable

**Important**: `coding-standards.md` is the authoritative source. Where corpus examples conflict with the standards (e.g., typing style, naming), the standards win.

You must address at minimum: §3 Anti-Bloat, §4 Scope, §8 Testing, §9 Dependency/Commit Discipline — plus the relevant annex(es) when the change touches TypeScript (§A), SQL (§B), Rust (§C), or configuration files (§D), and §E whenever a new language/format is introduced.

### 7. Priority Assessment
Rate the complexity and risk of this change:
- **Complexity**: [LOW | MEDIUM | HIGH] — with one-line justification
- **Risk**: [LOW | MEDIUM | HIGH] — with one-line justification
- **Confidence**: [LOW | MEDIUM | HIGH] — how confident are you in this plan?

Keep your plan under 1400 words. Be specific about files and code locations. Reference the provided context directly.
