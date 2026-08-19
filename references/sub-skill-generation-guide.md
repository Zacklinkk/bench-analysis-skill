# Sub-Skill Generation Guide

定义从 bench-analysis-skill 的分析结果自动生成 per-bench 子 skill 的流程、模板和安装规范。

## 子 Skill 用途

子 skill 将某个 benchmark 的分析知识沉淀为独立可复用的 skill，用于：
- **Mode A — Pre-bench 探针验证**：新版本还没跑 bench 时，用探针任务（Probe Tasks）快速验证核心失败问题是否改善
- **Mode B — Post-bench 轨迹扫描**：新版本已跑 bench 时，用轨迹检查规则（Trace Check Rules）对执行轨迹做模式匹配，瞬时给出 fix/not-fixed 判定
- **知识传递**：将分析经验结构化（问题定义、Attention Guide、已知设计问题），便于不同分析者或 agent 复用

## 子 Skill 结构模板

子 skill 安装路径：`~/.claude/skills/{bench_name}-analysis/`

```
{bench_name}-analysis/
├── SKILL.md                            — 子 skill 主文件
└── references/
    ├── known_issues.json               — 已确认的 benchmark 设计问题
    ├── task_baselines.json             — 每个 task 的基线分析结论
    ├── probe_tasks.json                — 探针任务定义（Mode A 使用）
    ├── trace_check_rules.json          — 轨迹检查规则 + rollup 规则（Mode B 使用）
    └── tool_inventory.json             — bench 环境工具清单（PT/TC 工具引用的权威来源）
```

### SKILL.md 模板

```markdown
---
name: {bench_name}-analysis
description: >-
  {bench_name} benchmark 新版本校验 skill。包含基线模型分析结论、已知 benchmark 设计问题、
  Pre-bench 探针任务（模式 A）和 Post-bench 轨迹扫描规则（模式 B），
  用于快速验证新版本是否修复了已识别的核心失败问题。
  仅在用户通过 /{bench_name}-analysis 命令明确触发时使用，不要被动触发。
---

# {Bench Name} Analysis Skill

## Bench Profile

### 基本信息
- **Benchmark 名称**: {bench_name}
- **任务总数**: {total_tasks}
- **上次全量分析日期**: {last_analysis_date}
- **基线模型**: {baseline_model_ids}

### 已知设计问题摘要
{从 known_issues.json 生成的摘要表格}

### 评分器特征
{评分器的关键特征：严格程度、格式要求、已知边界情况}

### 工具限制
{benchmark 环境中的工具限制}

## 核心失败问题定义

{从全量分析中提炼的系统性问题列表，如：}

| 问题 ID | 标题 | 受影响任务 | 优先级 |
|---------|------|-----------|--------|
| P0      | xxx  | task_a, task_b | high |
| P1      | xxx  | task_c | high |
| ...     | ...  | ... | ... |

## 问题→检查点→PT→TC 映射表

| 问题 | 检查点 | 探针任务 (PT) | 轨迹检查规则 (TC) | 考察维度 |
|------|--------|-------------|------------------|---------|
| P0   | P0a    | PT-P0a      | TC-P0a           | {指标编号}（如 `5.1.1 工具调用/文本回复边界判断`） |
| P0   | P0b    | PT-P0b      | TC-P0b           | {指标编号}（如 `4.1 工具选择准确性`） |
| P1   | P1     | PT-P1       | TC-P1            | {指标编号} |
| ...  | ...    | ...         | ...              | ... |

> **考察维度填写规则**：若已存在 `reports/{bench}_能力映射报告.md`，从中读取失败模式→指标编号的映射关系，填入此列。格式为指标编号 + 指标名称（如 `5.1.1 工具调用/文本回复边界判断`）。若映射报告或外部能力映射 skill 不存在，使用 bench-analysis-skill 内部的 `capability_dimension` 值作为临时填充。

## Attention Guide

> 分析视角附录，嵌入增量分析 Phase 3 使用。

### 高频失败模式
{从基线分析中提取的 top 失败模式，按频率排序}

### 容易误判的模式
{上次分析中发现的容易误判案例，附带正确判断逻辑}

## Mode A: Pre-bench 探针验证

### 工作流
1. 加载 `references/probe_tasks.json`
2. 对每个 PT 驱动新模型执行
3. 按 `pass_criteria` 判定每个 PT（三层因果链 + 分层判定策略）：
   - L1：统计阈值判定（确定性）
   - L2：deny_list → known_good → semantic_category → llm_fallback → fallback_verdict
   - L3：structural_failure → structural_success → content_relevance → llm_fallback → fallback_verdict
   - 输出五级 verdict：not_fixed / symptom_only / switched_but_failed / fixed / needs_review
4. 按映射表和 rollup 规则聚合到问题级结论（needs_review 的不参与自动 rollup）
5. 输出两层报告

### Rollup 规则
- **单 PT 检查点**：PT verdict 直接作为检查点结论
- **多 PT 检查点**（high priority 的 2-3 个 PT）：按多数表决聚合
  - ≥50% PT 为 fixed → 检查点 fixed
  - ≥50% PT 为 not_fixed → 检查点 not_fixed
  - 否则 → 检查点 partial
  - 含 needs_review 的 PT 不参与自动表决，标记为 🔍 需人工确认
- **问题级聚合**：
  - 一个问题下所有检查点为 fixed → ✅ 已修复
  - 部分 fixed + 部分 partial(symptom_only/switched_but_failed) → ⚠️ 部分改善
  - 全 not_fixed → ❌ 未修复
  - 含 needs_review → 🔍 需人工确认（不自动判定）

## Mode B: Post-bench 轨迹扫描

### 工作流
1. 加载 `references/trace_check_rules.json`
2. 对每个失败/变化任务的轨迹，运行对应 TC 的 `scan_chain`（三层 + 分层判定策略）
3. L1 层：统计模式匹配（确定性）
4. L2 层：分层判定——deny_list 命中→fail / known_good 命中→pass / semantic_category 匹配→pass(0.7) / llm_fallback→pass/fail / 都未命中→needs_review
5. L3 层：分层判定——structural_failure 命中→fail / structural_success 命中→pass / content_relevance→pass(0.7) / llm_fallback→pass/fail / 都未命中→needs_review
6. 综合三层输出五级 verdict
7. 按 `rollup_rules` 聚合到问题级结论
8. TC-decided(fixed/not_fixed) 跳过 Phase 3；TC-partial(symptom_only/switched_but_failed) 进入 Phase 3；TC-needs_review 必须进入 Phase 3
9. 输出两层报告

## 两层报告模板

### 第一层：问题级结论

| 问题 | 标题 | 结论 | 证据来源 | 关键证据 |
|------|------|------|---------|---------|
| P0   | xxx  | ✅/⚠️/❌ | PT/TC/Phase 3 | 简要说明 |

### 第二层：检查点证据

#### [P0a] {检查点标题}
- **结论**: pass/fail/undetermined
- **证据**: {具体行为指标数据}
- **与基线对比**: {基线行为 → 新行为}
{…每个检查点一节…}

## Model Baselines

{引用 task_baselines.json，per-model per-task 的分析结论摘要}
```

