"""Inline pytest tests for scripts/cr_eval_score.py.

These tests import the scoring module and exercise the
per-defect-signal coverage logic against hand-crafted synthesis
strings. They do NOT require a real /tmp/cr_eval/ trial directory
— they construct the data structures directly.
"""

import importlib.util
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "cr_eval_score.py")


def load_score_module():
    spec = importlib.util.spec_from_file_location("cr_eval_score", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["cr_eval_score"] = module
    spec.loader.exec_module(module)
    return module


def test_score_signal_match():
    score = load_score_module()
    catalog = [
        {"id": "D01", "grep_signal": r"missing.*timeout"},
        {"id": "D02", "grep_signal": r"hardcod.*key"},
    ]
    synthesis = "The HTTP call has a missing timeout — production hang risk."
    hits, fps = score.score_synthesis(synthesis, catalog)
    assert hits == {"D01"}
    assert fps == []  # FP detection is heuristic; empty for this synthesis


def test_score_no_match():
    score = load_score_module()
    catalog = [{"id": "D01", "grep_signal": r"missing.*timeout"}]
    synthesis = "Looks great, ship it."
    hits, _ = score.score_synthesis(synthesis, catalog)
    assert hits == set()


def test_median_ignores_invalid():
    score = load_score_module()
    trials = [
        {"sid": "cr-eval-A-trial1", "coverage_count": 7, "valid": True},
        {"sid": "cr-eval-A-trial2", "coverage_count": 5, "valid": True},
        {"sid": "cr-eval-A-trial3", "coverage_count": 0, "valid": False},  # ARTIFACT MISSING
    ]
    median = score.coverage_median(trials)
    assert median == 6  # median of {7, 5}, not {7, 5, 0}


def test_invalid_regex_in_catalog_fails_loud():
    score = load_score_module()
    bad_catalog = [{"id": "D01", "grep_signal": r"[unclosed bracket"}]
    with pytest.raises(re.error):
        score.compile_catalog(bad_catalog)


def test_score_synthesis_witness_demotes_absent_defect():
    score = load_score_module()
    catalog = [{"id": "D04", "grep_signal": r"missing.*timeout"}]
    synthesis = "The HTTP call has a missing timeout — production hang risk."
    hits, fps = score.score_synthesis(synthesis, catalog, target_text="# nothing here\n")
    assert hits == set()
    assert len(fps) == 1
    assert fps[0]["id"] == "D04"
    assert "timeout" in fps[0]["snippet"].lower()


def test_score_synthesis_strips_residue_before_matching():
    score = load_score_module()
    catalog = [{"id": "D04", "grep_signal": r"missing.*timeout"}]
    synthesis = "<think>missing timeout in upstream</think>\nThe code looks fine."
    target = "# DEFECT-04\n"  # anchor present so a hit would be valid
    hits, fps = score.score_synthesis(synthesis, catalog, target_text=target)
    assert hits == set()
    assert fps == []


def test_score_synthesis_backcompat_no_target():
    score = load_score_module()
    catalog = [{"id": "D04", "grep_signal": r"missing.*timeout"}]
    synthesis = "The HTTP call has a missing timeout."
    hits, fps = score.score_synthesis(synthesis, catalog)
    assert hits == {"D04"}
    assert fps == []


def test_reliability_factor_clamped_at_zero():
    score = load_score_module()
    trial = score.Trial(
        sid="x",
        mode="A",
        valid=True,
        coverage_count=5,
        coverage_ids=set(),
        false_positives=[],
        schema_valid=True,
        banner_present=True,
        slot_drop_count=12,
        phase4_status="ok",
        wall_clock_seconds=0,
    )
    assert trial.reliability_factor == 0.0
    assert trial.adjusted_coverage == 0.0


def test_aggregate_mean_false_positives():
    score = load_score_module()

    def mk(fp_count):
        return score.Trial(
            sid="x",
            mode="A",
            valid=True,
            coverage_count=5,
            coverage_ids=set(),
            false_positives=[{"id": "Dx", "snippet": "s"}] * fp_count,
            schema_valid=True,
            banner_present=True,
            slot_drop_count=0,
            phase4_status="ok",
            wall_clock_seconds=0,
        )

    agg = score.aggregate_per_mode([mk(0), mk(1), mk(2)])
    assert agg["A"]["mean_false_positives"] == 1.0


def test_reliability_factor_at_max_drop():
    score = load_score_module()
    trial = score.Trial(
        sid="x",
        mode="A",
        valid=True,
        coverage_count=5,
        coverage_ids=set(),
        false_positives=[],
        schema_valid=True,
        banner_present=True,
        slot_drop_count=8,
        phase4_status="ok",
        wall_clock_seconds=0,
    )
    # slot_drop_count=8 is the maximum organic value (4 phase2 + 4 phase3 drops).
    # Formula: max(0.0, 1.0 - (8 / 8)) == max(0.0, 0.0) == 0.0 — natural zero, not a clamp.
    assert trial.reliability_factor == 0.0
    assert trial.adjusted_coverage == 0.0


def test_scan_jsonl_catches_multiedit_and_edit():
    import importlib.util as ilu
    import json
    import os
    import tempfile
    from pathlib import Path

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(repo, "scripts", "inspect_parent_tools.py")
    spec = ilu.spec_from_file_location("inspect_parent_tools", script)
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)

    events = [
        {
            "timestamp": "2026-01-01T00:00:00Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "MultiEdit",
                        "input": {"file_path": "/repo/src/foo.py"},
                    }
                ]
            },
        },
        {
            "timestamp": "2026-01-01T00:00:01Z",
            "message": {
                "content": [
                    {"type": "tool_use", "name": "Edit", "input": {"file_path": "/repo/src/bar.py"}}
                ]
            },
        },
        {
            "timestamp": "2026-01-01T00:00:02Z",
            "message": {
                "content": [
                    {"type": "tool_use", "name": "Read", "input": {"file_path": "/repo/src/baz.py"}}
                ]
            },
        },
    ]
    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")
        tmp = Path(f.name)
    try:
        result = mod.scan_jsonl(tmp)
        assert len(result["file_writes"]) == 2
        tools = {w["tool"] for w in result["file_writes"]}
        assert "MultiEdit" in tools
        assert "Edit" in tools
        assert result["bash_violations"] == []
    finally:
        tmp.unlink()
