# Bench Analysis Skill — 生成物文件管理规范

> 版本: v1.1 | 创建日期: 2026-03-24 | 更新日期: 2026-04-07

本规范定义了 bench-analysis-skill 所有生成物的目录结构、命名规则、生命周期管理和清理策略。
目标：**任何人看到一个文件路径就能判断它是什么、谁产出的、用于什么阶段**。

---

## 1. 顶层目录架构

所有产出物挂载在 `{project_dir}/` 下，按**用途**分为三大区域：

```
{project_dir}/
├── reports/                    # 👤 人读区 — 最终交付物（报告、可视化、讲解文档）
├── analysis_cache/             # 🤖 机读区 — 过程文件、索引、中间状态（支持断点续传和增量分析）
└── stats/                      # 📊 统计区 — 宏观统计可视化产出（HTML/PNG/JSON）
```

**子 Skill** 独立安装到全局路径，不在 `{project_dir}/` 内：
```
~/.claude/skills/{bench_name}-analysis/   # 🧩 沉淀区 — per-bench 分析知识子 skill
```

**经验归档** 存储在 skill 内部，跨项目持久：
```
~/.claude/skills/bench-analysis-skill/experience_archive/   # 📚 经验区 — 提炼后的分析结论
```

### 1.1 `{project_dir}` 的确定规则

| 场景 | `{project_dir}` 取值 |
|------|---------------------|
| 用户在某 git 仓库根目录工作 | 仓库根目录 |
| 用户指定了输出目录 | 用户指定的路径 |
| 用户在某 bench 结果目录下工作 | 该目录本身 |
| 无法判断 | 当前工作目录，并向用户确认 |

---

## 2. reports/ — 人读区

### 2.1 目录结构

```
reports/
├── {bench_name}_详解.md                        # Step 0b: Benchmark 讲解文档（两层结构：快速认知卡片 + 深度解析）
├── {bench_name}_EvalFramework.svg              # Step 0c: 评估框架 SVG 原图
├── {bench_name}_EvalFramework.png              # Step 0d: 评估框架 PNG（2x 分辨率）
├── {bench_name}_ScoringDecisionTree.svg        # Step 0e: 评分决策树 SVG
├── {bench_name}_ScoringDecisionTree.png        # Step 0e: 评分决策树 PNG（2x 分辨率）
├── {bench_name}_GT采样验证.md                   # Step 0g: GT 质量审计人读报告
│
├── {bench_name}_{model_id}_analysis.md         # 单模型全量分析主报告
├── {bench_name}_{model_a}_vs_{model_b}.md      # 双模型对比分析主报告
├── {bench_name}_incremental_{new_model}.md     # 增量分析报告（Mode A/B）
├── {bench_name}_能力映射报告.md                  # Step 7: 能力体系映射报告（由能力映射 skill 产出）
│
├── {bench_name}_{model_id}_统计概览.md           # Step 1: 宏观统计关键发现（人可读摘要）
├── {bench_name}_{model_id}_归因日志.md           # Step 2-5: 逐 task 归因记录（追加写入）
│
├── execution_log.md                            # 分析过程日志（决策、异常、进度）
│
└── domains/                                    # 按领域/类别拆分的子报告（可选）
    ├── {domain_1}_report.md
    └── {domain_2}_report.md
```

### 2.2 命名规则

| 组件 | 规则 | 示例 |
|------|------|------|
| `{bench_name}` | 原始 benchmark 名，PascalCase 或保持原名 | `WildToolBench`, `VitaBench`, `BFCL` |
| `{model_id}` | 安全化模型名：`/` → `_`, 空格 → `_`, 小写 | `gpt_4o`, `claude_opus_4` |
| `{domain}` | 从 benchmark 任务分类中提取，snake_case | `api_calling`, `multi_turn` |
| 日期后缀（可选） | 仅在同名报告需区分版本时追加 | `_20260324` |

### 2.3 写入时机