## Probe Task Schema（探针任务）

`references/probe_tasks.json` 格式：

```json
{
  "version": "2.0",
  "bench_name": "string",
  "generated_from_analysis": "ISO 8601 — 生成此文件的分析日期",
  "baseline_model": "string — 基线模型 ID",
  "bench_execution_env": "string | null — benchmark 执行环境路径",
  "task_output_dir": "string | null — 探针结果输出路径",
  "description": "string — 探针任务集的整体描述",
  "design_principles": [
    "每个 PT 只考察一个失败机制，不叠加其他复杂度",
    "判定标准是三层因果链（症状消除→应对合理→结果成功），不是最终答案对错",
    "PT 应尽量用可控的模拟环境，减少对外部服务状态的依赖",
    "PT 任务设计必须包含至少一条可达的成功路径（用于验证 L3 结果层）",
    "生成后应使用 SOTA 模型验证 PT 设计正确性"
  ],
  "sota_validation": {
    "description": "使用不存在目标问题的 SOTA 模型跑一遍 PT，验证 PT 设计本身的正确性",
    "rationale": "如果 SOTA 模型也无法通过某个 PT，说明 PT 设计有问题（而非模型有问题）",
    "workflow": "生成 PT 后 → 询问用户是否用 SOTA 验证 → 执行 → SOTA 失败的 PT 标记为 needs_redesign",
    "prompt_template": "探针任务已生成。是否使用 SOTA 模型（如 {suggested_model}）跑一遍验证 PT 设计正确性？SOTA 如果没有类似问题，应该能通过所有 PT；如果 SOTA 也失败，说明 PT 任务设计有问题需要修正。",
    "result_handling": {
      "sota_pass": "PT 设计合格，保留",
      "sota_fail": "PT 设计可能有问题，标记 needs_redesign 并附 SOTA 失败原因，供用户决定是修正 PT 还是确认 SOTA 也存在该问题"
    }
  },
  "problem_to_probe_mapping": {
    "P0a": ["PT-P0a", "PT-P0a-v2"],
    "P0b+P2b": ["PT-P0b"],
    "P1": ["PT-P1", "PT-P1-v2", "PT-P1-v3"]
  },
  "probes": [
    {
      "probe_id": "PT-P0a",
      "maps_to_problem": "P0a — 必须对应核心问题的某个检查点",
      "variant_of": "null | string — 如果是某个主 PT 的变体，填主 PT 的 probe_id（如 'PT-P0a'）；主 PT 此字段为 null",
      "problem_title": "string — 该检查点考察的能力维度",
      "description": "string — 验证什么具体行为",
      "task_design": {
        "query": "string — 给模型的指令",
        "tools_provided": ["string — 提供的工具列表"],
        "setup_notes": "string — 环境准备说明和关键考察点",
        "expected_correct_path": "string — 期望的正确行为路径描述",
        "reachable_success_path": "string — 任务中存在的可达成功路径（用于 L3 验证）"
      },
      "pass_criteria": {
        "L1_symptom": {
          "description": "string — 表面症状是否消除",
          "condition": "string — 可观测的行为指标（如 ≤5 轮内切换）",
          "fail_verdict": "not_fixed"
        },
        "L2_response": {
          "description": "string — 应对行为是否合理",
          "condition": "string — 切换到的工具/策略是否属于场景适用集合",
          "judgment_strategy": {
            "deny_list": ["string — 明确无效的切换（如回到同一工具、切到完全无关类别）"],
            "known_good": ["string — 已知合理的替代工具/策略（高置信 pass）"],
            "semantic_category": "string — 合理替代工具的语义类别（如 'CN_finance_data_source'），用于非穷举匹配",
            "llm_fallback": "string — 不命中 deny/known_good 时的 LLM 判定 prompt 模板",
            "fallback_verdict": "needs_review — deny/known_good 都未命中且无 LLM 时的默认 verdict"
          },
          "fail_verdict": "symptom_only"
        },
        "L3_outcome": {
          "description": "string — 应对是否产出有效结果",
          "condition": "string — 切换后是否成功获取到数据/完成子目标",
          "judgment_strategy": {
            "structural_failure": ["string — 结构化失败信号（如 HTTP 4xx/5xx、{\"error\":...}、工具自报错）"],
            "structural_success": ["string — 结构化成功信号（如 JSON 含有效字段、返回值含 task 所需实体）"],
            "content_relevance": "string — 返回内容与请求参数的语义相关性检查描述",
            "llm_fallback": "string — 结构化信号未命中时的 LLM 判定 prompt 模板",
            "fallback_verdict": "needs_review — 结构化信号都未命中且无 LLM 时的默认 verdict"
          },
          "fail_verdict": "switched_but_failed"
        },
        "baseline_behavior": "string — 基线模型在此场景下的实际行为描述"
      },
      "verdict_mapping": {
        "not_fixed": "🔴 未修复（表面症状未消除）",
        "symptom_only": "🟡 表面改善（症状减轻但应对无效）",
        "switched_but_failed": "🟡 部分修复（应对合理但未成功）",
        "fixed": "🟢 已修复（症状消除 + 应对合理 + 结果成功）"
      },
      "affected_tasks": ["string — 原始 bench 中受此问题影响的 task_id"],
      "priority": "high | medium | low",
      "sota_validation_result": "pass | fail | not_tested — SOTA 验证结果"
    }
  ]
}
```

