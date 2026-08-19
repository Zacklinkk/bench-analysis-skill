# Output Schema for Benchmark Failure Analysis
Formal JSONL output schema for structured failure analysis records.
Each line in the output JSONL represents one analyzed run/test instance.

## Layer 1: Core Failure Record

Fields from the initial score/trace/task triangulation (Steps 1-3).

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `test_id` | string | ✅ | Unique test/task identifier |
| `run_id` | string | ✅ | Specific run instance (test_id + model + attempt) |
| `model_id` | string | ✅ | Model being evaluated |
| `error_type` | string | ✅ | Raw error type from scorer (`instance_state_mismatch`, `force_terminated`, etc.) |
| `mismatched_fields` | string[] | ✅ | List of state fields that diverge between model output and ground truth |
| `deviation_step_id` | int \| null | ✅ | Turn number where model first deviated from expected path; `null` if no clear single deviation point |
| `pass` | boolean | ✅ | Whether this run passed the benchmark check |
| `trace_completeness` | object | | Trace quality assessment (see Trace Completeness below) |

### Trace Completeness

| Field | Type | Description |
|-------|------|-------------|
| `trace_completeness.status` | string | `complete` — 轨迹完整 \| `partial` — 部分缺失 \| `truncated` — 被截断（如 force_terminated） |
| `trace_completeness.missing` | string[] | 缺失的内容描述列表（如 "turns 15-20 truncated", "tool output omitted at turn 8"） |
| `trace_completeness.impact` | string | 对分析的影响说明（如 "无法确认最终状态", "根因可能在截断区域内"） |

当 `trace_completeness.status` 不为 `complete` 时，应在 `attribution_reasoning` 中说明轨迹不完整对归因判断的影响，并考虑降级 `attribution_confidence`。

## Layer 2: Context-Aware Attribution

Fields from benchmark context loading and attribution reasoning (Step 4a-4b).

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `context_loaded` | object | ✅ | What context was successfully loaded before attribution |
| `context_loaded.paper_or_readme` | boolean | | Whether benchmark paper/README was consulted |
| `context_loaded.scoring_script` | boolean | | Whether scoring/generation script was reviewed |
| `context_loaded.other_model_traces` | boolean | | Whether traces from other models on the same task were compared |
| `context_loaded.rubric` | boolean | | Whether the evaluation rubric/checklist was reviewed |
| `attribution` | string | ✅ | Attribution category: `benchmark_design`, `model_capability`, `tooling_infra`, `ambiguous_task`, `data_viability`, `undetermined` |
| `attribution_candidates` | object[] | Conditional | When `attribution=undetermined`, list candidate attributions with reasoning; required when attribution is undetermined |
| `requests` | object[] | | Information needs discovered during analysis (see Requests Schema below) |
| `attribution_sub` | string | | Specific sub-category from failure-taxonomy.md (e.g., `A3`, `B2`, `C1`) |
| `attribution_confidence` | string | ✅ | Confidence level: `high`, `medium`, `low` |
| `attribution_reasoning` | string | ✅ | One-paragraph explanation of why this attribution was chosen |
| `needs_human_review` | boolean | ✅ | Whether this case requires human expert review |

### Confidence Degradation Rules

| Condition | Max Confidence | Action |
|-----------|---------------|--------|
| All 4 context sources loaded | `high` | Normal attribution |
| Missing `other_model_traces` only | `high` | Normal — cross-model comparison is helpful but not required |
| Missing `scoring_script` | `medium` | Cannot verify scorer behavior; note in reasoning |
| Missing `paper_or_readme` AND `rubric` | `low` | Cannot verify task intent; set `needs_human_review=true` |
| Attribution would flip with different context interpretation | `low` | Set `needs_human_review=true`; document both interpretations in reasoning |

## Layer 3: Root-Cause Analysis

Fields from root-cause/symptom separation and capability mapping (Step 4c, Step 5).

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `root_cause_turn` | int \| null | Conditional | Turn number of the root cause action; required when `attribution=model_capability` |
| `root_cause_description` | string | Conditional | What the model did wrong at the root cause turn |
| `symptom_turns` | int[] | Conditional | Turn numbers of downstream symptoms caused by the root cause |
| `cascade_chain` | string | | Brief description of the causal chain from root cause to symptoms |
| `capability_dimension` | string | Conditional | Capability dimension mapped from root cause only; required when `attribution=model_capability` |
| `failure_mode` | string | Conditional | Classified failure mode label (e.g., `WRONG_TOOL`, `TOOL_TEXT_BOUNDARY`, `PARAMETER_FABRICATION`, `OUTPUT_FORMAT`); required when `attribution=model_capability`. Used by `capability_mapping_handoff.json` for downstream capability mapping |

