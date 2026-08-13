"""Contract tests for the Phase 4 standards hard gate wiring (Auggie variant).

These assert that the gate's moving parts stay connected across the files
that implement it. The gate is prompt-level machinery, so the failure mode it
guards against is silent drift: a renamed artifact key or a dropped template
section would leave the workflow describing a gate that never fires.

Unlike the sibling Claude-Code-flavored repo, this repo's architectural
convention is that the orchestrator (`commands/code-review-augment.md`) never
calls dynamic MCP tools directly — the disposable Phase 1 Retrieval Agent
(`code-review/prompts/phase1-retrieval-agent.md`) does, returning a JSON
payload the orchestrator only reads and gates on. These tests assert that
split explicitly, not just the upstream shape.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

RETRIEVAL_AGENT = REPO_ROOT / "code-review" / "prompts" / "phase1-retrieval-agent.md"
COMMAND = REPO_ROOT / "commands" / "code-review-augment.md"
SYNTHESIS = REPO_ROOT / "code-review" / "templates" / "synthesis.md"
STANDARDS = REPO_ROOT / "code-review" / "coding-standards.md"
AGENTS = REPO_ROOT / "AGENTS.md"

ARTIFACT_KEY = "context/standards_verdict"
GATE_HEADER = "## Standards Hard Gate (armed)"
BLOCKED_SECTION = "#### Blocked: Standards Violations"


class StandardsGateWiringTests(unittest.TestCase):
    """The gate spans five files; each link is asserted explicitly."""

    def setUp(self):
        self.retrieval_agent = RETRIEVAL_AGENT.read_text(encoding="utf-8")
        self.command = COMMAND.read_text(encoding="utf-8")
        self.synthesis = SYNTHESIS.read_text(encoding="utf-8")
        self.standards = STANDARDS.read_text(encoding="utf-8")
        self.agents = AGENTS.read_text(encoding="utf-8")

    def test_retrieval_agent_runs_the_deterministic_check(self):
        """The MCP calls live in the disposable retrieval agent, not the orchestrator."""
        self.assertIn("mcp__code-inference-query__check_against_standards", self.retrieval_agent)
        self.assertIn("mcp__code-inference-query__validate_boundary", self.retrieval_agent)

    def test_orchestrator_never_calls_the_mcp_tools_directly(self):
        """Repo-specific invariant: the orchestrator only reads the resulting artifact."""
        self.assertNotIn("mcp__code-inference-query__check_against_standards", self.command)
        self.assertNotIn("mcp__code-inference-query__validate_boundary", self.command)

    def test_retrieval_agent_return_contract_declares_the_field(self):
        self.assertIn('"standards_verdict"', self.retrieval_agent)

    def test_verdict_artifact_key_matches_between_phases(self):
        """Phase 1 stores the key Phase 4 reads."""
        self.assertEqual(self.command.count(ARTIFACT_KEY), 5)

    def test_phase4_gate_reads_the_boundary_flags(self):
        self.assertIn("high_violation_density", self.command)
        self.assertIn("blocked_sections", self.command)

    def test_gate_header_matches_template_trigger(self):
        """The template keys off the exact header the orchestrator emits."""
        self.assertIn(GATE_HEADER, self.command)
        self.assertIn(GATE_HEADER, self.synthesis)

    def test_template_defines_the_blocked_section(self):
        self.assertIn(BLOCKED_SECTION, self.synthesis)
        self.assertIn(BLOCKED_SECTION, self.command)

    def test_coding_standards_defines_nesting_depth_section(self):
        self.assertIn("### §3.12 Nesting Depth", self.standards)

    def test_agents_md_documents_the_gate_via_the_retrieval_agent(self):
        """AGENTS.md must attribute the MCP call to the retrieval agent, not the orchestrator."""
        self.assertIn(ARTIFACT_KEY, self.agents)
        self.assertIn("inside the disposable Phase 1 Retrieval Agent", self.agents)


if __name__ == "__main__":
    unittest.main()