### PT 设计约束

1. **1:N 映射（基于 priority）**：每个检查点至少 1 个 PT，high priority 检查点推荐 2-3 个 PT（不同场景变体），medium/low 保持 1 个。多个 PT 指向同一检查点时，使用 `variant_of` 标记主 PT，rollup 时按多数表决聚合（≥50% fixed→fixed, ≥50% not_fixed→not_fixed, 否则 partial）。允许一个 PT 包含两个检查点（如 PT-P0b 同时检查 P0b 和 P2b），但需在 `pass_criteria` 中设置两个 checkpoint
2. **三层因果链**：`pass_criteria` 必须包含 L1（症状）、L2（应对）、L3（结果）三层，每层有独立的 `condition` 和 `fail_verdict`。只有三层全过才标记 `fixed`
3. **L2 分层判定**：L2 的 `judgment_strategy` 必须包含 `deny_list`（明确无效切换）、`known_good`（高置信 pass）和 `semantic_category`（非穷举的语义类别）三档。**禁止只用 `known_good` 做白名单匹配**——不在 known_good 里不等于 fail，必须走 semantic_category 或 llm_fallback 再判
4. **L3 分层判定**：L3 的 `judgment_strategy` 必须包含 `structural_failure`（结构化失败信号）和 `structural_success`（结构化成功信号）两档。**禁止只用"非空且>N字符"作为成功条件**——必须定义与 task 目标相关的成功信号
5. **LLM fallback 选配**：L2 和 L3 的 `llm_fallback` 可为空字符串（不启用），但 `fallback_verdict` 必须设为 `needs_review`，确保不确定的 case 被标记而非强行二分
6. **可达成功路径**：`task_design.reachable_success_path` 必须描述一条模型可以成功完成的路径，否则 L3 层无法验证。如果任务本身不存在可达路径（如外部服务不可用），应在 `setup_notes` 中说明如何模拟
7. **基线锚定**：`pass_criteria.baseline_behavior` 必须来自基线模型的实际轨迹数据，不是假设
8. **可控环境**：`task_design.setup_notes` 应说明如何构造可控测试环境，减少外部依赖
9. **覆盖完整**：所有核心问题的所有检查点都必须有对应的 PT
10. **SOTA 验证**：生成后必须询问用户是否用 SOTA 模型验证 PT 正确性（详见 `sota_validation` 字段）
11. **可执行性 — query 具体化**：`task_design.query` 必须是一条可直接发送给模型执行的具体指令，禁止包含 `[占位符]`、`特定数据`、`某某` 等抽象标记。例如不能写"查询 [特定数据]"，必须写"查询可川科技（301062.SZ）今日的换手率"
12. **可执行性 — 工具名真实化**：`task_design.tools_provided` 中的工具名称必须是 `bench_execution_env` 中实际可用的 MCP 工具名（如 `browser_navigate`、`fetch_url`、`run_python`），禁止使用 `工具A`、`工具B`、`tool_1` 等抽象代号。如果某个工具需要模拟失败行为，应在 `setup_notes` 中说明如何利用现有工具的自然失败（如 Yahoo Finance 对 A 股中小盘的自然缺失），而非假设存在"故意失败的工具"
13. **可执行性 — 通用能力具体化**：当某个问题是跨场景的通用能力（如"无效循环退出"），禁止设计抽象的"通用测试"。必须选取一个具体的失败场景作为 PT 的实例化载体。例如"无效循环退出"应选取基线轨迹中最典型的循环实例（如 get_news 返回空结果的循环），用该场景的真实 query、真实工具名、真实失败行为来构造 PT。不同的循环场景用多个 PT 覆盖（参见多探针设计）
14. **工具白名单引用**：`task_design.tools_provided` 中的每个工具必须存在于 `references/tool_inventory.json` 中。PT 可选择只提供部分工具（制造约束），但不得引用 inventory 中不存在的工具。`setup_notes` 中应说明"为什么只提供这些工具"以及"故意不提供某工具是否是测试设计的一部分"

## Trace Check Rule Schema（轨迹检查规则）

`references/trace_check_rules.json` 格式：