| 文件 | 产出步骤 | 可覆盖？ |
|------|---------|---------|
| `*_详解.md` | Step 0b 完成时 | 是，新理解覆盖旧版 |
| `*_EvalFramework.svg/png` | Step 0c/0d 完成时 | 是，重新生成时覆盖 |
| `*_ScoringDecisionTree.svg/png` | Step 0e 完成时 | 是，重新生成时覆盖 |
| `*_GT采样验证.md` | Step 0g 完成时 | 是，重新审计时覆盖 |
| `*_analysis.md` | Step 6 完成时 | 否，应追加日期后缀区分版本 |
| `*_能力映射报告.md` | Step 7 由能力映射 skill 产出 | 否，应追加日期后缀区分版本 |
| `*_统计概览.md` | Step 1 完成时 | 是，重新分析时覆盖 |
| `*_归因日志.md` | Step 2-5 每个 run 完成时追加 | 追加，不覆盖；新一轮全量分析时重新创建 |
| `execution_log.md` | 全程追加写入 | 追加，不覆盖 |
| `domains/*.md` | Step 6 中按需生成 | 随主报告一同更新 |

---

## 3. analysis_cache/ — 机读区

### 3.1 目录结构

```
analysis_cache/
├── index.json                                  # 全局索引：所有分析记录的元数据
│
├── runs/                                       # 逐 run 过程文件
│   └── {run_id}/
│       ├── trace_summary.json                  # Pipeline Stage 1 产出
│       ├── deviation_analysis.json             # Pipeline Stage 2 产出
│       ├── attribution_detail.json             # Pipeline Stage 3 产出
│       ├── root_cause_analysis.json            # Pipeline Stage 4 产出
│       └── final_record.jsonl                  # Pipeline Stage 5 产出（完整 Layer 1-3）
│
├── bench_meta/                                 # Benchmark 级元数据
│   ├── {bench_name}_known_issues.json          # 已确认的 benchmark 设计问题
│   ├── {bench_name}_tasks.json                 # Task 级元数据（类型、难度、标签）
│   ├── {bench_name}_profile_semantic.json      # Step 0f: Benchmark 语义 Profile（机读）
│   └── {bench_name}_gt_audit.json              # Step 0g: GT 质量审计结果（机读）
│
├── comparisons/                                # 模型对比中间结果
│   └── {model_a}_vs_{model_b}/
│       ├── diff_result.json                    # diff_scores.py 输出
│       └── sample_plan.json                    # sample_for_verification.py 输出
│
├── corrections/                                # 用户修正记录
│   └── correction_log.jsonl                    # 追加写入，每行一条修正
│
├── capability_mapping_handoff.json              # Step 7a: 能力映射衔接数据（传递给能力映射 skill）
├── phase0_probe_results.json                   # Mode A 探针结果
└── phase1_5_trace_scan.json                    # Mode B 轨迹扫描结果
```

### 3.2 ID 格式规范

| ID 类型 | 格式 | 示例 |
|---------|------|------|
| `run_id` | `{task_id}__{model_id}__run{N}` | `task_001__gpt_4o__run1` |
| `task_id` | 保持 benchmark 原始 ID | `session_12_turn_3` |
| `model_id` | 安全化模型名（同 reports 规则） | `claude_opus_4` |
| 已知问题 ID | `KI-{三位数}` | `KI-001` |
| 修正 ID | UUID v4 | `a1b2c3d4-...` |

> `run_id` 使用双下划线 `__` 分隔三段，避免与 task_id / model_id 内部的单下划线冲突。

### 3.3 写入时机与幂等性

| 文件 | 触发条件 | 幂等规则 |
|------|---------|---------|
| `index.json` | 每个 Pipeline Stage 完成时同步更新 | 按 `run_id` 做 upsert |
| `runs/{run_id}/*.json` | 对应 Stage 完成时写入 | 同 `run_id` 覆盖旧版 |
| `bench_meta/*.json` | 发现新问题 / 首次分析某 bench | 增量 merge，不删旧条目 |
| `corrections/*.jsonl` | 用户修正时 | 仅追加，不修改历史行 |
| `phase0/phase1_5` | 增量分析完成时 | 带时间戳键，保留历史版本 |
| `comparisons/` | diff_scores.py 运行时 | 覆盖同对比对的结果 |

### 3.4 index.json 结构要求

```jsonc
{
  "schema_version": "1.0",
  "bench_name": "WildToolBench",
  "created_at": "2026-03-24T10:00:00Z",
  "updated_at": "2026-03-24T15:30:00Z",
  "runs": {
    "{run_id}": {
      "task_id": "...",
      "model_id": "...",
      "status": "stage_1|stage_2|stage_3|stage_4|stage_5|complete",
      "attribution": "model_capability|benchmark_design|tooling|undetermined|null",
      "confidence": "high|medium|low|null",
      "last_updated": "2026-03-24T15:30:00Z"
    }
  },
  "corrections_pending_propagation": []
}
```

