# Failure Taxonomy for Benchmark Analysis

Systematic classification of benchmark failure patterns, organized by attribution category.
Each pattern includes signals, decision criteria, and real-world examples.

## Cross-Cutting Pattern: Context-Dependent Attribution

Before classifying into any category, check whether the attribution **depends on benchmark context** that you may or may not have loaded.

**Rule**: Always consult the rubric/scoring script before attributing format or value mismatches. The same gap can be a model error, a benchmark error, or ambiguous — depending entirely on what the rubric specifies.

**Example — "205 bytes" vs "205.00 bytes"**:
- Rubric says "integer byte values" → **Benchmark design issue** (ground truth "205.00" violates own rubric)
- Rubric says "two decimal places" → **Model capability failure** (model should have output "205.00 bytes")
- Rubric silent on format → **Ambiguous task** (A4/A7 hybrid); set `attribution_confidence=low`

**Example — Priority `1` vs `5`**:
- Rubric defines priority scale (1=highest) → Check which mapping the task uses
- No priority scale defined → Flag as ambiguous; both may be valid representations of "high"

**When context is unavailable**: Degrade confidence rather than guess. See `data-enrichment-pipeline.md` Stage 3c for degradation rules and `output-schema.md` for the `attribution_confidence` field.

---

## Category A: Benchmark Design Issues

Failures where the model's behavior is correct or reasonable, but the benchmark rejects it.

### A1: Stale Ground-Truth State

**Signal**: Model trace shows correct state transitions, but scorer compares against an outdated snapshot.

**Decision Criteria**: Tool outputs in the result trace demonstrate the expected state change, yet the scoring JSON flags a mismatch because the ground-truth was never updated after the model's actions.

**Example**: Model executes `fill_fuel(amount=50)`, tool returns `{fuelLevel: 50}`. Scorer still expects `{fuelLevel: 0}` because the reference snapshot predates the action.

**Action**: Update ground-truth snapshot or make scorer evaluate post-action state.

### A2: Overly Strict Content Matching

**Signal**: Model completes user intent but adds decorative text (emoji, hashtags, greeting phrases); scorer requires exact string match.

**Decision Criteria**: Diff between model output and expected output consists only of formatting or decorative additions that don't change semantic meaning.

**Example**: User asks "post a tweet about the weather." Model outputs "Sunny skies today! ☀️ #weather" but scorer expects exactly "Sunny skies today!" — mismatch on decorative suffix.

**Action**: Relax scoring to semantic equivalence or explicitly specify output format constraints in the task.

### A3: Equivalent Value Formatting

**Signal**: Values are semantically identical but string-differ due to formatting conventions.

**Decision Criteria**: The divergent field contains the same semantic value in a different format (precision, units, case, etc.).

**Examples**:
- `"205 bytes"` vs `"205.00 bytes"`
- Priority `1` vs `5` (when both map to "high")
- `"2024-01-15"` vs `"Jan 15, 2024"`

**Action**: Normalize values before comparison, or document accepted format variants in the scoring rubric.

### A4: Ambiguous Task with Multiple Valid Solutions

**Signal**: Query conditions match multiple objects/records, but checklist accepts only one specific answer.

**Decision Criteria**: The data unambiguously supports more than one correct result, yet only one is coded as "correct."

**Example**: User asks "find an available VIP table for 7 people." Database has VIP02 and VIP05 both meeting criteria. Checklist only accepts VIP05 — models answering VIP02 are marked wrong despite being equally valid.

**Action**: Rewrite task to have a unique answer, or broaden acceptance criteria to include all valid solutions.

### A5: Checklist Language / Field Hardcoding

**Signal**: Query uses one language (e.g., Chinese semantic description), but checklist checks for exact English field names or hardcoded text.

**Decision Criteria**: The model produces semantically correct output in the query's language, but fails because the check expects a different language or exact column name.

**Example**: User asks in Chinese to find overdue projects. Model correctly identifies them, but checklist checks for the exact English column name `deadline_status == "overdue"` rather than semantic equivalence.

**Action**: Convert checklist to semantic validation, or explicitly specify the language/format the model must use.

### A6: Non-Viable Sample Data