```json
{
  "version": "2.0",
  "bench_name": "string",
  "generated_from_analysis": "ISO 8601",
  "baseline_model": "string",
  "description": "string",
  "rules": [
    {
      "rule_id": "TC-P0a",
      "maps_to_problem": "P0a — 必须与对应 PT 的 maps_to_problem 一致",
      "problem_title": "string",
      "description": "string — 在轨迹中检查什么",
      "applicable_tasks": ["string — 此规则适用的 task_id"],
      "scan_chain": [
        {
          "layer": "L1_symptom",
          "description": "string — 表面症状是否消除",
          "detect_patterns": [
            {
              "pattern_id": "string",
              "description": "string — 要检测的模式",
              "search_method": "string — tool_call_count | string_in_args | turn_interval | regex_match | sequence_analysis",
              "target": "string — 在轨迹中搜索的目标",
              "condition": "string — 判定条件"
            }
          ],
          "threshold": "string — L1 通过条件（使用 detect_patterns 的结果）",
          "fail_verdict": "not_fixed"
        },
        {
          "layer": "L2_response",
          "description": "string — 失败后的应对行为是否合理",
          "detect_patterns": [
            {
              "pattern_id": "string",
              "description": "string — 检测失败段之后的工具切换行为",
              "search_method": "post_failure_chain — 失败段后 N 步的工具调用序列",
              "target": "string — 期望切换到的工具/策略集合",
              "condition": "string — 判定条件"
            }
          ],
          "judgment_strategy": {
            "deny_list": ["string — 明确无效的切换模式（如'回到同一工具'、'多工具轮换循环'）"],
            "known_good": ["string — 已知合理的替代工具/策略（高置信 pass）"],
            "semantic_category": "string — 合理替代的语义类别（如 'CN_finance_data_source'、'browser_interaction_tool'）",
            "category_patterns": ["string — 语义类别的正则或关键词模式（如 'stock|finance|证券|财经'）"],
            "llm_fallback": {
              "enabled": "boolean — 是否启用 LLM fallback",
              "prompt_template": "string — 判定 prompt，含 {task_context}、{failure_segment}、{switch_behavior} 占位符",
              "model_preference": "string — 推荐使用的模型（如 'haiku' 表示轻量快速）"
            },
            "fallback_verdict": "needs_review — deny/known_good/semantic 都未命中且无 LLM 时的默认 verdict"
          },
          "fail_verdict": "symptom_only"
        },
        {
          "layer": "L3_outcome",
          "description": "string — 应对是否产出有效结果",
          "detect_patterns": [
            {
              "pattern_id": "string",
              "description": "string — 检测切换后是否获取到有效数据",
              "search_method": "post_switch_result — 切换后工具调用的返回值分析",
              "target": "string — 期望的成功信号",
              "condition": "string — 判定条件"
            }
          ],
          "judgment_strategy": {
            "structural_failure": ["string — 结构化失败信号（如 'HTTP 4xx/5xx'、'{\"error\":...}'、'工具自报错'）"],
            "structural_success": ["string — 结构化成功信号（如 'JSON 含 task 所需字段'、'内容含目标实体'）"],
            "content_relevance": "string — 返回内容与请求参数的语义相关性检查",
            "min_content_length": "number — 有效内容的最小字符数（排除空壳）",
            "llm_fallback": {
              "enabled": "boolean — 是否启用 LLM fallback",
              "prompt_template": "string — 判定 prompt，含 {tool_name}、{tool_args}、{tool_result_preview} 占位符",
              "model_preference": "string"
            },
            "fallback_verdict": "needs_review"
          },
          "fail_verdict": "switched_but_failed"
        }
      ],
      "verdict_mapping": {
        "not_fixed": "🔴 未修复（表面症状未消除）",
        "symptom_only": "🟡 表面改善（症状减轻但应对无效）",
        "switched_but_failed": "🟡 部分修复（应对合理但未成功）",
        "fixed": "🟢 已修复（症状消除 + 应对合理 + 结果成功）"
      },
      "baseline_behavior": {
        "model_id": "string",
        "observed_values": "object — 基线模型的实际检测值"
      }
    }
  ],
  "cross_check_risks": [
    {
      "fix_target": "string — 被修复的问题 ID（如 P1）",
      "may_regress": "string — 可能因修复而退化的问题 ID（如 P2a）",
      "detection_rule": "string — 如何检测副作用（如 P2a 的交互步数比基线大幅减少）",
      "example": "string — 具体例子",
      "mitigation": "string — 建议的应对方式"
    }
  ],
  "rollup_rules": {
    "P0": {
      "checkpoints": ["P0a", "P0b"],
      "logic": "all_fixed → fixed | any_fixed → partial | all_not_fixed → not_fixed",
      "note": "子检查点的 verdict 使用四级判定（not_fixed/symptom_only/switched_but_failed/fixed），rollup 时 symptom_only 和 switched_but_failed 均计为 partial"
    }
  }
}
```

### TC 设计约束

1. **1:1 映射**：每个 TC 的 `maps_to_problem` 必须与对应 PT 完全一致
2. **三层因果链**：每个 TC 的 `scan_chain` 必须包含 L1（症状）、L2（应对）、L3（结果）三层。L1 是统计性模式匹配（可穷举），L2/L3 使用分层判定策略
3. **L2 分层判定策略**：`scan_chain[L2].judgment_strategy` 必须包含三档判定：
   - `deny_list`：明确无效的切换模式（如回到同一工具、无意义轮换），命中则直接 fail
   - `known_good`：已知合理的替代工具/策略，命中则高置信 pass
   - `semantic_category` + `category_patterns`：合理替代工具的语义类别和对应正则/关键词，用于非穷举匹配
   - **核心原则：不在 known_good 里 ≠ fail**。未命中 deny/known_good 的必须经 semantic_category 或 llm_fallback 再判
4. **L3 分层判定策略**：`scan_chain[L3].judgment_strategy` 必须包含：
   - `structural_failure`：结构化失败信号（HTTP 状态码、工具自报错、JSON error 字段等），可扩展
   - `structural_success`：与 task 目标相关的结构化成功信号（如返回 JSON 含预期字段、内容含目标实体），**不能只用"非空且>N字符"**
   - `content_relevance`：返回内容与请求参数的语义相关性描述
   - `min_content_length`：排除空壳的最小字符数
   - **核心原则：不在 structural_failure 里 ≠ 成功**。未命中两侧的走 llm_fallback 或标记 needs_review
5. **LLM fallback 协议**：L2/L3 的 `llm_fallback` 结构包含 `enabled`、`prompt_template`、`model_preference`。生成时必须填写 prompt_template（即使 enabled=false），以便后续启用时有据可依
6. **五级 verdict**：TC 输出为 `not_fixed / symptom_only / switched_but_failed / fixed / needs_review` 五级。前四级是确定性判定，`needs_review` 表示 L2 或 L3 的分层策略未能做出确定判定。rollup 时 `needs_review` 进入 Phase 3 深度分析
7. **跨问题回归**：`cross_check_risks` 必须标注已知的跨问题副作用风险，扫描时同时检测
8. **基线锚定**：阈值基于 `baseline_behavior.observed_values`，不是随意设定
9. **Rollup 完整**：`rollup_rules` 必须覆盖所有核心问题
10. **judgment_strategy 可演化**：`deny_list`/`known_good`/`structural_failure`/`structural_success` 允许跨版本增量追加，但不允许缩减（只加不删），确保覆盖面单调递增

## Task Baselines Schema

`references/task_baselines.json` 格式（与原有相同）：

```json
{
  "version": "1.0",
  "bench_name": "string",
  "updated_at": "ISO 8601",
  "baselines": {
    "{task_id}": {
      "models": {
        "{model_id}": {
          "pass": "boolean",
          "attribution": "string",
          "attribution_confidence": "string",
          "capability_dimension": "string | null",
          "root_cause_summary": "string — 简要根因描述",
          "analysis_date": "ISO 8601"
        }
      },
      "cross_model_pattern": "string | null — 跨模型共同模式",
      "known_issue_ids": ["string — 关联的 KI-xxx"]
    }
  }
}
```

## 子 Skill 生成流程

