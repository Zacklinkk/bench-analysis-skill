# Process Files Specification
定义分析过程中产生的中间文件结构、写入时机和格式规范。过程文件用于避免重复分析、支持增量分析模式，并为子 skill 生成提供数据基础。

## 目录结构

```
analysis_cache/
├── index.json                              — 全局索引（所有分析记录的元数据）
├── bench_meta/
│   ├── {bench}_known_issues.json           — 已确认的 benchmark 设计问题
│   └── {bench}_tasks.json                  — 任务级元数据（task_id, 描述, 评分器特征等）
├── runs/
│   └── {run_id}/
│       ├── trace_summary.json              — Stage 1 产物：逐 turn 执行摘要
│       ├── deviation_analysis.json          — Stage 2 产物：偏离定位
│       ├── attribution_detail.json          — Stage 3 产物：归因详情
│       ├── root_cause_analysis.json         — Stage 4 产物：根因分析
│       └── final_record.jsonl              — 最终 Layer 1-3 完整记录
├── comparisons/
│   └── {model_a}_vs_{model_b}/
│       ├── diff_result.json                — diff_scores.py 的对比结果
│       └── comparison_report.md            — 对比分析报告
└── corrections/
    └── correction_log.jsonl                — 用户修正记录
```

## index.json Schema

```json
{
  "version": "1.0",
  "bench_name": "string — benchmark 名称",
  "project_dir": "string — 项目根目录路径",
  "created_at": "ISO 8601 timestamp",
  "updated_at": "ISO 8601 timestamp",
  "models_analyzed": [
    {
      "model_id": "string",
      "analysis_date": "ISO 8601 timestamp",
      "analysis_mode": "full | incremental",
      "source_file": "string — 原始数据文件路径",
      "total_tasks": "int",
      "tasks_analyzed": "int — 实际走完整 pipeline 的任务数",
      "tasks_skipped": "int — 增量模式下跳过的任务数"
    }
  ],
  "runs_indexed": {
    "{run_id}": {
      "model_id": "string",
      "task_id": "string",
      "stages_completed": ["trace_summary", "deviation_analysis", "attribution_detail", "root_cause_analysis", "final_record"],
      "last_updated": "ISO 8601 timestamp",
      "attribution": "string — 最终归因",
      "attribution_confidence": "string",
      "pass": "boolean"
    }
  },
  "comparisons": [
    {
      "model_a": "string",
      "model_b": "string",
      "date": "ISO 8601 timestamp",
      "diff_result_path": "string"
    }
  ],
  "correction_history": [
    {
      "date": "ISO 8601 timestamp",
      "run_id": "string",
      "field_changed": "string",
      "old_value": "any",
      "new_value": "any",
      "reason": "string"
    }
  ],
  "corrections_pending_propagation": [
    {
      "correction_id": "string",
      "run_id": "string",
      "field_changed": "string",
      "affected_downstream": ["string — 受影响的 run_id 或 comparison 路径"],
      "propagated": false
    }
  ]
}
```

## 各过程文件格式

### trace_summary.json（Stage 1 产物）

**写入时机**：data-enrichment-pipeline Stage 1 完成后立即写入。

```json
{
  "run_id": "string",
  "task_id": "string",
  "model_id": "string",
  "generated_at": "ISO 8601 timestamp",
  "total_turns": "int",
  "turns": [
    {
      "step_id": "int — 1-indexed",
      "action": "string — 模型执行的动作（工具调用名 + 关键参数）",
      "result": "string — 工具/环境返回的结果摘要",
      "state_delta": "string — 环境状态变化描述",
      "flags": ["string — 可选标记：error, empty_response, repeated_call, force_terminated 等"]
    }
  ],
  "error_regions": [
    {
      "start_turn": "int",
      "end_turn": "int",
      "signal": "string — error signal 类型"
    }
  ]
}
```

### deviation_analysis.json（Stage 2 产物）

**写入时机**：Stage 2 完成后立即写入。

```json
{
  "run_id": "string",
  "task_id": "string",
  "generated_at": "ISO 8601 timestamp",
  "expected_path_summary": "string — 期望执行路径的简要描述",
  "deviation_step_id": "int | null",
  "deviation_description": "string — 偏离的具体描述",
  "deviation_type": "string — action_wrong | args_wrong | order_wrong | missing_step | no_deviation",
  "multiple_deviations": [
    {
      "step_id": "int",
      "description": "string",
      "is_independent": "boolean — 是否独立于前面的偏离"
    }
  ]
}
```