---

## 4. stats/ — 统计区

### 4.1 目录结构

```
stats/
├── {model_id}_stats.html                       # 单模型交互式统计报告
├── comparison_stats.html                       # 双模型对比交互式报告
│
├── png/                                        # 静态图片输出（可选）
│   ├── {model_id}_{chart_id}.png               # 单图表 PNG
│   ├── {model_id}_manifest.json                # 图表清单
│   └── comparison_{chart_id}.png               # 对比图表 PNG
│
└── data/                                       # 图表源数据（可选，用于复现）
    ├── {model_id}_{chart_id}.json              # ECharts option JSON
    └── comparison_{chart_id}.json
```

### 4.2 chart_id 枚举

| chart_id | 对应指标 | 适用场景 |
|----------|---------|---------|
| `boxLatency` | A1 延迟统计 | 单模型 |
| `lineTokenInflation` | A2 Token 效率 | 单模型 |
| `barReasoningAcc` | A3 思考量 vs 准确率 | 单模型 |
| `barSessionErr` | A4 Session 错误分布 | 单模型 |
| `scatterSteps` | A5 失败轨迹长度 | 单模型 |
| `barToolUsage` | A7 工具使用分布 | 单模型 |
| `barParallel` | A8 并行调用分布 | 单模型 |
| `boxTokenTotal` | A9 Token 总量分布 | 单模型 |
| `heatPaired` | A6 跨模型配对 | 双模型对比 |
| `boxLatencyComp` | A1 延迟对比 | 双模型对比 |
| `barSessionErrComp` | A4 Session 错误对比 | 双模型对比 |
| `custom_{name}` | Bench 特有指标 | 按需 |

### 4.3 generate_bench_stats.py 输出映射

```bash
# 推荐用法：指定 stats/ 为输出目录
python3 scripts/generate_bench_stats.py \
  -f result.jsonl -n ModelA \
  --output-dir {project_dir}/stats/ \
  --format both

# PNG 中间产物自动归入 stats/png/ 和 stats/data/
```

---

## 5. Sub-Skill — 沉淀区

### 5.1 安装路径

```
~/.claude/skills/{bench_name}-analysis/
├── SKILL.md                                    # 子 skill 主文件
└── references/
    ├── probe_tasks.json                        # PT 探针任务定义
    ├── trace_check_rules.json                  # TC 轨迹检查规则
    ├── known_issues.json                       # 已知 benchmark 设计问题
    ├── task_baselines.json                     # 基线 per-task 归因结论
    └── tool_inventory.json                     # 工具清单（可选）
```

### 5.2 命名规则

| 组件 | 规则 | 示例 |
|------|------|------|
| 目录名 | `{bench_name}-analysis`，kebab-case | `wildtoolbench-analysis` |
| `bench_name` | 全小写，连字符分隔 | `wildtoolbench`, `vitabench` |
| PT ID | `PT-{问题ID}{检查点序号}` | `PT-P0a`, `PT-P2b` |
| PT 变体 ID | `PT-{问题ID}{检查点序号}-v{N}` | `PT-P0a-v2` |
| TC ID | `TC-{问题ID}{检查点序号}` | `TC-P0a`, `TC-P2b` |
| 问题 ID | `P{N}`，从 0 开始 | `P0`, `P1`, `P4` |
| 检查点 ID | `P{N}{字母}`，从 a 开始 | `P0a`, `P0b`, `P2c` |

---

## 6. 跨区域关系图

```
┌─────────────────────────────────────────────────────────┐
│                    {project_dir}/                        │
│                                                         │
│  ┌── reports/ ──────┐  ┌── stats/ ──────┐               │
│  │ 人读：报告/SVG/PNG │  │ 统计：HTML/PNG │               │
│  │                   │  │               │               │
│  │  引用 ──────────────→│               │               │
│  │  (报告内嵌统计图链接) │               │               │
│  └───────────────────┘  └───────────────┘               │
│          ↑ 汇总                  ↑ 数据源                │
│  ┌── analysis_cache/ ───────────────────┐               │
│  │ 机读：过程文件 / 索引 / 修正记录      │               │
│  └──────────────────────────────────────┘               │
│          ↑ 知识提取        ↓ 增量分析加载                │
└──────────│─────────────────│────────────────────────────┘
           │                 │
  ┌────────┴─────────────────┴───────┐
  │  ~/.claude/skills/               │
  │  └── {bench}-analysis/           │
  │     沉淀：PT / TC / 基线 / 已知问题 │
  └──────────────────────────────────┘
```

