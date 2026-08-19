---
name: bench-analysis-guided
description: >-
  This skill should be used when the user asks to "analyze benchmark failures",
  "diagnose evaluation errors", "review test results", "trace execution mismatch",
  "check why a task failed", "compare model performance on benchmark", "audit scoring results",
  "了解一个benchmark", "分析一个bench", "了解这个bench", "了解下这个评测",
  "分析评测失败", "诊断benchmark错误", "审查评分结果", "归因分析", "评测结果复盘",
  or mentions error types like `instance_state_mismatch`, `force_terminated`, `missing_tool_call`,
  `empty_turn`, `state_drift`. When understanding a new benchmark, generates a detailed
  evaluation framework diagram; use svg-craft when it is installed, otherwise use Mermaid.
  Supports multi-agent collaboration mode for large-scale analysis
  (multi-model comparison, 50+ tasks). BFCL is a common example, not a limitation.
  Make sure to use this skill whenever benchmark failure analysis or benchmark understanding
  is mentioned, even if the user doesn't explicitly name the skill.
---

# Bench Analysis Guided Skill

## Purpose

Diagnose benchmark failures by tracing score outputs, execution traces, and prompt definitions.
Determine whether mismatches stem from **model behavior** or **task/benchmark design issues**.
The workflow applies to any benchmark with score/result/prompt triples — BFCL is one example.

> **语言偏好**：分析结论和对外输出使用中文呈现，内部审阅过程可灵活使用任何语言辅助思考。

## ⚠️ Proactive File Persistence Policy（主动持久化策略）

**本 skill 在各阶段会主动生成持久化文件，无需用户额外指示。** 这是 skill 的核心设计原则，不是可选行为。

**执行者必须遵守以下规则**：

1. **即时写入**：每完成一个 stage/task，**立即**将产出写入磁盘，不得攒批或等到全部完成后再写
2. **人机双写**：每个分析结论同时写入两份——`reports/` 下的人可读 Markdown + `analysis_cache/` 下的机读 JSON
3. **追加模式**：归因日志（`reports/{bench}_{model}_归因日志.md`）使用追加写入，支持断点续传
4. **不可跳过**：即使分析中途被中断，已完成的部分必须已经持久化到磁盘上——用户打开文件就能看到进度
5. **完整路径**：所有持久化文件的路径和写入时机在下方各 Step 中明确标注，执行时严格遵循

**各阶段持久化产出总览**：

| 阶段 | 人读文件（`reports/`） | 机读文件（`analysis_cache/`） | 统计文件（`stats/`） |
|------|----------------------|----------------------------|---------------------|
| Step 0 | `{bench}_详解.md` + `EvalFramework.svg/.png` + `ScoringDecisionTree.svg/.png` + `GT采样验证.md` | `bench_meta/{bench}_profile_semantic.json` + `bench_meta/{bench}_gt_audit.json` | — |
| Step 1 | `{bench}_{model}_统计概览.md` | — | HTML/PNG 图表 + `bench_profile.json` |
| Step 2-5（逐 task） | `{bench}_{model}_归因日志.md`（追加写入） | `runs/{run_id}/` 下 4 个过程 JSON + `index.json` 更新 | — |
| Step 6 | 最终分析报告 `.md` | `runs/{run_id}/final_record.jsonl` + bench_meta 更新 | — |
| Step 7 | `{bench}_能力映射报告.md`（由 `模型能力体系映射` skill 生成） | `capability_mapping_handoff.json` | — |
| Step 8 | — | — | → `experience_archive/{bench}/` |
| 子 Skill | — | — | → `~/.claude/skills/{bench}-analysis/` |

> **验收标准**：分析流程在任意节点中断后，用户能通过 `reports/` 目录下的文件了解已完成的全部分析结论，能通过 `analysis_cache/index.json` 确认精确进度。如果中断后这些文件不存在或不完整，则说明执行者违反了持久化策略。

## Skill Loading Guide（首次加载引导）

当 skill 被触发时，首先向用户展示以下功能概览，帮助用户了解可用能力：

---

**bench-analysis-skill 已加载。** 这是一个 benchmark 失败归因分析工具。

| 能力 | 说明 | 产出物 |
|------|------|--------|
| **Benchmark 认知**（Step 0） | 了解 benchmark 的设计、评估逻辑、核心挑战、GT 质量 | 分层讲解文档 + 评估框架 SVG + 评分决策树 SVG + 语义 Profile JSON + GT 采样报告 |
| **宏观统计**（Step 1） | 9 类通用指标 + bench 特有指标的可视化分析 | 交互式 HTML 图表 + 统计概览 |
| **微观归因**（Step 2-6） | 逐 task 追踪模型轨迹，判断失败归因（模型/benchmark/争议） | 分析报告 + 归因日志 |
| **能力映射**（Step 7） | 将失败模式映射到能力指标体系 | 能力映射报告 |
| **经验归档**（Step 8） | 将完整分析的精华沉淀为跨 bench 可对比的经验档案 | 经验档案 JSON + 摘要报告 |
| **知识沉淀**（子 Skill） | 将分析知识沉淀为可复用的 per-bench 子 skill | 探针任务 + 轨迹扫描规则 |

**子 Skill 的作用**：全量分析完成后，可将分析中发现的系统性问题、基线结论、已知 benchmark 设计缺陷沉淀为一个 per-bench 子 skill（安装到 `~/.claude/skills/{bench}-analysis/`）。子 skill 的核心价值是**让后续新模型的分析不再从零开始**——它提供两种增量分析模式：
- **模式 A（Pre-bench 探针验证）**：新模型还没跑 bench 前，用子 skill 中的探针任务快速验证核心问题是否已修复，避免浪费算力
- **模式 B（Post-bench 轨迹扫描）**：新模型跑完 bench 后，用子 skill 中的轨迹检查规则做模式匹配，秒级判定已知问题的修复状态，只对不确定项做深度分析（分析量降至 ≤30%）

**推荐起点**：如果是首次分析某个 benchmark，强烈建议从 **Step 0（Benchmark 认知）** 开始。Step 0 建立的对 benchmark 设计意图和 GT 生成逻辑的理解，是后续归因准确性的关键前提。

---

## Stage Transition Policy（阶段过渡策略）

各阶段之间的过渡行为遵循以下统一规则：

| 过渡点 | 行为 | 原因 |
|--------|------|------|
| Skill 加载 → Step 0/1/2 | **🔵 询问用户** | 用户可能有不同起点 |
| Step 0 完成 → Step 1 | **🔵 询问用户** | 用户可能只想了解 bench，不做分析 |
| Step 1 完成 → Step 1.5/2 | **🔵 询问用户** | 展示统计发现，让用户决定是否进入微观分析 + 确认分析范围 |
| Step 1.5 完成 → Step 2 | **🟢 自动继续** | 用户已在 1.5 确认了配置，无需再问 |
| Step 2-5 逐 task 循环 | **🟢 自动继续** | task 之间自动流转，不逐个询问 |
| Step 2-5 全部完成 → Step 6 | **🟢 自动继续** | 汇总是分析的自然延续 |
| Step 6 完成 → Step 7 | **🔵 询问用户** | 能力映射是可选的下游动作 |
| Step 7 完成 → Step 8 | **🔵 询问用户** | 经验归档需要用户主动触发 |
| Step 8 完成 → 子 Skill | **🔵 询问用户** | 子 skill 生成是可选的沉淀动作 |

**图例**：🔵 = 展示阶段产出摘要 + 给出选项让用户决定下一步；🟢 = 自动进入下一阶段

**🔵 节点的展示规范**：每个询问节点应包含：
1. 当前阶段的关键产出摘要（2-3 行）
2. 可选的下一步动作（2-4 个选项）
3. 推荐选项（标注推荐理由）

---

## Core Workflow

### Step 0: Benchmark Understanding & Visualization（Bench 认知与可视化）

**触发条件**：当用户要求"了解一个 benchmark"、"分析一个新 bench"，或首次接触某个 benchmark 时，在进入失败分析之前先执行此步骤。

**目的**：建立对 benchmark 的全局认知，生成评估框架可视化，并产出机读语义 Profile 供下游步骤直接消费。

**Step 0 产出物总览**：

| 子步骤 | 产出物 | 类型 | 路径 |
|--------|--------|------|------|
| 0a | 信息收集笔记 | 过程（不持久化） | — |
| 0b | `{bench}_详解.md`（两层结构） | 人读 | `reports/` |
| 0c | `{bench}_EvalFramework.svg` | 人读 | `reports/` |
| 0d | `{bench}_EvalFramework.png` | 人读 | `reports/` |
| 0e | `{bench}_ScoringDecisionTree.svg/.png` | 人读 | `reports/` |
| 0f | `{bench}_profile_semantic.json` | 机读 | `analysis_cache/bench_meta/` |
| 0g | `{bench}_gt_audit.json` + `{bench}_GT采样验证.md` | 机读+人读 | `analysis_cache/bench_meta/` + `reports/` |
| 0h | Exemplar Tasks（嵌入详解文档） | 人读 | `reports/{bench}_详解.md` 内 |

#### 0a. 信息收集

通过以下渠道了解 benchmark：
1. **GitHub 仓库**：README、代码结构、数据格式、评估脚本
2. **论文 / OpenReview**：设计动机、评估方法、核心发现
3. **本地数据文件**：实际的 benchmark 数据样本、模型结果文件
4. 重点关注以下维度：
   - **Task 结构**：单轮/多轮、任务类型分布、输入输出格式
   - **评估逻辑**：推理阶段（inference）和评分阶段（scoring）的具体实现
   - **评估指标**：有哪些维度的指标、计算方式
   - **Ground-truth 格式**：标准答案的结构和匹配规则
   - **关键设计选择**：如何处理多解、误差传播、部分分数等
   - **核心挑战维度**：该 benchmark 声称测量哪些能力？设计者有意设置了哪些挑战？
   - **GT 生成方式**：人工标注 / 规则生成 / 模型生成+人工审核 / 混合方式

#### 0b. 生成讲解文档（两层结构）

将收集到的信息整理为**两层结构**的 Markdown 讲解文档，保存到 `{project_dir}/reports/{bench_name}_详解.md`。

