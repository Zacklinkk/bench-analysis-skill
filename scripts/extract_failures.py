#!/usr/bin/env python3
"""
Extract and summarize failure cases from benchmark scoring JSON.

Usage:
    python extract_failures.py <score_json_path> [--output <output.jsonl>] [--error-type <type>]

Examples:
    # Extract all failures
    python extract_failures.py results/score.json

    # Extract only instance_state_mismatch errors
    python extract_failures.py results/score.json --error-type instance_state_mismatch

    # Custom output path
    python extract_failures.py results/score.json --output analysis/failures.jsonl

Output format (JSONL):
    Each line contains:
    {
        "test_id": "...",
        "error_type": "...",
        "error_message": "...",
        "mismatched_fields": [...],
        "source_file": "..."
    }
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def extract_failures(score_path: str, error_type_filter: str | None = None) -> list[dict]:
    """Extract failure entries from a benchmark scoring JSON file.

    Supports two common formats:
    1. List of test results: [{test_id, error_type, details, ...}, ...]
    2. Dict keyed by test_id: {test_id: {error_type, details, ...}, ...}
    """
    path = Path(score_path)
    if not path.exists():
        print(f"Error: File not found: {score_path}", file=sys.stderr)
        sys.exit(1)

    with open(path) as f:
        data = json.load(f)

    # Normalize to list of (test_id, entry) pairs
    entries: list[tuple[str, dict]] = []
    if isinstance(data, list):
        for item in data:
            tid = item.get("test_id") or item.get("id") or item.get("task_id", "unknown")
            entries.append((str(tid), item))
    elif isinstance(data, dict):
        for tid, item in data.items():
            if isinstance(item, dict):
                entries.append((str(tid), item))

    failures = []
    for test_id, entry in entries:
        # Detect failure - check multiple common field names
        error = entry.get("error_type") or entry.get("error") or entry.get("status")
        if not error:
            # Check if explicitly marked as passed
            if entry.get("pass") is True or entry.get("result") == "pass":
                continue
            # If no error field and no pass marker, skip
            if entry.get("pass") is not False and entry.get("result") != "fail":
                continue

        # Apply error type filter
        if error_type_filter and error != error_type_filter:
            continue

        # Extract mismatched fields from details
        details = entry.get("details") or entry.get("mismatch_details") or {}
        mismatched_fields = []
        if isinstance(details, dict):
            mismatched_fields = list(details.keys())
        elif isinstance(details, list):
            mismatched_fields = [str(d) for d in details]

        failures.append({
            "test_id": test_id,
            "error_type": str(error) if error else "unknown",
            "error_message": entry.get("error_message") or entry.get("message", ""),
            "mismatched_fields": mismatched_fields,
            "details": details,
            "source_file": str(path.name),
        })

    return failures


def main():
    parser = argparse.ArgumentParser(description="Extract failures from benchmark scoring JSON")
    parser.add_argument("score_json", help="Path to the scoring JSON file")
    parser.add_argument("--output", "-o", help="Output JSONL file path (default: stdout)")
    parser.add_argument("--error-type", "-e", help="Filter by specific error type")
    parser.add_argument("--summary", "-s", action="store_true", help="Print summary statistics")
    args = parser.parse_args()

    failures = extract_failures(args.score_json, args.error_type)

    if args.summary:
        print(f"\n=== Failure Summary ===", file=sys.stderr)
        print(f"Total failures: {len(failures)}", file=sys.stderr)
        # Count by error type
        type_counts: dict[str, int] = {}
        for f in failures:
            t = f["error_type"]
            type_counts[t] = type_counts.get(t, 0) + 1
        for t, count in sorted(type_counts.items(), key=lambda x: -x[1]):
            print(f"  {t}: {count}", file=sys.stderr)
        print(file=sys.stderr)

    # Output JSONL
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            for failure in failures:
                f.write(json.dumps(failure, ensure_ascii=False) + "\n")
        print(f"Wrote {len(failures)} failures to {args.output}", file=sys.stderr)
    else:
        for failure in failures:
            print(json.dumps(failure, ensure_ascii=False))


if __name__ == "__main__":
    main()
