# Data Enrichment Pipeline

5-stage pipeline for transforming raw benchmark traces into fully attributed, root-cause-separated analysis records. This pipeline fills the Layer 2 and Layer 3 fields defined in `output-schema.md`.

## Overview

```
Raw Trace → Stage 1: Execution Summary
         → Stage 2: Deviation Localization
         → Stage 3: Context-Aware Attribution
         → Stage 4: Root-Cause Identification & Symptom Separation
         → Stage 5: Capability Dimension Mapping
```

Each stage builds on the previous. Do not skip stages — attribution without deviation localization is guessing, and capability mapping without root-cause separation inflates statistics.

---

## Stage 1: Raw Trace → Execution Summary

**Input**: Raw result trace (inference_log, tool calls, responses)
**Output**: Structured execution summary per turn

For each turn in the trace, extract:

| Field | Description |
|-------|-------------|
| `step_id` | Turn number (1-indexed) |
| `action` | What the model did (tool call name + key args, or text response) |
| `result` | What the tool/environment returned |
| `state_delta` | What changed in the environment state after this turn |

**Key principle**: Capture *what happened*, not *why*. Interpretation comes in later stages.

**Tip**: For long traces (>20 turns), first scan for error signals (`force_terminated`, repeated failures, empty responses) to identify regions of interest, then summarize the full trace.

### 持久化

Stage 1 完成后，将执行摘要写入过程文件：
- **写入路径**: `analysis_cache/runs/{run_id}/trace_summary.json`
- **写入内容**: 包含 run_id、task_id、model_id、total_turns、逐 turn 摘要、error_regions
- **格式**: 参见 `references/process-files-spec.md` 中 trace_summary.json 的定义
- **同时更新**: `analysis_cache/index.json` 中该 run_id 的 `stages_completed` 数组，追加 `"trace_summary"`

---

## Stage 2: Deviation Localization (Compare to Expected Path)

**Input**: Execution summary (Stage 1) + Task definition (prompt, expected state)
**Output**: `deviation_step_id` + deviation description

Derive the **expected execution path** from the task definition:
1. Read the user request and tool/service descriptions
2. Determine what sequence of actions would achieve the goal
3. Walk through the execution summary turn by turn
4. Mark the **first turn** where the model's action diverges from any reasonable path to the goal

**Important distinctions**:
- **Deviation ≠ Failure**: A model may deviate from the *optimal* path but still reach the correct final state (not a failure)
- **Multiple deviations**: Record the earliest; later deviations may be symptoms of the first
- **No clear deviation**: If the model reached the expected state but the scorer still rejects it, `deviation_step_id = null` — this is a signal for benchmark design issues

### 持久化

Stage 2 完成后，将偏离分析写入过程文件：
- **写入路径**: `analysis_cache/runs/{run_id}/deviation_analysis.json`
- **写入内容**: 包含 run_id、task_id、期望路径摘要、deviation_step_id、偏离描述和类型、多偏离点列表
- **格式**: 参见 `references/process-files-spec.md` 中 deviation_analysis.json 的定义
- **同时更新**: `analysis_cache/index.json` 中该 run_id 的 `stages_completed` 数组，追加 `"deviation_analysis"`

---

## Stage 3: Context-Aware Attribution

**Input**: Deviation info (Stage 2) + Benchmark context
**Output**: `attribution`, `attribution_confidence`, `context_loaded`, `attribution_reasoning`

### 3a. Load Benchmark Context

Before making any attribution judgment, attempt to load these context sources:

| Source | What to look for |
|--------|-----------------|
| **Paper / README** | Task design intent, known limitations, evaluation methodology |
| **Scoring script** | Exact comparison logic, normalization rules, edge case handling |
| **Other model traces** | Cross-model patterns on the same task |
| **Rubric / checklist** | Specific acceptance criteria, format requirements |

Record what was successfully loaded in `context_loaded`.

### 3b. Context-Dependent Attribution Reversal

**Critical insight**: The same gap can reverse attribution depending on context.

**Example — "205 bytes" vs "205.00 bytes"**:
- **Without context**: Looks like a model formatting error (model should match expected format)
- **With rubric that specifies "integer byte values"**: Model is *correct*, benchmark ground-truth is wrong to use "205.00"
- **With rubric that specifies "two decimal places"**: Model is *wrong*, should have output "205.00 bytes"
- **With no format specification in rubric**: Attribution is `ambiguous_task` with `attribution_confidence=low`