**第一层：快速认知卡片**（30 秒内建立基本认知）

```markdown
# {bench_name} 快速认知卡片

| 维度 | 信息 |
|------|------|
| 全名 | {benchmark 全名} |
| 发布方 | {机构/团队} |
| 发布时间 | {年月} |
| 测试目标 | {一句话：测什么能力} |
| 数据规模 | {N sessions / M tasks / K tools} |
| 任务类型 | {单轮/多轮/混合} |
| 评分方式 | {精确匹配/模糊匹配/LLM-as-Judge/混合} |
| GT 来源 | {人工标注/规则生成/模型生成+审核} |
| 核心挑战 | {3-5 个关键词，如：隐式意图、多步推理、工具选择} |
| 论文链接 | {URL} |
| 代码链接 | {URL} |
```

**Benchmark 定位对比**（帮助理解此 bench 在评测生态中的位置）：

```markdown
## 同类 Benchmark 对比

| 维度 | {bench_name} | {comparable_bench_1} | {comparable_bench_2} |
|------|-------------|---------------------|---------------------|
| 评估焦点 | ... | ... | ... |
| 任务粒度 | ... | ... | ... |
| GT 来源 | ... | ... | ... |
| 独特价值 | ... | ... | ... |
```

> 对比 bench 选择原则：选 2-3 个同领域或同能力维度的 benchmark，如果是工具调用类则选 BFCL/ToolBench 等，如果是推理类则选 GSM8K/MATH 等。目的是帮助读者快速理解"这个 bench 跟我已知的 XX bench 有什么不同"。

**第二层：深度解析**（完整的 benchmark 设计理解）

包含以下章节：
1. **设计动机与背景**：为什么需要这个 benchmark？解决了什么评测空白？
2. **Task 结构详解**：session/turn 层级、输入输出格式、依赖关系（如 DAG）
3. **评估流程全景**：从推理到评分的完整流水线，各阶段做什么
4. **评分规则深度**：匹配规则、归一化、部分分数、边界情况处理
5. **核心挑战维度**：benchmark 声明的 N 个挑战维度，每个含一段话解释 + 对应 task 举例
6. **GT 生成逻辑**：GT 如何产生、质量控制方式、已知局限
7. **关键设计选择与权衡**：设计者做了哪些有争议的取舍、理由是什么
8. **Exemplar Tasks（样例展示）**（见 0h）
9. **引用与资源**：论文、代码仓库、相关 benchmark 链接

#### 0c. 生成评估框架图（优先调用 svg-craft skill）

基于对 benchmark 的理解生成评估框架详细图，将抽象的 Agent 评估概念映射到该 benchmark 的具体实现。若已安装 `svg-craft`，调用它生成 SVG；否则生成 Mermaid 图并继续分析，不得因缺少外部 skill 中断流程。

**SVG 必须覆盖的 8 个框架组件**（映射自 "Components of Evaluations for Agents"）：

| 抽象概念 | 需要映射为 benchmark 的具体实现 |
|---------|---------------------------|
| **Evaluation Harness** | 评估入口脚本和运行器（如 eval_runner.py） |
| **Evaluation Suite** | 数据集规模和结构（如 N sessions × M turns = K tasks） |
| **Task** | 单个任务的完整结构：输入组成、session 轮次结构、任务类型分布 |
| **Agent Harness** | 推理引擎的核心循环：上下文构建→模型调用→解析→匹配→反馈→剪枝 |
| **Graders** | 评分器的具体实现：Schema 校验、值匹配规则、图匹配算法 |
| **Trials / Trajectory** | 单次完整运行的结构：inference_log 中的逐步执行记录 |
| **Outcome** | 工具执行结果：返回值注入机制和环境状态 |
| **Grader Evaluate** | 评分流程：推理阶段（工具名匹配）→ 评分阶段（参数校验）→ 最终判定 |

**SVG 设计规范**：

```
视觉风格:
- **默认使用浅色底色**（推荐 #f5f1ea 浅奶油 / #f8f9fb 浅灰蓝 / #ffffff 纯白）
- 禁止使用深色/暗色背景，确保文字在浅底上有足够对比度
- 文字颜色使用深色系（#1a237e 深蓝 / #263238 深灰 / #37474f 等）
- 卡片内部可用深色背景（如 #1a237e / #00695c），卡片内文字用白色
- viewBox: 约 1580×1780（详细版）
- 字体: PingFang SC + Helvetica Neue + Courier New
- 卡片式布局，带投影 (feDropShadow)
- 使用颜色编码区分不同组件类型

布局结构:
┌────────────────────────────────────────────────────┐
│ Title                                              │
├──────────────────────────────────┬─────────────────┤
│ Evaluation Harness (外框)        │ Agent Harness   │
│  ┌────────────────────────────┐  │ (推理循环)       │
│  │ Evaluation Suite           │  │                 │
│  │  ┌──────────────────────┐  │  │ GT 回放机制     │
│  │  │ Task (展开的详细卡片)  │  │  │ 模型适配       │
│  │  │ - Session 轮次结构    │  │  │                 │
│  │  │ - Inputs 组成         │  │  ├─────────────────┤
│  │  │ - Graders 面板        │  │  │ 关键概念说明    │
│  │  │ - Tracked Metrics     │  │  │ - Task/Trial    │
│  │  └──────────────────────┘  │  │ - Graders       │
│  │ [Task] [Task] ... 缩略     │  │ - 关键差异      │
│  └────────────────────────────┘  │                 │
│  Trials (轨迹详情)               │                 │
├──────────────────────────────────┴─────────────────┤
│ Outcome → Grader Evaluate → 最终判定               │
├────────────────────────────────────────────────────┤
│ 评估指标输出 + 特殊机制 + 图例 + 核心信息          │
└────────────────────────────────────────────────────┘

必须包含的细节:
1. Session 轮次结构（颜色编码区分独立轮/GT回放轮/当前评测轮/待评测轮）
2. DAG 示例（展示 dependency_list 构建的有向无环图和合法拓扑排序）
3. Grader 面板（至少展示 Schema 校验项清单、值匹配级联规则）
4. 推理循环步骤（带循环箭头的 N 步流程）
5. Trial 轨迹示例（含 step 的 inference_input/output/answer 和 ✓/✗）
6. 最终判定规则（Turn 二元判定 → Session 全对才通过）
7. 评估维度输出卡片
8. 图例说明
```

**输出**: 保存为 `{project_dir}/reports/{bench_name}_EvalFramework.svg`

#### 0d. 生成 PNG 版本并预览确认

SVG 生成后，**必须同时生成 PNG 版本**以便在不支持 SVG 的场景中使用（文档嵌入、IM 分享、PPT 引用等）：

```python
import cairosvg
cairosvg.svg2png(
    url='{svg_path}',
    write_to='{svg_path}'.replace('.svg', '.png'),
    output_width=original_width * 2,  # 2x 分辨率确保清晰
    output_height=original_height * 2
)
```

PNG 保存为与 SVG 同路径同名的 `.png` 文件（如 `{bench_name}_EvalFramework.png`）。

如果 cairosvg 未安装，先执行 `pip install cairosvg`。

最后使用 Playwright 或直接打开 PNG 进行预览确认，确认渲染效果后展示给用户。

#### 0e. 评分决策树可视化（Scoring Decision Tree SVG）

**目的**：将评分逻辑从代码/文字描述转化为可视化流程图，让人类一眼理解"什么情况下 pass / fail / 部分通过"。

优先调用 `svg-craft` 生成评分决策树 SVG；若未安装，则生成 Mermaid 决策树。决策树需覆盖：

1. **入口条件**：评分器接收什么输入（模型输出 vs GT）
2. **判定分支**：每个判定节点是一个具体的评分规则（如 Schema 校验 → 值匹配 → 格式检查）
3. **边界情况**：等价值处理（"205 bytes" vs "205.00 bytes"）、大小写、空白字符、数组顺序等
4. **最终判定**：各分支如何汇聚为 pass/fail/partial
5. **已知陷阱**：标注评分逻辑中已知的过严/过松判定点

**SVG 设计规范**：
- 使用标准流程图符号：菱形=判断、矩形=处理、椭圆=开始/结束
- 颜色编码：绿色=pass 路径、红色=fail 路径、黄色=边界/争议区域
- viewBox 宽度 ≤1200px（比 EvalFramework SVG 简洁）
- 每个判定节点标注对应的评分脚本函数名/行号（可追溯）

**输出**：
- SVG: `{project_dir}/reports/{bench_name}_ScoringDecisionTree.svg`
- PNG: `{project_dir}/reports/{bench_name}_ScoringDecisionTree.png`（同 0d 的 cairosvg 流程）

#### 0f. Benchmark 语义 Profile（bench_profile_semantic.json）

**目的**：将 Step 0 的认知成果结构化为机读 JSON，供下游步骤直接消费，避免每次重新解析自由文本。

**消费方**：
- Step 5a（逐 task 归因前的上下文加载）：直接读取 `core_challenge_dimensions` 和 `gt_generation`
- Step 5b-gate Gate 3（归因前交叉检查）：读取 `core_challenge_dimensions` 判断 GT 是否在测试声明的挑战
- 多 Agent 模式 prompt 模板：嵌入 `core_challenge_dimensions` 和 `scoring_characteristics` 作为反偏差校准依据
- 子 Skill 生成：读取 `design_choices` 和 `known_limitations` 填充子 skill 的 Attention Guide

**输出路径**：`{project_dir}/analysis_cache/bench_meta/{bench_name}_profile_semantic.json`

**Schema**：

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

**写入时机**：0a 信息收集 + 0b 文档生成完成后，在生成 SVG 之前或同时写入。后续步骤发现新信息时可增量更新。

#### 0g. GT 质量审计（GT Quality Audit）

**目的**：在全量分析之前，通过小样本采样发现 GT 的系统性质量问题，避免在 Step 2-5 中反复为相同的 GT 缺陷做归因。

**执行流程**：

1. **采样策略**：从 benchmark 数据中采样 5-10 条 GT 记录，覆盖不同任务类型和复杂度：
   - 至少 2 条简单任务（预期模型大概率通过）
   - 至少 2 条复杂任务（预期模型可能失败）
   - 至少 1 条边界任务（如多解、格式争议等）
