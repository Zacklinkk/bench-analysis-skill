# Benchmark 结果统计分析方法论

> 本文件定义了从 benchmark 推理结果 JSONL 中提取统计指标的完整方法论。
> 分为**通用指标**（适用于任何有推理轨迹的 benchmark）和**Bench 特有指标发现方法论**两部分。
> 配套元工具脚本：`scripts/generate_bench_stats.py`

---

## 第一部分：通用指标

> 以下 6 类指标在几乎所有提供 inference trace 的 benchmark 中都能计算。
> 每类指标记录：**数据获取 → 计算逻辑 → 展示形式 → 分析目的 → 洞察模板**。

### A1. 延迟统计（Latency）

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `result[i].latency` | `list[float]` | 每步推理耗时（秒） |

衍生字段：
- `total_latency = sum(latency)` — 该 turn 的总延迟
- `latency_per_step = latency` — 逐步延迟数组

**计算逻辑**

```python
# 聚合统计
all_latencies = [t.total_latency for t in turns if t.total_latency > 0]
avg_latency = statistics.mean(all_latencies)
p50_latency = statistics.median(all_latencies)
sorted_lat = sorted(all_latencies)
p95_idx = int(math.ceil(0.95 * len(sorted_lat))) - 1
p95_latency = sorted_lat[min(p95_idx, len(sorted_lat) - 1)]

# 按结果分组
correct_lats = [t.total_latency for t in turns
                if t.label == "correct" and t.total_latency > 0]
error_lats = [t.total_latency for t in turns
              if t.label != "correct" and t.total_latency > 0]
avg_latency_correct = statistics.mean(correct_lats) if correct_lats else 0
avg_latency_error = statistics.mean(error_lats) if error_lats else 0
```

**展示形式：ECharts boxplot**

```javascript
// 箱线图 + 离群点散点
option = {
  title: { text: '延迟分布: Correct vs Error', left: 'center', top: 10 },
  tooltip: { trigger: 'item' },
  xAxis: { type: 'category', data: ['Correct', 'Error'] },
  yAxis: { type: 'value', name: '延迟(秒)' },
  series: [
    {
      type: 'boxplot',
      data: [bp_correct, bp_error],  // 每个是 [lo, Q1, median, Q3, hi]
      itemStyle: { borderColor: '#5470c6' }
    },
    {
      type: 'scatter',
      data: outliers_correct.map(v => [0, v])
            .concat(outliers_error.map(v => [1, v])),
      symbolSize: 5,
      itemStyle: { color: '#ef5350', opacity: 0.4 }
    }
  ]
}
```

**boxplot 计算辅助函数**

```python
def calc_boxplot(data):
    """计算 5 数概括: [lo_whisker, Q1, median, Q3, hi_whisker]"""
    if not data:
        return [0, 0, 0, 0, 0]
    s = sorted(data)
    n = len(s)
    q1 = s[int(n * 0.25)]
    q2 = s[int(n * 0.5)]
    q3 = s[int(n * 0.75)]
    iqr = q3 - q1
    lo = max(s[0], q1 - 1.5 * iqr)
    hi = min(s[-1], q3 + 1.5 * iqr)
    return [round(lo, 2), round(q1, 2), round(q2, 2), round(q3, 2), round(hi, 2)]

def get_outliers(data, bp):
    """获取超出 whisker 范围的离群点"""
    if not data:
        return []
    return [round(v, 2) for v in data if v < bp[0] or v > bp[4]]
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| "想得久是否答得对？" | 对比 correct vs error 的延迟分布 |
| 推理速度基本面 | avg / P50 / P95 延迟 |
| 异常值检测 | P95 远高于均值 → 有极慢推理 |
| 跨模型效率对比 | 两模型延迟并排箱线图 |

**洞察模板**

> **反直觉发现**：WildToolBench 实测中，correct turns 的延迟**显著高于** error turns
> （EB5: 150.7s vs 97.0s；GLM5: 17.4s vs 11.4s）。
> 原因：correct turns 需要完成更多推理步骤（多步成功匹配后才结束），
> 而 error turns 往往在较早步骤就因工具名匹配失败而终止。
> **启发**：延迟差异的方向可以反映 benchmark 的评估机制——
> 如果 error 更快，说明评估是"一错即止"；如果 error 更慢，说明模型在错误路径上挣扎。

---

### A2. Token 效率精细分析

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `result[i].input_token_count` | `list[int]` | 每步的输入 token 数 |
| `result[i].output_token_count` | `list[int]` | 每步的输出 token 数 |

**计算逻辑**

```python
# 逐步 token 膨胀曲线
step_input_buckets = {}
for t in turns:
    for si, tok in enumerate(t.input_tokens_per_step):
        step_input_buckets.setdefault(si, []).append(tok)
