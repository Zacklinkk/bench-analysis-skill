# Experience Archive Specification

> 版本: v1.0 | 创建日期: 2026-04-07

定义 bench-analysis-skill 的经验归档机制：归档路径、文件结构、schema、触发条件和跨 bench 使用方式。

---

## 1. 概述

经验归档是 bench-analysis-skill 的**第四个存储区域**（前三个：`reports/` 人读区、`analysis_cache/` 机读区、`stats/` 统计区）。

**核心定位**：存储**提炼后的**分析结论，面向跨 bench 对比和经验积累。

**与其他存储区的区别**：

| 区域 | 内容 | 生命周期 | 用途 |
|------|------|---------|------|
| `reports/` | 完整分析报告 | 随项目 | 当次分析的完整交付物 |
| `analysis_cache/` | 过程文件 | 随项目 | 断点续传、增量分析 |
| `stats/` | 统计可视化 | 随项目 | 图表展示 |
| `experience_archive/` | 提炼后的结论 | **跨项目持久** | 跨 bench 对比、经验积累 |
| 子 Skill | PT/TC/基线 | 跨项目持久 | per-bench 增量分析工具 |

---

## 2. 目录结构

```
{skill_base_dir}/experience_archive/
├── _index.json                         # 归档索引：所有已归档 bench 的元数据
└── {bench_name}/                       # per-bench 归档目录（bench_name 使用 kebab-case）
    ├── summary.json                    # 结构化分析摘要（机读）
    ├── key_findings.md                 # 核心发现（人读，1-2 页）
    ├── failure_pattern_catalog.md      # 失败模式目录（人读）
    └── benchmark_design_review.md      # Benchmark 设计评审结论（人读）
```

其中 `{skill_base_dir}` 为 bench-analysis-skill 的安装路径，当前为 `~/.claude/skills/bench-analysis-skill/`。

---

## 3. _index.json Schema

```json
{
  "schema_version": "1.0",
  "updated_at": "ISO 8601 timestamp",
  "archives": [
    {
      "bench_name": "string",
      "dir_name": "string — kebab-case 目录名",
      "archived_at": "ISO 8601 timestamp",
      "models_analyzed": ["string"],
      "total_tasks_analyzed": "int",
      "attribution_summary": {
        "model_capability_pct": "string",
        "benchmark_design_pct": "string",
        "boundary_dispute_pct": "string"
      },
      "cross_bench_tags": ["string"],
      "sub_skill_exists": "boolean"
    }
  ]
}
```

---

## 4. summary.json Schema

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
      "mode": "string — 失败模式名称",
      "count": "int",
      "primary_capability_dimension": "string",
      "brief_description": "string — 一句话描述"
    }
  ],
  "benchmark_design_issues_count": "int",
  "gt_quality_rating": "high | medium | low",
  "key_design_insights": ["string — 3-5 条核心设计洞察"],
  "cross_bench_tags": ["string — 用于跨 bench 检索的标签"],
  "source_project_dir": "string — 原始分析项目目录（绝对路径）",
  "source_report_path": "string — 主分析报告的相对路径",
  "sub_skill_generated": "boolean",
  "sub_skill_path": "string | null — 子 skill 路径（如有）"
}
```

---

## 5. 人读文件内容规范

### 5.1 key_findings.md

限制在 **1-2 页**（约 800-1500 字），结构如下：

```markdown
# {bench_name} 核心发现

> 归档时间：{archived_at}
> 分析模型：{models}
> 分析规模：{tasks_analyzed} tasks / {total_runs} runs

## 一句话结论

{该 bench 对被测模型的核心挑战是什么}

## Top 失败模式

### 1. {mode_name}（{count} 例，{percentage}）
{2-3 句话描述 + 涉及的能力维度 + 典型 task 举例}

### 2. {mode_name}（{count} 例，{percentage}）
{同上}

### 3. {mode_name}（{count} 例，{percentage}）
{同上}

## Benchmark 设计质量评价

- **GT 质量**：{high/medium/low} — {一句话说明}
- **评分规则合理性**：{评价}
- **核心设计缺陷**：{列举}

## 跨 Bench 可迁移的洞察

{哪些发现可能适用于其他 benchmark}
```

### 5.2 failure_pattern_catalog.md

按能力维度分组的**简洁目录**：

```markdown
# {bench_name} 失败模式目录

> 归档时间：{archived_at}
> 仅含 attribution=model_capability 的案例