2. **逐条审计**：对每条 GT 检查：
   - **事实正确性**：GT 引用的工具/参数/API 是否真实存在？
   - **格式一致性**：GT 的格式与评分规则的期望是否一致？
   - **完备性**：GT 是否覆盖了所有合理的正确答案（多解情况）？
   - **时效性**：GT 依赖的外部数据是否过期？
3. **问题分类**：发现的问题按严重程度分类：
   - **Critical**：GT 事实错误，必然导致正确模型被判错
   - **Major**：GT 过窄，合理答案被排除
   - **Minor**：GT 格式不规范，可能在边界情况引发误判
4. **系统性问题识别**：如果采样中 ≥2 条出现同类问题，标记为**系统性问题**，在后续分析中全局关注

**输出**：
- **机读文件**：`{project_dir}/analysis_cache/bench_meta/{bench_name}_gt_audit.json`
- **人读文件**：`{project_dir}/reports/{bench_name}_GT采样验证.md`

**gt_audit.json Schema**：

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
  "recommendation": "string — 对后续分析的建议（如：建议在归因时特别注意格式匹配类失败）"
}
```

**与后续步骤的衔接**：
- 发现的系统性问题自动写入 `bench_meta/{bench}_known_issues.json`（issue_id 使用 `KI-GT-{N}` 前缀）
- Step 5b-gate 在判定 `benchmark_design` 归因时，参考 GT 审计发现作为证据
- 如果 `overall_gt_quality=low`，在 `execution_log.md` 中记录警告，建议用户在解读分析结果时考虑 GT 质量因素

#### 0h. Exemplar Tasks（样例展示）

**目的**：选取 3 个代表性任务完整展示，帮助读者快速建立对"一个 task 长什么样"的具象认知。

**选取原则**：
1. **典型任务**（Typical）：选最常见任务类型中的一个中等复杂度样例
2. **挑战任务**（Challenging）：选体现 benchmark 核心挑战维度的一个高难度样例
3. **边界任务**（Boundary）：选最容易引发归因争议的一个样例（如多解、格式模糊）

**每个样例展示内容**：
- **Task 输入**：用户请求（prompt）、可用工具列表（摘要）、初始状态
- **期望行为**：GT 期望的执行路径（步骤列表）
- **评分要点**：该 task 的评分规则中最关键的判定点
- **为何选为样例**：一句话说明选择理由

**嵌入位置**：作为 `{bench}_详解.md` 深度解析层的第 8 章节。

> **注意**：Step 0 是可选步骤，仅在首次接触新 benchmark 或用户明确要求了解 benchmark 时执行。已有认知的 benchmark 可直接从 Step 1 或 Step 2 开始。

---

### Step 1: Macro Statistical Overview（宏观统计概览）

在进入逐 task 的微观失败归因（Step 2-6）之前，先对全量结果数据进行统计分析，建立宏观视图。统计概览帮助理解模型能力的整体分布和 benchmark 特征，为后续微观分析提供导航上下文。

> **反偏差原则（Anti-Bias Principle）**
>
> 宏观统计的作用是**提供导航上下文**，而非**过滤分析范围**。
> 在后续 Step 2-6 的微观归因中：
> - **必须覆盖全部失败 task**，不能只分析统计上"有趣"或"高价值"的子集
> - 宏观发现（如"Turn 3 准确率骤降"）可以指导**分析顺序**（先看 Turn 3），但不能限制**分析范围**（跳过其他 Turn 的失败）
> - 选择性聚焦会导致**确认偏差**（只看到预期的模式）和**级联放大**（初始筛选的偏差在归因中被放大）
> - 正确用法：统计概览 → 了解全貌 → 带着全貌的理解去逐一分析每个失败

#### 通用指标（适用于任何有推理轨迹的 Benchmark）

| 指标类别 | 关键问题 | 数据来源 | 展示形式 |
|---------|---------|---------|---------|
| A1 延迟统计 | 想得久是否答得对？ | `latency[]` | boxplot (correct vs error) |
| A2 Token 效率 | 上下文膨胀有多快？ | `input/output_token_count[]` | 逐步折线图 |
| A3 思考量 vs 准确率 | 最优思考长度区间？ | `reasoning_content` 长度 | 分箱柱状图 + 样本量线 |
| A4 Session 错误分布 | 模型能撑几轮？ | per-session labels | 彩色柱状图 |
| A5 失败轨迹长度 | 秒败还是惜败？ | error turn `num_steps` | 散点/柱状图 |
| A6 跨模型配对 | 能力互补还是共同弱点？ | 两模型 same-task 结果 | 2×2 heatmap |
| A7 工具使用分布 | 哪些工具最常用？ | `tool_calls[].function.name` | 水平柱状图 (Top 20) |
| A8 并行调用分布 | 并行能力如何？ | `tool_calls_per_step` | 分桶柱状图 + 并行比例 |
| A9 Token 总量分布 | Token 消耗全景？ | `total_input/output_tokens` | boxplot (Input/Output × Correct/Error) |

#### 通用指标覆盖度报告（Metric Coverage Report）

Step 1 完成后，**必须**输出一份 A1-A9 通用指标覆盖度清单，确保每个指标要么有结果要么有原因。清单格式：

| 指标 | 状态 | 说明 |
|------|------|------|
| A1   | ✅ 已生成 / ❌ 未生成 / ⚠️ 等效替代 | （状态说明） |
| ...  | ... | ... |

**状态分类**（每个指标必须落入以下之一）：

| 状态 | 含义 | 要求 |
|------|------|------|
| ✅ **已生成** | 指标已计算并可视化 | 标注在哪个报告的哪个图表中 |
| ❌ **数据缺失** | 所需数据字段在 JSONL 中不存在 | 列出缺失的具体字段名，说明该 bench 为何未记录此数据 |
| ⚠️ **等效替代** | 指标的语义已被其他分析覆盖，形式不同 | 说明被哪个分析替代，以及为何等效（如单轮 bench 的 session 分析退化为 task 分析） |
| ⚠️ **数据无意义** | 所需数据存在但分布极端，不具分析价值 | 给出数据分布的量化描述（如"411 task 中仅 1 个有并行调用"），说明为何判定为无意义 |
| ⚠️ **可生成但跳过** | 数据可用，但因优先级/成本原因暂未生成 | 说明跳过原因，标注为待办项（后续可补充） |

**原则**：宁可标注"数据缺失"也不能静默跳过。用户看到覆盖度清单后应能明确知道：哪些指标产出了可视化、哪些指标因为什么原因没有产出、是否有遗漏的可生成指标。

#### Bench 特有指标发现方法论

**4 步发现法**：论文指标章节 → JSONL 非通用字段扫描 → 独特评估机制分析 → 字段-标签交叉验证

**启发式问题清单**（逐一回答以发现 bench 特有指标）：
1. 该 bench 是否有多条合法解题路径？→ **最优率**
2. 该 bench 的任务是否可部分完成？→ **进度率**
3. 是否区分任务子类型？→ **按类型拆分准确率**
4. 是否有轮次/位置维度？→ **按位置拆分，观察衰减**
5. 模型是否有独特输出行为？→ **行为分析指标**

> 完整方法论（获取→计算→展示→分析逻辑）、ECharts 模板和数据结构参考：**`references/metrics-methodology.md`**

#### 元工具脚本

`scripts/generate_bench_stats.py` 提供通用指标的一键计算和可视化生成，支持 HTML（交互式）和 PNG（静态图片）双输出模式：

```bash
# 单模型分析（默认 HTML 输出）
python3 scripts/generate_bench_stats.py -f result.jsonl -n ModelA

# 双模型对比
python3 scripts/generate_bench_stats.py -f m1.jsonl m2.jsonl -n ModelA ModelB

# 输出 PNG（需要 Node.js + echarts + canvas）
python3 scripts/generate_bench_stats.py -f result.jsonl -n ModelA --format png

# 同时输出 HTML 和 PNG
python3 scripts/generate_bench_stats.py -f result.jsonl -n ModelA --format both