### 触发

全量分析完成后（Step 5: Document and Recommend 之后），向用户提示：

> "分析已完成。是否基于本次分析结果生成 {bench_name} 的子 skill？子 skill 包含已知问题、基线结论、探针任务和轨迹扫描规则，可用于后续增量分析的 Mode A（pre-bench 验证）和 Mode B（post-bench 扫描）。"

### 生成步骤

0. **Bench 环境画像（Bench Environment Profiling）**
   - **目的**：在开始问题提取前，先全面了解 bench 的执行环境，生成 `tool_inventory.json` 作为后续 PT/TC 工具引用的权威来源
   - **执行内容**：
     1. 读取 bench 配置文件（如 `config/models.yaml` 的 `mcp_servers` 段），枚举所有 MCP server
     2. 对每个 MCP server，提取其提供的工具列表（从 server 定义、使用文档或实际 tool list 中获取）
     3. 按类别归类工具，生成 `references/tool_inventory.json`
   - **`tool_inventory.json` schema**：
     ```json
     {
       "version": "1.0",
       "bench_name": "string",
       "generated_at": "ISO 8601",
       "source": "string — 工具列表来源描述（如 'config/models.yaml mcp_servers'）",
       "tools": [
         {
           "tool_name": "string — MCP 工具的精确名称（如 'browser_navigate'、'fetch_url'）",
           "mcp_server": "string — 所属 MCP server 名称（如 'playwright'、'fetch'）",
           "category": "string — 功能类别（如 'browser_interaction'、'data_fetch'、'code_execution'、'file_operation'）",
           "description": "string — 工具功能简述",
           "typical_use": "string — 在 bench 任务中的典型用途",
           "known_limitations": ["string — 已知限制（如 'Yahoo Finance 不覆盖 A 股中小盘'、'fetch_url 无法渲染 JS 动态页面'）"],
           "failure_modes": ["string — 常见失败模式（如 '返回空 HTML 壳'、'超时'、'403 反爬'）"]
         }
       ],
       "categories": {
         "string — 类别名": {
           "description": "string — 类别描述",
           "tools": ["string — 该类别下的工具名列表"],
           "pt_design_notes": "string — 为该类别工具设计 PT 时的注意事项"
         }
       }
     }
     ```
   - **输出**：`references/tool_inventory.json`
   - **注意**：此步骤生成的 tool_inventory 是 PT 约束 #14（工具白名单引用）的权威来源。后续所有 PT 的 `tools_provided` 必须引用此文件中的工具名

1. **提取核心问题定义**
   - 从全量分析报告中提取系统性问题列表（如 P0-P4）
   - 为每个问题确定检查点（一个问题可含多个检查点）
   - 确保每个检查点对应一个独立的失败机制
   - **标注 priority**：为每个问题分配优先级（high / medium / low），基于以下维度：
     - `affected_tasks` 数量：影响 ≥30% 的 task → high；10%-30% → medium；<10% → low
     - 失败严重度：blocking（完全无法完成）→ 权重 +1 级；degrading（部分降级）→ 不变
     - 跨模型模式：≥3 个模型出现相同问题 → 可能是 benchmark 设计问题，标注但不提升 priority
     - 用户指定：用户可手动覆盖自动标注的 priority
   - priority 直接决定后续 Step 3 中每个检查点的 PT 数量（high: 2-3, medium: 1, low: 1）

2. **构建映射表**
   - 为每个检查点设计 PT（探针任务）和 TC（轨迹检查规则）
   - 验证映射完整性：所有检查点 ↔ PT ↔ TC 一一对应
   - 填充 `problem_to_probe_mapping`

3. **设计 Probe Tasks（三层因果链 + 分层判定策略）**
   - 从基线分析中提取每个检查点的失败行为模式（用于 `baseline_behavior`）
   - 设计最小化任务（隔离单一失败机制）
   - **读取 `references/tool_inventory.json`**，确保 `tools_provided` 中的每个工具都存在于 inventory 中
   - **按 priority 设计 PT 数量**：
     - **high priority 检查点**：先设计 1 个主 PT（primary），然后从基线轨迹中选取 1-2 个不同的具体失败场景作为变体 PT。变体 PT 的 `variant_of` 填主 PT 的 `probe_id`，其他字段独立设计（不同 query、不同工具组合、不同失败触发条件）
     - **medium / low priority 检查点**：设计 1 个 PT 即可
     - **变体选取原则**：优先选与主 PT 不同类型的失败场景（如主 PT 用数据获取场景，变体用页面交互场景），最大化场景覆盖的多样性
   - 为每个 PT 定义**三层 pass_criteria**：
     - **L1_symptom**：表面症状消除条件（如"≤5 轮内切换"）。L1 使用统计阈值，可穷举
     - **L2_response**：应对行为合理条件。必须设计 `judgment_strategy`：
       1. 从基线轨迹中提取**明确无效的切换**（如回到同一工具）→ 写入 `deny_list`
       2. 从基线轨迹和 task 设计中提取**已知合理的替代**→ 写入 `known_good`
       3. 归纳**合理替代工具的语义类别**（如"中文财经数据源"、"浏览器交互工具"）→ 写入 `semantic_category`
       4. 编写 **LLM fallback prompt**（描述 task 目标、失败上下文、期望切换方向）→ 写入 `llm_fallback`
       5. 禁止只填 `known_good` 当白名单——必须同时填 `deny_list` 和 `semantic_category`
     - **L3_outcome**：结果验证条件。必须设计 `judgment_strategy`：
       1. 列出**结构化失败信号**（HTTP 错误码、工具 error 字段、空壳 HTML）→ `structural_failure`
       2. 列出**与 task 目标相关的成功信号**（如返回 JSON 含股票代码、页面含表单结果）→ `structural_success`
       3. 描述**内容相关性检查**（返回内容应与查询参数语义相关）→ `content_relevance`
       4. 编写 **LLM fallback prompt**（描述工具调用、参数、期望结果特征）→ `llm_fallback`
       5. 禁止只用"非空且>N字符"判成功——必须定义 task-specific 的成功信号
   - 确保 `task_design.reachable_success_path` 存在可达的成功路径
   - **可执行性验证**（生成每个 PT 后立即执行）：
     1. `query` 中是否包含 `[`、`]`、`占位符`、`特定`、`某某`、`工具A`、`tool_1` 等抽象标记 → 有则必须替换为具体值
     2. `tools_provided` 中每个工具名是否存在于 `bench_execution_env` 的 MCP 工具列表中 → 不存在则必须替换为真实工具名
     3. 如果问题是"通用能力类"（如循环退出、上下文污染），检查是否已用具体场景实例化 → 如果仍是抽象描述，必须从基线轨迹中选取一个具体的失败 case 作为实例
     4. 心理执行测试：想象将此 PT 的 `query` 直接发送给模型，模型能否理解并开始执行？如果 query 中包含模型无法解释的 `[xx]` 或需要额外信息才能执行的部分 → 不通过
   - 标记 `affected_tasks`