**Signal**: No records in the data satisfy the query conditions. Model runs correctly but returns empty results. Auto-check may still pass or fail unpredictably.

**Decision Criteria**: Inspection of the underlying data confirms no matching records exist.

**Example**: Task asks "find projects exceeding budget." No projects in the dataset are over budget. Model correctly returns empty, but this doesn't test any meaningful capability.

**Action**: Refresh data to include matching records, or remove the task as non-viable.

### A7: Precision / Rounding Rules Not Specified

**Signal**: Numeric results differ at decimal precision or rounding method.

**Decision Criteria**: The task doesn't specify precision/rounding, and the diff between model output and expected output is solely due to rounding conventions.

**Example**: Task asks for "average score." Model outputs `87.3`, expected answer is `87.33`. Neither is "wrong" — the precision rule was never stated.

**Action**: Explicitly specify precision and rounding rules in the task definition.

### A8: GT Tool Available But Ignored

**Signal**: Ground-truth expects text response (prepare_to_answer / ask_user), but a directly applicable tool exists in the session's tool set and the model correctly identified and called it.

**Decision Criteria**: (1) Tool schema clearly covers the user's request; (2) GT's observation text itself may acknowledge the tool's applicability; (3) The same session may have used the exact tool successfully in another turn.

**Examples**:
- GT tells user "check Google Maps," while `searchPOI` tool is available and was used in turn 0 of the same session
- GT says "cannot list songs," but `searchContent` tool description explicitly includes "Search for specific tracks"
- GT says "need WHOIS tool," but `getWHOISInfo` is already in the tool set

**Action**: Add the model's tool call as an accepted alternative path, or fix GT to use the available tool.

### A9: GT Factual Error in Answer

**Signal**: Ground-truth references non-existent parameters, wrong tool names, or logically impossible mappings.

**Decision Criteria**: The expected answer contains verifiably false claims when checked against tool schema, API docs, or session context.

**Examples**:
- GT expects `excludeRoutes` parameter, but the tool schema only has `leastTransfers` and `leastWalking`
- GT references `getWordDefinitions` but user asked about pronunciation (should be `getWordPronunciations`)
- GT requires a multi-hop inference chain where one link has no logical basis

**Action**: Correct the GT answer to match actual tool schemas and user requests.

### A10: Evaluation Framework Implementation Bug

**Signal**: Model completes all required tool calls correctly, but the scoring logic still reports failure.

**Decision Criteria**: Step-level annotations show correct behavior (e.g., step_0 marked "correct"), but the overall label is still "error" due to scorer logic issues — commonly involving parallel/batch tool call handling.

**Examples**:
- Model calls all 3 correct tools in step_0 (marked correct), but step_1 penalizes for not re-calling an already-completed tool
- Multi-tool parallel matching logic produces false negatives when tools are called in a different order than GT

**Action**: Fix scoring logic to handle batch/parallel tool completions and order-independent matching.

---

## Category E: Attribution Boundary Disputes

Cases where GT's expectation aligns with the benchmark's stated design intent (e.g., testing Implicit Intent), but the model's alternative behavior is also reasonable. These are **not** benchmark design errors — the benchmark may be intentionally testing this capability — but the attribution is genuinely debatable.

⚠️ **Key distinction from Category A**: In Category A, the benchmark is demonstrably wrong or unfair. In Category E, the benchmark is testing a legitimate capability dimension, but reasonable people can disagree on whether the model's alternative approach should be penalized.

### E1: Implicit Intent Inference Boundary

**Signal**: GT expects the model to infer missing information from context (or explicitly ask for it), and the model does the opposite.

**Decision Criteria**: (1) The benchmark explicitly claims to test implicit intent / coreference / partial information challenges; (2) GT's expectation is reasonable under that design intent; (3) Model's alternative (infer vs. ask) is also defensible.

**Examples**:
- GT expects model to infer author='Linus Torvalds' from context and call `addQuote`. Model asks user for author. The author is a required parameter never explicitly stated — inference is reasonable but not certain.
- GT expects ask_user for missing state parameter. Model infers "California" from prior turns discussing California. The inference chain requires a logical leap ("discussed California" → "lives in California").
- GT expects ask_user for number of forecast days. Model uses `getForecast(days=5)` because the tool description says "next five days." Using the default is a reasonable strategy.