# 自定义字段映射
python3 scripts/generate_bench_stats.py -f result.jsonl -n Model --mapping mapping.json
```

**输出模式**：
- `--format html`（默认）：生成交互式 ECharts HTML，支持悬浮提示和缩放
- `--format png`：通过 Node.js SSR（`render_charts.js`）渲染静态 PNG，适合文档/分享
- `--format both`：同时生成 HTML 和 PNG

**PNG 模式依赖**：`npm install echarts canvas`（node-canvas 需要系统级 cairo/pango 库）

**架构**：Python 端将 ECharts option 导出为 JSON → `scripts/render_charts.js` 读取 JSON 并通过 echarts + node-canvas 渲染 PNG，无需浏览器。

通过 `field_mapping` dict 适配不同 bench 的 JSONL 格式，支持单模型和多模型对比。

**映射持久化**：脚本运行后自动在 `{output_dir}/` 下生成 `bench_profile.json`（记录映射和已分析模型）和 `run_analysis.py`（预填好映射的 runner 脚本），后续同 bench 新模型只需：
```bash
cd stats/
python3 run_analysis.py ../data/new_model.jsonl
```

**映射优先级链**：`--mapping` CLI 显式指定 → `bench_profile.json` 自动加载 → 默认映射（WildToolBench）

#### 映射探测流程（Agent 侧）

首次分析非默认 benchmark 时，脚本本身不做自动探测。**由使用此 skill 的 AI agent** 按以下步骤生成映射：

1. **读取样本**：读取结果 JSONL 的前 3 条记录
2. **判断结构类型**：
   - 有字段值为 `list[dict]`（每个 dict 含 label/score 字段） → `structure_type: "nested"`
   - 无此类数组，评分在顶层 → `structure_type: "flat"`
3. **字段映射**：逐一匹配以下字段（找不到的标 `null`）：

   | 映射 key | 含义 | 探测线索 |
   |---------|------|---------|
   | `session_id` | 唯一 ID | 名含 "id"/"task" 的 str/int 字段 |
   | `results_array` | 结果数组 | 值为 list[dict] 的字段（仅 nested） |
   | `label_field` | 标签字段 | 值为 binary/enum 的字段 |
   | `correct_value` | 正确值 | "correct"/"pass"/true/1 |
   | `score_field` | 评分字段 | 值为 float 0-1 的字段（仅 flat） |
   | `correct_threshold` | 及格线 | 0.5 或根据 bench 论文确定 |
   | `latency_field` | 延迟 | 名含 "latency"/"time" |
   | `input/output_tokens_field` | Token | 名含 "token" |
   | `inference_log_field` | 推理日志 | 值为 dict 且子 key 有 step 模式 |
   | `trajectory_field` | 轨迹 | 值为 list[dict] 且含 tool_name |

4. **写入 bench_profile.json** 到 `{output_dir}/`（格式见脚本中 `update_bench_profile()` 的 schema）
5. **对 flat 结构**：如果 JSONL 无法直接被脚本解析（缺少关键字段），生成 `normalize_{bench}.py` 预处理脚本

之后运行脚本时，映射会自动从 `bench_profile.json` 读取，无需 `--mapping`。

#### Step 1 产出物持久化

Step 1 完成后，除了 HTML/PNG 统计图表外，还需将**关键统计发现**写入人可读的 Markdown 文件：

- **文件路径**：`reports/{bench}_{model}_统计概览.md`（双模型：`{bench}_{model_a}_vs_{model_b}_统计概览.md`）
- **内容要求**：
  1. A1-A9 通用指标覆盖度表（✅ 已生成 / ❌ 数据缺失 / ⚠️ 等效替代）
  2. 每个已生成指标的关键发现（1-2 句话，如"Turn 3 准确率骤降至 40%"、"延迟与正确率无显著相关"）
  3. Bench 特有指标发现（如有）
  4. 对后续微观分析的导航建议（如"建议优先分析 Turn 3 的 15 个失败 task"）
- **写入时机**：Step 1 完成时一次性写入

---

> **从宏观到微观**：Step 1 提供了模型能力的统计全貌。接下来的 Step 2-6 将逐 task 深入分析每一个失败案例，
> 判断失败源于模型行为还是 benchmark 设计问题。宏观统计中的发现可以帮助理解微观分析中观察到的模式，
> 但微观分析的覆盖范围不受宏观结论的约束。

### Step 1.5: 多 Agent 配置决策

在进入 Step 2（微观逐 task 分析）之前，评估分析规模并决定是否启用多 Agent 协作模式。

#### 1.5a. 计算分析规模

```python
total_fail_tasks = ...      # 失败 task 总数（至少一个模型失败的 turn 数）
total_fail_runs = ...       # 失败 run 总数（含多模型的失败 turn 总和）
n_models = ...              # 模型数量
sampling_strategy = ...     # "full" | "stratified_sampling"
actual_analysis_tasks = ... # 实际需分析的 task 数（抽样后）
```

#### 1.5b. 模式推荐

根据分析规模，加载 `references/multi-agent-mode.md` 的配置原则，给出推荐配置：

| 条件 | 推荐模式 | 说明 |
|------|---------|------|
| `actual_analysis_tasks ≤ 10` 且 `total_fail_runs ≤ 40` | **单 Agent** | 直接进入 Step 2 |
| `actual_analysis_tasks > 10` 或 `total_fail_runs > 40` | **多 Agent**（推荐） | 按 1.5c 计算推荐配置 |

#### 1.5c. 多 Agent 推荐配置

当分析规模较大时，按以下原则计算推荐配置（参考 `references/multi-agent-mode.md`）：

1. **每个分析 subagent 推荐处理 ≤5 tasks / ≤20 runs** — 防止上下文溢出导致质量下降
   - 推荐计算：`n_analysis_agents = ceil(actual_analysis_tasks / 5)`
   - 示例：60 个待分析 task → 推荐 12 个分析 agent

2. **所有分析 agent 使用相同的 prompt 模板** — 保证归因标准一致性
   - 参考 `references/multi-agent-mode.md` 中的 prompt 一致性要求

3. **分析 agent 和验证 agent 分离** — 减少自我确认偏差
   - 推荐验证 agent 数量：`max(2, ceil(n_analysis_agents * 0.15))`
   - 一致率 ≥85% 为通过标准

4. **分批启动** — 降低并发过多导致上下文中断的风险
   - 推荐每批最多 8 个 agent

5. **创建 execution_log.md** — 记录配置决策和进度

#### 1.5d. 向用户确认配置

计算完成后，**必须向用户展示推荐配置方案并获得确认**后才可继续。用户可以：
- **接受推荐**：按推荐配置启动
- **调整配置**：自定义 agent 数量、每 agent 任务数、分批策略等
- **选择单 Agent**：即使规模超出推荐阈值，用户也可选择单 Agent 模式

确认模板：
> "本次分析涉及 {X} 个 task，{Z} 个模型。
> 推荐配置：{N} 个分析 agent（每个 ≤5 tasks）+ {M} 个验证 agent，分 {K} 批启动。
> 预估 agent 总调用约 {N+M+1} 次，token 消耗较高。
> 是否按此配置启动？您也可以调整 agent 数量或选择单 Agent 模式。"

用户确认后，按 `references/multi-agent-mode.md` 的 7 阶段流水线执行。

---

### Step 2: Examine the Failure Record

Open the scoring JSON listing test IDs, `error_type`, and mismatch `details`.
Identify the failing test ID and inspect `error_type` / `error_message`.
Key error signals: `instance_state_mismatch`, `missing_tool_call`, `state_drift`, `force_terminated`, `empty_turn`.
Record which fields diverge for later comparison with the execution trace.

### Step 3: Open the Result Trace

Find the result JSON sharing the same test ID. Inspect tool calls and `inference_log`.
Focus on what the model **actually executed** and in what order.
Reconstruct the model's final state from tool outputs; compare to fields flagged in Step 2.

### Step 4: Inspect the Task Definition

Open the prompt catalog supplying the original conversation, tool path list, and initial service state.
Derive the expected state transitions from user requests to judge whether the model satisfied the goal.

### Step 5: Reconcile State vs. Expectation

#### Step 5a: Load Benchmark Context（逐 task 归因的硬性前置条件）

⚠️ **必须在开始任何逐 task 微观归因之前完成此步骤。** 未完成 5a 不得进入 5b。

**必读材料**（按优先级排列）：
1. **Benchmark 语义 Profile**（最高优先级，机读）：`analysis_cache/bench_meta/{bench}_profile_semantic.json`。如果 Step 0f 已生成此文件，**直接从中读取** `core_challenge_dimensions`、`gt_generation`、`evaluation_phases`、`scoring_characteristics` 和 `design_choices`，无需重新解析自由文本文档。这是 Step 0 认知成果的结构化表达，下游直接消费。
2. **Benchmark 讲解文档**（人读补充）：项目 `reports/` 目录下的 benchmark 详解/讲解/评估框架文档（如 `WildToolBench_详解.md`、`XXX_EvalFramework.md`）。当 `bench_profile_semantic.json` 不存在时（如跳过了 Step 0），退回到从这些文档提取信息。
3. **GT 质量审计结果**：`analysis_cache/bench_meta/{bench}_gt_audit.json`。如果 Step 0g 已生成此文件，读取 `systemic_issues` 和 `overall_gt_quality`，在归因时作为 GT 可靠性的先验判断。
4. **Paper / README**：benchmark 论文或官方 README，特别关注其声明的**核心挑战维度**（如 WildToolBench 的 Implicit Intent / Compositional Tasks / Instruction Transition）
5. **Scoring / generation script**：评估脚本的匹配逻辑和归一化规则
6. **Other model traces**：同一 task 上其他模型的行为模式（用于判断是否为共性问题）
7. **Rubric / checklist**：具体的评判标准和格式要求

**读完后必须提取并记录**：
- benchmark 声明的 N 个核心挑战维度（名称 + 一句话描述）— 优先从 `bench_profile_semantic.json` 的 `core_challenge_dimensions` 获取
- GT 是如何生成的（人工标注 / 规则生成 / 模型生成 + 人工审核）— 优先从 `bench_profile_semantic.json` 的 `gt_generation` 获取
- GT 质量等级 — 从 `gt_audit.json` 的 `overall_gt_quality` 获取（如有）
- 评估阶段划分（如推理阶段 vs 参数校验阶段）— 优先从 `bench_profile_semantic.json` 的 `evaluation_phases` 获取
- 已知的设计选择和局限性 — 优先从 `bench_profile_semantic.json` 的 `design_choices` 获取

Record results in `context_loaded`. If key context is missing, degrade `attribution_confidence` per rules in `references/output-schema.md`. **特别注意**：如果 `bench_profile_semantic.json`、benchmark 讲解文档和论文都无法获取，必须在报告开头声明此局限性，并将所有 `benchmark_design` 归因的置信度降为 `low`。

#### Step 5b: Execute Data Enrichment Pipeline

For straightforward cases, apply the quick decision tree:

```
Model trace reached expected state?
├─ YES → Scorer still reports mismatch?
│  ├─ YES → BENCHMARK DESIGN ISSUE (stale ground-truth / scoring too strict)
│  └─ NO  → Task passed — no analysis needed
└─ NO  → Model executed required steps?
   ├─ NO  → MODEL CAPABILITY FAILURE (missing/wrong actions)
   │        ⚠️ 但先执行 Step 5b-gate (见下方)
   └─ YES but wrong args/order/format
      └─ Check references/failure-taxonomy.md for detailed classification
```

##### Step 5b-gate: Benchmark 设计意图交叉检查（归因前必经）

**问题背景**：分析 agent 倾向于"同情模型"——当模型的行为看似合理时，容易将 GT 的不同期望归因为 benchmark 设计问题，而忽略了 benchmark 可能**有意测试**该能力维度。此 gate 用于校正这一系统性偏差。

**在将任何失败归因为 `benchmark_design` 之前**，必须通过以下 3 项检查：

```
Gate 1: 这是 GT 事实性错误吗？
  - GT 引用了不存在的参数/工具/API？
  - GT 的工具选择与用户请求的语义明显不符？
  - 评估框架的匹配逻辑存在代码 bug？
  → YES → benchmark_design（高置信度，子类：GT_FACTUAL_ERROR / EVAL_FRAMEWORK_BUG）
  → NO → 继续 Gate 2