avg_input_tokens_by_step = {
    si: statistics.mean(vals) for si, vals in step_input_buckets.items()
}

# correct vs error 的 output token 消耗
correct_output = [sum(t.output_tokens_per_step) for t in turns if t.label == "correct"]
error_output = [sum(t.output_tokens_per_step) for t in turns if t.label != "correct"]

# 推理效率（token/秒）— per step
tokens_per_second = [
    out / lat
    for t in turns
    for out, lat in zip(t.output_tokens_per_step, t.latency_per_step)
    if lat > 0
]
```

**展示形式：ECharts 折线图（area fill）**

```javascript
option = {
  title: { text: '逐步 Input Token 膨胀', left: 'center' },
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: step_labels },  // ["Step 0", "Step 1", ...]
  yAxis: { type: 'value', name: 'Avg Input Tokens' },
  series: [{
    type: 'line', smooth: true,
    areaStyle: { opacity: 0.15 },
    data: step_values,
    markArea: {
      data: [
        [{ yAxis: 0, name: '安全区', itemStyle: { color: 'rgba(76,175,80,0.05)' } },
         { yAxis: 4000 }],
        [{ yAxis: 8000, name: '膨胀区', itemStyle: { color: 'rgba(244,67,54,0.05)' } },
         { yAxis: max_val }]
      ]
    }
  }]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| 上下文膨胀率 | Step 0→1→2... 的 input token 增长斜率 |
| 错误的 token 浪费 | error turns 的 output token 是否显著高于 correct |
| 是否触及 context window | 最大 step 的平均 input token 是否接近模型限制 |
| 推理效率（token/秒） | 不同模型的计算效率对比 |

---

### A3. 思考量与准确率关系

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `inference_output.reasoning_content` | `str \| null` | 每步的 CoT 推理文本 |

衍生：每个 turn 的平均推理长度 `avg_reasoning_len = mean(len(reasoning_content) for each step)`

**计算逻辑**

```python
# 5 级分箱
bins = [
    (0, 0, "无思考"),
    (1, 200, "1-200"),
    (201, 500, "201-500"),
    (501, 1000, "501-1000"),
    (1001, float("inf"), "1000+")
]

reasoning_bins_accuracy = {}
for lo, hi, label in bins:
    bin_turns = [t for t in turns
                 if lo <= t.avg_reasoning_len <= hi]
    if bin_turns:
        acc = sum(1 for bt in bin_turns if bt.label == "correct") / len(bin_turns) * 100
        reasoning_bins_accuracy[label] = (round(acc, 1), len(bin_turns))
    else:
        reasoning_bins_accuracy[label] = (0, 0)
```

**展示形式：ECharts 双轴柱线图**

```javascript
option = {
  title: { text: '思考长度 vs 准确率' },
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: bin_labels },
  yAxis: [
    { type: 'value', name: '准确率(%)', max: 100 },
    { type: 'value', name: '样本数' }
  ],
  series: [
    {
      type: 'bar', yAxisIndex: 0, data: accuracies,
      label: { show: true, position: 'top', formatter: '{c}%' }
    },
    {
      type: 'line', yAxisIndex: 1, data: sample_counts,
      label: { show: true, formatter: 'n={c}' }
    }
  ]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| "想得多是否做得对？" | 是否存在最优思考长度区间（"甜点区间"） |
| 过度思考检测 | 极长 reasoning 的准确率是否反而下降 |
| 思考不足检测 | 无思考 (0) 和极短推理的准确率 |
| 跨模型对比 | 两模型的"思考效率曲线"形态差异 |

**洞察模板**

> 如果准确率随思考长度呈**倒 U 型**（先升后降），说明存在"过度思考"现象——
> 模型在简单任务上不需要长推理，强制长推理反而引入干扰。
> 如果准确率随思考长度**单调递增**，说明该 bench 的任务确实需要深入推理。
> 如果"无思考"组准确率很高，说明该模型在不使用 CoT 时也有较强的直觉判断能力。

---

### A4. Session/批次级错误分布

**数据获取**

按 `session_id` 分组所有 turn 的 label（correct/error）。

**计算逻辑**

```python
# 1. Session 错误数分布
session_results = {}
for t in turns:
    session_results.setdefault(t.session_id, []).append(t)