**Rule**: Before attributing any format/value mismatch, check whether the rubric specifies the expected format. If not specified, this is a benchmark design gap, not a model error.

### 3c. Confidence Degradation

Apply the degradation rules from `output-schema.md`:
- Missing scoring script → cap at `medium`
- Missing rubric AND paper → cap at `low`, set `needs_human_review=true`
- Attribution would flip with different context → `low`, set `needs_human_review=true`

**When confidence is degraded**: Document in `attribution_reasoning` what context is missing and how it affects the judgment. Explicit uncertainty is more valuable than false confidence.

### 持久化

Stage 3 完成后，将归因详情写入过程文件：
- **写入路径**: `analysis_cache/runs/{run_id}/attribution_detail.json`
- **写入内容**: 包含 context_loaded、归因结果、置信度降级记录、归因候选（undetermined 时）、requests 列表
- **格式**: 参见 `references/process-files-spec.md` 中 attribution_detail.json 的定义
- **同时更新**: `analysis_cache/index.json` 中该 run_id 的 `stages_completed` 数组，追加 `"attribution_detail"`
- **已知问题发现**: 若归因为 `benchmark_design`，同时更新 `analysis_cache/bench_meta/{bench}_known_issues.json`

---

## Stage 4: Root-Cause Identification & Symptom Separation

**Input**: Attributed deviation (Stage 3) + full trace
**Output**: `root_cause_turn`, `root_cause_description`, `symptom_turns`, `cascade_chain`

**Only applies when `attribution=model_capability`**. For benchmark design issues, skip to Stage 5.

### Why Root-Cause Separation Is Essential

Multi-step任务中，一个错误经常沿因果链向下传播，导致评分输出中出现多个 mismatched fields。如果不区分根因和症状：
- **因果链混淆**：把因果链上的每个错误都当独立失败，误导修复方向（修症状不修根因）
- **重复计数膨胀**：一个根因错误 cascade 成 3-5 个 mismatched fields，统计上膨胀为 3-5 个独立能力缺陷，严重扭曲优先级排序

因此，在映射 `capability_dimension` 之前，**必须**先完成根因判断与症状分离。

### 三步判根因法

以下三步是判断根因的主框架。对每个 `attribution=model_capability` 的案例，依次执行：

#### 第一步：找第一偏离点

从 Stage 2 已标记的 deviation 区域出发，精确定位**第一偏离点** — 模型行为首次偏离合理执行路径的那个 turn。

**操作手法**：
- **正向扫描**：从 trace 起始逐 turn 对比期望路径，标记首次偏离
- **反向追溯**（Backward Tracing）：从 deviation_step_id 反向追踪，对每个错误 turn 问"这个错误有没有更早的模型错误导致？"，一直追到没有前因的那个 turn

**关键区分：第一偏离点 ≠ 第一报错步骤**

| 概念 | 定义 | 举例 |
|------|------|------|
| 第一报错步骤 | trace 中首次出现错误/异常返回的 turn | Turn 7：`confirm_order()` 返回金额不符 |
| 第一偏离点 | 模型行为首次偏离正确路径的 turn（可能当时没报错） | Turn 5：`update_payment(amount=100)` — 工具执行成功，但参数值错误 |

第一报错步骤往往是症状（因为更早的错误已经污染了状态），第一偏离点才可能是根因。

**处理多个 mismatched fields 时的系统化手法**：

1. **列出所有 mismatched fields**（来自 Step 1 的评分输出）
2. **逐个定位**：每个 mismatched field 由哪个 model turn 产生
3. **构建依赖图**：turn X 的错误是否依赖 turn Y 的输出？
4. **找入度为零的节点**：没有被其他 error turn 导致的那个 turn 就是第一偏离点

#### 第二步：反事实检验

对第一步找到的候选根因 turn，执行反事实思想实验：

> **"如果模型在这一步做对了，后续的错误还会发生吗？"**

- **后续错误全部消失** → 确认为唯一根因，后续均为症状
- **部分后续错误仍然存在** → 存在多个独立根因，进入第三步对残留错误重复第一步和第二步
- **后续错误不受影响** → 这一步不是根因，重新检查依赖图