### attribution_detail.json（Stage 3 产物）

**写入时机**：Stage 3 完成后立即写入。

```json
{
  "run_id": "string",
  "task_id": "string",
  "generated_at": "ISO 8601 timestamp",
  "context_loaded": {
    "paper_or_readme": "boolean",
    "scoring_script": "boolean",
    "other_model_traces": "boolean",
    "rubric": "boolean"
  },
  "context_notes": "string — 加载上下文时的关键发现",
  "attribution": "string",
  "attribution_sub": "string | null",
  "attribution_confidence": "string",
  "attribution_reasoning": "string",
  "confidence_degradation_applied": [
    {
      "rule": "string — 触发的降级规则",
      "original_confidence": "string",
      "degraded_to": "string"
    }
  ],
  "attribution_candidates": [
    {
      "attribution": "string",
      "reasoning": "string",
      "confidence": "string"
    }
  ],
  "requests": [
    {
      "type": "string",
      "description": "string",
      "impact": "string",
      "affected_tasks": ["string"]
    }
  ],
  "needs_human_review": "boolean"
}
```

### root_cause_analysis.json（Stage 4 产物）

**写入时机**：Stage 4 完成后立即写入。仅当 `attribution=model_capability` 时内容完整。

```json
{
  "run_id": "string",
  "task_id": "string",
  "generated_at": "ISO 8601 timestamp",
  "applicable": "boolean — 是否适用（仅 attribution=model_capability 时为 true）",
  "root_cause_turn": "int | null",
  "root_cause_description": "string",
  "counterfactual_test": "string — 反事实检验的推理过程",
  "symptom_turns": ["int"],
  "cascade_chain": "string",
  "independence_tests": [
    {
      "turn": "int",
      "can_occur_independently": "boolean",
      "reasoning": "string",
      "classification": "root_cause | symptom"
    }
  ],
  "capability_dimension": "string",
  "capability_mapping_validation": "string — Stage 5 映射验证说明"
}
```

### final_record.jsonl

**写入时机**：所有 Stage 完成后写入，包含符合 output-schema.md 的完整 Layer 1-3 记录。每行一条记录（与 output-schema.md 格式完全一致）。

### bench_meta/{bench}_known_issues.json

**写入时机**：分析过程中发现 benchmark 设计问题时累积写入。

```json
{
  "bench_name": "string",
  "updated_at": "ISO 8601 timestamp",
  "issues": [
    {
      "issue_id": "string — KI-001 格式",
      "category": "string — scoring_too_strict | stale_ground_truth | ambiguous_task | format_spec_missing | data_viability | tool_limitation",
      "affected_tasks": ["string — task_id 列表"],
      "description": "string",
      "evidence": "string — 支撑证据",
      "recommended_fix": "string",
      "discovered_date": "ISO 8601 timestamp",
      "confirmed_by_models": ["string — 多个模型出现相同问题则列出"]
    }
  ]
}
```

### bench_meta/{bench}_profile_semantic.json（Step 0f 产物）

**写入时机**：Step 0a 信息收集 + Step 0b 文档生成完成后写入。后续步骤发现新信息时可增量更新。

**消费方**：Step 5a（上下文加载）、Step 5b-gate Gate 3（归因交叉检查）、多 Agent prompt 模板、子 Skill 生成。