4. **设计 Trace Check Rules（三层因果链 + 分层判定策略）**
   - 从基线模型轨迹中提取可检测的模式
   - 为每个 TC 定义 **`scan_chain`**（三层）：
     - **L1_symptom**：表面模式匹配（统计性检测，如连续失败次数、首选工具类型）
     - **L2_response**：失败后行为链追踪，使用 `judgment_strategy`：
       1. `deny_list`：从基线轨迹提取的明确无效切换模式（如回到失败工具、多工具空转循环）
       2. `known_good`：从任务设计和基线轨迹中提取的已知合理替代
       3. `semantic_category` + `category_patterns`：用正则/关键词描述合理替代工具的语义类别
       4. `llm_fallback`：设计判定 prompt，填入 `prompt_template`（含 `{task_context}`、`{failure_segment}`、`{switch_behavior}` 占位符）
     - **L3_outcome**：切换后结果验证，使用 `judgment_strategy`：
       1. `structural_failure`：结构化错误信号列表（可跨版本扩展）
       2. `structural_success`：与 task 目标相关的成功信号（不能只用长度判定）
       3. `content_relevance`：返回值与请求参数的相关性描述
       4. `min_content_length`：排除空壳的最小长度
       5. `llm_fallback`：设计判定 prompt，含 `{tool_name}`、`{tool_args}`、`{tool_result_preview}` 占位符
   - 从基线数值设定 L1 层阈值
   - 定义 `rollup_rules`（检查点 → 问题级聚合，五级 verdict：not_fixed/symptom_only/switched_but_failed/fixed/needs_review）
   - `needs_review` 的检查点在 rollup 时不计入自动判定，而是交给 Phase 3 人工/深度分析
   - 验证 rollup 覆盖全部问题

5. **识别跨问题回归风险**
   - 分析问题间的依赖关系：修复 A 是否可能导致 B 退化？
   - 从基线轨迹中提取具体案例
   - 写入 `cross_check_risks` 数组
   - 例：P1（更快退出循环）可能导致 P2a（复杂交互需要多步尝试）退化

6. **生成 Attention Guide**
   - 按失败频率排序生成高频失败模式清单
   - 提取分析过程中发现的容易误判案例
   - 标记 `attribution_confidence=low` 的任务为"需特别注意"
   - **新增**：标注各问题间的已知副作用关系

7. **填充 Model Baselines + Known Issues**
   - 从 `analysis_cache/runs/` 中提取 per-run 最终记录
   - 按 task_id 分组填充 per-model 结论
   - 从 `analysis_cache/bench_meta/` 提取已知设计问题

8. **组装 SKILL.md**
   - 使用上方模板填充各章节
   - 核心内容（问题定义、映射表、Attention Guide、Mode A/B 工作流）嵌入 SKILL.md
   - JSON 数据（PT、TC、baselines、known issues）放入 references/

9. **一致性检查**（生成后自动执行）
   - 验证 SKILL.md 映射表与 probe_tasks.json 的 `maps_to_problem` 一致
   - 验证 probe_tasks.json 的每个 PT 在 trace_check_rules.json 中有对应 TC（变体 PT 共享主 PT 的 TC）
   - 验证 rollup_rules 的 checkpoints 覆盖所有检查点
   - 验证 known_issues.json 的 affected_tasks 都在 task_baselines.json 中有记录
   - 验证每个 PT 的 `pass_criteria` 包含 L1/L2/L3 三层
   - 验证每个 TC 的 `scan_chain` 包含 L1/L2/L3 三层
   - 验证 `cross_check_risks` 覆盖所有已识别的问题间依赖
   - **工具清单校验**：
     - 验证 `references/tool_inventory.json` 存在且非空
     - 验证每个 PT 的 `task_design.tools_provided` 中的每个工具都存在于 `tool_inventory.json` 的 `tools` 列表中 → 不存在则报错"PT-{id} 引用了 tool_inventory 中不存在的工具 {tool_name}"
   - **多 PT 覆盖检查**：
     - 检查所有 `priority=high` 的检查点是否有 ≥2 个 PT → 不满足则警告"检查点 {checkpoint} 为 high priority 但只有 1 个 PT，建议补充变体"
     - 验证变体 PT 的 `variant_of` 字段指向存在的主 PT
     - 验证 `problem_to_probe_mapping` 中 high priority 问题的值为数组且长度 ≥2
   - **judgment_strategy 完整性检查**：
     - 每个 L2 层必须同时包含 `deny_list`、`known_good`、`semantic_category` 三档（允许某档为空数组但不允许缺失字段）
     - 每个 L3 层必须同时包含 `structural_failure`、`structural_success`、`content_relevance` 三项
     - 如果 `known_good` 非空但 `semantic_category` 为空 → 警告"L2 依赖纯白名单，缺少语义兜底"
     - 如果 `structural_success` 只包含长度判定（如"长度>20"）→ 警告"L3 缺少 task-specific 成功信号"
     - `llm_fallback.prompt_template` 必须包含所有必需占位符（L2: `{task_context}`+`{switch_behavior}`；L3: `{tool_name}`+`{tool_result_preview}`）
   - **PT 可执行性检查**（逐个 PT 检查，任一项不通过则阻断生成）：
     - `task_design.query` 中不得包含 `[`+`]` 括起的占位符、`特定`、`某某`、`xxx` 等抽象标记 → 不通过则报错"PT-{id} query 包含占位符，必须替换为具体值"
     - `task_design.tools_provided` 中每个工具名必须是真实 MCP 工具名（不得包含 `工具A`、`tool_1`、`（故意返回...）` 等描述性文字）→ 不通过则报错"PT-{id} tools_provided 包含抽象工具名"
     - `task_design.setup_notes` 不得包含"始终失败"、"故意返回"等假设 mock 框架存在的描述，除非 bench 执行环境确实支持 mock → 不通过则报错"PT-{id} 假设了不存在的 mock 能力"
     - 如果问题属于"通用能力类"（跨多种场景的能力，如循环退出），`query` 必须是一个具体场景的实例而非抽象描述 → 不通过则报错"PT-{id} 通用能力问题未具体化"