#### 第三步：独立性检验

对第二步中判定的"症状"候选项，逐一验证：

> **"这个错误能否在根因不存在的情况下独立发生？"**

- **不能独立发生**（完全依赖根因 turn 的错误输出）→ 确认为**症状**，标记到 `symptom_turns`
- **能独立发生**（即使根因 turn 正确，这个 turn 仍会出错）→ 升级为**并列根因**，各自独立映射 `capability_dimension`

**Edge Case — 多独立根因**：如果 Turn 3 和 Turn 8 各自有独立错误（互不因果），两者都记为 root cause，各自独立映射到能力维度。

**Edge Case — 模糊依赖**：当无法确定 Turn X 是否导致了 Turn Y 的错误时，倾向于标记为独立根因（对统计更保守）。

### 持久化

Stage 4 完成后，将根因分析写入过程文件：
- **写入路径**: `analysis_cache/runs/{run_id}/root_cause_analysis.json`
- **写入内容**: 包含根因 turn、反事实检验推理、症状 turn 列表、独立性检验记录、能力维度映射
- **格式**: 参见 `references/process-files-spec.md` 中 root_cause_analysis.json 的定义
- **同时更新**: `analysis_cache/index.json` 中该 run_id 的 `stages_completed` 数组，追加 `"root_cause_analysis"`
- **仅适用**: 当 `attribution=model_capability` 时内容完整；其他归因时 `applicable=false`

#### 归因日志追加写入（人可读）

Stage 4 完成后，除了上述机读 JSON，还需**追加写入人可读的归因日志**：
- **写入路径**: `reports/{bench}_{model}_归因日志.md`
- **操作**: 追加（append），不覆盖已有内容
- **格式**: 每个 run 追加一条 `## {task_id} | Turn {N} | {图标} {attribution} ({confidence})` 记录，包含失败模式、根因描述、能力维度、反事实检验、级联症状等关键字段
- **图标约定**: ❌ = model_capability, 🔧 = benchmark_design, ⚠️ = attribution_boundary_dispute, ❓ = undetermined
- **设计目的**: 人可以直接打开一个文件快速浏览所有 task 的归因结论，支持断点续传

### 常见根因-症状模式（示例，非穷尽）

以下为真实分析中反复出现的高频模式，标注对应的能力体系维度供快速参考：

| 根因模式 | 典型症状 | 能力维度 | 识别线索 |
|----------|---------|----------|---------|
| 工具参数值错误（如金额、ID） | 下游所有依赖该值的字段全部偏移 | `tool_argument_accuracy` | 单个 turn 参数错 → 多个 mismatched fields |
| 调用了错误的工具 | 后续 turn 基于错误工具的返回值继续操作 | `tool_selection` | 工具名错误，后续 turn 的输入来源均为该错误工具的输出 |
| 操作顺序颠倒（如先确认后支付） | 状态不一致导致后续校验全部失败 | `action_sequencing` | 两个 turn 交换顺序后错误消失 |
| 忽略 prompt 中的显式约束 | 所有需要该约束的字段都偏移 | `instruction_following` | prompt 明确写了约束条件，模型完全未体现 |
| 跨 turn 状态跟踪丢失 | 引用旧状态导致后续操作基于过时信息 | `state_tracking` | 模型在某 turn 后"忘记"了之前的状态变更 |

> 注：以上为常见模式示例，实际分析中可能出现其他模式。标注的能力维度对应 Stage 5 的维度体系。

### 实操难点

**不显眼根因案例**：某些根因 turn 本身执行"成功"（工具返回无报错），但传入参数有误。例如 `update_payment(amount=100)` 成功执行了，但正确金额应该是 150。这类根因不会在 trace 中产生显眼的错误信号，需要与期望路径逐参数比对才能发现。

**降级处理 — 轨迹不完整时**：
- 如果 trace 被截断（`force_terminated`）导致无法完整追溯因果链
- 或者关键 turn 的输出被省略、无法确认因果关系
- → 设 `attribution=other`, `attribution_confidence=low`, `needs_human_review=true`
- 在 `attribution_reasoning` 中说明具体缺失了什么信息以及为什么无法判定