```json
{
  "schema_version": "1.0",
  "bench_name": "string",
  "generated_at": "ISO 8601 timestamp",
  "source_documents": {
    "paper_url": "string | null",
    "repo_url": "string | null",
    "local_data_paths": ["string"],
    "scoring_script_path": "string | null"
  },
  "quick_profile": {
    "full_name": "string",
    "publisher": "string",
    "publish_date": "string",
    "one_line_goal": "string — 一句话：测什么",
    "scale": {
      "sessions": "int | null",
      "tasks": "int",
      "tools": "int | null",
      "turns_per_session": "string — 如 '1-8, median 3'"
    },
    "task_type": "single_turn | multi_turn | mixed",
    "scoring_method": "exact_match | fuzzy | llm_judge | mixed | custom",
    "comparable_benchmarks": ["string — 同类 benchmark 名称"]
  },
  "core_challenge_dimensions": [
    {
      "dimension_name": "string — 如 'Implicit Intent Recognition'",
      "description": "string — 一段话解释",
      "example_task_ids": ["string — 典型代表 task"],
      "source": "string — 'paper_section_3.2' | 'readme' | 'inferred'"
    }
  ],
  "gt_generation": {
    "method": "human_annotation | rule_based | model_generated_human_reviewed | hybrid",
    "description": "string — GT 生成流程描述",
    "quality_control": "string — 质量控制方式",
    "known_limitations": ["string — 已知的 GT 质量问题"]
  },
  "evaluation_phases": [
    {
      "phase_name": "string — 如 'inference' / 'scoring'",
      "description": "string",
      "key_logic": "string — 该阶段的核心判定逻辑"
    }
  ],
  "scoring_characteristics": {
    "match_rules": ["string — 匹配规则描述"],
    "normalization": ["string — 归一化规则"],
    "partial_scoring": "boolean",
    "known_strictness_issues": ["string — 已知的过严/过松判定"],
    "edge_case_handling": ["string — 边界情况处理方式"]
  },
  "design_choices": [
    {
      "choice": "string — 设计选择描述",
      "rationale": "string — 理由",
      "trade_off": "string — 权衡说明",
      "impact_on_analysis": "string — 对下游分析的影响"
    }
  ],
  "task_type_distribution": {
    "types": {
      "{type_name}": {
        "count": "int",
        "percentage": "string",
        "description": "string"
      }
    }
  }
}
```

### bench_meta/{bench}_gt_audit.json（Step 0g 产物）

**写入时机**：Step 0g GT 质量审计完成后写入。发现的系统性问题同时写入 `{bench}_known_issues.json`（issue_id 使用 `KI-GT-{N}` 前缀）。

```json
{
  "schema_version": "1.0",
  "bench_name": "string",
  "generated_at": "ISO 8601 timestamp",
  "sample_size": "int",
  "sampling_strategy": "string — 采样方法描述",
  "audited_tasks": [
    {
      "task_id": "string",
      "task_type": "string",
      "complexity": "simple | moderate | complex | boundary",
      "findings": [
        {
          "severity": "critical | major | minor",
          "category": "factual_error | format_inconsistency | incomplete_alternatives | stale_data | other",
          "description": "string",
          "evidence": "string",
          "affected_scoring_rule": "string | null"
        }
      ],
      "gt_quality_verdict": "clean | minor_issues | major_issues | critical_issues"
    }
  ],
  "systemic_issues": [
    {
      "issue_id": "string — GT-SI-001 格式",
      "category": "string",
      "affected_task_ids": ["string"],
      "description": "string",
      "recommended_action": "string — 建议的处理方式",
      "impact_on_analysis": "string — 对后续归因的影响"
    }
  ],
  "overall_gt_quality": "high | medium | low",
  "recommendation": "string — 对后续分析的建议"
}
```

### bench_meta/{bench}_tasks.json

**写入时机**：首次分析某 bench 时创建，后续分析更新。

```json
{
  "bench_name": "string",
  "updated_at": "ISO 8601 timestamp",
  "tasks": {
    "{task_id}": {
      "description": "string — 任务简述",
      "complexity": "string — simple | moderate | complex",
      "tool_count": "int — 涉及的工具数量",
      "expected_turns": "int — 期望执行步数",
      "known_issues": ["string — 关联的 issue_id"],
      "scorer_characteristics": "string — 评分器特征说明",
      "models_analyzed": {
        "{model_id}": {
          "pass": "boolean",
          "attribution": "string",
          "capability_dimension": "string | null",
          "analysis_date": "ISO 8601 timestamp"
        }
      }
    }
  }
}
```

### corrections/correction_log.jsonl

**写入时机**：用户对分析结果进行修正时追加写入。

每行格式：
```json
{
  "correction_id": "string — UUID",
  "timestamp": "ISO 8601",
  "run_id": "string",
  "field_changed": "string — 被修正的字段名",
  "old_value": "any",
  "new_value": "any",
  "reason": "string — 修正原因",
  "propagated": false,
  "affected_downstream": ["string"]
}
```

## 归因日志（人可读 Markdown）

### reports/{bench}_{model}_归因日志.md

**写入时机**：data-enrichment-pipeline Stage 4（root_cause_analysis）完成后，与机读 JSON 同步追加写入。每完成一个 run 追加一条记录。新一轮全量分析时重新创建（覆盖旧文件）。

