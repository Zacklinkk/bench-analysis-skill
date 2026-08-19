# Accumulated Analysis Experience

Categorized experience entries from real benchmark analysis work (VitaBench, BFCL, etc.).
Organized by failure attribution category for quick lookup.

---

## Benchmark Design Issues

### Experience 1: Overly Strict Content Matching

**Pattern**: Model completes user intent but adds decorative text (emoji, hashtags, emotional phrasing). Benchmark requires exact string match → `instance_state_mismatch`.

**Signal**: Diff between model output and expected output is purely formatting or decorative additions.

**Recommendation**: Check whether the diff is only format/decorative text. If so, classify as benchmark-too-strict, not model error.

**Example**: Task asks to "post a tweet about finishing a road trip." Model adds "🚗💨" and a hashtag. Scorer rejects because expected text has no emoji.

---

### Experience 2: Equivalent Value Formatting Failures

**Pattern**: Semantically equivalent values fail due to string-level comparison.

**Signal**: `"205 bytes"` vs `"205.00 bytes"`, priority `1` vs `5`, etc.

**Recommendation**: Identify equivalent expressions and log as potential over-narrow benchmark rule. Especially flag when multiple models all produce the same "wrong" format.

---

### Experience 3: Ambiguous Tasks with Multiple Valid Solutions

**Pattern**: Query matches multiple valid objects, but checklist only accepts one.

**Signal**: Auto-check passes for one answer but human reviewer sees another equally valid answer.

**Recommendation**: Flag as multi-solution instability. Suggest removing or rewriting the task.

**Example**: "Find a VIP table for 7 people." Both VIP02 and VIP05 satisfy constraints. Checklist only accepts VIP05 — any model answering VIP02 is penalized unfairly.

---

### Experience 4: Hardcoded Language / Field Names in Checklists

**Pattern**: Query uses Chinese semantics, but checklist validates against exact English field names or hardcoded text.

**Signal**: "Semantically correct but check fails" or "semantically wrong but check passes" — inconsistency between language of query and language of validation.

**Recommendation**: Convert checklists to semantic equivalence validation, or explicitly specify the language/format expected in the task.

---

### Experience 5: Non-Viable Sample Data

**Pattern**: No records in the underlying data satisfy the query conditions. Model runs correctly but returns empty results.

**Signal**: Auto-check may pass or fail unpredictably on empty results.

**Recommendation**: Flag "empty result but passed" as a design issue. Suggest refreshing data or adjusting the task description to ensure viable results exist.

---

### Experience 6: Missing Precision / Rounding Specification

**Pattern**: Numeric results differ only at decimal precision or rounding method.

**Signal**: `87.3` vs `87.33` — task never specified precision rules.

**Recommendation**: Explicitly document precision rules as a gap. Suggest benchmark-level standardization of precision and format.

---

## Model Capability Issues

### Experience 7: Tool Parameter Name Confusion

**Pattern**: Multiple models repeatedly call a function with wrong parameter name → error loop → `force_terminated`.

**Signal**: ≥3 consecutive calls to the same function with consistent parameter name error (e.g., `dir_name` instead of `folder`).

**Recommendation**: Classify as model tool-calling robustness gap. However, also flag the tool's parameter name sensitivity as a contributing factor — if multiple SOTA models all make the same mistake, the tool's naming may be non-intuitive.

---

## Tooling / Infrastructure Issues

### Experience 8: Missing Tool Capability Blocks Model

**Pattern**: Files exist in subdirectories, but no `cd` or path-navigation tool is available. Model correctly identifies the need but cannot act.

**Signal**: `force_terminated` or `empty_turn` when the model repeatedly attempts to access an unreachable resource.

**Recommendation**: Distinguish "tool capability gap" from "model strategy error." If the tool chain objectively cannot access the target resource, classify as benchmark/tooling design issue, not model failure.

---

## Cross-Cutting Heuristic

### Experience 9: Cross-Model Consensus Failure = Design Issue Signal

**Pattern**: Multiple strong models (SOTA-level) fail the same task ID with the same error pattern (e.g., priority field mismatch, tweet strict matching, path limitation).

**Signal**: ≥2 independent SOTA models producing the same failure mode on the same task.

**Recommendation**: Strongly suggests unreasonable benchmark expectations. In the report, explicitly note "cross-model consistent failure" to support the design-issue attribution.

**Key insight**: A single model failing might be the model's fault. Multiple strong models failing in exactly the same way almost always points to the benchmark.

---

## Attribution Methodology

### Experience 10: Root-Cause vs Symptom Cascade Inflation

**Pattern**: A single model error at turn N cascades into multiple mismatched fields downstream. Naive counting treats each mismatched field as an independent capability failure, inflating gap statistics by 2-5x.

**Signal**: Multiple `mismatched_fields` in the scoring output, but backward tracing reveals they all depend on one earlier error. Common in multi-step tasks (order processing, workflow management) where state propagates across turns.

**Example**: Model passes wrong `payment_amount` at turn 5 → `order_status` wrong at turn 7 → `delivery_date` wrong at turn 9. Scoring reports 3 mismatched fields. Without root-cause separation, this counts as 3 capability failures across 3 dimensions. With separation, it's 1 failure in `tool_argument_accuracy`.

**Recommendation**: Always perform root-cause vs symptom separation before aggregating capability statistics. Use the 三步判根因法 in `data-enrichment-pipeline.md` Stage 4: (1) 找第一偏离点, (2) 反事实检验, (3) 独立性检验. Map `capability_dimension` only from `root_cause_turn`, never from `symptom_turns`. See `output-schema.md` for the formal field definitions.