数据流向：
- `analysis_cache/` → 汇总到 → `reports/`（Step 6 生成报告）
- `analysis_cache/` → 数据源 → `stats/`（Step 1 统计分析）
- `analysis_cache/` → 知识提取 → sub-skill（全量分析后生成子 skill）
- sub-skill → 增量加载 → `analysis_cache/`（Mode A/B 增量分析时读取）
- `reports/` → 引用链接 → `stats/`（报告中嵌入统计图路径）

---

## 7. 文件生命周期管理

### 7.1 生命周期分类

| 区域 | 生命周期 | 清理策略 |
|------|---------|---------|
| `reports/` | **长期保留** | 用户手动管理；同名报告追加日期后缀而非覆盖 |
| `analysis_cache/runs/` | **中期保留** | 完成全量分析 + 子 skill 生成后，可安全归档 |
| `analysis_cache/bench_meta/` | **长期保留** | 跨分析复用，仅增量更新 |
| `analysis_cache/corrections/` | **长期保留** | 审计轨迹，不可删除 |
| `analysis_cache/phase0/1_5` | **短期** | 增量分析报告生成后可清理 |
| `analysis_cache/comparisons/` | **中期** | 对比报告生成后可归档 |
| `stats/` | **中期** | 随分析迭代自然覆盖 |
| `stats/data/` | **短期** | 复现完成后可清理 |
| sub-skill | **长期保留** | 随 benchmark 版本更新时覆盖安装 |

### 7.2 归档操作（可选）

当需要清理 `analysis_cache/runs/` 时，推荐归档而非删除：

```bash
# 将已完成的 runs 归档
tar -czf analysis_cache/archive/{bench}_{model}_{date}.tar.gz \
  analysis_cache/runs/{task_id}__{model_id}__run*/

# 归档后安全移除
rm -rf analysis_cache/runs/{task_id}__{model_id}__run*/
```

归档文件放入 `analysis_cache/archive/`，不计入常规目录树。

### 7.3 .gitignore 建议

```gitignore
# bench-analysis-skill 生成物
analysis_cache/
stats/data/
stats/png/
reports/execution_log.md
```

保留纳入版本管理的文件：
- `reports/*.md`（分析报告，团队共享）
- `reports/*_EvalFramework.svg`（评估框架图）
- `stats/*.html`（统计可视化）

---

## 8. 并发与冲突处理

### 8.1 多 Agent 模式下的文件隔离

| 场景 | 隔离方式 |
|------|---------|
| 多个 subagent 同时分析不同 run | `runs/{run_id}/` 天然隔离，无冲突 |
| 多个 subagent 同时更新 `index.json` | **需要锁机制**：写入前读取，更新后整体写入；如检测到版本冲突则重试 |
| 汇总 agent 写报告时 | 等所有分析 agent 完成后再汇总，不并发写 `reports/` |

### 8.2 断点续传

基于 `index.json` 的 `status` 字段判断续传点：

```python
# 续传逻辑示意
for run_id, meta in index["runs"].items():
    if meta["status"] == "stage_2":
        # 从 Stage 3 继续，读取已有的 trace_summary + deviation_analysis
        resume_from_stage_3(run_id)
```

---

## 9. 路径引用规范

### 9.1 报告中引用其他生成物

在 Markdown 报告中引用文件时，统一使用**相对于 `{project_dir}/` 的相对路径**：

```markdown
<!-- 正确 -->
详见 [统计分析](../stats/gpt_4o_stats.html)
评估框架见 [SVG](./WildToolBench_EvalFramework.svg)

<!-- 错误：绝对路径 -->
详见 [统计分析](/absolute/path/to/project/stats/gpt_4o_stats.html)
```

### 9.2 过程文件中引用源数据

在 `analysis_cache/` 的 JSON 文件中引用源数据文件（用户的 benchmark 结果）时，记录**绝对路径**以避免歧义：