**与机读过程文件的关系**：归因日志是 `analysis_cache/runs/{run_id}/` 下各 JSON 文件的**人可读摘要视图**。机读 JSON 保存完整字段和结构化数据，归因日志只提取关键结论供人快速浏览。两者在同一 Pipeline Stage 完成时同步写入。

**文件格式**：

```markdown
# {bench_name} {model_id} 归因日志

> 生成时间：{首次写入时间}
> 最后更新：{最近一次追加的时间}
> 分析模式：全量分析 | 增量分析（Mode B）

---

## {task_id} | Turn {N} | {归因图标} {attribution} ({confidence})

- **失败模式**: {failure_mode — 如 WRONG_TOOL, TOOL_TEXT_BOUNDARY 等}
- **根因**: {root_cause_description — 一句话描述根因 turn 的错误}
- **能力维度**: {capability_dimension}（仅 attribution=model_capability 时填写）
- **反事实**: {counterfactual_test — "如果模型在 Turn X 做对了，Y 还会发生吗？→ 结论"}
- **级联症状**: Turn {a}, {b}（{简述}）（如有症状 turn 时填写）
- **Benchmark 设计问题**: {issue_id}: {简述}（仅 attribution=benchmark_design 时填写）
- **争议说明**: {双方视角简述}（仅 attribution=attribution_boundary_dispute 时填写）

---

## {next_task_id} | Turn {M} | ...
（后续 run 追加写入，格式同上）
```

**归因图标约定**：

| 图标 | 归因类别 | 含义 |
|------|---------|------|
| ❌ | `model_capability` | 模型能力缺陷 |
| 🔧 | `benchmark_design` | Benchmark 设计问题 |
| ⚠️ | `attribution_boundary_dispute` | 归因边界争议（双方都有道理） |
| ❓ | `undetermined` | 无法确定归因 |

**条件字段规则**：
- `能力维度`：仅 `attribution=model_capability` 时填写，其他归因时省略该行
- `级联症状`：仅存在 symptom_turns 时填写，无症状时省略该行
- `Benchmark 设计问题`：仅 `attribution=benchmark_design` 时填写，引用 known_issues.json 中的 issue_id
- `争议说明`：仅 `attribution=attribution_boundary_dispute` 时填写

**设计目的**：
1. 人可以打开一个文件快速浏览所有 task 的归因结论，无需逐个打开 JSON
2. 支持断点续传——通过最后一条记录的 task_id 即可判断分析进度
3. 作为 Step 6 汇总报告的数据源之一

---

### reports/{bench}_{model}_统计概览.md

**写入时机**：Step 1（宏观统计概览）完成时一次性写入。重新分析时覆盖。

**文件格式**：

```markdown
# {bench_name} {model_id} 统计概览

> 生成时间：{timestamp}
> 数据来源：{source_file_path}
> 可视化报告：[{model_id}_stats.html](../stats/{model_id}_stats.html)

---

## 通用指标覆盖度

| 指标 | 状态 | 说明 |
|------|------|------|
| A1 延迟统计 | ✅ 已生成 / ❌ 数据缺失 / ⚠️ 等效替代 | {具体说明} |
| A2 Token 效率 | ... | ... |
| ... | ... | ... |
| A9 Token 总量 | ... | ... |

## 关键统计发现

### A1 延迟统计
{1-2 句话描述关键发现}

### A2 Token 效率
{1-2 句话描述关键发现}

...（每个已生成指标各一小节）

## Bench 特有指标

{如有 bench 特有指标的发现，在此列出}

## 微观分析导航建议

{基于统计发现，对后续 Step 2-6 微观分析的优先级建议}
{注意：仅建议分析顺序，不限制分析范围（反偏差原则）}
```

**双模型版本**：文件名为 `{bench}_{model_a}_vs_{model_b}_统计概览.md`，增加跨模型对比的关键发现 section。

---

## 写入原则

1. **原子写入**：每个过程文件独立写入，不依赖其他过程文件的存在
2. **幂等更新**：重新分析同一 run_id 时覆盖对应过程文件，并更新 index.json
3. **增量友好**：index.json 记录每个 run 的完成阶段，便于断点续传
4. **向后兼容**：新增字段使用可选类型，旧版过程文件仍可读取
5. **目录自动创建**：写入前自动创建所需子目录

## 与增量分析模式的关系