**Reporting guideline**: List these cases separately from A-category issues. Present both perspectives (benchmark intent vs. model rationale). Do NOT count toward the benchmark_design percentage.

### E2: Action vs. Clarification Threshold

**Signal**: GT expects one of {tool_call, ask_user, prepare_to_answer}, model chooses a different one, and the benchmark's design intent supports GT's choice as a valid test of the model's judgment.

**Decision Criteria**: The disagreement is about *when* to act vs. *when* to ask — a judgment call rather than a factual error.

**Examples**:
- User says "one of the above words" — GT expects ask_user (which word?), model picks one and calls the tool. "One of" can be read as granting selection discretion.
- User's message is ambiguous ("What's next?") — GT assumes a specific contextual meaning, model asks for clarification.

**Reporting guideline**: Same as E1. These inform benchmark refinement discussions but should not inflate either benchmark_design or model_capability counts.

---

## Category B: Model Capability Failures

Failures where the model genuinely did not meet the task requirements.

### B1: Missing Required Actions

**Signal**: Result trace shows the model never called the required tool(s) or skipped critical steps.

**Decision Criteria**: Expected state transitions require specific tool calls that are absent from the `inference_log`.

**Example**: Task requires "fill fuel, then start engine." Model only called `start_engine()` — never called `fill_fuel()`.

### B2: Wrong Tool Arguments

**Signal**: Model called the right tool but with incorrect parameter values (wrong IDs, reversed arguments, missing required fields).

**Decision Criteria**: Tool call exists but the arguments don't match what the task context requires.

**Example**: Model calls `send_message(to="user_A", body="hello")` but task requires sending to `user_B`.

### B3: Tool Parameter Name Confusion

**Signal**: Model repeatedly calls a function with wrong parameter name, gets error, retries with same mistake until `force_terminated`.

**Decision Criteria**: Execution log shows ≥3 repeated calls to the same function with a consistent parameter name error (e.g., `dir_name` instead of `folder`).

**Example**: Multiple models call `cd(dir_name="/tmp")` but the actual parameter is `folder`. All get stuck in an error loop.

**Note**: When multiple models hit this, also flag as a tooling sensitivity issue (Category C).

### B4: Reasoning / Planning Errors

**Signal**: Model executes tools in wrong order, applies incorrect logic, or misunderstands the user request.

**Decision Criteria**: The tool calls are valid individually but the sequence or logic doesn't achieve the user's goal.

**Example**: User asks "move file X to folder Y, then rename it to Z." Model renames first (in the wrong location), then moves — resulting in the wrong final state.

---

## Category C: Tooling / Infrastructure Issues

Failures caused by limitations in the benchmark's tool setup rather than model or task issues.

### C1: Missing Tool Capability

**Signal**: Task requires an action (e.g., navigate directories) but no tool supports it. Model recognizes the need but cannot act.

**Decision Criteria**: The required functionality is objectively absent from the tool set, not just difficult to discover.

**Example**: Files exist in a subdirectory, but no `cd` tool is provided. Model correctly tries to access them but has no way to navigate.

### C2: Tool Parameter Name Sensitivity

**Signal**: Tool rejects semantically correct but differently-named parameters. Multiple models consistently hit this.

**Decision Criteria**: The parameter the model uses is a reasonable alias (e.g., `dir_name` for `folder`), and the tool provides no helpful error message.

**Action**: Improve tool parameter aliases or add helpful error messages indicating the correct parameter name.

---

## Category D: Statistical / Methodology Issues

Not per-task failures, but systematic analysis concerns.

### D1: Step-Count Sub-Classification Subjectivity

The boundary between `CHAT_LOOP`, `TOOL_LOOP`, and "efficiency gap" is inherently subjective. In cross-validation studies, this category accounts for the majority of disagreements (e.g., 3/40 in VitaBench).

**Recommendation**: Report this as a known limitation. Define clear thresholds (e.g., >5 consecutive same-tool calls = TOOL_LOOP) and document them.

### D2: Statistical Metric Inconsistency

Run-level pass rate vs. task-level mean pass rate can produce different conclusions.

**Recommendation**: Choose one metric, state it explicitly at the start of the report, and maintain consistency throughout.
