#!/usr/bin/env python3
"""
Sampling tool for selecting tasks to verify in incremental analysis.

Given a diff result from diff_scores.py, samples tasks for deep analysis
using one of three strategies: random, stratified, or weighted.

Usage:
    python sample_for_verification.py <diff_result.json> [options]

Examples:
    # Random sample of 5 unchanged_fail tasks
    python sample_for_verification.py diff_result.json --strategy random --count 5

    # Stratified sample across all categories
    python sample_for_verification.py diff_result.json --strategy stratified --count 10

    # Weighted sample using attribution confidence from prior analysis
    python sample_for_verification.py diff_result.json --strategy weighted --prior-analysis analysis_cache/index.json --count 8

    # Output to file
    python sample_for_verification.py diff_result.json -o sample_tasks.json
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path


def load_diff_result(filepath: str) -> dict:
    """Load diff result from diff_scores.py output."""
    path = Path(filepath)
    if not path.exists():
        print(f"Error: File not found: {filepath}", file=sys.stderr)
        sys.exit(1)
    with open(path) as f:
        return json.load(f)


def load_prior_analysis(filepath: str) -> dict[str, dict]:
    """Load prior analysis index to get attribution confidence per run.

    Returns {task_id: {attribution_confidence, attribution, ...}}.
    """
    path = Path(filepath)
    if not path.exists():
        print(f"Warning: Prior analysis file not found: {filepath}", file=sys.stderr)
        return {}
    with open(path) as f:
        data = json.load(f)

    result = {}
    for run_id, info in data.get("runs_indexed", {}).items():
        task_id = info.get("task_id")
        if task_id:
            result[task_id] = {
                "attribution_confidence": info.get("attribution_confidence", "medium"),
                "attribution": info.get("attribution", ""),
                "pass": info.get("pass"),
            }
    return result


def sample_random(task_ids: list[str], count: int, seed: int | None = None) -> list[str]:
    """Uniform random sampling."""
    if seed is not None:
        random.seed(seed)
    count = min(count, len(task_ids))
    return sorted(random.sample(task_ids, count))


def sample_stratified(categories: dict[str, list[dict]], count: int, seed: int | None = None) -> list[dict]:
    """Stratified sampling — proportional to category size.

    Ensures at least 1 sample from each non-empty category (if count allows).
    """
    if seed is not None:
        random.seed(seed)

    # Categories to sample from (exclude baseline_only, new_only)
    sample_cats = ["unchanged_fail", "improved", "new_failure_pattern", "unchanged_pass"]
    non_empty = {cat: items for cat, items in categories.items() if cat in sample_cats and items}

    if not non_empty:
        return []

    total = sum(len(items) for items in non_empty.values())
    if total == 0:
        return []

    # Allocate proportionally, minimum 1 per non-empty category
    allocations = {}
    remaining = count
    for cat, items in non_empty.items():
        alloc = max(1, round(count * len(items) / total))
        alloc = min(alloc, len(items), remaining)
        allocations[cat] = alloc
        remaining -= alloc
        if remaining <= 0:
            break

    # Distribute any remaining slots to largest categories
    while remaining > 0:
        for cat in sorted(non_empty.keys(), key=lambda c: len(non_empty[c]), reverse=True):
            if allocations[cat] < len(non_empty[cat]) and remaining > 0:
                allocations[cat] += 1
                remaining -= 1

    result = []
    for cat, alloc in allocations.items():
        sampled = random.sample(non_empty[cat], min(alloc, len(non_empty[cat])))
        for item in sampled:
            item["sample_source_category"] = cat
            result.append(item)

    return result


def sample_weighted(
    categories: dict[str, list[dict]],
    prior: dict[str, dict],
    count: int,
    seed: int | None = None,
) -> list[dict]:
    """Weighted sampling — low-confidence tasks are sampled more often.

    Weight mapping:
    - low confidence: weight 3
    - medium confidence: weight 2
    - high confidence: weight 1
    - no prior data: weight 2 (default)
    """
    if seed is not None:
        random.seed(seed)

    confidence_weights = {"low": 3, "medium": 2, "high": 1}

    # Collect all sampleable tasks from relevant categories
    pool = []
    for cat in ["unchanged_fail", "improved", "new_failure_pattern", "unchanged_pass"]:
        for item in categories.get(cat, []):
            task_id = item["task_id"]
            prior_info = prior.get(task_id, {})
            conf = prior_info.get("attribution_confidence", "medium")
            weight = confidence_weights.get(conf, 2)
            pool.append((item, weight, cat))

    if not pool:
        return []

    count = min(count, len(pool))

    # Weighted sampling without replacement
    selected = []
    remaining_pool = list(pool)
    for _ in range(count):
        if not remaining_pool:
            break
        total_weight = sum(w for _, w, _ in remaining_pool)
        r = random.uniform(0, total_weight)
        cumulative = 0
        for idx, (item, weight, cat) in enumerate(remaining_pool):
            cumulative += weight
            if cumulative >= r:
                item_copy = dict(item)
                item_copy["sample_source_category"] = cat
                item_copy["sample_weight"] = weight
                prior_info = prior.get(item["task_id"], {})
                item_copy["prior_attribution_confidence"] = prior_info.get("attribution_confidence", "unknown")
                selected.append(item_copy)
                remaining_pool.pop(idx)
                break

    return selected


def main():
    parser = argparse.ArgumentParser(
        description="Sample tasks from diff result for incremental verification"
    )
    parser.add_argument("diff_result", help="Path to diff_result.json from diff_scores.py")
    parser.add_argument("--strategy", "-t", choices=["random", "stratified", "weighted"],
                        default="stratified", help="Sampling strategy (default: stratified)")
    parser.add_argument("--count", "-n", type=int, default=5, help="Number of tasks to sample (default: 5)")
    parser.add_argument("--prior-analysis", "-p", help="Path to analysis_cache/index.json for weighted sampling")
    parser.add_argument("--seed", type=int, help="Random seed for reproducibility")
    parser.add_argument("--output", "-o", help="Output JSON file path (default: stdout)")
    args = parser.parse_args()

    diff = load_diff_result(args.diff_result)
    categories = diff.get("categories", {})

    if args.strategy == "random":
        # Collect all task_ids from sampleable categories
        all_tasks = []
        for cat in ["unchanged_fail", "improved", "new_failure_pattern", "unchanged_pass"]:
            for item in categories.get(cat, []):
                all_tasks.append(item["task_id"])
        sampled_ids = sample_random(all_tasks, args.count, args.seed)
        result = {
            "strategy": "random",
            "count": len(sampled_ids),
            "requested_count": args.count,
            "task_ids": sampled_ids,
        }

    elif args.strategy == "stratified":
        sampled = sample_stratified(categories, args.count, args.seed)
        result = {
            "strategy": "stratified",
            "count": len(sampled),
            "requested_count": args.count,
            "tasks": sampled,
            "task_ids": [t["task_id"] for t in sampled],
            "category_distribution": {},
        }
        for item in sampled:
            cat = item.get("sample_source_category", "unknown")
            result["category_distribution"][cat] = result["category_distribution"].get(cat, 0) + 1

    elif args.strategy == "weighted":
        prior = {}
        if args.prior_analysis:
            prior = load_prior_analysis(args.prior_analysis)
        elif not args.prior_analysis:
            print("Warning: --prior-analysis not specified, using default weights", file=sys.stderr)

        sampled = sample_weighted(categories, prior, args.count, args.seed)
        result = {
            "strategy": "weighted",
            "count": len(sampled),
            "requested_count": args.count,
            "tasks": sampled,
            "task_ids": [t["task_id"] for t in sampled],
            "weight_distribution": {},
        }
        for item in sampled:
            conf = item.get("prior_attribution_confidence", "unknown")
            result["weight_distribution"][conf] = result["weight_distribution"].get(conf, 0) + 1

    output = json.dumps(result, indent=2, ensure_ascii=False)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(output + "\n")
        print(f"Wrote {result['count']} sampled tasks to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