## tool_argument_accuracy（N 例）
- **模式 1**：{描述} — 典型 task: {task_id}
- **模式 2**：{描述} — 典型 task: {task_id}

## tool_selection（M 例）
- **模式 1**：{描述} — 典型 task: {task_id}

## state_tracking（K 例）
- ...

{按实际能力维度展开，空维度不列出}
```

### 5.3 benchmark_design_review.md

面向 benchmark 开发者或后续分析者：

```markdown
# {bench_name} 设计评审结论

> 归档时间：{archived_at}

## 已确认的设计问题

| ID | 类别 | 描述 | 影响范围 | 建议修复 | 优先级 |
|----|------|------|---------|---------|--------|
| KI-001 | scoring_too_strict | ... | N tasks | ... | P1 |
| KI-002 | stale_ground_truth | ... | M tasks | ... | P2 |

## 归因边界争议案例

| Task | 争议点 | Bench 视角 | Model 视角 |
|------|--------|-----------|-----------|
| {task_id} | {争议点} | {bench 的理由} | {model 的理由} |

## 改进建议优先级

1. **P0（必须修复）**：{影响 >20% tasks 的问题}
2. **P1（强烈建议）**：{影响 >10% tasks 的问题}
3. **P2（建议改进）**：{影响 <10% tasks 的问题}
```

---

## 6. 触发条件与归档流程

### 6.1 触发条件

**必须同时满足**：
1. 用户**主动触发**（说"归档"、"保存经验"、"存为经验"等）
2. 至少完成了 Step 6（Document and Recommend），有完整的分析报告

### 6.2 归档流程

```
用户触发 → 检查前置条件 → 从 reports/ + analysis_cache/ 读取产出
         → 提炼摘要（不是复制文件）
         → 写入 experience_archive/{bench}/
         → 更新 _index.json
         → 向用户展示归档摘要
```

**"提炼而非复制"原则**：
- `key_findings.md` 从完整分析报告中提取核心结论，不是截取报告的某个章节
- `failure_pattern_catalog.md` 从归因日志和 final_record 中汇总模式，不是复制归因日志
- `summary.json` 的数据从 `analysis_cache/index.json` 和报告中聚合计算，不是重复存储过程文件

### 6.3 更新策略

| 场景 | 行为 |
|------|------|
| 首次归档 | 创建 `{bench}/` 目录和所有文件 |
| 重新归档同一 bench（新模型/新分析） | 覆盖已有文件，更新 `_index.json` |
| 多次分析同一 bench 的不同模型 | `models_analyzed` 数组追加，其他字段按最新分析更新 |

---

## 7. 跨 Bench 使用方式

### 7.1 在 Step 0a（信息收集）中参考

分析新 benchmark 时，自动检查 `experience_archive/_index.json`：
- 如果存在同 `cross_bench_tags` 的已归档 bench，提示用户参考
- 读取相关 bench 的 `key_findings.md` 了解同类 bench 的常见问题

### 7.2 在多 Agent 模式中作为上下文

多 Agent 协作时，可将相关经验归档的 `failure_pattern_catalog.md` 作为分析 subagent 的参考上下文，帮助识别已知模式。

### 7.3 跨 bench 对比报告（可选）

当用户归档 ≥2 个 bench 后，可生成跨 bench 对比报告：
- 对比不同 bench 的归因分布
- 识别跨 bench 共现的失败模式
- 发现模型的跨 bench 一致性弱点

**⚠️ 偏见防控**：跨 bench 经验仅用作参考和模式识别辅助，**不得**用于：
- 预判新 bench 的归因分布（避免先入为主）
- 跳过归因流程中的任何步骤（每个 task 必须独立走完整 pipeline）
- 替代 Step 5b-gate 的三层检查（gate 检查不可跳过）

---

## 8. 命名规范

| 组件 | 规则 | 示例 |
|------|------|------|
| `{bench_name}` 目录名 | kebab-case，全小写 | `wildtoolbench`, `bfcl`, `vita-bench` |
| `cross_bench_tags` | 小写 snake_case | `tool_calling`, `multi_turn`, `code_generation` |
| 日期格式 | ISO 8601 | `2026-04-07T15:30:00Z` |

---

## 9. .gitignore 建议

经验归档存储在 skill 目录内（`~/.claude/skills/bench-analysis-skill/experience_archive/`），不在用户项目目录中，因此不需要 `.gitignore` 配置。

如果用户将 skill 目录纳入版本管理，建议排除：
```gitignore
# experience_archive 包含项目相关路径信息
experience_archive/
```
