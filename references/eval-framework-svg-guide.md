# Evaluation Framework SVG Generation Guide

本文件为 Step 0c 生成评估框架 SVG 的详细模板和设计规范。

## 1. 概念映射表

以下 8 个抽象概念来自 "Components of Evaluations for Agents"，需要为每个 benchmark 找到其具体实现：

| # | 抽象概念 | 含义 | 映射示例（WildToolBench） |
|---|---------|------|------------------------|
| 1 | **Evaluation Harness** | 评估系统的外层容器，负责加载数据、调度评估、汇总结果 | `eval_runner.py` + `openfunctions_evaluation` |
| 2 | **Evaluation Suite** | 数据集整体规模和组织方式 | 256 Sessions × 4 Turns = 1024 Tasks |
| 3 | **Task** | 单个评估实例的完整定义：输入、期望输出、评判标准 | Session 中的一个 Turn，含 tools/tasks/answer_list/task_types |
| 4 | **Agent Harness** | 包裹被评模型的推理引擎，控制模型如何接收输入和产出输出 | `BaseHandler`：GT 回放 → 构建上下文 → 调用 API → 解析 → 匹配 → 反馈 |
| 5 | **Graders** | 评分器集合，判断模型输出是否正确 | `ToolCallGraph`（DAG 路径匹配）+ `ToolArgsChecker`（Schema + 值匹配） |
| 6 | **Trials / Trajectory** | 模型的一次完整运行记录 | `inference_log`：step_0/step_1/.../step_N |
| 7 | **Outcome** | 每一步执行的结果/环境反馈 | GT `observation` 注入（模拟工具返回值） |
| 8 | **Grader Evaluate** | 评分流程：如何从 Trajectory + Outcome 得到最终分数 | Phase A（工具名匹配）→ Phase B（参数校验）→ Turn 二元判定 → Session 全对 |

## 2. SVG 视觉规范

### 2.1 画布与背景

```
viewBox: 1580 × 1780（详细版）/ 1440 × 960（简版）
背景色: #f5f1ea（浅奶油色）
圆角: rx="16"
```

### 2.2 配色方案

| 用途 | 颜色 | 说明 |
|------|------|------|
| 外框 (Evaluation Harness) | `#efece5` 填充 + `#d6d0c4` 边框 | 低调容器 |
| Evaluation Suite | `#e8eaf6` 填充 (0.45 透明度) + `#c5cae9` 边框 | 淡蓝色区域 |
| Task 卡片 | `white` 填充 + `#f0a030` 边框 | 醒目橙色边框 |
| Agent Harness | `white` 填充 + `#43a047` 边框 | 绿色系 |
| Grader 面板 | 各自使用独立色：蓝(`#e3f2fd`)、绿(`#e8f5e9`)、紫(`#f3e5f5`) | |
| Turn 颜色编码 | 蓝(独立) → 蓝(GT回放) → 橙(当前评测) → 紫(待评测) | |
| 成功/失败标记 | 绿色 `#43a047` (✓) / 红色 `#e53935` (✗) | |

### 2.3 字体

```
标题: PingFang SC, Noto Sans SC（中文）
正文: Helvetica Neue, Arial（英文）
代码: Courier New, monospace
```

### 2.4 投影效果

```xml
<filter id="cardShadow">
  <feDropShadow dx="0" dy="2" stdDeviation="5" flood-color="rgba(0,0,0,0.10)"/>
</filter>
<filter id="softShadow">
  <feDropShadow dx="0" dy="1" stdDeviation="3" flood-color="rgba(0,0,0,0.07)"/>
</filter>
```

### 2.5 箭头标记

```xml
<marker id="arrowG" viewBox="0 0 10 10" refX="9" refY="5"
  markerWidth="7" markerHeight="7" orient="auto-start-reverse">
  <path d="M 0 1 L 8 5 L 0 9 z" fill="#9e9e9e"/>
</marker>
```

## 3. 布局结构

```
┌─────────────────────────────────────────────────────────┐
│ Title: {bench_name} 评估框架组件（详细版）                 │
│ Subtitle: Components of Evaluations for Agents          │
├────────────────────────────────────┬────────────────────┤
│ EVALUATION HARNESS (24,90)         │ AGENT HARNESS      │
│ w=1160, h=1660                     │ (1200,90)          │
│                                    │ w=360, h=900       │
│  ┌──────────────────────────────┐  │                    │
│  │ EVALUATION SUITE (44,130)    │  │ 推理循环 6步       │
│  │ w=1120, h=1000               │  │ (带循环箭头)       │
│  │                              │  │                    │
│  │  ┌────────────────────────┐  │  │ GT 回放机制        │
│  │  │ TASK (64,172)          │  │  │ 模型适配           │
│  │  │ w=780, h=940           │  │  ├────────────────────┤
│  │  │                        │  │  │ 关键概念           │
│  │  │ A. Session 轮次结构    │  │  │ - Task/Trial定义   │
│  │  │ B. Inputs 组成         │  │  │ - Graders 说明     │
│  │  │ C. Graders 面板 (3个)  │  │  │ - 关键差异(5条)    │
│  │  │ D. Tracked Metrics     │  │  │                    │
│  │  └────────────────────────┘  │  │                    │
│  │                              │  │                    │
│  │  [Task][Task]... (缩略)      │  │                    │
│  └──────────────────────────────┘  │                    │
│                                    │                    │
│  TRIALS 轨迹详情 (44, 1150)       │                    │
│  w=1120, h=380                     │                    │
├────────────────────────────────────┴────────────────────┤
│ OUTCOME → GRADER EVALUATE → 最终判定 (24, 1430)        │
│ w=1536, h=200                                           │
├─────────────────────────────────────────────────────────┤
│ 评估指标输出 (6维) + 特殊工具 + 图例 + 核心信息         │
│ (24, 1640) w=1536, h=120                                │
└─────────────────────────────────────────────────────────┘
```