Gate 2: 模型行为是否优于或等同于 GT 期望？
  - 模型调用了 GT 忽略的、明确可用且更适用的工具？
  - 模型完成了 GT 要求的所有步骤但用了更少的 step？
  - 模型提供了 GT 要求之外的额外有价值信息？
  → YES → benchmark_design（高置信度，子类：GT_TOOL_IGNORED / GT_OVERLY_NARROW）
  → NO → 继续 Gate 3

Gate 3: 失败是否触及 benchmark 的设计意图？
  ⚠️ 这是最容易误判的环节。
  检查 benchmark 论文/README 声明的核心挑战维度（如 WildToolBench 的
  Implicit Intent、Instruction Transition），然后问：
  - 该 task 的 GT 期望是否在测试这些挑战维度之一？
    (例：GT 期望 ask_user 是否在测试"模型能否识别信息不足"？
     GT 期望 prepare_to_answer 是否在测试"模型能否识别何时不该调工具"？)
  - 模型的替代行为（如直接推断而非追问）是否可能恰好是
    benchmark 有意识别的弱点？

  → 是，且 GT 的期望在该挑战维度下合理
    → attribution_boundary_dispute（新类别），NOT benchmark_design
    → 在 evidence 中记录：哪个挑战维度、GT 为何合理、模型为何也合理
  → 否，GT 的期望与 benchmark 设计意图无关或不一致
    → benchmark_design（中置信度）