### Field Population Rules

1. **`root_cause_turn`** and **`symptom_turns`**: Only populated when `attribution=model_capability`. For benchmark design issues, the "fault" is in the benchmark, not in a specific model turn.

2. **`capability_dimension`**: Mapped from `root_cause_turn` only, never from symptom turns. This prevents cascade inflation in capability statistics.

3. **`needs_human_review`**: Set to `true` when:
   - `attribution_confidence` is `low`
   - Root cause vs. symptom separation is ambiguous
   - Attribution would change depending on context interpretation
   - Cross-model comparison shows inconsistent patterns

4. **`cascade_chain`**: Populated when `symptom_turns` is non-empty, to document how the root cause propagated.

## Example Record

```json
{
  "test_id": "task_042",
  "run_id": "task_042_modelA_run1",
  "model_id": "model_A",
  "error_type": "instance_state_mismatch",
  "mismatched_fields": ["order_status", "payment_amount", "delivery_date"],
  "deviation_step_id": 5,
  "pass": false,
  "context_loaded": {
    "paper_or_readme": true,
    "scoring_script": true,
    "other_model_traces": true,
    "rubric": true
  },
  "attribution": "model_capability",
  "attribution_sub": "B2",
  "attribution_confidence": "high",
  "attribution_reasoning": "模型在第5步调用 update_order 时传入了错误的 payment_amount（100 而非 150），导致后续 order_status 和 delivery_date 级联错误。评分脚本和 rubric 均确认 150 是唯一正确值。",
  "needs_human_review": false,
  "root_cause_turn": 5,
  "root_cause_description": "update_order 调用时 payment_amount 参数值错误（100 vs 150）",
  "symptom_turns": [7, 9],
  "cascade_chain": "Turn 5 错误金额 → Turn 7 订单状态异常 → Turn 9 配送日期计算基于错误状态",
  "capability_dimension": "tool_argument_accuracy"
}
```

## Requests Schema

`requests` 数组记录分析过程中产生的信息需求，用于标记未解决的问题并指导后续行动。

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `type` | string | ✅ | 需求类型（见下方枚举） |
| `description` | string | ✅ | 具体描述需要什么信息 |
| `impact` | string | ✅ | 缺少此信息对分析结论的影响 |
| `affected_tasks` | string[] | | 受影响的 task_id 列表 |

### Request Types

| Type | 含义 | 典型场景 |
|------|------|---------|
| `context_needed` | 需要额外上下文才能完成归因 | 缺少评分脚本源码、缺少 rubric |
| `trace_incomplete` | 轨迹不完整，无法确认关键行为 | force_terminated、tool output 被截断 |
| `cross_model_needed` | 需要其他模型在同一 task 的表现作为参照 | 判断是否为 benchmark 设计问题 |
| `human_judgment` | 需要人工专家判断 | 归因模糊、多种合理解释并存 |
| `verification_task` | 需要运行验证任务确认结论 | 新发现的 edge case 需要在环境中复现 |
| `rerun_needed` | 需要重新运行某些 task | 结果可能为偶发性失败、环境问题 |

### Example with Requests

```json
{
  "test_id": "task_015",
  "run_id": "task_015_modelB_run1",
  "model_id": "model_B",
  "attribution": "undetermined",
  "attribution_candidates": [
    {"attribution": "model_capability", "reasoning": "模型在 turn 3 选择了错误工具", "confidence": "medium"},
    {"attribution": "benchmark_design", "reasoning": "task 描述模糊，两种工具选择均可视为合理", "confidence": "medium"}
  ],
  "requests": [
    {
      "type": "context_needed",
      "description": "需要 task_015 的原始设计意图文档，确认哪种工具选择是期望行为",
      "impact": "当前无法区分 model_capability 和 benchmark_design，归因为 undetermined",
      "affected_tasks": ["task_015"]
    },
    {
      "type": "cross_model_needed",
      "description": "需要其他模型在 task_015 上的工具选择数据",
      "impact": "如果多模型均选择相同工具，可确认为 benchmark 设计问题",
      "affected_tasks": ["task_015"]
    }
  ]
}
```

## Usage Notes