```jsonc
{
  "source_files": {
    "score_file": "/abs/path/to/scored_results.jsonl",
    "trace_file": "/abs/path/to/inference_logs/"
  }
}
```

---

## 10. 清单：一次完整分析的全部生成物

以 `WildToolBench` + `gpt_4o` 全量分析为例：

```
{project_dir}/
├── reports/
│   ├── WildToolBench_详解.md                           ← Step 0b
│   ├── WildToolBench_EvalFramework.svg                 ← Step 0c
│   ├── WildToolBench_EvalFramework.png                 ← Step 0d
│   ├── WildToolBench_gpt_4o_analysis.md                ← Step 6
│   ├── WildToolBench_gpt_4o_统计概览.md                 ← Step 1
│   ├── WildToolBench_gpt_4o_归因日志.md                 ← Step 2-5（追加写入）
│   ├── execution_log.md                                ← 全程
│   └── domains/
│       ├── api_calling_report.md                       ← Step 6
│       └── data_retrieval_report.md                    ← Step 6
│
├── stats/
│   ├── gpt_4o_stats.html                               ← Step 1
│   ├── png/
│   │   ├── gpt_4o_boxLatency.png                       ← Step 1
│   │   ├── gpt_4o_lineTokenInflation.png               ← Step 1
│   │   ├── gpt_4o_barReasoningAcc.png                  ← Step 1
│   │   ├── gpt_4o_barSessionErr.png                    ← Step 1
│   │   ├── gpt_4o_scatterSteps.png                     ← Step 1
│   │   └── gpt_4o_manifest.json                        ← Step 1
│   └── data/
│       ├── gpt_4o_boxLatency.json                      ← Step 1
│       └── ...
│
├── analysis_cache/
│   ├── index.json                                      ← 全程更新
│   ├── bench_meta/
│   │   ├── WildToolBench_known_issues.json             ← Step 5
│   │   └── WildToolBench_tasks.json                    ← Step 2
│   ├── runs/
│   │   ├── task_001__gpt_4o__run1/
│   │   │   ├── trace_summary.json                      ← Stage 1
│   │   │   ├── deviation_analysis.json                 ← Stage 2
│   │   │   ├── attribution_detail.json                 ← Stage 3
│   │   │   ├── root_cause_analysis.json                ← Stage 4
│   │   │   └── final_record.jsonl                      ← Stage 5
│   │   └── task_002__gpt_4o__run1/
│   │       └── ...
│   └── corrections/
│       └── correction_log.jsonl                         ← 用户修正时
│
~/.claude/skills/
└── wildtoolbench-analysis/                              ← 子 skill（可选）
    ├── SKILL.md
    └── references/
        ├── probe_tasks.json
        ├── trace_check_rules.json
        ├── known_issues.json
        ├── task_baselines.json
        └── tool_inventory.json
```

---

## 附录 A：安全化命名函数

所有文件名中的模型名 / bench 名需通过统一函数处理：

```python
def safe_name(raw: str) -> str:
    """将原始名称转为文件系统安全的标识符"""
    return raw.replace("/", "_").replace(" ", "_").replace(":", "_")

def bench_kebab(raw: str) -> str:
    """将 bench 名转为 kebab-case（用于子 skill 目录名）"""
    import re
    s = re.sub(r'([A-Z])', r'-\1', raw).lower().strip('-')
    return re.sub(r'[^a-z0-9-]', '-', s).strip('-')
```

## 附录 B：文件大小预期

| 文件类型 | 典型大小 | 异常阈值 |
|---------|---------|---------|
| `*_详解.md` | 5-15 KB | > 50 KB 考虑拆分 |
| `*_EvalFramework.svg` | 30-80 KB | > 200 KB 检查冗余元素 |
| `*_EvalFramework.png` (2x) | 200-800 KB | > 2 MB 检查分辨率 |
| `*_analysis.md` | 10-50 KB | > 100 KB 拆分到 domains/ |
| `trace_summary.json` | 2-10 KB | > 50 KB 检查轨迹截断 |
| `final_record.jsonl` | 1-5 KB | > 20 KB 检查是否误存轨迹原文 |
| `*_stats.html` | 50-200 KB | > 500 KB 正常（内嵌 ECharts） |
| `index.json` | 5-500 KB | > 2 MB 考虑分片 |
| `known_issues.json` | 2-20 KB | > 50 KB 正常（长期累积） |