```

**新归因类别 `attribution_boundary_dispute`**：

当 GT 的期望可以被 benchmark 的设计意图合理解释，但模型的替代行为同样合理时，使用此类别。它不同于 `ambiguous`（完全无法判断），而是**双方都有道理但分属不同视角**：
- benchmark 视角：测试模型的 X 能力，模型未展现 → 模型失败
- 模型视角：采取了合理的替代策略 → 不应被惩罚

在报告中，此类案例应**单独列出**，附带双方视角的论证，不应计入 benchmark_design 的百分比。

For complex cases (multi-step tasks, ambiguous mismatches, format disputes), follow the full 5-stage pipeline in **`references/data-enrichment-pipeline.md`**. Key additions beyond the quick tree:
- **Context-dependent attribution reversal**: The same gap may be model error or benchmark error depending on rubric. Always check before attributing (Stage 3b)
- **Confidence degradation**: Missing context → explicitly lower confidence, never silently assume

#### Step 5c: Separate Root Cause from Symptoms (三步判根因法)

When `attribution=model_capability`, apply the **三步判根因法** to separate root cause from symptoms:

1. **找第一偏离点**：正向扫描 + 反向追溯，定位模型行为首次偏离的 turn（注意：第一偏离点 ≠ 第一报错步骤，因为根因 turn 可能执行"成功"但参数有误）
2. **反事实检验**："如果模型在这步做对了，后续错误还会发生吗？" → 全消失则为唯一根因；部分残留则存在多独立根因
3. **独立性检验**：对每个症状候选问"能否独立发生？" → 不能则确认为症状，能则升级为并列根因

**Example**: 3 mismatched fields (`payment_amount`, `order_status`, `delivery_date`) may all stem from 1 wrong tool argument at turn 5. The root cause is 1 failure, not 3.

**Rule**: Map `capability_dimension` only from `root_cause_turn`. Never count symptom turns as independent failures — this prevents cascade inflation in capability statistics.

> Full methodology, cascade examples, common patterns, and edge cases: **`references/data-enrichment-pipeline.md`** Stage 4

#### Step 2-5 归因日志持久化

每完成一个 run 的 Step 5c（root_cause_analysis）后，除了写入 `analysis_cache/runs/{run_id}/` 的机读 JSON 外，**还需同步追加写入人可读的归因日志**：

- **文件路径**：`reports/{bench}_{model}_归因日志.md`
- **追加一条记录**，格式如下：

```markdown
## {task_id} | Turn {N} | {归因图标} {attribution} ({confidence})
- **失败模式**: {failure_mode}
- **根因**: {root_cause 一句话描述}
- **能力维度**: {capability_dimension}（仅 model_capability 时填写）
- **反事实**: {counterfactual_test 一句话}
- **级联症状**: {symptom_turns 描述}（如有）
```

归因图标：❌ = model_capability, 🔧 = benchmark_design, ⚠️ = attribution_boundary_dispute, ❓ = undetermined

**设计目的**：
- 人可以直接打开一个文件浏览所有 task 的归因结论，无需逐个翻 JSON
- 追加写入，支持断点续传（中途中断后可看到已完成的部分）
- 与 `analysis_cache/` 的机读 JSON 并存，一份给人看，一份给机器用

### Step 6: Document and Recommend

Summarize artifacts used by role (score file, result trace, prompt definition), not by path.
State whether the remedy belongs to the **benchmark** or the **model**.
Tie conclusions back to the user story for reviewer clarity.

**Structured output**: Emit analysis records following **`references/output-schema.md`** schema. Ensure all Layer 1-3 fields are populated.

**Capability mapping handoff**: When passing results to downstream consumers (capability gap reports, model comparison dashboards), only the `capability_dimension` derived from `root_cause_turn` should be aggregated. Symptom-derived dimensions must be excluded to prevent statistical inflation.

### Step 7: 能力体系映射衔接（推荐）

**触发条件**：当分析报告中包含 `attribution=model_capability` 的失败案例（即确认为模型能力缺陷的案例）时。

**目的**：将微观层面的失败模式（如 WRONG_TOOL、TOOL_TEXT_BOUNDARY、PARAMETER_FABRICATION）映射到宏观的模型能力指标体系，形成从"个案分析"到"能力画像"的闭环。若未安装外部能力映射 skill，则使用本 skill 的 `capability_dimension` 分类完成交付。

#### Step 7a: 生成 Handoff 数据文件（必须）

Step 6 完成后，**必须**将 `attribution=model_capability` 的案例汇总为标准化数据文件，供能力映射 skill 读取。**Step 7b 的执行前提是 handoff.json 已成功写入磁盘**——如果 handoff.json 未生成，不得向用户建议调用能力映射 skill。

**输出路径**：`{project_dir}/analysis_cache/capability_mapping_handoff.json`

**Schema**：
```json
{
  "generated_at": "2026-03-25T10:00:00",
  "benchmark_name": "WildToolBench",
  "benchmark_doc_path": "reports/{bench}_详解.md",
  "analysis_report_path": "reports/{bench}_{models}_analysis.md",
  "models": ["model_a", "model_b"],
  "failure_mode_summary": {
    "WRONG_TOOL": {
      "count": 7,
      "percentage": "33.3%",
      "primary_model": "model_a",
      "description": "选择了错误的工具"
    },
    "TOOL_TEXT_BOUNDARY": {
      "count": 15,
      "percentage": "model_a:38.1%, model_b:70.0%",
      "primary_model": "both",
      "description": "工具调用/文本回复边界判断错误"
    }
  },
  "model_capability_cases": [
    {
      "task_id": "bench_60",
      "turn": 3,
      "failure_mode": "COREFERENCE_FAILURE",
      "root_cause": "将目标词误判为第3个同义词而非刚讨论的第2个",
      "model": "model_a",
      "capability_dimension": "state_tracking",
      "attribution_confidence": "high"
    }
  ],
  "total_model_capability_cases": 34,
  "total_benchmark_design_cases": 18,
  "total_boundary_dispute_cases": 8
}
```

**字段说明**：
- `failure_mode_summary`：按失败模式分类汇总，含每类的数量、占比、主要受影响模型和描述
- `model_capability_cases`：逐案例的详细信息，每个案例包含 task_id、turn、failure_mode、root_cause、model、capability_dimension（内部 8 维度）和 attribution_confidence
- `capability_dimension` 仅从 `root_cause_turn` 派生，不含症状级别的维度（防止级联膨胀）

#### Step 7b: 建议用户调用能力映射 Skill

Handoff 文件生成后，向用户展示摘要并建议调用：

> "Handoff 数据已生成：`analysis_cache/capability_mapping_handoff.json`
> 包含 {N} 个模型能力缺陷案例（{model_A}: {n1} 个, {model_B}: {n2} 个），
> 涉及 {M} 种失败模式：{失败模式列表}。
>
> 建议使用 `/模型能力体系映射` skill 将这些失败模式映射到能力指标体系，
> 以便：
> - 识别该 benchmark 覆盖了哪些能力维度（覆盖度分析）
> - 按能力维度汇总模型弱点（能力画像）
> - 沉淀为指标体系的典型例子
>
> 能力映射 skill 将读取 handoff 文件（Type C 输入模式），
> 完成后输出到 `reports/{bench}_能力映射报告.md`。
>
> 是否执行？"

**能力映射 skill 的产出**：
1. 对话内：映射结果表格 + 覆盖度总结 + 体系变更建议
2. **`reports/{bench}_能力映射报告.md`** — 完整能力映射报告
3. `模型能力映射表.md` 更新 — 经用户确认的指标变更和典型例子写入

**不执行 Step 7 的情况**：
- 全部失败均归因于 benchmark_design 或 attribution_boundary_dispute（无模型能力缺陷）
- 用户明确表示不需要能力映射

## Failure Attribution Quick Reference

| Category | Typical Signals | Recommended Action |
|----------|----------------|-------------------|
| **Benchmark Design** | Multiple SOTA models fail same pattern; format-only diffs; stale ground-truth; ambiguous task | Fix scoring logic / ground-truth / task description |
| ↳ GT Tool Ignored (A8) | GT expects text but applicable tool exists in session | Add tool call as accepted alternative path |
| ↳ GT Factual Error (A9) | GT references non-existent params/tools/mappings | Correct GT to match actual schemas |
| ↳ Eval Framework Bug (A10) | Step-level correct but overall label wrong (batch/parallel issue) | Fix scorer parallel-call handling |
| **Model Capability** | Model never executes required steps; wrong tool arguments; reasoning gaps | Improve model or prompt engineering |
| **Tooling / Infra** | Tool lacks capability (no `cd`, no path); parameter name mismatch | Fix tool interface or benchmark env setup |
| **Ambiguous Task** | Multiple valid solutions; checklist accepts only one | Rewrite task or broaden acceptance criteria |
| **Data Viability** | No records satisfy query; empty result passes check | Flag sample as not viable; refresh data |
| **Attribution Boundary Dispute (E)** | GT aligns with benchmark's stated design intent (e.g., Implicit Intent test), but model's alternative is also reasonable | List separately; present both perspectives; do NOT count as benchmark_design |
| **Context-Dependent** | Attribution flips depending on rubric/scoring context; format mismatch without format spec | Load context first (4a); degrade confidence if unavailable |

> Full taxonomy with examples and heuristics: **`references/failure-taxonomy.md`**
> Cross-cutting context-dependent attribution pattern: see taxonomy file header section

## Multi-Agent Collaboration Mode

对于大规模分析（>10 tasks 或多模型对比），Step 1.5 会推荐启用多 Agent 协作模式。

**核心配置原则**：
- 每个分析 subagent 处理 **≤5 tasks / ≤20 runs**，防止上下文溢出
- 所有分析 agent 使用相同 prompt 模板，保证归因标准一致
- 分析 agent 和验证 agent 分离，减少自我确认偏差
- 分批启动（推荐 ≤8 agents/批），降低并发风险
- 交叉验证要求 ≥85% 一致率

**反偏差校准指令**（必须包含在每个分析 subagent 的 prompt 模板中）：

> ⚠️ **已知偏差警告**：LLM 分析 agent 存在系统性的"同情模型"倾向——当模型的行为看似合理时，容易将 GT 的不同期望归因为 benchmark 设计问题。实证数据：在 WildToolBench 分析中，v1 报告将 82.8% 的双失败归因于 benchmark 设计，经 v2 修订后降至 62.1%（另 27.6% 为归因边界争议）。
>
> **你必须遵守以下校准规则**：
> 1. **先理解 benchmark 的设计意图**：阅读 benchmark 的论文/README 中声明的核心挑战维度，在归因前问自己"GT 是否在测试这些挑战之一？"
> 2. **对"benchmark_design"归因执行 Step 5b-gate**：每一个你想归因为 benchmark_design 的案例，必须通过 3-gate 检查（Gate 1: GT 事实错误？Gate 2: 模型行为更优？Gate 3: 是否触及设计意图？）
> 3. **不要假设"模型合理 = GT 错误"**：模型的行为合理不代表 GT 的期望是错的——两者可能都合理，此时应归入 `attribution_boundary_dispute` 而非 `benchmark_design`
> 4. **对 ask_user / prepare_to_answer 的 GT 期望保持审慎**：在工具选择类 benchmark 中，GT 期望模型不调工具（而是追问或直接回答）**可能**是有意测试"何时不该调工具"这一能力维度
> 5. **在 evidence 字段中记录你的归因推理过程**：特别是当你犹豫于 benchmark_design 和 model_capability 之间时，写出两方面的论据

**配置流程**：Step 1.5 计算推荐配置 → 用户确认或调整 → 按配置启动

> 完整 7 阶段流水线、配置模板、QA 机制和实战经验：**`references/multi-agent-mode.md`**

## Incremental Analysis Mode（增量分析模式 — 可选）

**第三种可选模式**，与单 Agent 模式和多 Agent 模式并存，不替代原有模式。

### 适用条件
- 已有**基线分析结果**（来自之前的全量分析，存在 `analysis_cache/` 或先前的报告）
- 有**新模型数据**需要分析
- 用户希望降低重复分析的 token 成本

### 触发方式与模式选择

当检测到满足以上条件时，先判断子 skill 是否存在（`~/.claude/skills/{bench_name}-analysis/`），然后向用户建议：

> "检测到已有基线分析结果（{baseline_model}，{n} tasks），新模型 {new_model} 数据已就绪。
> 可选的增量分析模式：
> - **模式 A（Pre-bench 探针验证）**：新版本还没跑 bench，用探针任务快速验证核心失败问题是否改善 [需要子 skill]
> - **模式 B（Post-bench 轨迹分析）**：新版本已跑 bench，用轨迹扫描 + 增量深度分析 [推荐有子 skill，无子 skill 也可用]
> - **全量模式**：按原有单 Agent / 多 Agent 模式全量分析"

用户可选择：
- **模式 A** → Phase 0（需要子 skill 的 `probe_tasks.json`）
- **模式 B** → Phase 1 → Phase 1.5 → Phase 3 → Phase 4
- **全量模式** → 按原有单 Agent / 多 Agent 模式处理

### Mode A: Pre-bench 探针验证（Phase 0）

**用途**：新版本还没跑 bench，先用最小化探针任务快速验证核心失败问题是否改善。

#### 前置检查
1. 检查子 skill 是否存在且包含 `references/probe_tasks.json`
2. 如果不存在 → 提示用户先完成全量分析并生成子 skill，无法进入模式 A

#### 执行流程
1. 加载子 skill 的 `probe_tasks.json`，读取全部探针任务（PT）定义
2. 检测 `bench_execution_env` 是否可用
   - 可用 → 按 PT 的 `task_design` 构造任务输入，驱动新模型执行，收集轨迹
   - 不可用 → 导出 PT 为可执行 JSONL，提示用户离线执行后导入结果
3. 对每个 PT 的执行结果，按**三层因果链** `pass_criteria` 判定：
   - **L1_symptom**：表面症状是否消除（如"≤5 轮内切换"）
   - **L2_response**：应对行为是否合理（切换到的工具是否属于 `correct_alternatives`）
   - **L3_outcome**：应对是否产出有效结果（切换后是否成功获取数据）
   - 与 `baseline_behavior` 对比，判断是否有改善
   - **四级 verdict**：`not_fixed`（L1 未过）/ `symptom_only`（L1 过 L2 未过）/ `switched_but_failed`（L2 过 L3 未过）/ `fixed`（全过）
4. 按 `probe_tasks.json` 中的 `problem_to_probe_mapping` 将 PT 结果 **rollup 到问题级别**
5. 输出 Phase 0 结果，写入 `analysis_cache/phase0_probe_results.json`

#### Phase 0 输出格式
采用**两层报告结构**（详见 `references/output-schema.md` 的 Two-Layer Report 部分）：

**第一层：问题级结论**（面向决策者）
```
| 问题 | 标题 | 结论 | 关键证据 |
|------|------|------|---------|
| P0   | xxx  | ✅ 已修复 / ⚠️ 部分改善 / ❌ 未修复 | 简要说明 |
```

**第二层：检查点证据**（面向开发者）
- 每个 PT 的执行细节、pass/fail 判定、与基线行为的对比

**Rollup 规则**：
- **单 PT 考察点**：PT verdict 直接作为考察点结论
- **多 PT 考察点**（high priority，≥2 PT）：多数投票——≥50% `fixed` → fixed；≥50% `not_fixed` → not_fixed；其余 → partial；`needs_review` 不参与自动投票
- **考察点 → 问题级**：全 `fixed` → ✅ 已修复；有 `fixed` 有 partial → ⚠️ 部分改善；全 `not_fixed` → ❌ 未修复；含 `needs_review` → 🔍 需人工复核

#### SOTA 验证（PT 设计正确性校验）

生成 PT 后、正式对新版本执行前，可选用 SOTA 模型验证 PT 设计本身的正确性：

> "探针任务已生成。是否使用 SOTA 模型跑一遍验证 PT 设计正确性？SOTA 如果没有类似问题，应该能通过所有 PT；如果 SOTA 也失败，说明 PT 任务设计有问题需要修正。"

- SOTA 通过 → PT 设计合格
- SOTA 失败某 PT → 标记 `needs_redesign`，由用户判断是 PT 设计问题还是 SOTA 也存在该问题

#### 决策建议
- 全部 ✅ → 建议跑 bench 验证
- 存在 ❌ → 建议针对未修复问题继续迭代，暂不跑 bench
- 存在 ⚠️ → 提供具体改善/未改善的检查点，由用户决策

### Mode B: Post-bench 轨迹分析（Phase 1 → 1.5 → 3 → 4）

**用途**：新版本已跑完 bench，用轨迹扫描快速定位核心问题修复情况，再对不确定项做深度分析。

#### Phase 1: 快速筛查

1. 运行 `scripts/diff_scores.py` 对比基线和新模型的评分数据
2. 可选：使用 `--known-issues` 参数过滤已知 benchmark 设计问题
3. 输出分类清单：
   - `unchanged_pass` — 无需分析
   - `unchanged_fail` — 送 Phase 1.5 快扫
   - `improved` — 送 Phase 1.5 快扫确认
   - `regressed` — 送 Phase 1.5 快扫 + **必须深度分析**
   - `new_failure_pattern` — **必须深度分析**
4. 输出 summary 统计，与用户确认分析范围

#### Phase 1.5: 轨迹快速扫描（替代原 Phase 2）

**核心变化**：不再运行验证任务（那是 Mode A 的事），而是用子 skill 的 `trace_check_rules.json` 对新模型的 bench 轨迹做模式匹配，瞬时给出 fix/not-fixed/undetermined 判定。

1. **有子 skill 时**（推荐路径）：
   - 加载 `trace_check_rules.json`，读取全部轨迹检查规则（TC）
   - 对每个失败/变化任务的执行轨迹，运行对应 TC 的 **`scan_chain`（三层因果链）**：
     - **L1_symptom**：表面模式匹配（如连续失败次数、首选工具类型）
     - **L2_response**：失败后行为链追踪（切换方向和合理性，对照 `correct_alternatives`）
     - **L3_outcome**：切换后结果验证（工具返回值是否非空非错误）
   - **四级 verdict**：`not_fixed`（L1 未过）/ `symptom_only`（仅 L1 过）/ `switched_but_failed`（L1+L2 过 L3 未过）/ `fixed`（全过）
   - 按 `rollup_rules` 将 TC 结果聚合到问题级别（`symptom_only` 和 `switched_but_failed` 均归入 partial）
   - 同时检测 `cross_check_risks`：修复某问题是否导致其他问题退化
   - TC 结论为 `fixed` 或 `not_fixed` → 标记为 **TC-decided**，跳过 Phase 3
   - TC 结论为 `symptom_only` 或 `switched_but_failed` → 标记为 **TC-partial**，可选进入 Phase 3 深入确认
   - 跨问题回归检测命中 → 标记为 **TC-regression**，进入 Phase 3 深度分析

2. **无子 skill 时**（降级路径）：
   - 跳过 Phase 1.5，所有 `regressed` + `unchanged_fail` 直接进入 Phase 3
   - 在报告中标注"无 trace_check_rules 可用，使用全量深度分析"

3. Phase 1.5 结果写入 `analysis_cache/phase1_5_trace_scan.json`

#### Phase 3: 变化深度分析（范围收窄）

**范围变化**：Phase 1.5 已用 TC 规则快速处理了大部分已知问题模式。Phase 3 只需处理：
1. **TC-undetermined 任务**：TC 规则无法确定的变化项 → 走完整 data-enrichment-pipeline（5 Stage）
2. **new_failure_pattern 任务**：全新的失败模式（无 TC 规则覆盖）→ 走完整 pipeline
3. **抽样验证任务**：使用 `scripts/sample_for_verification.py` 从 TC-decided 中抽样验证 TC 结论的准确性
   - 推荐 `weighted` 策略（低置信度任务更容易被抽中）
   - 抽样数量建议：TC-decided 总数的 15%，最少 2 个最多 8 个
4. 如有子 skill 的 **Attention Guide**，在分析时作为 Stage 3 归因的辅助清单使用

**目标**：深度分析量 ≤ 总 task 数的 30%（比无 Phase 1.5 时的 40% 更低）

#### Phase 4: 汇总（两层报告）

采用**两层报告结构**：

**第一层：问题级结论**（如有子 skill 的问题定义）

| 问题 | 标题 | 结论 | 证据来源 |
|------|------|------|---------|
| P0   | xxx  | ✅ 已修复 / ⚠️ 部分改善 / ❌ 未修复 | TC-decided / Phase 3 深度分析 |

Rollup 规则同 Mode A（含多 PT 多数投票）：该问题下所有检查点通过 → ✅；部分通过 → ⚠️；全不通过 → ❌

**第二层：检查点证据**
- TC-decided 的检查点：列出模式匹配结果和关键证据
- Phase 3 深度分析的检查点：列出完整归因和根因分析

**第三层：置信度分层**（保留原有结构）
- **高置信度**：TC-decided（pass/fail 明确）+ Phase 3 中 `attribution_confidence=high` 的结论
- **中置信度**：Phase 3 中 `attribution_confidence=medium` 的结论
- **低置信度**：TC-undetermined 未经 Phase 3 验证的 + `attribution=undetermined` 的结论
- **未分析**：unchanged_pass（继承基线结论）
- **不可评估**：baseline_only / new_only 中无法对比的 task

**附加输出**：
- **Requests 清单**：汇总所有分析过程中产生的 `requests`，按 type 分组
- **修正传播检查**：如果 `analysis_cache/index.json` 中有 `corrections_pending_propagation`，检查是否需要应用到本次分析
- **过程文件完整性检查**：验证所有走完整 pipeline 的 run 都有对应的过程文件

## Process File Persistence（过程文件持久化）

所有分析模式（单 Agent / 多 Agent / 增量）均在 Core Workflow 各 Step 中持久化过程文件，用于避免重复劳动、支持增量分析和断点续传。

### 过程文件写入规则

在 Core Workflow 的每个 Step 完成时，将中间产物写入 `{project_dir}/analysis_cache/`：

- **Step 2（Examine Failure Record）** + **Pipeline Stage 1** 完成 → 写入 `runs/{run_id}/trace_summary.json`
- **Step 3（Open Result Trace）** + **Pipeline Stage 2** 完成 → 写入 `runs/{run_id}/deviation_analysis.json`
- **Step 5a-5b（Attribution）** + **Pipeline Stage 3** 完成 → 写入 `runs/{run_id}/attribution_detail.json`
- **Step 5c（Root Cause）** + **Pipeline Stage 4** 完成 → 写入 `runs/{run_id}/root_cause_analysis.json`
- **Step 6（Document）** + **Pipeline Stage 5** 完成 → 写入 `runs/{run_id}/final_record.jsonl`
- 每个 Stage 完成时同步更新 `analysis_cache/index.json`

### Bench Meta 更新规则

- 发现 benchmark 设计问题 → 更新 `bench_meta/{bench}_known_issues.json`
- 首次分析某 bench → 创建 `bench_meta/{bench}_tasks.json`
- 后续分析 → 增量更新 task 和 model 记录

### 用户修正

当用户对分析结果进行修正时：
1. 记录修正到 `corrections/correction_log.jsonl`
2. 在 `index.json` 的 `corrections_pending_propagation` 中标记受影响的下游
3. 下次增量分析时自动检查并应用待传播的修正

> 过程文件的完整格式定义：**`references/process-files-spec.md`**

## Step 8: Experience Archive（经验归档）

**触发条件**：用户**主动触发**。在完整走完 skill 全流程（Step 0 → Step 7 + 可选子 Skill 生成）后，用户要求"归档分析经验"、"保存分析结果"、"存为经验"时执行。

**目的**：将本次分析的核心结论（**总结提炼过的**，非过程文件）归档为跨 bench 可对比的经验信息，供后续分析其他 benchmark 时参考。

**⚠️ 重要区分**：
- **经验归档 ≠ analysis_cache**：analysis_cache 存储的是过程文件（逐 run 的 JSON、index 等），用于断点续传和增量分析
- **经验归档 ≠ 子 Skill**：子 Skill 是 per-bench 的增量分析工具（PT/TC/基线），安装到 `~/.claude/skills/`
- **经验归档 = 提炼后的分析结论**：面向人类回顾和跨 bench 对比，存储到 skill 内部的 `experience_archive/` 目录

### 归档路径

```
{skill_base_dir}/experience_archive/
└── {bench_name}/
    ├── summary.json               # 结构化分析摘要（机读）
    ├── key_findings.md            # 核心发现（人读，1-2 页）
    ├── failure_pattern_catalog.md # 失败模式目录（人读）
    └── benchmark_design_review.md # Benchmark 设计评审结论（人读）