## 4. 各组件详细内容要求

### 4.1 Task 卡片内容

**A. Session 轮次结构**（颜色编码的 Turn 卡片）
- 每个 Turn 卡片包含：Turn 编号、类型标签（如 Single-Tool）、状态标签（GT回放/模型跑/待定）
- 用箭头 → 连接
- 当前评测轮用橙色高亮 + 粗边框

**B. Inputs 组成**
- 列出该 bench 的输入字段，用圆点标记，如:
  - `english_tasks[i]` — 用户任务文本
  - `english_tools` — 5-10 个工具定义
  - `dependency_list` — DAG 依赖
  - `answer_list[i]` — GT 动作 + observation

**C. Graders 面板**（至少 3 个并排面板）
每个面板包含标题、具体检查项：
1. **图/路径匹配器**：展示 DAG 小图、路径枚举逻辑
2. **Schema 校验器**：列出校验项（JSON解析、必需参数、类型匹配等）
3. **值匹配器**：展示级联规则（精确→归一化→模糊→语义）

**D. Tracked Metrics**
- 列出该 bench 跟踪的度量指标及其说明

### 4.2 Agent Harness

推理循环步骤（以编号列表形式）：
1. 构建消息上下文（GT 回放前 N-1 轮 + 当前用户任务）
2. 调用模型 API
3. 解析 tool_calls/content
4. 与 DAG 候选路径匹配
5. 注入 GT observation
6. 动态剪枝 DAG 路径

加一个循环箭头表示"重复直到完成或失败"。

### 4.3 Trials / Trajectory

展示一个具体的 Trial 示例：
- model_name
- 3 个 step 的 inference_input/output/answer
- 每步标记 ✓ 或 ✗
- 底部汇总：action_name_label, is_optimal, progress rate
- latency 和 token counts

### 4.4 Outcome → Grader Evaluate

水平流：
```
Outcome (GT observation) → Grader Evaluate:
  Phase A: 推理阶段 — 工具名 DAG 匹配 → action_name_label
  Phase B: 评分阶段 — 参数 Schema + 值匹配 → action_arguments_label
输出: score_json + metric_json + 总报告文件
判定: Turn 级 correct/error (二元) → Session = 4 轮全对
```

### 4.5 评估指标输出

6 个维度卡片（小型色块）：
1. 总体准确率
2. 按任务类型
3. 按轮次位置
4. 按隐含意图
5. 最优率
6. 进度率

## 5. 适配不同 Benchmark 的要点

生成 SVG 时，根据实际 benchmark 替换以下可变部分：

| 可变部分 | WildToolBench 值 | 其他 bench 需要替换为 |
|---------|-----------------|---------------------|
| 数据规模 | 256 Sessions × 4 Turns = 1024 Tasks | 实际规模 |
| Turn 结构 | 4 轮固定 | 实际轮数和组织方式 |
| 任务类型 | Single/Parallel/Sequential/Mixed/Clarify/Chat | 实际类型 |
| 评分脚本 | eval_runner.py + openfunctions_evaluation | 实际脚本名 |
| 推理引擎 | BaseHandler | 实际类名 |
| Grader 类型 | ToolCallGraph + ToolArgsChecker | 实际评分器 |
| 匹配规则 | DAG 全路径枚举 + 4级值匹配 | 实际规则 |
| 特殊机制 | GT 回放、伪工具 | 实际特殊机制 |
| 评估维度 | 6 维（总体/类型/轮次/意图/最优/进度） | 实际维度 |

## 6. SVG 代码结构模板

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1580 1780">
  <title>{bench_name} 评估框架组件（详细版）</title>

  <defs>
    <!-- 投影、箭头标记 -->
  </defs>

  <!-- 背景 -->
  <rect width="1580" height="1780" rx="16" fill="#f5f1ea"/>

  <!-- 标题 -->

  <!-- EVALUATION HARNESS (外框) -->
    <!-- EVALUATION SUITE -->
      <!-- TASK (展开详情) -->
        <!-- Session 轮次结构 -->
        <!-- Inputs 组成 -->
        <!-- Graders 面板 -->
        <!-- Tracked Metrics -->
      <!-- 其他 Task 缩略 -->
    <!-- TRIALS 轨迹 -->

  <!-- AGENT HARNESS (右侧) -->
    <!-- 推理循环 -->
    <!-- GT 回放机制 -->
    <!-- 模型适配 -->
    <!-- 关键概念说明 -->

  <!-- OUTCOME → GRADER EVALUATE -->
  <!-- 评估指标输出 -->
  <!-- 特殊机制 / 伪工具 -->
  <!-- 图例 -->
  <!-- 核心信息 -->
</svg>
```

## 7. 质量检查清单

生成 SVG 后，验证以下项目：

- [ ] 8 个框架组件全部覆盖
- [ ] 所有中文文本使用 PingFang SC 字体
- [ ] viewBox 设置正确，无固定 width/height
- [ ] 所有颜色编码一致
- [ ] 箭头连接正确，流向清晰
- [ ] 成功/失败标记颜色正确（绿/红）
- [ ] 评估维度与实际 bench 一致
- [ ] Grader 面板内容与实际评分逻辑一致
- [ ] 推理循环步骤与实际引擎一致
- [ ] 用 Playwright 截图预览，确认渲染正常