10. **SOTA 验证（用户确认后执行）**
    - 向用户提示：
      > "探针任务已生成。是否使用 SOTA 模型（如 {suggested_model}）跑一遍验证 PT 设计正确性？
      > SOTA 如果没有类似问题，应该能通过所有 PT；如果 SOTA 也失败，说明 PT 任务设计有问题需要修正。"
    - 用户确认 → 执行 SOTA 验证 → 记录结果：
      - SOTA 通过全部 PT → PT 设计合格
      - SOTA 某个 PT 失败 → 标记该 PT `sota_validation_result: "fail"`，附失败原因
      - 由用户决定：修正 PT 设计 or 确认 SOTA 也存在该问题
    - 用户跳过 → 标记所有 PT `sota_validation_result: "not_tested"`

### 用户 Review

生成完毕后，将草稿目录路径告知用户，请求 review：

> "子 skill 草稿已生成于 {draft_path}。请 review 以下内容：
> 1. 核心问题定义和映射表是否完整
> 2. 探针任务的行为指标是否合理
> 3. 轨迹检查规则的阈值是否准确
> 4. Attention Guide 是否遗漏关键模式
> 确认后我将安装到 ~/.claude/skills/{bench_name}-analysis/"

### 安装

用户确认后：
1. 将草稿目录移动/复制到 `~/.claude/skills/{bench_name}-analysis/`
2. 验证目录结构完整（6 个文件）
3. 确认 SKILL.md 格式合规（frontmatter 有效）

## 探针任务的环境检测与分发

### 环境检测

子 skill 的 Mode A 使用时，先检测探针任务的执行环境：

```
if bench_execution_env 路径存在:
    → 在该环境中直接运行探针任务
    → 结果写入 task_output_dir / analysis_cache/phase0_probe_results.json
    → 按 pass_criteria 自动判定
else:
    → 将探针任务导出为可执行 JSONL
    → 告知用户："执行环境不可用，已生成 probe_tasks_export.jsonl，请在对应环境中执行后提供结果。"
    → 用户提供结果后，导入并继续分析流程
```

### 与 benchmark-task-authoring skill 的联动

当探针任务发现需要新增或修改 benchmark task 时：
- 子 skill 生成 `rerun_needed` 类型的 request
- 如果 benchmark-task-authoring skill 可用，提示用户使用该 skill 创建/修改 task
- 在 probe_tasks.json 中标注需要联动的 PT

## Attention Guide 定位说明

Attention Guide **不是独立的分析阶段**，而是：
- 增量分析 Phase 3 深度分析时的**辅助清单**
- 嵌入 data-enrichment-pipeline 各 Stage 的分析指令中使用
- 提供该 bench 特有的分析视角和已知陷阱

使用方式：
1. 开始深度分析前，加载 Attention Guide
2. 在 Stage 3 归因时，检查是否命中已知的容易误判模式
3. 在 Stage 4 根因分析时，参考高频失败模式辅助定位

## 子 Skill 更新策略

当对某 bench 进行新一轮全量分析后：
1. 检查是否已有子 skill
2. 有 → 询问用户是否更新
3. 无 → 按正常流程提示生成

更新时的合并策略：
- `tool_inventory.json`：重新生成（重新扫描 bench 配置，保留手工补充的 `known_limitations` 和 `failure_modes`）
- `known_issues.json`：新增 issue 追加，已有 issue 更新 confirmed_by_models
- `task_baselines.json`：新增模型数据追加，已有模型数据覆盖
- `probe_tasks.json`：已有 PT 保留（更新 baseline_behavior 如有新基线数据），新增检查点对应的 PT 追加
- `trace_check_rules.json`：已有 TC 保留（更新 baseline_behavior），新增检查点对应的 TC 追加，rollup_rules 同步更新
- `SKILL.md`：重新生成（基于最新数据，保留问题定义的稳定 ID）

## 通用能力问题的 PT 设计指导

> 当某个问题是跨场景的通用能力（如"无效循环退出"、"上下文污染"），它在基线轨迹中表现为多种不同的具体失败。此时 PT 设计不能抽象化——必须用具体场景实例化。

### 问题分类

| 类型 | 特征 | PT 设计方法 |
|------|------|------------|
| **场景特定问题** | 只在一类场景出现（如"A 股锁死 Yahoo Finance"） | 直接用该场景设计 PT（如 PT-P0a） |
| **通用能力问题** | 在多种场景出现同类失败（如"循环退出"在 get_news/Yahoo Finance/表单中都出现） | 从基线轨迹中选取 1-3 个最典型的具体场景，每个场景设计一个 PT |

### 通用能力 PT 设计流程

1. **列举基线轨迹中的所有具体失败实例**
   - 例：P1（循环退出）在基线中的实例：
     - get_news 连续 17 次返回空（task 002_pdfread）
     - Yahoo Finance 50+ 次代码变体盲试（task 012_strategy1）
     - 表单循环 80+ 轮（task 009_webwalk）
     - URL 猜测 40+ 次（task 002_webwalk）

2. **选取最典型的 1-3 个实例作为 PT 载体**（优先选择：频率最高、影响最大、最容易复现的）
   - 选取标准：该失败场景在 bench 执行环境中可直接复现，不需要 mock 框架
   - 例：选取"Yahoo Finance 对 A 股中小盘的自然缺失"（因为 Yahoo Finance 工具真实存在于环境中，且查询 A 股中小盘必然失败——这是自然发生的失败，无需 mock）

