# Multi-Agent Collaboration Mode

Complete guide for running large-scale benchmark analysis with parallel agents.

## When to Use

Prompt the user to enable multi-agent mode when:
- Analysis involves >10 tasks or >40 runs
- Multi-model comparison is required
- Cross-domain or cross-category analysis is needed
- Cross-validation is desired for result reliability

## User Prompt Template

Before starting analysis, present this to the user:

> "本次分析涉及 [X] 个task、[Y] 条run，数据量较大。是否启用多Agent协作模式？
> 该模式会启动多个并行subagent分工完成分析，质量更高但会大量消耗token（预估 [Z] 轮agent调用）。"

Options:
- **单Agent模式**（默认）：≤10 tasks, ≤40 runs
- **多Agent协作模式**：>10 tasks or cross-model comparison

## Configuration Template

After user opts in, recommend a specific plan based on data scale.

**Example** (VitaBench: 80 tasks / 590 runs / 2 models / 4 domains):

```
=== 多Agent协作配置方案 ===

数据规模：80 task, 590 run, 2个模型对比
分析领域：4个（delivery/instore/OTA/cross，各20 task）

推荐配置：
┌─────────────────────┬───────┬──────────────────────────────┐
│ 阶段                │ Agent数│ 说明                         │
├─────────────────────┼───────┼──────────────────────────────┤
│ 1. 数据预处理       │ 1     │ 提取run为独立JSON + manifest │
│ 2. 模型A逐条分析    │ 16    │ 每领域4个，每个5task/~18run  │
│ 3. 模型B逐条分析    │ 16    │ 与Step2并行                  │
│ 4. 交叉验证         │ 4     │ 每领域抽样验证，≥85%一致率   │
│ 5. 成对对比         │ 16    │ 逐task对比两模型结果         │
│ 6. 领域汇总+验证    │ 4     │ 每领域1个，含抽查验证        │
│ 7. 最终报告         │ 1     │ 汇总生成                     │
├─────────────────────┼───────┼──────────────────────────────┤
│ 合计                │ ~58   │ 预估token消耗：高            │
└─────────────────────┴───────┴──────────────────────────────┘
```

## Configuration Principles

- Each subagent handles **≤5 tasks / ≤20 runs** — prevents context overflow
- **Separate analysis from verification** — analysis agents and verification agents use independent prompts for objectivity
- **Maximize parallelism** — launch independent stages simultaneously
- **Update execution log** after each stage — record progress and exceptions

## 7-Stage Execution Flow

```
Stage 1: Data Preprocessing
  ├── Extract raw data into independent JSON (one file per run)
  ├── Generate manifest.json (global index + agent assignment plan)
  ├── Create execution_log.md (dynamic progress report)
  ├── **[NEW] Read & summarize benchmark context documents** (见下方 Stage 1-ctx)
  └── Create execution_log.md (dynamic progress report)
  ↓
Stage 1-ctx: Benchmark Context Preparation（归因前硬性前置）
  ├── 在 reports/ 目录下搜索 benchmark 讲解/详解/评估框架文档
  ├── 阅读 benchmark 论文 / README，提取核心挑战维度
  ├── 生成 benchmark_context_summary.md，包含：
  │   ├── 核心挑战维度列表（名称 + 描述）
  │   ├── GT 生成方式（人工 / 规则 / 模型+审核）
  │   ├── 评估阶段划分
  │   └── 已知设计选择和局限性
  ├── 将摘要文本嵌入每个分析 subagent 的 prompt 中
  └── ⚠️ 如果无法获取任何 benchmark 文档，在 execution_log 中标记风险
  ↓
Stage 2+3: Parallel Analysis (launch both model groups simultaneously)
  ├── Each run → structured JSONL output (schema: references/output-schema.md)
  └── Required fields per layer:
      Layer 1: test_id, run_id, model_id, error_type, mismatched_fields, deviation_step_id
      Layer 2: context_loaded, attribution, attribution_confidence, attribution_reasoning
      Layer 3: root_cause_turn, symptom_turns, capability_dimension
      evidence must contain:
        - key_trajectory_turns
        - critical_tool_calls
        - rubric_failures
        - reasoning_excerpt
  ↓
Stage 4: Cross-Validation
  ├── Per domain: sample 5-10 runs
  ├── Independent agent re-reads raw trace and compares to analysis
  ├── Agreement ≥85% → PASS
  ├── Agreement 70-85% → Launch arbiter agent for disputes
  └── Agreement <70% → ROLLBACK and redo that domain
  ↓
Stage 5: Pairwise Comparison (if multi-model)
  ├── Per task: generate verdict (improved / regressed / stable / mixed)
  └── Include: pass_rate / delta / failure_mode / narrative / evidence
  ↓
Stage 6: Domain Summaries + Spot Checks
  ├── One agent per domain
  └── Synthesize all results into domain-level report
  ↓
Stage 7: Final Report
  ├── Combine all domain reports into main report
  ├── Generate capability_dimension frequency summary section:
  │   ├── Aggregate capability_dimension from all root_cause_turn entries
  │   ├── Group by dimension, count failures, rank by frequency
  │   ├── Output as table: dimension | failure_count | percentage | top_tasks
  │   └── Feed into capability_mapping_handoff.json for downstream mapping
  └── Output everything to reports/ folder
```