session_error_dist = {}       # {错误数: session数}
session_first_error_pos = {}  # {首错位置: session数}
consecutive_correct_dist = {} # {连续正确轮数: session数}

for sid, s_turns in session_results.items():
    s_turns_sorted = sorted(s_turns, key=lambda x: x.turn_idx)

    # 错误数分布
    error_count = sum(1 for st in s_turns_sorted if st.label != "correct")
    session_error_dist[error_count] = session_error_dist.get(error_count, 0) + 1

    # 首错位置（仅对有 error 的 session）
    for st in s_turns_sorted:
        if st.label != "correct":
            session_first_error_pos[st.turn_idx] = \
                session_first_error_pos.get(st.turn_idx, 0) + 1
            break

    # 连续正确轮数（从 Turn 0 开始）
    streak = 0
    for st in s_turns_sorted:
        if st.label == "correct":
            streak += 1
        else:
            break
    consecutive_correct_dist[streak] = consecutive_correct_dist.get(streak, 0) + 1
```

**展示形式：ECharts 彩色柱状图**

```javascript
option = {
  title: { text: 'Session 错误 Turn 数分布' },
  xAxis: { type: 'category', data: ['0错(全对)', '1错', '2错', '3错', '4错(全错)'] },
  yAxis: { type: 'value', name: 'Session 数' },
  series: [{
    type: 'bar',
    data: sed_values.map((v, i) => ({
      value: v,
      itemStyle: {
        color: ['#43a047', '#66bb6a', '#ffa726', '#ef5350', '#c62828'][i]
      }
    })),
    label: { show: true, position: 'top' }
  }]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| 模型稳定性 | 0 错 (全对) vs 4 错 (全错) 的比例 |
| "翻车位置" | 首错位置分布 → 前期翻车=基础能力不足，后期翻车=长程推理衰减 |
| "能撑几轮" | 连续正确轮数分布 → 衰减曲线 |
| 多轮乘法效应量化 | 解释"每轮 70% 正确但 session 只有 24%"的原因 |

**洞察模板**

> 如果 0 错和 4 错的比例都很高，中间（1-3 错）很少，说明模型表现**两极分化**——
> 要么全对，要么全错。这暗示 session 内的 turn 高度相关（全靠上下文理解能力）。
> 如果 1-2 错集中在后期 turn，说明**多轮推理衰减**是主要问题。

---

### A5. 失败轨迹长度分析

**数据获取**

| 字段 | 含义 |
|------|------|
| `num_steps` | 该 turn 执行的推理步数 |
| `action_name_label` | correct / error |

**计算逻辑**

```python
# 失败 turn 的步数分布
error_steps = [t.num_steps for t in turns if t.label != "correct"]
error_steps_dist = Counter(error_steps)

# correct vs error 的平均步数
avg_steps_correct = statistics.mean(
    [t.num_steps for t in turns if t.label == "correct"]
) if any(t.label == "correct" for t in turns) else 0
avg_steps_error = statistics.mean(error_steps) if error_steps else 0
```

**展示形式**

已有散点图覆盖（X=Turn, Y=步数, 颜色=correct/error），可补充 error-only 的步数分布柱状图。

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| "秒败" vs "惜败" | 1 步 error = 工具选择就错；多步 error = 复杂推理链中迷失 |
| 跨模型对比 | 模型 A error 时最多走 12 步（挣扎），模型 B 最多 5 步（快速失败） |

**注意事项**

> 某些 bench（如 WildToolBench）中，error 永远发生在最后一步——
> 因为每步匹配成功才能继续，一旦匹配失败就终止。
> 在这种机制下，`error_step_idx / num_steps ≈ 1` 恒成立，
> **"近似进度率"不适用**。但步数本身仍有意义：
> 步数多的 error = 模型在前几步都做对了，只在最后失误。

---

### A7. 工具使用分布（Tool Usage Distribution）

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `inference_output.tool_calls[].function.name` | `str` | 每步调用的工具函数名 |

衍生字段：
- `tool_names` — 该 turn 调用的所有工具函数名列表（从每步的 `tool_calls` 中提取）
- `tool_usage_counter` — 全局工具使用频次计数
- `total_tool_calls` — 工具调用总次数

**计算逻辑**

```python
from collections import Counter

# 全局工具使用频次
tool_counter = Counter()
for t in turns:
    for name in t.tool_names:
        tool_counter[name] += 1

tool_usage_counter = dict(tool_counter.most_common())
total_tool_calls = sum(tool_counter.values())
unique_tools = len(tool_counter)
```

**展示形式：ECharts 水平柱状图（Top 20）**

```javascript
option = {
  title: { text: `工具使用次数分布 (Top 20, 共 ${unique_tools} 种)` },
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
  grid: { left: '35%', right: '8%', top: 50, bottom: 30 },
  xAxis: { type: 'value', name: '调用次数' },
  yAxis: {
    type: 'category',
    data: top20_names.reverse(),  // 最多的在上
    axisLabel: { fontSize: 11, width: 200, overflow: 'truncate' }
  },
  series: [{
    type: 'bar',
    data: top20_counts.reverse(),
    label: { show: true, position: 'right', formatter: '{c}' },
    itemStyle: {
      color: new echarts.graphic.LinearGradient(0, 0, 1, 0,
        [{offset: 0, color: '#5470c6'}, {offset: 1, color: '#91cc75'}])
    }
  }]
}
```

> **注意**：图表高度应根据工具数量动态调整。当工具数 ≤ 10 时使用 320px，10-20 时使用 400px，> 20 时使用 500px。左侧 grid 留 35% 以容纳较长的工具函数名。

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| 工具调用偏好 | 高频工具 = 模型的"主力武器"；低频工具 = 冷门或仅特定任务需要 |
| 工具覆盖广度 | 工具种类数 / benchmark 可用工具总数 = 工具利用率 |
| 异常集中 | 如果 Top 1 工具占比 > 50%，可能存在工具选择偏差 |
| 跨模型对比 | 两模型的工具偏好排序是否一致 → 策略差异 |

**洞察模板**

> 模型共调用了 N 种工具，总计 M 次。Top 3 工具（X, Y, Z）占总调用的 P%。
> 如果工具使用高度集中（Top 3 > 70%），说明模型策略单一，可能在需要其他工具的任务上表现不佳。
> 如果工具分布均匀，说明 benchmark 涵盖了多种工具场景，模型能灵活选择。

---

### A8. 并行调用分布（Parallel Tool Call Distribution）

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `tool_calls_per_step` | `list[int]` | 每步的 tool call 数量（已有字段） |

衍生字段：
- `parallel_ratio` — 并行步骤（tool_calls > 1）占总步骤数的比例
- `parallel_distribution` — 每步 tool call 数量的频次分布

**计算逻辑**

```python
from collections import Counter

# 收集所有步骤的 tool call 数量
all_tc_counts = []
for t in turns:
    all_tc_counts.extend(t.tool_calls_per_step)

if all_tc_counts:
    parallel_steps = sum(1 for c in all_tc_counts if c > 1)
    parallel_ratio = round(parallel_steps / len(all_tc_counts) * 100, 1)
    parallel_distribution = dict(Counter(all_tc_counts))
```

**展示形式：ECharts 分桶柱状图**

```javascript
// 分为 5 个桶：0, 1, 2, 3, 4+
option = {
  title: { text: `单步工具调用数量分布 (并行比例: ${parallel_ratio}%)` },
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: ['0 calls', '1 call', '2 calls', '3 calls', '4+ calls'] },
  yAxis: { type: 'value', name: '步骤数' },
  series: [{
    type: 'bar',
    data: bucket_values.map((v, i) => ({
      value: v,
      itemStyle: {
        color: ['#e0e0e0', '#5470c6', '#91cc75', '#fac858', '#ee6666'][i]
      }
    })),
    label: { show: true, position: 'top' }
  }]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| 并行能力 | parallel_ratio 高 → 模型擅长同时调用多工具；低 → 倾向串行 |
| 并行深度 | 3+ calls 的比例 → 模型是否真正利用了并行执行 |
| 空步骤检测 | 0 calls 比例高 → 可能有无效推理步骤 |
| 跨模型对比 | 两模型的并行比例差异 → 工具使用策略差异 |

**洞察模板**

> 全部 N 个推理步骤中，并行调用（单步 ≥ 2 个工具）占 P%。
> 绝大多数步骤为单工具调用（Q%），说明模型{倾向串行执行 / 能有效利用并行}。
> 如果 benchmark 的 Optimal Rate 指标考察并行度，低并行比例可能是准确率损失的来源之一。

---

### A9. Token 总量分布（Token Total Distribution）

**数据获取**

| 字段路径 | 类型 | 含义 |
|---------|------|------|
| `input_token_count` | `list[int]` | 每步的输入 token 数 |
| `output_token_count` | `list[int]` | 每步的输出 token 数 |

衍生字段：
- `total_input_tokens = sum(input_token_count)` — 该 turn 的总输入 token
- `total_output_tokens = sum(output_token_count)` — 该 turn 的总输出 token

**计算逻辑**

```python
# 按结果分组的 token 总量
correct_input = [t.total_input_tokens for t in turns if t.label == "correct" and t.total_input_tokens > 0]
error_input = [t.total_input_tokens for t in turns if t.label != "correct" and t.total_input_tokens > 0]
correct_output = [t.total_output_tokens for t in turns if t.label == "correct" and t.total_output_tokens > 0]
error_output = [t.total_output_tokens for t in turns if t.label != "correct" and t.total_output_tokens > 0]

# 使用 calc_boxplot 和 get_outliers 辅助函数
bp_ci = calc_boxplot(correct_input)
bp_ei = calc_boxplot(error_input)
bp_co = calc_boxplot(correct_output)
bp_eo = calc_boxplot(error_output)
```

**展示形式：ECharts boxplot（4 组）**

```javascript
option = {
  title: { text: 'Token 总量分布: Correct vs Error' },
  tooltip: { trigger: 'item' },
  xAxis: {
    type: 'category',
    data: ['Input-Correct', 'Input-Error', 'Output-Correct', 'Output-Error']
  },
  yAxis: { type: 'value', name: 'Token 数' },
  series: [
    {
      type: 'boxplot',
      data: [bp_ci, bp_ei, bp_co, bp_eo],
      itemStyle: { borderColor: primary_color }
    },
    {
      type: 'scatter',
      data: outlier_points,  // [[group_idx, value], ...]
      symbolSize: 5,
      itemStyle: { color: '#ef5350', opacity: 0.4 }
    }
  ]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| Token 消耗全景 | Input vs Output 的量级关系 → 输入重还是输出重 |
| 错误的 token 代价 | error turns 的 token 总量 vs correct turns → 错误"烧"了多少 token |
| 成本估算 | 结合模型定价，可估算成功/失败 turn 的平均成本 |
| 上下文长度压力 | Input token 的 P95 → 是否接近模型 context window 上限 |

**洞察模板**

> Correct turns 平均消耗 Input X tokens / Output Y tokens，Error turns 消耗 Input X' tokens / Output Y' tokens。
> 如果 error 的 Input token 显著高于 correct，说明错误 turn 在更多步骤中积累了更多上下文但仍失败——
> 可能是"越努力越失败"的长程推理衰减。
> 如果 error 的 Output token 更高，说明模型在错误路径上产生了大量无效输出。

---

### A6. 跨模型配对分析

**数据获取**

两个模型在**相同 task_id × turn_idx** 上的结果。要求两模型评估了相同的 task 集合。

**计算逻辑**

```python
# per-turn 配对
paired = Counter()
for key in all_task_keys:  # (session_id, turn_idx)
    label_m1 = m1_results[key].label
    label_m2 = m2_results[key].label
    paired[(label_m1, label_m2)] += 1

# 2×2 矩阵
both_correct  = paired[("correct", "correct")]
m1_only_error = paired[("correct", "error")]   # M1 对 M2 错
m2_only_error = paired[("error", "correct")]   # M1 错 M2 对
both_error    = paired[("error", "error")]

total = sum(paired.values())

# Cohen's Kappa（可选）
p_o = (both_correct + both_error) / total  # 观察一致率
p_m1_correct = (both_correct + m1_only_error) / total
p_m2_correct = (both_correct + m2_only_error) / total
p_e = p_m1_correct * p_m2_correct + (1 - p_m1_correct) * (1 - p_m2_correct)
kappa = (p_o - p_e) / (1 - p_e) if p_e < 1 else 0
```

**展示形式：ECharts heatmap（2×2）**

```javascript
option = {
  title: { text: '跨模型配对分析' },
  tooltip: {
    formatter: p => `${p.data[2]} turns (${(p.data[2]/total*100).toFixed(1)}%)`
  },
  xAxis: { type: 'category', data: ['M2 Correct', 'M2 Error'], name: 'Model 2' },
  yAxis: { type: 'category', data: ['M1 Error', 'M1 Correct'], name: 'Model 1' },
  visualMap: { min: 0, max: max_val, calculable: true,
    inRange: { color: ['#e8f5e9', '#1b5e20'] } },
  series: [{
    type: 'heatmap',
    data: [
      [0, 1, both_correct],    // M1 correct, M2 correct
      [1, 1, m1_only_error],   // M1 correct, M2 error
      [0, 0, m2_only_error],   // M1 error, M2 correct
      [1, 0, both_error]       // both error
    ],
    label: {
      show: true,
      formatter: p => `${p.data[2]}\n(${(p.data[2]/total*100).toFixed(1)}%)`
    }
  }]
}
```

**分析目的**

| 问题 | 解读方法 |
|------|---------|
| 能力互补性 | `m1_only + m2_only` 高 → 两模型互补 |
| 共同难题 | `both_error` 高 → benchmark 本身有难点 |
| Cohen's Kappa | 量化两模型判断的一致性程度 |
| 具体 session 定位 | 提取 "只有模型 A 错的 session" 列表 → 定向归因分析 |

**洞察模板**

> 如果 `both_error` 占比 > 20%，说明有相当数量的"共同难题"——
> 这些 task 值得优先检查：可能是 benchmark 设计问题（过难/标注错误），
> 也可能是真正困难的任务。
> 如果 `m1_only_error` >> `m2_only_error`，说明 M2 在 M1 的弱点上表现更好，
> 可以定位 M1 的具体能力缺陷。

---

## 第二部分：Bench 特有指标发现方法论

### 4 步发现法

| 步骤 | 操作 | 示例 |
|------|------|------|
| **1. 论文指标章节** | 阅读论文/README 中"Evaluation Metrics"或"Results"章节，列出作者定义的指标 | WildToolBench 论文定义了 Optimal Rate 和 Progress Rate |
| **2. JSONL 非通用字段** | 检查结果文件中不在通用类别（label/latency/tokens）中的字段 | 发现 `is_optimal` 字段 → 对应 Optimal Rate |
| **3. 独特评估机制** | 分析 benchmark 的评估设计有什么独特之处 | DAG 全路径枚举 → 最优路径 vs 次优路径的区分 |
| **4. 字段-标签交叉验证** | 将特有字段与 label 交叉统计，验证其信息量 | `is_optimal` 在 correct turns 中的比率 vs 全量比率 |

### 启发式问题清单

当分析一个新 benchmark 时，逐一回答以下问题以发现特有指标：

| # | 问题 | 如果"是" | 对应的指标设计 |
|---|------|---------|-------------|
| 1 | 该 bench 是否有**多条合法解题路径**？ | DAG/图结构 | **最优率**：是否选择了步数最少/并行度最高的路径 |
| 2 | 该 bench 的任务是否可**部分完成**？ | 多步骤、渐进 | **进度率**：失败前完成了多少步占总步数的比例 |
| 3 | 该 bench 是否区分**任务子类型**？ | 有 task_type 字段 | **按类型准确率**：拆分统计每种类型的表现 |
| 4 | 该 bench 是否有**轮次/位置维度**？ | 多轮对话 | **按位置准确率**：观察多轮衰减或某个位置的异常 |
| 5 | 该 bench 是否有**隐含意图子类型**？ | 有 subtype 字段 | **按子类型准确率**：共指引用/部分信息/远程依赖 |
| 6 | 模型是否有**独特输出行为**？ | dual output 等 | **行为分析指标**：异常行为的准确率影响 |
| 7 | 该 bench 的评分是否区分**名称正确 vs 参数正确**？ | 两阶段评分 | **分阶段准确率**：分别统计工具选择和参数填写 |
| 8 | 该 bench 是否涉及**工具返回值的利用**？ | observation 注入 | **上下文利用率**：模型是否正确使用前步返回值 |

### WildToolBench 特有指标案例

#### B1. 最优率（Optimal Rate）

- **来源**：`is_optimal` 字段，标识模型是否选择了 DAG 的最大并行度路径
- **发现过程**：论文 Section 4 定义 → JSONL 中找到 `is_optimal` 布尔字段 → 交叉验证发现 correct turns 中 95%+ 是 optimal
- **计算**：`optimal_count / total_turns`；`optimal_among_correct / correct_count`
- **论文限定**：Optimal Rate 仅限 Parallel + Mixed 任务，但无 task_type 字段时可先用全量粗算

#### B2. Dual Output 行为分析

- **来源**：GLM5 模型同时返回 `tool_calls` 和 `content`（违反常规二选一模式）
- **发现过程**：解析 inference trace 时发现 278/1024 turns 有此行为 → 按此分组统计准确率
- **结论**：dual output 准确率 70.1% vs 总体 69.9% → 中性行为，不影响准确率
- **启发**：模型的特异行为不一定是错误，需要数据验证后再下结论

#### B3. 6 维评估体系

- **来源**：论文定义的 6 个评估维度
- **维度**：总体准确率、按任务类型、按轮次位置、按隐含意图子类型、最优率、进度率
- **启发**：benchmark 的评估维度设计本身就是分析框架——沿着作者的维度拆分，通常能发现最有意义的差异

---

## 第三部分：ECharts 图表快速参考

### 模板 1：boxplot（分组箱线图）

适用于：A1 延迟分布、任何连续变量的分组对比

```javascript
{
  tooltip: { trigger: 'item' },
  xAxis: { type: 'category', data: group_labels },
  yAxis: { type: 'value', name: unit_label },
  series: [
    {
      type: 'boxplot',
      data: boxplot_arrays,  // [[lo,q1,med,q3,hi], ...]
      itemStyle: { borderColor: primary_color }
    },
    {
      type: 'scatter',
      data: outlier_points,  // [[group_idx, value], ...]
      symbolSize: 5,
      itemStyle: { color: '#ef5350', opacity: 0.4 }
    }
  ]
}
```

### 模板 2：heatmap（2×2 矩阵）

适用于：A6 跨模型配对、任何二分类变量的交叉统计

```javascript
{
  tooltip: { formatter: p => `${p.data[2]} (${pct}%)` },
  xAxis: { type: 'category', data: col_labels },
  yAxis: { type: 'category', data: row_labels },
  visualMap: { min: 0, max: max_val, calculable: true,
    inRange: { color: ['#e8f5e9', '#1b5e20'] } },
  series: [{
    type: 'heatmap',
    data: [[col, row, value], ...],
    label: { show: true, formatter: p => `${p.data[2]}\n(${pct}%)` }
  }]
}
```

### 模板 3：双轴 bar + line

适用于：A3 思考量 vs 准确率、任何分箱统计 + 样本量展示

```javascript
{
  xAxis: { type: 'category', data: bin_labels },
  yAxis: [
    { type: 'value', name: '准确率(%)', max: 100 },
    { type: 'value', name: '样本数' }
  ],
  series: [
    { type: 'bar', yAxisIndex: 0, data: accuracies,
      label: { show: true, position: 'top', formatter: '{c}%' } },
    { type: 'line', yAxisIndex: 1, data: counts,
      label: { show: true, formatter: 'n={c}' } }
  ]
}
```

### 模板 4：彩色柱状图

适用于：A4 Session 错误分布、任何有序分类变量的分布

```javascript
{
  xAxis: { type: 'category', data: category_labels },
  yAxis: { type: 'value', name: count_label },
  series: [{
    type: 'bar',
    data: values.map((v, i) => ({
      value: v,
      itemStyle: { color: color_scale[i] }  // 渐变色标
    })),
    label: { show: true, position: 'top' }
  }]
}
```

### 模板 5：平滑折线图（area fill）

适用于：A2 Token 膨胀曲线、任何随序号变化的趋势

```javascript
{
  xAxis: { type: 'category', data: step_labels },
  yAxis: { type: 'value', name: metric_name },
  series: [{
    type: 'line', smooth: true,
    areaStyle: { opacity: 0.15 },
    data: values,
    markArea: {  // 可选：标注阈值区域
      data: [[{ yAxis: threshold, name: '阈值' }, { yAxis: max_val }]]
    }
  }]
}
```

---

## 第四部分：数据结构参考

### TurnData 通用字段

以下字段在大多数有推理轨迹的 benchmark 中都可提取：

```python
@dataclass
class TurnData:
    # 标识
    session_id: str          # session/sample 唯一 ID
    turn_idx: int            # 轮次/step 索引

    # 结果标签
    label: str               # "correct" / "error" / bench 特定值

    # 轨迹
    num_steps: int           # 推理步数
    tool_calls_per_step: list[int]  # 每步的 tool call 数量
    has_parallel: bool       # 是否有并行 tool call (count > 1)
    tool_names: list[str]    # 调用的工具函数名列表

    # Token
    total_input_tokens: int
    total_output_tokens: int
    input_tokens_per_step: list[int]
    output_tokens_per_step: list[int]

    # 延迟
    latency_per_step: list[float]
    total_latency: float

    # 推理内容
    reasoning_lengths: list[int]  # 每步 reasoning_content 的字符长度

    # 消息统计
    num_messages: int        # step_0 时的消息数
    user_msg_lengths: list[int]
    tool_msg_lengths: list[int]
```

### ModelMetrics 通用字段

```python
@dataclass
class ModelMetrics:
    model_name: str

    # 总体
    total_turns: int
    total_sessions: int
    correct_count: int       # label == "correct" 的 turn 数
    session_correct: int     # 全部 turn 都 correct 的 session 数

    # A1 延迟
    avg_latency: float
    p50_latency: float
    p95_latency: float
    avg_latency_correct: float
    avg_latency_error: float
    latency_correct_list: list[float]  # 用于 boxplot
    latency_error_list: list[float]

    # A2 Token 膨胀
    avg_input_tokens_by_step: dict[int, float]

    # A3 思考量分箱
    reasoning_bins_accuracy: dict[str, tuple[float, int]]  # {label: (acc%, count)}

    # A4 Session 错误分布
    session_error_dist: dict[int, int]       # {错误数: session数}
    session_first_error_pos: dict[int, int]  # {首错turn_idx: session数}
    consecutive_correct_dist: dict[int, int] # {连续正确轮数: session数}

    # A5 步数统计
    steps_distribution: dict[int, int]       # {步数: turn数}
    avg_steps: float

    # A7 工具使用分布
    tool_usage_counter: dict[str, int]       # {工具名: 调用次数} (most_common 排序)
    total_tool_calls: int                    # 工具调用总次数

    # A8 并行调用分布
    parallel_ratio: float                    # 并行步骤占比 (%)
    parallel_distribution: dict[int, int]    # {单步call数: 步骤数}

    # A9 Token 总量分布
    total_input_tokens_list: list[int]       # 每 turn 的总 input token
    total_output_tokens_list: list[int]      # 每 turn 的总 output token
```

### 字段映射约定

元工具脚本通过 `field_mapping` dict 适配不同 bench 的 JSONL 格式：

```python
# WildToolBench 的映射示例
WILDTOOLBENCH_MAPPING = {
    "session_id": "id",
    "results_array": "result",           # session 下的结果数组字段名
    "label_field": "action_name_label",  # 每个 result 中的标签字段
    "correct_value": "correct",          # 标签的"正确"值
    "latency_field": "latency",
    "input_tokens_field": "input_token_count",
    "output_tokens_field": "output_token_count",
    "inference_log_field": "inference_log",
    "step_prefix": "step_",
    "model_name_field": "model_name",
}

# 另一个假设的 bench 映射
OTHER_BENCH_MAPPING = {
    "session_id": "task_id",
    "results_array": "turns",
    "label_field": "score",
    "correct_value": "pass",
    "latency_field": "time_ms",         # 毫秒，需要 /1000
    "latency_unit": "ms",               # 自动转换
    ...
}
```

---

## 第五部分：分析报告模板

统计分析完成后，可用以下模板组织发现：

```markdown
# {模型名} 在 {Benchmark名} 上的统计分析

## 总体表现
- Turn 准确率: X% (n1/n2)
- Session 准确率: Y% (n3/n4)

## 关键发现

### 1. 延迟特征
- 平均延迟: Xs, P50: Ys, P95: Zs
- **发现**: correct turns 延迟 {高于/低于} error turns（Xs vs Ys）
- **解读**: {原因分析}

### 2. Token 效率
- 上下文膨胀率: Step 0 平均 X tokens → Step N 平均 Y tokens（增长 Z%）
- **发现**: {是否触及 context window}

### 3. 思考量效率
- 最优思考区间: {区间}（准确率 X%）
- **发现**: {过度思考/思考不足的证据}

### 4. 稳定性分析
- Session 全对率: X%, 全错率: Y%
- 首错主要集中在 Turn {N}
- **发现**: {两极分化/渐进衰减}

### 5. [跨模型对比] (如有)
- 共同难题: N 个 turn（X%）
- 模型 A 独有优势: M 个 turn
- **发现**: {互补性/同质性}

## Bench 特有指标
- {特有指标1}: 值
- {特有指标2}: 值
```