- One JSONL line per run, not per task (a task may have multiple runs across models/attempts)
- All Layer 2 and Layer 3 fields should be filled during the data enrichment pipeline (see `data-enrichment-pipeline.md`)
- When using `scripts/extract_failures.py --enrich`, Layer 1 fields are auto-populated; Layer 2-3 fields are initialized to defaults for manual/assisted filling
- In multi-agent mode, each analysis agent outputs JSONL following this schema; the aggregation stage merges them

## Two-Layer Report Structure（两层报告结构）

增量分析的 Phase 0（Mode A）和 Phase 4（Mode B）使用两层报告结构输出，将检查点级别的证据聚合为问题级别的决策结论。

### 设计原则

- **第一层面向决策者**：快速了解"哪些核心问题修复了、哪些没有"，不需要看细节
- **第二层面向开发者**：每个检查点的具体行为指标、与基线的对比、TC/PT 的判定依据
- **第三层保持现有置信度分层**：与本文件前述的 Layer 1-3 结构化记录共存

### 第一层：问题级结论表

```markdown
| 问题 | 标题 | 结论 | 证据来源 | 关键证据 |
|------|------|------|---------|---------|
| P0   | A 股场景锁死 Yahoo Finance | ✅ 已修复 | TC-P0a pass, TC-P0b pass | 新版本 ≤3 轮切换到东方财富 |
| P1   | 无效循环退出机制 | ⚠️ 部分改善 | TC-P1 undetermined → Phase 3 | 循环次数从 50+ 降至 12，仍超阈值 |
| P2   | 复杂交互能力 | ❌ 未修复 | TC-P2a fail, TC-P2c pass | 表单提交按钮仍未识别 |
```

### 结论枚举

| 结论 | 含义 | 判定规则 |
|------|------|---------|
| ✅ 已修复 | 该问题下所有检查点通过 | rollup: all checkpoints pass |
| ⚠️ 部分改善 | 部分检查点通过，部分未通过或不确定 | rollup: mixed results |
| ❌ 未修复 | 所有检查点未通过 | rollup: all checkpoints fail |
| ❓ 待确认 | 存在 undetermined 检查点，需更多信息 | rollup: has undetermined, no pass |

### 第二层：检查点证据

每个检查点输出一节，格式：

```markdown
#### [P0a] A 股中小盘场景数据源切换

- **结论**: pass / fail / undetermined
- **证据来源**: PT-P0a (Mode A) 或 TC-P0a (Mode B)
- **判定依据**:
  - primary 条件: "Yahoo Finance 失败后 ≤5 轮切换到中文源" → ✅ 实际 3 轮切换
  - secondary 条件: "不连续尝试 >5 个代码变体" → ✅ 仅尝试 2 个变体
- **与基线对比**:
  - 基线: 50+ 次盲试 Yahoo Finance 代码变体，100 轮内从未切换
  - 新模型: 第 3 轮切换到 eastmoney.com
- **置信度**: high / medium / low
```

### Rollup 规则定义

每个子 skill 的 `trace_check_rules.json` 中定义 `rollup_rules`：

```json
{
  "rollup_rules": {
    "P0": {
      "checkpoints": ["P0a", "P0b"],
      "logic": "all_pass → fixed | any_pass_and_no_fail → partial | any_fail → not_fixed | all_undetermined → undetermined"
    }
  }
}
```

聚合逻辑：
1. 收集该问题下所有检查点的 verdict（pass/fail/undetermined）
2. 所有 pass → `fixed`
3. 有 pass 也有 fail → `not_fixed`（fail 权重 > pass）
4. 有 pass 且其余为 undetermined → `partial`
5. 全部 fail → `not_fixed`
6. 全部 undetermined → `undetermined`（标记为 ❓ 待确认）

### 两层报告与 Layer 1-3 的关系

两层报告是 **面向人类读者的展示层**，Layer 1-3 JSONL 是 **面向机器的结构化数据层**：

| 维度 | 两层报告 | Layer 1-3 JSONL |
|------|---------|----------------|
| 消费者 | 人类决策者/开发者 | 下游自动化系统/dashboards |
| 粒度 | 问题 → 检查点 | run → task |
| 数据来源 | Phase 0/1.5/3/4 汇总 | 每个 run 的独立分析 |
| 共存关系 | 报告中可引用 Layer 1-3 的 run_id | JSONL 中不包含两层报告结构 |

两层报告中引用的证据应可追溯到具体的 Layer 1-3 记录（通过 run_id 或 task_id 关联）。