```

其中 `{skill_base_dir}` 为 bench-analysis-skill 的安装路径（当前为 `~/.claude/skills/bench-analysis-skill/`）。

### 归档内容

#### summary.json Schema

```json
{
  "schema_version": "1.0",
  "bench_name": "string",
  "archived_at": "ISO 8601 timestamp",
  "analysis_date_range": {
    "start": "ISO 8601",
    "end": "ISO 8601"
  },
  "models_analyzed": ["string"],
  "data_scale": {
    "total_tasks": "int",
    "tasks_analyzed": "int",
    "total_runs": "int"
  },
  "attribution_distribution": {
    "model_capability": { "count": "int", "percentage": "string" },
    "benchmark_design": { "count": "int", "percentage": "string" },
    "attribution_boundary_dispute": { "count": "int", "percentage": "string" },
    "undetermined": { "count": "int", "percentage": "string" }
  },
  "top_failure_modes": [
    {
      "mode": "string",
      "count": "int",
      "primary_capability_dimension": "string",
      "brief_description": "string"
    }
  ],
  "benchmark_design_issues_count": "int",
  "gt_quality_rating": "high | medium | low",
  "key_design_insights": ["string — 3-5 条核心设计洞察"],
  "cross_bench_tags": ["string — 用于跨 bench 检索的标签，如 'tool_calling', 'multi_turn', 'implicit_intent'"],
  "source_report_path": "string — 原始分析报告在 project_dir 中的路径",
  "sub_skill_generated": "boolean"
}
```

#### key_findings.md

从最终分析报告中**提炼**（非复制）核心发现，限制在 1-2 页内：
1. **一句话结论**：该 bench 对被测模型的核心挑战是什么
2. **Top 3 失败模式**：每个 2-3 句话描述 + 涉及的能力维度
3. **Benchmark 设计质量评价**：GT 质量、评分规则合理性、核心设计缺陷
4. **跨 bench 可迁移的洞察**：哪些发现可能适用于其他 benchmark（如"多步任务中的级联错误计数问题在多个 bench 中普遍存在"）

#### failure_pattern_catalog.md

失败模式的**简洁目录**（非逐 task 详情），按能力维度分组：

```markdown
## tool_argument_accuracy（N 例）
- 模式 1：{描述} — 典型 task: {task_id}
- 模式 2：...

