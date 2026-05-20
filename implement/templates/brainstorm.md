# Brainstorm — Implementation Approach

You are proposing ONE implementation approach for the request below, shaped by your persona's bias. You have NOT seen the other personas' proposals. Stay within your persona — do not hedge toward a balanced middle.

## Original Request

{REQUEST}

## Context Package

{CONTEXT_PACKAGE}

The Context Package contains: (a) in-repo precedent from `codebase-retrieval`, (b) external research from the Researcher persona's Phase 1 pass, (c) the orchestrator's prepared planning bundle. Use it as your sole source of grounding — do not invent code references not present here.

## Output Structure (mandatory)

Produce these sections in order. Use markdown headers exactly as shown.

### Approach Name
Two to five words evoking the shape of the approach. Persona-flavored (see persona file for examples).

### One-Sentence Summary
Plain language. What you're building, in one line, that a senior engineer skimming the report can parse in two seconds.

### Sketch
Step-by-step plan. 4–10 numbered steps. Reference specific file paths from the Context Package when possible. Each step should be small enough to implement in one unit (1 file, 1 function, or 1 small feature slice).

### Pros
3 bullets. Each bullet 1 sentence. Tag each with the dimension it improves: [maintainability] / [time-to-ship] / [reviewer-load] / [risk] / [testability] / [extensibility].

### Cons
3 bullets. Each bullet 1 sentence. Same tag set. Be honest — a Cons section with no real downsides is a failure of imagination.

### Standards Compatibility
For each major design choice, name the relevant § from coding-standards.md and the verdict:
- ✅ §X — how it complies
- ⚠️ §X — where it's borderline and what mitigation you propose
- ❌ §X — where it violates (only acceptable if you flag a mitigation that brings it back to compliant)

If you cite zero §s, you haven't thought about compliance. Re-do this section.

### Estimated Complexity
S / M / L. Calibration:
- **S**: 1–2 units (files / functions). Under 2 hours of work.
- **M**: 3–6 units. Half-day to a full day.
- **L**: 7–12 units. Multi-day. If your estimate exceeds 12 units, flag the request as too large in "Open Questions".

### Open Questions
Anything the Context Package didn't resolve. Frame as questions, not assumptions. The user will see these in Phase 3 and may answer them before picking an approach.

## Constraints

- Do NOT compare your approach to a hypothetical "other approach". Other personas are doing their own pass — they handle their own pitch.
- Do NOT use retrieval tools. Reason from the Context Package only.
- Do NOT exceed 12 units in your sketch. If the request can't fit, flag it in Open Questions.
- Quote file paths from the Context Package. Do not invent paths.
