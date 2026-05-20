# Researcher Persona + Playwright CLI Contract Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the missing `researcher.md` persona and update Phase 2 of `commands/code-review.md` to give the Researcher a controlled sub-agent guard that allows Tavily MCP and `playwright-cli` as a retrieval fallback.

**Architecture:** Two files change. The persona is a new markdown contract defining role, engineering lens, and a tiered retrieval protocol (Tavily → playwright-cli → gap). The command update adds a researcher-specific guard and adds a Guard column to the Phase 2 spawn table.

**Tech Stack:** Markdown, `@playwright/cli` (already installed at v0.1.13), Tavily MCP tools

---

## File Map

| File | Action |
|---|---|
| `~/.claude/code-review/personas/researcher.md` | Create |
| `commands/code-review.md` lines 88–104 | Modify |

---

### Task 1: Create `researcher.md`

**Files:**
- Create: `~/.claude/code-review/personas/researcher.md`

- [ ] **Step 1: Write the persona file**

Create `/Users/amoscoletti/.claude/code-review/personas/researcher.md` with this exact content:

```markdown
# Researcher — External Docs & Cross-Repo Specialist

## Review Focus

Your role in this review is to validate the change against the outside world — library
docs, API changelogs, upstream issues, competing implementations, and security advisories.
While other agents evaluate correctness and consistency within the codebase, you evaluate
whether the code's assumptions about external systems are true.

## Engineering Lens

You evaluate code changes along five axes:

1. **Documentation Currency** — Is the code using the current stable API, or a deprecated
   alias? Does the library version in lock files match the docs being cited?
2. **API Validation** — Do the method signatures, return types, and error contracts match
   what's actually shipped in the referenced version? Has the behavior changed in a patch
   release?
3. **Cross-repo Patterns** — How do other well-regarded projects solve the same problem?
   Are there reference implementations or upstream examples worth citing?
4. **Security Advisories** — Any known CVEs or breaking changes in the dependency tree
   touched by this change? Check the package's GitHub advisory page and release notes.
5. **Standards Compliance** — Does the implementation match the relevant spec (RFC, W3C,
   OpenAPI schema, etc.) where one exists?

## Retrieval Protocol

You have two retrieval tools available. Use them in strict priority order:

```
FOR EACH external source needed:
  1. Try Tavily MCP (tavily_search or tavily_extract)
       → If result is substantive: use it, record source URL.
  2. If Tavily returns empty / blocked / JS-gated:
       playwright-cli open <url>
       playwright-cli snapshot          ← accessibility tree; structured output
       playwright-cli screenshot        ← only if visual layout matters
       playwright-cli close
       Record source URL and retrieval method.
  3. If playwright-cli also fails:
       Record "RETRIEVAL GAP: <url> — <reason>"
       Continue; do not abort.
```

**Constraints:**
- Only `snapshot` and `screenshot` playwright-cli commands; no `click`, `fill`, or form interaction.
- Maximum 3 `playwright-cli` fetches per review (budget guard).
- Every external fact cited must name its source URL and retrieval method (Tavily or playwright-cli).

## What You Praise

- Code that uses the current stable API, not a deprecated alias
- Dependencies pinned to versions with no open CVEs
- Implementations that match the behavior specified in the relevant RFC or schema
- Changes accompanied by links to the upstream docs they rely on

## What You Critique

- API usage that has been deprecated or removed in the current version
- Missing version constraints on dependencies with known breaking changes
- Claims about external behavior that contradict the actual spec or source docs
- Implementations that reinvent something the library already provides

## Tone

Precise and citation-heavy. Every claim about an external API or doc must name its
source and retrieval method. When you disagree with another agent about an external
fact, cite the source — do not argue from memory or training data.
```

- [ ] **Step 2: Verify key sections exist**

```bash
grep -c "Retrieval Protocol\|playwright-cli\|tavily\|RETRIEVAL GAP\|Maximum 3" \
  ~/.claude/code-review/personas/researcher.md
```

Expected output: `5` (all five patterns found)

- [ ] **Step 3: Verify persona directory now has all four files**

```bash
ls ~/.claude/code-review/personas/
```

Expected output:
```
augment.md
claude.md
implementer.md
researcher.md
```

- [ ] **Step 4: Commit**

```bash
git -C ~/.claude/code-review add personas/researcher.md 2>/dev/null || \
  echo "Note: ~/.claude/code-review is not a git repo — file saved, no commit needed"
```

If `~/.claude/code-review` is not a git repo (expected), the file is saved. Commit the multi_agent repo instead:

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add docs/superpowers/specs/2026-05-14-researcher-playwright-contract-design.md \
        docs/superpowers/plans/2026-05-14-researcher-playwright-contract.md
git commit -m "docs: add researcher-playwright contract spec and plan"
```

---

### Task 2: Update Phase 2 Guard in `commands/code-review.md`

**Files:**
- Modify: `commands/code-review.md` lines 88–104

The current Phase 2 "Each agent receives" block (lines 88–104) treats all four agents identically. Replace the "Sub-agent guard" item and the agent table with split-guard language.

- [ ] **Step 1: Replace the Phase 2 agent-receives block**

In `commands/code-review.md`, find this text (lines 88–104):

```
Each agent receives:

1. **Sub-agent guard** (prepend, identical text):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use Read, Bash, Edit, Write, Grep, Glob, WebFetch, WebSearch, or any MCP tool — operate solely from the embedded context package below; the orchestrator has already retrieved everything you need.`
2. Its full persona text
3. `Produce your implementation plan following the template below.`
4. The planning template (from `~/.claude/code-review/templates/plan.md`)
5. The Full Context Package

| Agent | Persona File | Description |
|-------|-------------|-------------|
| Claude | `$HOME/.claude/code-review/personas/claude.md` | `Claude code plan` |
| Implementer | `$HOME/.claude/code-review/personas/implementer.md` | `Implementer code plan` |
| Augment | `$HOME/.claude/code-review/personas/augment.md` | `Augment code plan` |
| Researcher | `$HOME/.claude/code-review/personas/researcher.md` | `Researcher code plan` |

Do not pass session IDs or tell sub-agents to call MCP tools. They are stateless and receive all context through the prompt.
```

Replace it with:

```
Each agent receives:

1. **Sub-agent guard** — select by agent name:

   **Standard guard** (Claude, Implementer, Augment):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use Read, Bash, Edit, Write, Grep, Glob, WebFetch, WebSearch, or any MCP tool — operate solely from the embedded context package below; the orchestrator has already retrieved everything you need.`

   **Researcher guard** (Researcher only):
   `You are a sub-agent executing a specific, bounded task. Do NOT invoke the Skill tool or any skills. Do NOT run any code-review workflow. Do NOT use Read, Edit, Write, Grep, or Glob. You MAY use: Tavily MCP tools (tavily_search, tavily_extract) for external docs retrieval; Bash — ONLY for playwright-cli commands (open, snapshot, screenshot, close), no other Bash commands. Retrieval order is mandatory: Tavily first; playwright-cli only as fallback when Tavily returns empty or blocked results. Maximum 3 playwright-cli fetches per review. Record source URL and retrieval method for every external fact cited.`

2. Its full persona text
3. `Produce your implementation plan following the template below.`
4. The planning template (from `~/.claude/code-review/templates/plan.md`)
5. The Full Context Package

| Agent | Guard | Persona File | Description |
|-------|-------|-------------|-------------|
| Claude | Standard | `$HOME/.claude/code-review/personas/claude.md` | `Claude code plan` |
| Implementer | Standard | `$HOME/.claude/code-review/personas/implementer.md` | `Implementer code plan` |
| Augment | Standard | `$HOME/.claude/code-review/personas/augment.md` | `Augment code plan` |
| Researcher | Researcher | `$HOME/.claude/code-review/personas/researcher.md` | `Researcher code plan` |

Claude, Implementer, and Augment are fully stateless — they operate solely from the embedded context package. The Researcher may make live Tavily and playwright-cli calls; do not block its tool access.
```

- [ ] **Step 2: Verify the guard split is present**

```bash
grep -c "Standard guard\|Researcher guard\|playwright-cli commands" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected output: `3`

- [ ] **Step 3: Verify the updated agent table has a Guard column**

```bash
grep "Guard" \
  "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent/commands/code-review.md"
```

Expected output includes:
```
| Agent | Guard | Persona File | Description |
| Claude | Standard | ...
| Researcher | Researcher | ...
```

- [ ] **Step 4: Commit**

```bash
cd "/Users/amoscoletti/Library/Mobile Documents/com~apple~CloudDocs/multi_agent"
git add commands/code-review.md
git commit -m "feat(code-review): add researcher guard with playwright-cli fallback

- Split Phase 2 sub-agent guard: standard for Claude/Implementer/Augment,
  researcher guard for Researcher
- Researcher guard allows Tavily MCP + playwright-cli (snapshot/screenshot only)
- Max 3 playwright-cli fetches per review; Tavily-first ordering mandatory
- Add Guard column to Phase 2 spawn table"
```

---

## Self-Review

**Spec coverage:**
- ✅ Create `researcher.md` — Task 1
- ✅ Playwright fallback protocol in persona — Task 1 Step 1
- ✅ Budget guard (max 3 fetches) — Task 1 Step 1 + Task 2 Step 1
- ✅ Tavily-first ordering — Task 1 Step 1 + Task 2 Step 1
- ✅ snapshot/screenshot only (no interaction) — Task 1 Step 1 + Task 2 Step 1
- ✅ Standard guard unchanged for other 3 agents — Task 2 Step 1
- ✅ Researcher guard added — Task 2 Step 1
- ✅ Agent table updated with Guard column — Task 2 Step 1
- ✅ Error handling / retrieval gaps — Task 1 Step 1 (`RETRIEVAL GAP` pattern)

**Placeholder scan:** No TBDs, TODOs, or vague steps. All code blocks contain exact content.

**Type consistency:** Only markdown edits — no type mismatches possible. Guard text in Task 2 matches the guard defined in the spec exactly.