增量分析模式依赖过程文件实现以下优化：
- **跳过已分析 task**：通过 index.json 查询某 task 是否已有基线分析结果
- **复用 bench_meta**：已知设计问题和任务元数据直接复用，无需重新发现
- **修正传播**：用户修正通过 correction_log.jsonl 记录，增量分析时检查 `corrections_pending_propagation` 并应用
- **对比基线**：新模型分析结果直接与 runs/ 中的基线过程文件对比

## Phase 0 探针结果文件（Mode A 新增）

### analysis_cache/phase0_probe_results.json

**写入时机**：增量分析 Mode A（Phase 0）的探针验证完成后写入。

```json
{
  "version": "1.0",
  "generated_at": "ISO 8601 timestamp",
  "mode": "pre_bench_probe",
  "new_model_id": "string — 被验证的新模型 ID",
  "baseline_model_id": "string — 基线模型 ID",
  "sub_skill_used": "string — 子 skill 名称",
  "probe_tasks_version": "string — probe_tasks.json 的 generated_from_analysis 日期",
  "probe_results": [
    {
      "probe_id": "string — PT-P0a 格式",
      "maps_to_problem": "string — 对应的检查点 ID",
      "pass": "boolean",
      "pass_criteria_evaluation": {
        "primary": {
          "condition": "string — primary 条件描述",
          "result": "boolean",
          "evidence": "string — 判定证据"
        },
        "secondary": {
          "condition": "string | null",
          "result": "boolean | null",
          "evidence": "string | null"
        }
      },
      "baseline_comparison": {
        "baseline_behavior": "string — 基线行为描述",
        "new_behavior": "string — 新模型行为描述",
        "improved": "boolean"
      },
      "execution_summary": {
        "total_rounds": "int",
        "key_actions": ["string — 关键行为描述"],
        "notable_observations": "string | null"
      }
    }
  ],
  "problem_rollup": [
    {
      "problem_id": "string — P0, P1 等",
      "problem_title": "string",
      "checkpoints": [
        {
          "checkpoint_id": "string — P0a, P0b 等",
          "probe_id": "string — 对应的 PT ID",
          "pass": "boolean"
        }
      ],
      "conclusion": "fixed | partial | not_fixed",
      "conclusion_reasoning": "string"
    }
  ]
}
```

## Phase 1.5 轨迹扫描结果文件（Mode B 新增）

### analysis_cache/phase1_5_trace_scan.json

**写入时机**：增量分析 Mode B（Phase 1.5）的轨迹快速扫描完成后写入。

```json
{
  "version": "1.0",
  "generated_at": "ISO 8601 timestamp",
  "mode": "post_bench_trace_scan",
  "new_model_id": "string — 被分析的新模型 ID",
  "baseline_model_id": "string — 基线模型 ID",
  "sub_skill_used": "string | null — 子 skill 名称，null 表示无子 skill（降级路径）",
  "trace_check_rules_version": "string | null — trace_check_rules.json 的 generated_from_analysis 日期",
  "scan_results": [
    {
      "rule_id": "string — TC-P0a 格式",
      "maps_to_problem": "string — 对应的检查点 ID",
      "applicable_tasks_scanned": ["string — 实际扫描的 task_id"],
      "per_task_results": [
        {
          "task_id": "string",
          "verdict": "pass | fail | undetermined",
          "pattern_matches": [
            {
              "pattern_id": "string",
              "expected": "string — 阈值/条件描述",
              "observed": "string — 实际检测值",
              "match": "boolean"
            }
          ],
          "evidence_summary": "string"
        }
      ],
      "aggregated_verdict": "pass | fail | undetermined — 该检查点的汇总判定",
      "aggregation_reasoning": "string"
    }
  ],
  "problem_rollup": [
    {
      "problem_id": "string",
      "problem_title": "string",
      "checkpoints": [
        {
          "checkpoint_id": "string",
          "rule_id": "string",
          "verdict": "pass | fail | undetermined"
        }
      ],
      "conclusion": "fixed | partial | not_fixed | undetermined",
      "conclusion_reasoning": "string"
    }
  ],
  "routing_summary": {
    "tc_decided_pass": ["string — task_id 列表"],
    "tc_decided_fail": ["string — task_id 列表"],
    "tc_undetermined": ["string — 需进入 Phase 3 深度分析的 task_id"],
    "no_rule_applicable": ["string — 无对应 TC 规则的 task_id（也进入 Phase 3）"]
  }
}
```
