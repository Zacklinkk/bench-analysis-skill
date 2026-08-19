# Bench Analysis Skill

A reusable skill and toolkit for diagnosing benchmark failures from scores, execution traces, task definitions, and grader behavior.

It helps separate failures caused by **model behavior**, **benchmark design**, **tooling or infrastructure**, **ambiguous tasks**, and **data quality**. The workflow is benchmark-agnostic; BFCL and tool-use benchmarks are examples, not requirements.

## What is included

- A guided investigation workflow in [`SKILL.md`](./SKILL.md)
- A failure taxonomy and confidence-based attribution method
- Specifications for analysis artifacts, process persistence, and output schemas
- Scripts for extracting failures, comparing runs, sampling cases, and generating statistics
- A fully synthetic example report and score file
- A failure-attribution flow diagram

This public repository intentionally excludes private benchmark data, machine-specific paths, bundled third-party books, and internal evaluation environments.

## Core workflow

1. Inspect the score record and identify the first observable mismatch.
2. Trace the model trajectory and relevant tool or environment state.
3. Reconstruct the task and grader expectations.
4. Test counterfactuals and alternative valid solutions.
5. Attribute the root cause with an explicit confidence level.
6. Recommend a model-side, benchmark-side, or infrastructure-side remedy.

See the [failure-attribution flow](./docs/failure-attribution-flow.md) for the full decision path.

## Installation

Clone the repository:

```bash
git clone https://github.com/Zacklinkk/bench-analysis-skill.git
```

Install for Claude Code:

```bash
ln -s "$(pwd)/bench-analysis-skill" ~/.claude/skills/bench-analysis-guided
```

Install for Codex:

```bash
ln -s "$(pwd)/bench-analysis-skill" ~/.codex/skills/bench-analysis-guided
```

You can also copy the repository into either skills directory instead of creating a symlink.

Optional integrations such as SVG generation or capability-system mapping are referenced by the workflow but are not bundled. When those skills are unavailable, the analysis continues with Markdown or Mermaid artifacts and the built-in `capability_dimension` taxonomy.

## Quick start

Extract failures from a score file:

```bash
python scripts/extract_failures.py examples/sanitized-score.json --summary
```

Compare a baseline with a new run:

```bash
python scripts/diff_scores.py baseline.jsonl candidate.jsonl -o diff-result.json
```

Sample cases for manual verification:

```bash
python scripts/sample_for_verification.py diff-result.json \
  --strategy stratified \
  --count 10 \
  --seed 42
```

The files in [`examples/`](./examples/) are synthetic and contain no production data. Start with the [example analysis report](./examples/example-report.md).

## Attribution categories

| Category | Typical evidence |
| --- | --- |
| Model capability | The first incorrect action precedes downstream failures and the grader accepts the intended behavior |
| Benchmark design | The task is ambiguous, the ground truth is stale, or the grader rejects an equivalent valid state |
| Tooling / infrastructure | The requested action is correct but execution, environment state, or tool availability fails |
| Data viability | Missing or invalid inputs make the task unanswerable or produce misleading passes |
| Boundary dispute | Evidence supports more than one attribution; report competing explanations and confidence |

## Repository structure

```text
bench-analysis-skill/
├── SKILL.md
├── docs/
│   └── failure-attribution-flow.md
├── examples/
│   ├── example-report.md
│   └── sanitized-score.json
├── references/
│   ├── failure-taxonomy.md
│   ├── metrics-methodology.md
│   ├── output-schema.md
│   └── ...
└── scripts/
    ├── diff_scores.py
    ├── extract_failures.py
    ├── generate_bench_stats.py
    ├── render_charts.js
    └── sample_for_verification.py
```

## Requirements

- Python 3.9+ for the analysis scripts
- Node.js plus `echarts` and `canvas` only when rendering PNG charts

The core attribution workflow and most scripts use only the Python standard library.

## Maintainer

Author / Maintainer: [@Zacklinkk](https://github.com/Zacklinkk)

## License

[MIT](./LICENSE)
