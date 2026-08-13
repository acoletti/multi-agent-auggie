#!/usr/bin/env python3
"""Inspect sub-agent transcripts in a Claude Code session for forbidden tool use."""

import glob
import json
import pathlib
import sys
from collections import Counter

FORBIDDEN_EXACT = {"Bash", "Read", "Edit", "Write", "Grep", "Glob", "WebFetch", "WebSearch"}
FORBIDDEN_PREFIXES = ("mcp__",)


def is_forbidden(name):
    return name in FORBIDDEN_EXACT or any(name.startswith(p) for p in FORBIDDEN_PREFIXES)


def main(subdir):
    rows = []
    for meta_path in sorted(glob.glob(f"{subdir}/*.meta.json")):
        meta = json.load(pathlib.Path(meta_path).open())
        desc = meta.get("description", "?")
        jl = meta_path.replace(".meta.json", ".jsonl")
        counts = Counter()
        if pathlib.Path(jl).exists():
            for line in pathlib.Path(jl).open():
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                content = obj.get("message", {}).get("content", [])
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict) and c.get("type") == "tool_use":
                            counts[c.get("name", "?")] += 1
        rows.append((desc, sum(counts.values()), dict(counts)))
    print(f"agent count: {len(rows)}")
    print()
    any_violations = False
    for desc, total, breakdown in sorted(rows, key=lambda r: r[0]):
        forbid = sum(v for k, v in breakdown.items() if is_forbidden(k))
        flag = "WARN" if forbid > 0 else "OK"
        if forbid > 0:
            any_violations = True
        print(f"[{flag}] {desc!r}: total={total} forbidden={forbid} breakdown={breakdown}")
    sys.exit(1 if any_violations else 0)


if __name__ == "__main__":
    main(sys.argv[1])
