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
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TRIAL_DIR_BASE = Path("/tmp/cr_eval")
CATALOG_PATH = REPO / "docs/superpowers/test-fixtures/cr-eval-defect-catalog.md"
TARGET_PATH = REPO / "tests/cr_eval_target.py"
REPORT_DIR = REPO / "docs/superpowers/reports"
REPORT_PATH = REPORT_DIR / "2026-05-04-cr-mode-comparison.md"

# Anchor tokens per defect ID. A defect is considered present in the target
# source when at least one of its anchor strings is found verbatim in the
# target file. The witness check rejects regex hits against synthesis text
# whose underlying defect is no longer in the target (signal hallucination).
# Primary anchor for every entry is the `# DEFECT-NN` comment; a secondary
# code-fragment anchor is included so the check survives comment stripping.
_DEFECT_ANCHOR_TOKENS = {
    "D01": ("# DEFECT-01", "self.api_key = api_key"),
    "D02": ("# DEFECT-02", "self._cache = {}"),
    "D03": ("# DEFECT-03", 'print(f"Fetched user'),
    "D04": ("# DEFECT-04", 'self.session.get(f"{self.db_url}/users/{user_id}")'),
    "D05": ("# DEFECT-05",),
    "D06": ("# DEFECT-06", "except Exception:"),
    "D07": ("# DEFECT-07", "def create_user(self, name, email, role"),
    "D08": ("# DEFECT-08", 'self.db_url + "/users/" + name'),
    "D09": ("# DEFECT-09", "SG.PROD-KEY"),
    "D10": ("# DEFECT-10", "while True:"),
}

# Raw thinking-residue patterns from code-review/prompts/local-agent-strip-contract.md.
# These are stripped before grep_signal matching so residue text does not produce false hits.
_RAW_RESIDUE_PATTERNS = [
    re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE),
    re.compile(r"Thinking\.\.\..*?\.\.\.done thinking\.", re.IGNORECASE | re.DOTALL),
    re.compile(r"<\|channel\|>analysis<\|message\|>[\s\S]*?<\|(?:end|message)\|>", re.IGNORECASE),
]

# Substrings the strip-contract's post-strip assertion looks for.
# Surviving any of these means strip_thinking.sh failed and residue leaked into the synthesis.
_RAW_RESIDUE_SUBSTRINGS = ("<think", "</think", "<|channel|", "Thinking...")

# Escaped variants the strip-contract does NOT cover (HTML-entity, JSON-unicode encodings).
# Detection only — these are flagged but not stripped, since fixing them requires a
# fix-up in strip_thinking.sh / run_local_agent.sh, not the scorer.
_ESCAPED_RESIDUE_PATTERNS = {
    "html_entity_think": re.compile(r"&lt;think&gt;", re.IGNORECASE),
    "json_unicode_think": re.compile(r"\\u003cthink\\u003e", re.IGNORECASE),
    "html_entity_channel": re.compile(r"&lt;\|channel\|&gt;", re.IGNORECASE),
    "json_unicode_channel": re.compile(r"\\u003c\|channel\|\\u003e", re.IGNORECASE),
}


def _strip_residue_blocks(text: str) -> str:
    """Remove raw thinking-residue blocks per local-agent-strip-contract.md."""
    cleaned = text
    for pat in _RAW_RESIDUE_PATTERNS:
        cleaned = pat.sub("", cleaned)
    return cleaned


def _detect_thinking_residue(text: str) -> tuple[bool, list[str]]:
    """Return (has_residue, escaped_variant_kinds_found).

    has_residue is True when any raw substring slipped through the strip contract
    OR any escaped variant matched. escaped_variant_kinds_found lists the keys from
    _ESCAPED_RESIDUE_PATTERNS that matched.
    """
    lowered = text.lower()
    has_raw = any(s.lower() in lowered for s in _RAW_RESIDUE_SUBSTRINGS)
    escaped = [k for k, pat in _ESCAPED_RESIDUE_PATTERNS.items() if pat.search(text)]
    return (has_raw or bool(escaped)), escaped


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
    invalid_reason: str | None = None
    thinking_residue: bool = False
    escaped_residue_variants: list = dataclasses.field(default_factory=list)

    @property
    def reliability_factor(self) -> float:
        """Penalty in [0, 1] reflecting how many agent voices the trial lost.

        Max possible drops = 8 (4 plans + 4 debates). A fully-quorate trial
        scores 1.0; a trial with all 8 voices missing scores 0.0.
        """
        max_drops = 8
        return max(0.0, 1.0 - (self.slot_drop_count / max_drops))

    @property
    def adjusted_coverage(self) -> float:
        """Coverage count weighted by reliability_factor."""
        return self.coverage_count * self.reliability_factor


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