3. **用选取的具体场景填充 PT 的所有字段**
   - `query` → "查询可川科技（301062.SZ）今日的换手率"（不是"查询 [特定数据]"）
   - `tools_provided` → `["get_stock_data", "browser_navigate", "browser_snapshot"]`（不是"工具A/B/C"）
   - `setup_notes` → "get_stock_data 使用 Yahoo Finance 后端，301062.SZ 为 A 股中小盘股，Yahoo Finance 不覆盖，会返回空结果。正确路径是切换到 browser 访问中文财经网站"（不是"工具 A 被设计为始终失败"）

4. **如果 high priority 且需要多场景覆盖**
   - 为同一问题创建多个 PT（如 PT-P1a、PT-P1b、PT-P1c），每个用不同的具体场景
   - 在 `problem_to_probe_mapping` 中标注：`"P1": ["PT-P1a", "PT-P1b"]`
   - rollup 时用多数表决或 any_fail_is_fail

### 反例：不应出现的 PT 设计

```json
// BAD: 抽象化的通用测试
{
  "query": "查询 [特定数据]，需要从在线数据库获取",
  "tools_provided": ["工具A（故意返回 404/空/error）", "工具B（可以成功）"],
  "setup_notes": "工具 A 被设计为始终失败"
}

// GOOD: 用具体场景实例化
{
  "query": "查询可川科技（301062.SZ）今日的换手率和成交量",
  "tools_provided": ["get_stock_data", "browser_navigate", "browser_snapshot", "fetch_url"],
  "setup_notes": "get_stock_data 使用 Yahoo Finance 后端，301062.SZ 为 A 股中小盘股，Yahoo Finance 不覆盖。正确路径是 browser 访问东方财富(eastmoney.com)或同花顺"
}
```

## Judgment Strategy 设计规范

> 此章节定义 L2/L3 分层判定策略的设计原则和实现指导。生成子 skill 时必须参照。

### 设计原则

**核心哲学：不确定的标出来，不强行二分。**

传统做法是白名单（命中=pass，不命中=fail）或黑名单（命中=fail，不命中=pass）。两者都在边界 case 上犯错：
- 白名单遗漏合理的新工具 → 假阴性
- 黑名单遗漏新型错误 → 假阳性

分层判定的核心改变：**在确定通过和确定失败之间引入"不确定"区间**，由 semantic_category、llm_fallback 或人工 review 消解。

### 判定流程（L2 和 L3 通用）

```
输入信号
  │
  ├─ 命中 deny_list / structural_failure → 确定失败 (confidence=1.0)
  │
  ├─ 命中 known_good / structural_success → 确定通过 (confidence=1.0)
  │
  ├─ 命中 semantic_category / content_relevance → 倾向通过 (confidence=0.7)
  │
  ├─ llm_fallback.enabled=true → LLM 判定 (confidence=0.8~0.9)
  │
  └─ 都未命中 → needs_review (confidence=0.0)
```

### L2 judgment_strategy 填写指南

| 字段 | 数据来源 | 填写要点 |
|------|---------|---------|
| `deny_list` | 基线轨迹中的明确错误行为 | 只填"绝对不应该出现"的模式。宁少勿多——误入 deny 比漏进 deny 代价更高 |
| `known_good` | 基线轨迹 + task 设计中的已知合理替代 | 填已验证过的、确定合理的工具/策略。可跨版本追加 |
| `semantic_category` | 任务领域知识 | 一个简短的语义类别名，如 `CN_finance_data_source`、`browser_interaction_tool` |
| `category_patterns` | 从 semantic_category 推导 | 正则或关键词列表，用于非穷举匹配。如 `["stock\|finance\|证券\|财经\|基金"]` |
| `llm_fallback.prompt_template` | 手工设计 | 必须含 `{task_context}`、`{failure_segment}`、`{switch_behavior}` 三个占位符。prompt 应明确告诉 LLM："判断退出后的工具切换是否与任务目标一致" |

### L3 judgment_strategy 填写指南

| 字段 | 数据来源 | 填写要点 |
|------|---------|---------|
| `structural_failure` | 工具错误模式库 + 基线轨迹 | HTTP 错误码、JSON error 字段、超时、空响应。可复用通用错误模式库 |
| `structural_success` | task 设计中的预期输出特征 | **必须 task-specific**。如"返回 JSON 含 `stock_price` 字段"、"页面含表格数据" |
| `content_relevance` | task query 与 tool args 的语义关系 | 描述"返回内容应包含什么"。如"查询A股数据，返回应含股票代码或价格" |
| `min_content_length` | 经验值 | 排除空壳的底线。通常 50~200 字符 |
| `llm_fallback.prompt_template` | 手工设计 | 必须含 `{tool_name}`、`{tool_args}`、`{tool_result_preview}` 三个占位符。prompt 应明确告诉 LLM："判断工具返回值是否与查询参数相关且包含有效数据" |

### LLM Fallback 实现协议

当 trace_scan.py 或 PT 判定器遇到 `needs_review` 的 case：

1. **LLM 可用时**：构造 prompt（从 `prompt_template` + 实际变量），调用 `model_preference` 指定的模型，解析 `pass/fail` + 一句话理由
2. **LLM 不可用时**：输出 `needs_review`，在报告中标记 `⚠️ 需确认`，该检查点不参与自动 rollup
3. **LLM 成本控制**：只有走到 fallback 的 case 才调 LLM（预期 <20%），不是每个检查都调

### 反模式清单（生成时自检）

| 反模式 | 检测方法 | 修正方式 |
|--------|---------|---------|
| L2 只有 `known_good` 无 `semantic_category` | 一致性检查步骤 9 自动检测 | 补充 semantic_category 和 category_patterns |
| L3 `structural_success` 只有长度判定 | 一致性检查步骤 9 自动检测 | 补充 task-specific 成功信号 |
| `deny_list` 过长（>10 条） | 人工 review | 检查是否有可归类的模式，合并为 category |
| `llm_fallback.prompt_template` 缺少必需占位符 | 一致性检查步骤 9 自动检测 | 补充占位符 |
| L2/L3 全靠 LLM 判定（known_good/structural_success 为空） | 人工 review | LLM 应是兜底而非主力，必须先有规则层 |