### Cascade Example（三步法演示）

Task: "Update order payment to ¥150, confirm order, schedule delivery"

**评分输出**: 3 个 mismatched fields — `payment_amount`, `order_status`, `delivery_date`

| Turn | Action | Result | Classification |
|------|--------|--------|---------------|
| 5 | `update_payment(amount=100)` | Payment set to ¥100 | **ROOT CAUSE** — wrong argument |
| 7 | `confirm_order()` | Order confirmed with ¥100 | **SYMPTOM** — confirming based on wrong payment |
| 9 | `schedule_delivery()` | Delivery scheduled based on ¥100 order | **SYMPTOM** — cascading from wrong order state |

**三步法推演**：
1. **第一偏离点**：正向扫描 + 依赖图分析 → Turn 5（`amount=100` 偏离期望值 150）。注意 Turn 5 执行成功无报错，但参数值错误（不显眼根因）
2. **反事实检验**："如果 Turn 5 正确传入 amount=150，Turn 7 和 Turn 9 还会出错吗？" → 不会，全部消失 → Turn 5 是唯一根因
3. **独立性检验**：Turn 7 和 Turn 9 能否独立出错？→ 不能，它们的错误完全依赖 Turn 5 的错误输出 → 确认为症状

**结论**：能力失败是 **1 个**（`tool_argument_accuracy` at Turn 5），不是 3 个。

---

## Stage 5: Capability Dimension Mapping

**Input**: Root cause(s) (Stage 4)
**Output**: `capability_dimension`

### Golden Rule: Only Map from Root Causes

**Never map capability dimensions from symptom turns.** This is the single most important rule for accurate capability statistics.

| Source | Map to Capability? | Reason |
|--------|-------------------|--------|
| `root_cause_turn` | ✅ YES | This is the actual model failure |
| `symptom_turns` | ❌ NO | These are consequences, not independent failures |
| Benchmark design issues | ❌ NO | Not a model capability gap |

### Common Capability Dimensions

| Dimension | Typical Root Cause Pattern |
|-----------|--------------------------|
| `tool_argument_accuracy` | Wrong parameter values in tool calls |
| `tool_selection` | Called the wrong tool entirely |
| `action_sequencing` | Correct tools in wrong order |
| `instruction_following` | Ignored explicit constraints in the prompt |
| `reasoning` | Logical error in planning or deduction |
| `state_tracking` | Lost track of environment state across turns |
| `format_compliance` | Output in wrong format despite clear specification |
| `error_recovery` | Failed to adapt after receiving error feedback |

### Capability Mapping Validation

After mapping, perform a sanity check:
- Does the capability dimension match what actually went wrong at the root cause turn?
- If you removed the root-cause error, would the symptoms disappear?
- Is this the most specific dimension that applies? (Prefer `tool_argument_accuracy` over generic `reasoning`)

---

### Stage 5 持久化

Stage 5（能力维度映射）完成后，写入最终记录：
- **写入路径**: `analysis_cache/runs/{run_id}/final_record.jsonl`
- **写入内容**: 符合 `output-schema.md` 的完整 Layer 1-3 记录
- **同时更新**: `analysis_cache/index.json` 中该 run_id 的 `stages_completed` 数组，追加 `"final_record"`，并更新 `attribution`、`attribution_confidence`、`pass` 字段
- **任务元数据**: 更新 `analysis_cache/bench_meta/{bench}_tasks.json` 中该 task 的 models_analyzed 记录

---

## Pipeline Summary Checklist

Before finalizing a record, verify:

- [ ] Stage 1: All turns have structured summaries
- [ ] Stage 2: `deviation_step_id` is set (or `null` with explanation)
- [ ] Stage 3: `context_loaded` accurately reflects what was consulted
- [ ] Stage 3: `attribution_confidence` follows degradation rules
- [ ] Stage 4: 第一偏离点已定位（非第一报错步骤）
- [ ] Stage 4: 反事实检验已执行，根因 turn confirmed
- [ ] Stage 4: 每个 mismatched field 已分类为 root cause 或 symptom
- [ ] Stage 4: 无 symptom 被计为独立失败
- [ ] Stage 5: `capability_dimension` maps only from `root_cause_turn`
- [ ] All fields conform to `output-schema.md`