## Output Structure

```
reports/
├── {main_report}.md              # Final comprehensive report
├── execution_log.md              # Stage-by-stage progress, decisions, exceptions
├── {domain1}_report.md           # Domain-level detailed analysis
├── {domain2}_report.md
├── ...
└── {domainN}_report.md
```

## Quality Assurance Mechanisms

### 1. Cross-Validation
Analysis results must pass independent verification agent spot-checks.
Agreement rate ≥85% required to proceed. Below 70% triggers domain redo.

### 2. Execution Log
Real-time logging of each stage: start time, completion status, exceptions, decision rationale.
Enables post-hoc audit and debugging of the analysis process itself.

### 3. Evidence Traceability
Every analysis entry must include evidence traceable to the original trajectory:
- Turn numbers where key events occurred
- Specific tool calls and their arguments/responses
- Rubric item numbers that were checked
- Relevant reasoning excerpts from the model

### 4. Context Disruption Handling
If a subagent is lost due to context window overflow or session interruption:
- Record the loss in execution_log.md
- Launch a replacement agent with the same assignment
- Note the replacement in the log for transparency

## Operational Lessons (from VitaBench: 80 tasks / 590 runs / 58 agents)

### Optimal Agent Granularity
5 tasks (~18 runs) per agent is the best balance point.
- Fewer tasks: wastes parallel capacity
- More tasks: risks context overflow or quality degradation

### Context Disruption Prevention
Launching 16+ agents simultaneously can trigger context disruption.
**Mitigation**: Launch in two batches of 8, with a brief pause between batches.

### Prompt Consistency
All analysis-stage agents must use the **identical prompt template** containing the full methodology and attribution experience. Prompt divergence causes inconsistent analysis standards, which undermines cross-validation.

### Benchmark Context Injection（关键新增）
每个分析 subagent 的 prompt 中**必须包含** Stage 1-ctx 生成的 `benchmark_context_summary.md` 摘要。这确保每个 agent 在归因前已理解 benchmark 的设计意图和核心挑战维度。

**注入格式**：在 prompt 模板的开头添加以下块：
```
## Benchmark 设计意图摘要（来自 Stage 1-ctx）
{benchmark_context_summary 内容}

⚠️ 你在归因时必须参考上述设计意图。特别是当你想将失败归因为 benchmark_design 时，
先检查 GT 的期望是否在测试上述某个挑战维度。
```

**教训**（来自 WildToolBench 分析）：分析 agents 未读 benchmark 讲解文档就开始归因，导致将 Implicit Intent 挑战下的合理 GT 期望误判为 benchmark 设计缺陷，v1 报告的 benchmark_design 比例被高估约 20 个百分点。

### Step-Count Subjectivity
The boundary between `CHAT_LOOP`, `TOOL_LOOP`, and "efficiency gap" is inherently subjective.
In cross-validation, 3/40 disagreements concentrated entirely on this classification.
**Recommendation**: Report as a known limitation in every analysis.

### Benchmark Design Signal
When multiple models fail the same task with the same error pattern, prioritize checking benchmark design:
- Rubric vs. environment data mismatch
- User simulator vs. rubric contradiction
- System time vs. rubric date contradiction

### Root-Cause Inflation Prevention
When aggregating capability statistics across agents, ensure each agent has performed root-cause vs symptom separation using the 三步判根因法 (see `data-enrichment-pipeline.md` Stage 4). In the aggregation stage, validate that `capability_dimension` is only populated when `root_cause_turn` is set — never from `symptom_turns`. A single root-cause error cascading into 3 mismatched fields should count as **1** capability failure, not 3. This is the most common source of inflated statistics in multi-agent analysis.

### Statistical Consistency
Run-level pass rate and task-level mean pass rate produce different results.
Choose one metric, state it explicitly at the start, and maintain consistency throughout all reports.
