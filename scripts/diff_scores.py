#!/usr/bin/env python3
"""
Quick diff tool for comparing two benchmark score files.

Compares a baseline and a new model's results task-by-task, categorizing each
task into: unchanged_pass, unchanged_fail, improved, regressed, new_failure_pattern.

Supported input formats:
  1. Verified JSONL: one JSON object per line with task_id + pass/score fields
  2. Scored JSONL / scored CSV (MCP-Atlas): JSONL or CSV with task_id + score columns
  3. Generic score JSON (BFCL etc.): JSON dict keyed by task_id or list with task_id field

Usage:
    python diff_scores.py <baseline_file> <new_file> [options]

Examples:
    # Compare two verified JSONL files
    python diff_scores.py baseline_verified.jsonl new_verified.jsonl

    # With known issues filtering
    python diff_scores.py baseline.jsonl new.jsonl --known-issues known_issues.json

    # Output to file
    python diff_scores.py baseline.jsonl new.jsonl -o diff_result.json

    # Compare scored CSVs
    python diff_scores.py baseline_scored.csv new_scored.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


def load_scores(filepath: str) -> dict[str, dict]:
    """Load scores from various formats into {task_id: {pass, score, error_type, ...}}.

    Supports:
    - JSONL (one JSON per line)
    - JSON (dict keyed by task_id, or list of objects)
    - CSV (with task_id/id column + score/pass columns)
    """
    path = Path(filepath)
    if not path.exists():
        print(f"Error: File not found: {filepath}", file=sys.stderr)
        sys.exit(1)

    suffix = path.suffix.lower()

    if suffix == ".csv":
        return _load_csv(path)
    elif suffix == ".json":
        return _load_json(path)
    elif suffix == ".jsonl":
        return _load_jsonl(path)
    else:
        # Try JSONL first, then JSON
        try:
            return _load_jsonl(path)
        except (json.JSONDecodeError, ValueError):
            return _load_json(path)


def _extract_task_id(record: dict) -> str | None:
    """Extract task_id from a record using common field names."""
    for key in ("task_id", "test_id", "id", "task"):
        val = record.get(key)
        if val is not None:
            return str(val)
    return None


def _extract_pass(record: dict) -> bool | None:
    """Extract pass/fail status from a record."""
    # Direct pass field
    if "pass" in record and record["pass"] is not None:
        val = record["pass"]
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "pass")
        return bool(val)

    # verification.overall_result (common verified JSONL format)
    verification = record.get("verification")
    if isinstance(verification, dict):
        overall = verification.get("overall_result")
        if overall is not None:
            return overall in ("success", "pass", "passed", True)

    # success field (common evaluation format)
    if "success" in record and record["success"] is not None:
        val = record["success"]
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "success")
        return bool(val)

    # Result field
    if "result" in record:
        return record["result"] in ("pass", "passed", True)

    # Score field (treat >0 as pass for simple cases)
    if "score" in record:
        try:
            return float(record["score"]) > 0
        except (ValueError, TypeError):
            return None

    # Accuracy field
    if "accuracy" in record:
        try:
            return float(record["accuracy"]) > 0
        except (ValueError, TypeError):
            return None

    return None


def _extract_score(record: dict) -> float | None:
    """Extract numeric score if available."""
    for key in ("score", "accuracy", "accuracy_rate"):
        if key in record:
            try:
                return float(record[key])
            except (ValueError, TypeError):
                pass
    # verification.weighted_score (common verified JSONL format)
    verification = record.get("verification")
    if isinstance(verification, dict):
        ws = verification.get("weighted_score")
        if ws is not None:
            try:
                return float(ws)
            except (ValueError, TypeError):
                pass
    return None


def _normalize_record(record: dict) -> dict:
    """Normalize a record to standard fields."""
    return {
        "pass": _extract_pass(record),
        "score": _extract_score(record),
        "error_type": record.get("error_type") or record.get("error") or None,
        "raw": record,
    }


def _load_jsonl(path: Path) -> dict[str, dict]:
    results = {}
    with open(path) as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            task_id = _extract_task_id(record)
            if task_id is None:
                print(f"Warning: line {line_num} has no task_id, skipping", file=sys.stderr)
                continue
            results[task_id] = _normalize_record(record)
    return results


def _load_json(path: Path) -> dict[str, dict]:
    with open(path) as f:
        data = json.load(f)

    results = {}
    if isinstance(data, dict):
        # Check if it's a dict of records keyed by task_id
        for key, val in data.items():
            if isinstance(val, dict):
                results[str(key)] = _normalize_record(val)
            else:
                # Might be {task_id: score} format
                try:
                    score = float(val)
                    results[str(key)] = {
                        "pass": score > 0,
                        "score": score,
                        "error_type": None,
                        "raw": {key: val},
                    }
                except (ValueError, TypeError):
                    pass
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                task_id = _extract_task_id(item)
                if task_id:
                    results[task_id] = _normalize_record(item)
    return results


def _load_csv(path: Path) -> dict[str, dict]:
    results = {}
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            task_id = None
            for key in ("task_id", "test_id", "id", "task"):
                if key in row and row[key]:
                    task_id = row[key]
                    break
            if task_id is None:
                continue
            results[task_id] = _normalize_record(row)
    return results


def diff_scores(
    baseline: dict[str, dict],
    new_model: dict[str, dict],
    known_issues: set[str] | None = None,
) -> dict:
    """Compare baseline and new model scores task by task.

    Returns structured diff result with categories and summary.
    """
    if known_issues is None:
        known_issues = set()

    all_task_ids = sorted(set(baseline.keys()) | set(new_model.keys()))

    categories = {
        "unchanged_pass": [],
        "unchanged_fail": [],
        "improved": [],
        "regressed": [],
        "new_failure_pattern": [],
        "baseline_only": [],
        "new_only": [],
        "known_issue_filtered": [],
    }

    for task_id in all_task_ids:
        b = baseline.get(task_id)
        n = new_model.get(task_id)

        entry = {"task_id": task_id}

        # Task only in one file
        if b is None:
            entry["new_pass"] = n["pass"]
            entry["new_score"] = n["score"]
            categories["new_only"].append(entry)
            continue
        if n is None:
            entry["baseline_pass"] = b["pass"]
            entry["baseline_score"] = b["score"]
            categories["baseline_only"].append(entry)
            continue

        entry["baseline_pass"] = b["pass"]
        entry["new_pass"] = n["pass"]
        entry["baseline_score"] = b["score"]
        entry["new_score"] = n["score"]
        entry["baseline_error_type"] = b["error_type"]
        entry["new_error_type"] = n["error_type"]

        # Filter known issues
        if task_id in known_issues:
            entry["reason"] = "known_benchmark_issue"
            categories["known_issue_filtered"].append(entry)
            continue

        b_pass = b["pass"]
        n_pass = n["pass"]

        if b_pass and n_pass:
            categories["unchanged_pass"].append(entry)
        elif not b_pass and not n_pass:
            # Both fail — check if failure pattern changed
            b_err = b["error_type"]
            n_err = n["error_type"]
            if b_err != n_err:
                entry["pattern_change"] = f"{b_err} -> {n_err}"
                categories["new_failure_pattern"].append(entry)
            else:
                categories["unchanged_fail"].append(entry)
        elif not b_pass and n_pass:
            categories["improved"].append(entry)
        elif b_pass and not n_pass:
            categories["regressed"].append(entry)

    # Build summary
    summary = {
        "total_tasks": len(all_task_ids),
        "comparable_tasks": len(all_task_ids) - len(categories["baseline_only"]) - len(categories["new_only"]),
        "unchanged_pass": len(categories["unchanged_pass"]),
        "unchanged_fail": len(categories["unchanged_fail"]),
        "improved": len(categories["improved"]),
        "regressed": len(categories["regressed"]),
        "new_failure_pattern": len(categories["new_failure_pattern"]),
        "baseline_only": len(categories["baseline_only"]),
        "new_only": len(categories["new_only"]),
        "known_issue_filtered": len(categories["known_issue_filtered"]),
    }

    # Pass rates
    baseline_passes = sum(1 for t in baseline.values() if t["pass"])
    new_passes = sum(1 for t in new_model.values() if t["pass"])
    summary["baseline_pass_rate"] = round(baseline_passes / len(baseline), 4) if baseline else 0
    summary["new_pass_rate"] = round(new_passes / len(new_model), 4) if new_model else 0
    summary["pass_rate_delta"] = round(summary["new_pass_rate"] - summary["baseline_pass_rate"], 4)

    return {
        "summary": summary,
        "categories": categories,
    }


def load_known_issues(filepath: str) -> set[str]:
    """Load known issue task IDs from a known_issues.json file."""
    path = Path(filepath)
    if not path.exists():
        print(f"Warning: Known issues file not found: {filepath}", file=sys.stderr)
        return set()

    with open(path) as f:
        data = json.load(f)

    task_ids = set()
    # Support format from process-files-spec.md
    if "issues" in data:
        for issue in data["issues"]:
            for tid in issue.get("affected_tasks", []):
                task_ids.add(str(tid))
    # Support simple list format
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                task_ids.add(item)
            elif isinstance(item, dict):
                for tid in item.get("affected_tasks", []):
                    task_ids.add(str(tid))

    return task_ids


def main():
    parser = argparse.ArgumentParser(
        description="Compare two benchmark score files and categorize task-level changes"
    )
    parser.add_argument("baseline", help="Path to baseline score file")
    parser.add_argument("new_model", help="Path to new model score file")
    parser.add_argument("--output", "-o", help="Output JSON file path (default: stdout)")
    parser.add_argument("--known-issues", "-k", help="Path to known_issues.json to filter out known benchmark issues")
    parser.add_argument("--summary-only", "-s", action="store_true", help="Print summary only")
    args = parser.parse_args()

    baseline = load_scores(args.baseline)
    new_model = load_scores(args.new_model)

    print(f"Loaded baseline: {len(baseline)} tasks from {args.baseline}", file=sys.stderr)
    print(f"Loaded new model: {len(new_model)} tasks from {args.new_model}", file=sys.stderr)

    known_issues = None
    if args.known_issues:
        known_issues = load_known_issues(args.known_issues)
        print(f"Loaded {len(known_issues)} known issue task IDs", file=sys.stderr)

    result = diff_scores(baseline, new_model, known_issues)

    if args.summary_only:
        output = json.dumps(result["summary"], indent=2, ensure_ascii=False)
    else:
        output = json.dumps(result, indent=2, ensure_ascii=False)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(output + "\n")
        print(f"Wrote diff result to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