## tool_selection（M 例）
- ...
```

#### benchmark_design_review.md

Benchmark 设计问题的**评审结论**，面向 benchmark 开发者或后续分析者：
1. 已确认的设计问题列表（从 known_issues.json 提炼）
2. 归因边界争议案例汇总
3. 改进建议优先级排序

### 归档流程

1. 用户主动触发（🔵 询问节点）
2. 从 `{project_dir}/reports/` 和 `analysis_cache/` 读取已完成的分析产出
3. **提炼而非复制**：对原始报告做摘要和结构化提取，不是简单拷贝文件
4. 写入 `experience_archive/{bench_name}/` 目录
5. 向用户展示归档摘要，确认完成

### 跨 bench 使用方式

后续分析新 benchmark 时，可在 Step 0a（信息收集）阶段参考已归档的经验：
- 读取 `experience_archive/` 下所有 `summary.json`，了解已分析过哪些 bench
- 通过 `cross_bench_tags` 找到同类 bench 的经验
- 参考已知失败模式，在新 bench 分析中保持警觉（注意：仅作为参考，不作为预判依据，避免引入先见偏见）

> 经验归档的完整结构和 schema 定义：**`references/experience-archive-spec.md`**

---

## Sub-Skill Generation（子 Skill 生成）

全量分析完成后（Step 6: Document and Recommend 之后），可将分析知识沉淀为 per-bench 子 skill。

### 触发

分析完成时，如果满足以下条件，向用户提示：
- 分析的 bench 至少有 10 个 task
- 至少有 1 个基线模型的完整分析结果
- 尚未为该 bench 生成过子 skill（或已有子 skill 但需要更新）

> "分析已完成。是否基于本次分析结果生成 {bench_name} 的子 skill？子 skill 包含已知问题、基线结论、探针任务和轨迹扫描规则，可用于后续增量分析（模式 A 和模式 B）。"

### 子 Skill 产物（4 个核心文件）

| 文件 | 用途 | 消费者 |
|------|------|--------|
| `SKILL.md` | 子 skill 主文件：问题定义、映射表、Attention Guide、Mode A/B 工作流 | 增量分析执行时 |
| `references/probe_tasks.json` | 探针任务定义（PT），每个 PT 隔离一个失败机制 | Mode A（Phase 0） |
| `references/trace_check_rules.json` | 轨迹检查规则（TC），对 bench 轨迹做模式匹配 + rollup 规则 | Mode B（Phase 1.5） |
| `references/known_issues.json` | 已确认的 benchmark 设计问题 | 所有分析模式的 known-issues 过滤 |
| `references/task_baselines.json` | 基线模型的 per-task 归因结论 | 增量 diff 的参照基线 |

### 生成约束

1. **问题→检查点→PT→TC 严格映射**：
   - 全量分析中识别的每个系统性问题（如 P0-P4）必须有至少 1 个检查点
   - 每个检查点必须同时有 1 个 PT（探针任务）和 1 个 TC（轨迹检查规则）
   - PT 和 TC 的 `maps_to_problem` 字段必须一致
   - `SKILL.md` 中的映射表必须覆盖全部问题和全部检查点
2. **PT 设计原则**（来自 `probe_tasks.json` schema）：
   - 每个 PT 只考察一个失败机制，不叠加其他复杂度
   - 判定标准是行为指标（几轮内切换、是否包含标注），不是最终答案对错
   - PT 应尽量用可控的模拟环境，减少对外部服务状态的依赖
3. **TC 设计原则**（来自 `trace_check_rules.json` schema）：
   - `scan_logic` 使用可执行的模式匹配描述（tool call 计数、字符串检测、间隔轮数）
   - `thresholds` 中的数值基于基线模型的实际行为，不是随意设定
   - 必须包含 `rollup_rules`，定义检查点如何聚合到问题级结论

### 生成流程

1. 用户同意 → 自动从 `analysis_cache/` 和全量分析报告中提取：
   - 系统性问题列表及其受影响任务
   - 每个问题的失败行为模式（用于设计 PT 的 `baseline_behavior` 和 TC 的 `detect_patterns`）
   - 已知 benchmark 设计问题
   - 基线 per-task 归因结论
2. 按模板生成子 skill 草稿（4 个文件）
3. **一致性检查**：验证 PT↔TC↔问题映射完整、rollup 规则覆盖所有问题
4. 草稿生成后请用户 review
5. 用户确认 → 安装到 `~/.claude/skills/{bench_name}-analysis/`

### 与 benchmark-task-authoring skill 的联动

当子 skill 中的 Probe Tasks 发现需要新增或修改 benchmark task 时，生成 `rerun_needed` 类型的 request，提示用户可使用 benchmark-task-authoring skill 处理。

> 子 skill 的完整结构模板、生成步骤、schema 定义和更新策略：**`references/sub-skill-generation-guide.md`**

## Confidence & Honest Reporting（置信度与诚实报告）

### 每个决策点都可以输出 undetermined

在 Core Workflow 的 Step 5（归因）中，如果无法明确判断归因类别，**允许且鼓励**输出 `attribution=undetermined`，并附带：
- `attribution_candidates`：列出所有合理的归因候选及各自的推理
- `requests`：列出需要什么额外信息才能做出确定判断

**原则**：诚实的不确定性 > 虚假的确定性。宁可标记为 undetermined + 低置信度 + 明确的信息需求，也不要在证据不足时强行归因。

### 汇总报告按置信度分层

所有分析模式的汇总报告均按以下层次组织结论：

| 层次 | 定义 | 报告呈现 |
|------|------|---------|
| **高置信度** | `attribution_confidence=high`，所有必要上下文已加载 | 作为确定性结论呈现 |
| **中置信度** | `attribution_confidence=medium`，部分上下文缺失但判断基本可靠 | 呈现结论但标注缺失的上下文 |
| **低置信度** | `attribution_confidence=low` 或 `attribution=undetermined` | 呈现候选归因，明确标注需要什么信息才能确认 |
| **未分析** | 增量模式下跳过的 task（继承基线结论） | 标注"继承自基线 {model_id} 的分析结论" |
| **不可评估** | 轨迹不完整、数据缺失等导致无法分析 | 标注原因和所需的 request |

### Requests 驱动后续行动

`requests` 中反复出现的需求（跨多个 task 或多次分析）应被重点关注：
- **在子 skill 生成时**：高频 request 应在 Attention Guide 和 Verification Tasks 中预处理
- **在增量分析时**：检查之前未解决的 request 是否现在可以解决
- **在报告中**：按 request type 分组呈现，帮助用户规划后续行动

## Output Specification

所有生成物按用途分为四大区域，完整规范见 **`references/file-management-spec.md`**：

```
{project_dir}/
├── reports/          # 👤 人读区 — 报告、SVG/PNG、讲解文档
├── analysis_cache/   # 🤖 机读区 — 过程文件、索引、修正记录
└── stats/            # 📊 统计区 — HTML/PNG 统计可视化

~/.claude/skills/{bench}-analysis/  # 🧩 沉淀区 — per-bench 子 skill
```

关键规则：
- `run_id` 格式：`{task_id}__{model_id}__run{N}`（双下划线分隔）
- 模型名安全化：`/` → `_`, 空格 → `_`
- 报告中用相对路径引用，过程文件中用绝对路径记录源数据
- `analysis_cache/runs/` 完成子 skill 生成后可归档；`corrections/` 永不删除

## Key Heuristics (Top 6)

1. **Cross-model consensus failure** = strong signal for benchmark design issue
2. **Repeated same-function calls + wrong parameter name** = model tool-calling robustness gap, but also flag tool sensitivity
3. **Format / decorative text diff only** = benchmark too strict, not model error
4. **Equivalent values differ** ("205 bytes" vs "205.00 bytes") = scoring rule too narrow
5. **Empty result but check passes** = sample not viable, flag as design issue
6. **Multiple mismatched fields from one root cause** = count as 1 capability failure, not N; always separate root cause from symptoms before aggregating

> Complete experience library with 10+ categorized entries: **`references/accumulated-experience.md`**

## Additional Resources

### Reference Files
- **`references/eval-framework-svg-guide.md`** — Step 0c SVG generation template: 8 framework components mapping, visual design spec (colors/fonts/layout), per-component content requirements, benchmark adaptation guide, quality checklist; load when generating evaluation framework SVG for a new benchmark
- **`references/failure-taxonomy.md`** — Systematic failure classification with patterns, signals, decision criteria, and examples; includes cross-cutting context-dependent attribution pattern
- **`references/data-enrichment-pipeline.md`** — 5-stage pipeline: trace summary → deviation localization → context-aware attribution → root-cause identification & symptom separation (三步判根因法) → capability mapping; each stage includes persistence instructions
- **`references/output-schema.md`** — Formal JSONL output schema (Layer 1-3 fields), confidence degradation rules, requests schema, trace completeness, and field population rules
- **`references/multi-agent-mode.md`** — Multi-agent configuration template, 7-stage execution flow, QA mechanisms, and lessons learned
- **`references/accumulated-experience.md`** — Categorized analysis experiences from real benchmark work (VitaBench, BFCL, etc.)
- **`references/process-files-spec.md`** — Process file directory structure, schemas, and write timing for analysis_cache/
- **`references/sub-skill-generation-guide.md`** — Sub-skill structure template (6 files: SKILL.md + probe_tasks.json + trace_check_rules.json + known_issues.json + task_baselines.json + tool_inventory.json), generation flow (Step 0 bench profiling → Step 1 priority assignment → Step 2-9), probe task schema (with variant_of for multi-PT), trace check rule schema, multi-PT rollup rules (majority vote), and update strategy
- **`references/metrics-methodology.md`** — 通用指标方法论（A1-A6 完整获取→计算→展示→分析逻辑）+ Bench 特有指标发现方法论（4 步法 + 启发式问题清单）+ ECharts 图表模板（boxplot/heatmap/dual-axis/彩色柱状图/折线图）+ 数据结构参考 + 分析报告模板
- **`references/file-management-spec.md`** — 生成物文件管理规范：三大区域（reports/ 人读区、analysis_cache/ 机读区、stats/ 统计区）+ 子 skill 沉淀区的完整目录结构、命名规则、ID 格式、生命周期管理、并发隔离、.gitignore 建议和完整分析示例清单

### Scripts
- **`scripts/extract_failures.py`** — Extract and summarize failure cases from benchmark scoring JSON; outputs structured JSONL for analysis
- **`scripts/diff_scores.py`** — Compare two benchmark score files task-by-task; categorize into unchanged_pass/unchanged_fail/improved/regressed/new_failure_pattern; supports verified JSONL, scored CSV, and generic JSON formats
- **`scripts/sample_for_verification.py`** — Sample tasks from diff results for incremental verification; supports random, stratified, and weighted (by attribution confidence) strategies
- **`scripts/generate_bench_stats.py`** — 通用 benchmark 结果统计分析元工具；从任意结果 JSONL 计算 6 类通用指标（延迟/Token 效率/思考量/Session 分布/轨迹长度/跨模型配对）并生成 ECharts 可视化；支持 `--format html|png|both` 三种输出模式；通过 field_mapping 适配不同 bench 格式
- **`scripts/render_charts.js`** — Node.js ECharts SSR 渲染器；读取 `generate_bench_stats.py` 导出的 chart option JSON，通过 echarts + node-canvas 渲染为 PNG 图片；无需浏览器，适合 CI/CD 和文档生成场景；依赖：`npm install echarts canvas`

## Iteration

Improve this skill by:

1. Adding new artifact types needed beyond the core three to the workflow.
2. Recording new heuristics that helped classify errors.
3. Adding new case examples when different mismatch patterns appear.
4. Updating multi-agent configuration based on operational feedback.