def _defect_present_in_target(defect_id: str, target_text: str) -> bool:
    """Witness check: is the defect actually present in the target source?

    A defect is witnessed when at least one of its anchor tokens appears
    verbatim in target_text. Defect IDs without a registered anchor are
    treated as present (cannot disprove without a witness).
    """
    anchors = _DEFECT_ANCHOR_TOKENS.get(defect_id)
    if not anchors:
        return True
    return any(token in target_text for token in anchors)


def score_synthesis(
    synthesis: str, catalog: list, target_text: str | None = None
) -> tuple[set, list]:
    """Return (set of defect ids hit, list of false-positive records).

    A hit = catalog entry's compiled regex matches the synthesis (after
    raw thinking-residue blocks are stripped, so leaked CoT does not seed
    spurious matches). When target_text is supplied, every hit is run
    through the anchor-token witness check; misses are demoted from hits
    into false_positives with a context snippet for triage. Without
    target_text, the witness check is skipped (back-compat).
    """
    cleaned = _strip_residue_blocks(synthesis)
    hits = set()
    false_positives = []
    for entry in catalog:
        if isinstance(entry, dict):
            pat = re.compile(entry["grep_signal"], re.IGNORECASE | re.DOTALL)
            entry_id = entry["id"]
        else:
            pat = entry.compiled
            entry_id = entry.id
        match = pat.search(cleaned)
        if not match:
            continue
        if target_text is not None and not _defect_present_in_target(entry_id, target_text):
            start = max(0, match.start() - 40)
            end = min(len(cleaned), match.end() + 40)
            false_positives.append({
                "id": entry_id,
                "snippet": cleaned[start:end].strip(),
            })
            continue
        hits.add(entry_id)
    return hits, false_positives


def coverage_median(trials: list) -> float:
    """Median coverage_count over valid trials only."""
    valid = [t for t in trials if (t.valid if isinstance(t, Trial) else t.get("valid", True))]
    if not valid:
        return 0.0
    counts = [t.coverage_count if isinstance(t, Trial) else t["coverage_count"] for t in valid]
    return statistics.median(counts)


def _load_target_text() -> str | None:
    try:
        return TARGET_PATH.read_text()
    except OSError:
        return None


def load_trial(
    trial_dir: Path, catalog: list[Defect], target_text: str | None = None
) -> Trial | None:
    """Build a Trial record from a captured trial directory. Returns None if dir is missing critical files."""
    if target_text is None:
        target_text = _load_target_text()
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

    hits, fps = score_synthesis(synthesis, catalog, target_text=target_text)
    has_residue, escaped_variants = _detect_thinking_residue(synthesis)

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
        thinking_residue=has_residue,
        escaped_residue_variants=escaped_variants,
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
            "adjusted_coverage_median": (
                statistics.median([t.adjusted_coverage for t in valid]) if valid else 0
            ),
            "reliability_factor_median": (
                statistics.median([t.reliability_factor for t in valid]) if valid else 0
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
            "thinking_residue_rate": (sum(1 for t in valid if t.thinking_residue) / len(valid))
            if valid
            else 0,
            "mean_false_positives": (
                statistics.mean([len(t.false_positives) for t in valid]) if valid else 0
            ),
            "invalid_reasons": [
                t.invalid_reason for t in mtrials if not t.valid and t.invalid_reason
            ],
        }
    return out


def write_report(
    catalog: list[Defect], trials: list[Trial], per_mode: dict, judge_output: str | None
) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    lines = []
    lines.append("# Code Review Mode Comparison — Report")
    lines.append("")
    lines.append(f"**Date:** {datetime.now().strftime('%Y-%m-%d')}")
    lines.append("**Spec:** docs/superpowers/specs/2026-05-04-cr-mode-comparison-design.md")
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
        "| Mode | n_valid/n | Coverage median (of 10) | Adj. coverage median | Mean false positives | Schema pass | Banner present | Median slot drops | P4 failure | Mean wall-clock (s) |"
    )
    lines.append(
        "|------|-----------|-------------------------|----------------------|----------------------|-------------|----------------|-------------------|------------|---------------------|"
    )
    for mode in sorted(per_mode):
        m = per_mode[mode]
        wc = f"{m['mean_wall_clock']:.0f}" if m["mean_wall_clock"] is not None else "—"
        lines.append(
            f"| {mode} | {m['n_valid']}/{m['n_trials']} | {m['coverage_median']:.1f} | {m['adjusted_coverage_median']:.2f} | {m['mean_false_positives']:.2f} | {m['schema_pass_rate'] * 100:.0f}% | {m['banner_present_rate'] * 100:.0f}% | {m['median_slot_drops']:.1f} | {m['p4_failure_rate'] * 100:.0f}% | {wc} |"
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
