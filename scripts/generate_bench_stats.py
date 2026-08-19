#!/usr/bin/env python3
"""通用 Benchmark 结果统计分析元工具.

从任意结果 JSONL 计算 6 类通用指标并生成 ECharts 可视化。
通过 field_mapping 适配不同 benchmark 的 JSONL 格式。
支持三种输出格式：HTML（交互式）、PNG（通过 Node.js SSR）、或同时输出两者。

用法:
    # 单模型分析（默认 HTML 输出）
    python3 generate_bench_stats.py -f result.jsonl -n ModelA

    # 双模型对比
    python3 generate_bench_stats.py -f m1.jsonl m2.jsonl -n ModelA ModelB

    # 输出 PNG（需要 Node.js + echarts + canvas 依赖）
    python3 generate_bench_stats.py -f result.jsonl -n ModelA --format png

    # 同时输出 HTML 和 PNG
    python3 generate_bench_stats.py -f result.jsonl -n ModelA --format both

    # 自定义字段映射
    python3 generate_bench_stats.py -f result.jsonl -n Model --mapping custom_mapping.json

    # 指定输出目录
    python3 generate_bench_stats.py -f result.jsonl -n Model -o ./reports/

方法论参考: references/metrics-methodology.md
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import statistics
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# ─────────────────────────────────────────────
# 默认字段映射（WildToolBench 格式）
# ─────────────────────────────────────────────

DEFAULT_MAPPING = {
    "session_id": "id",
    "results_array": "result",
    "label_field": "action_name_label",
    "correct_value": "correct",
    "latency_field": "latency",
    "latency_unit": "s",  # "s" or "ms"
    "input_tokens_field": "input_token_count",
    "output_tokens_field": "output_token_count",
    "inference_log_field": "inference_log",
    "step_prefix": "step_",
    "model_name_field": "model_name",
    "optimal_field": "is_optimal",  # bench-specific, optional
    # flat 结构支持
    "structure_type": "nested",     # "nested" (session→results[]) | "flat" (每条=1 task)
    "score_field": None,            # flat 用: 浮点评分字段名 (如 "coverage_score")
    "correct_threshold": None,      # flat 用: score >= threshold 视为 correct
    "trajectory_field": None,       # flat 用: 工具调用轨迹字段名 (list[dict])
}

ECHARTS_CDN = "https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"


# ─────────────────────────────────────────────
# 数据结构
# ─────────────────────────────────────────────

@dataclass
class TurnData:
    """通用 turn 级数据."""

    session_id: str
    turn_idx: int
    label: str  # "correct" / "error" etc.
    num_steps: int
    # token
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    input_tokens_per_step: list = field(default_factory=list)
    output_tokens_per_step: list = field(default_factory=list)
    # latency
    latency_per_step: list = field(default_factory=list)
    total_latency: float = 0.0
    # reasoning
    reasoning_lengths: list = field(default_factory=list)
    avg_reasoning_len: float = 0.0
    # trajectory
    tool_calls_per_step: list = field(default_factory=list)
    has_parallel: bool = False
    tool_names: list = field(default_factory=list)
    # bench-specific extras (dict for extensibility)
    extras: dict = field(default_factory=dict)


@dataclass
class ModelMetrics:
    """通用模型级聚合指标."""

    model_name: str
    total_turns: int = 0
    total_sessions: int = 0
    correct_count: int = 0
    session_correct: int = 0
    # A1: latency
    avg_latency: float = 0.0
    p50_latency: float = 0.0
    p95_latency: float = 0.0
    avg_latency_correct: float = 0.0
    avg_latency_error: float = 0.0
    latency_correct_list: list = field(default_factory=list)
    latency_error_list: list = field(default_factory=list)
    # A2: token inflation
    avg_input_tokens_by_step: dict = field(default_factory=dict)
    # A3: reasoning bins
    reasoning_bins_accuracy: dict = field(default_factory=dict)
    # A4: session error distribution
    session_error_dist: dict = field(default_factory=dict)
    session_first_error_pos: dict = field(default_factory=dict)
    consecutive_correct_dist: dict = field(default_factory=dict)
    # A5: steps
    steps_distribution: dict = field(default_factory=dict)
    avg_steps: float = 0.0
    # per turn position
    per_turn_position: dict = field(default_factory=dict)
    # A7: tool usage
    tool_usage_counter: dict = field(default_factory=dict)
    total_tool_calls: int = 0
    # A8: parallel tool calls
    parallel_ratio: float = 0.0
    parallel_distribution: dict = field(default_factory=dict)
    # A9: token total distribution
    total_input_tokens_list: list = field(default_factory=list)
    total_output_tokens_list: list = field(default_factory=list)


# ─────────────────────────────────────────────
# 解析
# ─────────────────────────────────────────────

def parse_result_jsonl(path: str, mapping: dict) -> tuple[list[TurnData], list[dict]]:
    """从 JSONL 解析 turn 数据.

    根据 mapping["structure_type"] 选择解析策略:
    - "nested": session → results[] → per-turn (WildToolBench 等)
    - "flat": 每条 JSONL = 一个 task/turn (MCP-Atlas 等)

    Args:
        path: JSONL 文件路径
        mapping: 字段映射 dict，定义如何从该 bench 的格式中提取通用字段

    Returns:
        (turns, raw_sessions)
    """
    structure = mapping.get("structure_type", "nested")
    if structure == "flat":
        return _parse_flat_jsonl(path, mapping)
    return _parse_nested_jsonl(path, mapping)


def _parse_nested_jsonl(path: str, mapping: dict) -> tuple[list[TurnData], list[dict]]:
    """解析嵌套结构 JSONL: 每条 = 一个 session，session 内有 results[]."""
    turns = []
    sessions = []
    latency_divisor = 1000.0 if mapping.get("latency_unit") == "ms" else 1.0

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            session = json.loads(line)
            sessions.append(session)
            sid = session.get(mapping["session_id"], f"unknown_{len(sessions)}")

            results = session.get(mapping["results_array"], [])
            for ti, result in enumerate(results):
                # label
                label_val = result.get(mapping["label_field"], "error")
                label = "correct" if str(label_val) == mapping["correct_value"] else "error"

                # latency
                raw_latency = result.get(mapping["latency_field"], [])
                latency_per_step = [v / latency_divisor for v in raw_latency]
                total_latency = sum(latency_per_step)

                # tokens
                input_toks = result.get(mapping["input_tokens_field"], [])
                output_toks = result.get(mapping["output_tokens_field"], [])

                # inference log → steps, reasoning
                log = result.get(mapping["inference_log_field"], {})
                prefix = mapping.get("step_prefix", "step_")
                step_keys = sorted(
                    [k for k in log if k.startswith(prefix)],
                    key=lambda x: int(x.split("_")[-1]),
                )
                num_steps = len(step_keys) if step_keys else max(1, len(raw_latency))

                reasoning_lens = []
                tc_per_step = []
                has_parallel = False
                tool_names = []
                for sk in step_keys:
                    step = log[sk]
                    out = step.get("inference_output", {})
                    # reasoning
                    rc = out.get("reasoning_content")
                    reasoning_lens.append(len(rc) if rc else 0)
                    # tool calls
                    tcs = out.get("tool_calls")
                    tc_count = len(tcs) if tcs else 0
                    tc_per_step.append(tc_count)
                    if tc_count > 1:
                        has_parallel = True
                    # tool names
                    if tcs:
                        for tc in tcs:
                            func = tc.get("function", {})
                            tool_names.append(func.get("name", "unknown"))

                avg_rl = statistics.mean(reasoning_lens) if reasoning_lens else 0

                # extras (bench-specific fields)
                extras = {}
                opt_field = mapping.get("optimal_field")
                if opt_field and opt_field in result:
                    extras["is_optimal"] = result[opt_field]

                td = TurnData(
                    session_id=sid,
                    turn_idx=ti,
                    label=label,
                    num_steps=num_steps,
                    total_input_tokens=sum(input_toks),
                    total_output_tokens=sum(output_toks),
                    input_tokens_per_step=input_toks,
                    output_tokens_per_step=output_toks,
                    latency_per_step=latency_per_step,
                    total_latency=total_latency,
                    reasoning_lengths=reasoning_lens,
                    avg_reasoning_len=avg_rl,
                    tool_calls_per_step=tc_per_step,
                    has_parallel=has_parallel,
                    tool_names=tool_names,
                    extras=extras,
                )
                turns.append(td)

    return turns, sessions


def _parse_flat_jsonl(path: str, mapping: dict) -> tuple[list[TurnData], list[dict]]:
    """解析扁平结构 JSONL: 每条 = 一个 task，评分在顶层."""
    turns = []
    records = []
    latency_divisor = 1000.0 if mapping.get("latency_unit") == "ms" else 1.0

    score_field = mapping.get("score_field")
    threshold = mapping.get("correct_threshold")
    traj_field = mapping.get("trajectory_field")

    with open(path) as f:
        for idx, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            records.append(record)
            sid = record.get(mapping["session_id"], f"unknown_{idx}")

            # label 判定: score+threshold 优先，否则用 label_field+correct_value
            if score_field and threshold is not None:
                try:
                    score_val = float(record.get(score_field, 0))
                    label = "correct" if score_val >= float(threshold) else "error"
                except (ValueError, TypeError):
                    label = "error"
            else:
                label_val = record.get(mapping.get("label_field", ""), "error")
                label = "correct" if str(label_val) == mapping.get("correct_value", "correct") else "error"

            # latency: 可能是 float (总延迟) 或 list (逐步)
            raw_lat = record.get(mapping.get("latency_field", ""), 0)
            if isinstance(raw_lat, list):
                latency_per_step = [v / latency_divisor for v in raw_lat]
                total_latency = sum(latency_per_step)
            elif isinstance(raw_lat, (int, float)):
                total_latency = raw_lat / latency_divisor
                latency_per_step = [total_latency]
            else:
                total_latency = 0.0
                latency_per_step = []

            # tokens: 可能不存在
            input_toks_raw = record.get(mapping.get("input_tokens_field", ""), [])
            output_toks_raw = record.get(mapping.get("output_tokens_field", ""), [])
            if isinstance(input_toks_raw, list):
                input_toks = input_toks_raw
            elif isinstance(input_toks_raw, (int, float)):
                input_toks = [int(input_toks_raw)]
            else:
                input_toks = []
            if isinstance(output_toks_raw, list):
                output_toks = output_toks_raw
            elif isinstance(output_toks_raw, (int, float)):
                output_toks = [int(output_toks_raw)]
            else:
                output_toks = []

            # trajectory: 从 trajectory 字段提取 tool call 信息
            tool_names = []
            tc_per_step = []
            has_parallel = False
            num_steps = 1
            reasoning_lens = []

            if traj_field and traj_field in record:
                traj = record[traj_field]
                if isinstance(traj, list):
                    num_steps = max(1, len(traj))
                    for entry in traj:
                        if isinstance(entry, dict):
                            tn = entry.get("tool_name") or entry.get("name") or entry.get("function_name", "")
                            if tn:
                                tool_names.append(tn)
                            tc_per_step.append(1)  # flat trajectory 通常每步 1 个 tool call
            else:
                # 尝试从 inference_log 提取 (如果存在)
                log_field = mapping.get("inference_log_field", "")
                log = record.get(log_field, {})
                if isinstance(log, dict) and log:
                    prefix = mapping.get("step_prefix", "step_")
                    step_keys = sorted(
                        [k for k in log if k.startswith(prefix)],
                        key=lambda x: int(x.split("_")[-1]),
                    )
                    num_steps = len(step_keys) if step_keys else 1
                    for sk in step_keys:
                        step = log[sk]
                        out = step.get("inference_output", {})
                        rc = out.get("reasoning_content")
                        reasoning_lens.append(len(rc) if rc else 0)
                        tcs = out.get("tool_calls")
                        tc_count = len(tcs) if tcs else 0
                        tc_per_step.append(tc_count)
                        if tc_count > 1:
                            has_parallel = True
                        if tcs:
                            for tc in tcs:
                                func = tc.get("function", {})
                                tool_names.append(func.get("name", "unknown"))

            avg_rl = statistics.mean(reasoning_lens) if reasoning_lens else 0

            # extras
            extras = {}
            if score_field and score_field in record:
                extras["score"] = record[score_field]
            opt_field = mapping.get("optimal_field")
            if opt_field and opt_field in record:
                extras["is_optimal"] = record[opt_field]

            td = TurnData(
                session_id=str(sid),
                turn_idx=0,
                label=label,
                num_steps=num_steps,
                total_input_tokens=sum(input_toks),
                total_output_tokens=sum(output_toks),
                input_tokens_per_step=input_toks,
                output_tokens_per_step=output_toks,
                latency_per_step=latency_per_step,
                total_latency=total_latency,
                reasoning_lengths=reasoning_lens,
                avg_reasoning_len=avg_rl,
                tool_calls_per_step=tc_per_step,
                has_parallel=has_parallel,
                tool_names=tool_names,
                extras=extras,
            )
            turns.append(td)

    return turns, records


# ─────────────────────────────────────────────
# 计算
# ─────────────────────────────────────────────

def compute_universal_metrics(turns: list[TurnData], sessions: list[dict],
                              mapping: dict) -> ModelMetrics:
    """计算 A1-A5 通用指标."""
    structure = mapping.get("structure_type", "nested")
    model_field = mapping.get("model_name_field") or "model_name"
    model_name = sessions[0].get(model_field, "unknown") if sessions else "unknown"
    m = ModelMetrics(model_name=model_name)
    m.total_turns = len(turns)
    m.total_sessions = len(sessions)

    correct_val = mapping.get("correct_value")
    results_key = mapping.get("results_array")
    label_key = mapping.get("label_field")

    m.correct_count = sum(1 for t in turns if t.label == "correct")

    if structure == "flat":
        # flat: 每条 JSONL = 1 session = 1 turn，session 准确率 = turn 准确率
        # 按 session_id 分组，session 内全部 correct 才算 session correct
        from collections import defaultdict
        session_turns: dict[str, list[TurnData]] = defaultdict(list)
        for t in turns:
            session_turns[t.session_id].append(t)
        m.total_sessions = len(session_turns)
        m.session_correct = sum(
            1 for ts in session_turns.values()
            if all(t.label == "correct" for t in ts)
        )
    else:
        # nested: 用原始 session dict 的 results_array 判断
        m.session_correct = sum(
            1 for s in sessions
            if results_key and all(
                str(r.get(label_key)) == correct_val
                for r in s.get(results_key, [])
            )
        )

    # A1: Latency
    all_latencies = [t.total_latency for t in turns if t.total_latency > 0]
    if all_latencies:
        m.avg_latency = statistics.mean(all_latencies)
        m.p50_latency = statistics.median(all_latencies)
        sorted_lat = sorted(all_latencies)
        p95_idx = int(math.ceil(0.95 * len(sorted_lat))) - 1
        m.p95_latency = sorted_lat[min(p95_idx, len(sorted_lat) - 1)]

    m.latency_correct_list = [t.total_latency for t in turns
                               if t.label == "correct" and t.total_latency > 0]
    m.latency_error_list = [t.total_latency for t in turns
                             if t.label != "correct" and t.total_latency > 0]
    m.avg_latency_correct = (statistics.mean(m.latency_correct_list)
                              if m.latency_correct_list else 0)
    m.avg_latency_error = (statistics.mean(m.latency_error_list)
                            if m.latency_error_list else 0)

    # A2: Token inflation per step
    step_buckets: dict[int, list] = {}
    for t in turns:
        for si, tok in enumerate(t.input_tokens_per_step):
            step_buckets.setdefault(si, []).append(tok)
    for si, vals in step_buckets.items():
        m.avg_input_tokens_by_step[si] = statistics.mean(vals)

    # A3: Reasoning bins → accuracy
    bins = [
        (0, 0, "No CoT"),
        (1, 200, "1-200"),
        (201, 500, "201-500"),
        (501, 1000, "501-1000"),
        (1001, float("inf"), "1000+"),
    ]
    for lo, hi, label in bins:
        bin_turns = [t for t in turns if lo <= t.avg_reasoning_len <= hi]
        if bin_turns:
            acc = sum(1 for bt in bin_turns if bt.label == "correct") / len(bin_turns) * 100
            m.reasoning_bins_accuracy[label] = (round(acc, 1), len(bin_turns))
        else:
            m.reasoning_bins_accuracy[label] = (0, 0)

    # A4: Session error distribution
    session_groups: dict[str, list[TurnData]] = {}
    for t in turns:
        session_groups.setdefault(t.session_id, []).append(t)
    for sid, s_turns in session_groups.items():
        s_sorted = sorted(s_turns, key=lambda x: x.turn_idx)
        error_count = sum(1 for st in s_sorted if st.label != "correct")
        m.session_error_dist[error_count] = m.session_error_dist.get(error_count, 0) + 1
        for st in s_sorted:
            if st.label != "correct":
                m.session_first_error_pos[st.turn_idx] = (
                    m.session_first_error_pos.get(st.turn_idx, 0) + 1
                )
                break
        streak = 0
        for st in s_sorted:
            if st.label == "correct":
                streak += 1
            else:
                break
        m.consecutive_correct_dist[streak] = m.consecutive_correct_dist.get(streak, 0) + 1

    # A5: Steps distribution
    all_steps = [t.num_steps for t in turns]
    m.avg_steps = statistics.mean(all_steps) if all_steps else 0
    m.steps_distribution = dict(Counter(all_steps))

    # A7: Tool usage distribution
    tool_counter = Counter()
    for t in turns:
        for name in t.tool_names:
            tool_counter[name] += 1
    m.tool_usage_counter = dict(tool_counter.most_common())
    m.total_tool_calls = sum(tool_counter.values())

    # A8: Parallel tool calls
    all_tc_counts = []
    for t in turns:
        all_tc_counts.extend(t.tool_calls_per_step)
    if all_tc_counts:
        parallel_steps = sum(1 for c in all_tc_counts if c > 1)
        m.parallel_ratio = round(parallel_steps / len(all_tc_counts) * 100, 1)
        m.parallel_distribution = dict(Counter(all_tc_counts))

    # A9: Token total distribution
    m.total_input_tokens_list = [t.total_input_tokens for t in turns
                                  if t.total_input_tokens > 0]
    m.total_output_tokens_list = [t.total_output_tokens for t in turns
                                   if t.total_output_tokens > 0]

    # Per turn position accuracy
    max_turn = max((t.turn_idx for t in turns), default=0)
    for pos in range(max_turn + 1):
        pos_turns = [t for t in turns if t.turn_idx == pos]
        correct = sum(1 for t in pos_turns if t.label == "correct")
        m.per_turn_position[pos] = correct / len(pos_turns) * 100 if pos_turns else 0

    return m


def compute_cross_model_pairing(turns1: list[TurnData],
                                 turns2: list[TurnData]) -> dict:
    """A6: 跨模型配对分析.

    Returns:
        {
            "both_correct": int, "m1_only_error": int,
            "m2_only_error": int, "both_error": int,
            "total": int, "kappa": float
        }
    """
    idx1 = {(t.session_id, t.turn_idx): t for t in turns1}
    idx2 = {(t.session_id, t.turn_idx): t for t in turns2}
    common_keys = set(idx1.keys()) & set(idx2.keys())

    both_correct = 0
    m1_only_error = 0
    m2_only_error = 0
    both_error = 0

    for key in common_keys:
        l1 = idx1[key].label
        l2 = idx2[key].label
        if l1 == "correct" and l2 == "correct":
            both_correct += 1
        elif l1 == "correct" and l2 != "correct":
            m1_only_error += 1
        elif l1 != "correct" and l2 == "correct":
            m2_only_error += 1
        else:
            both_error += 1

    total = len(common_keys)

    # Cohen's Kappa
    kappa = 0.0
    if total > 0:
        p_o = (both_correct + both_error) / total
        p_m1c = (both_correct + m1_only_error) / total
        p_m2c = (both_correct + m2_only_error) / total
        p_e = p_m1c * p_m2c + (1 - p_m1c) * (1 - p_m2c)
        kappa = (p_o - p_e) / (1 - p_e) if p_e < 1 else 0

    return {
        "both_correct": both_correct,
        "m1_only_error": m1_only_error,
        "m2_only_error": m2_only_error,
        "both_error": both_error,
        "total": total,
        "kappa": round(kappa, 3),
    }


# ─────────────────────────────────────────────
# Boxplot 辅助
# ─────────────────────────────────────────────

def calc_boxplot(data: list) -> list:
    """计算 5 数概括: [lo_whisker, Q1, median, Q3, hi_whisker]."""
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


def get_outliers(data: list, bp: list) -> list:
    """获取超出 whisker 范围的离群点."""
    if not data:
        return []
    return [round(v, 2) for v in data if v < bp[0] or v > bp[4]]


# ─────────────────────────────────────────────
# ECharts Option 构建（与 HTML 解耦）
# ─────────────────────────────────────────────

def build_single_model_options(metrics: ModelMetrics, turns: list[TurnData],
                                color: str = "#5470c6") -> list[dict]:
    """构建单模型所有图表的 ECharts option dict 列表.

    Returns:
        list of {"id": str, "title": str, "width": int, "height": int, "option": dict}
    """
    charts = []

    # V1: Latency boxplot
    bp_c = calc_boxplot(metrics.latency_correct_list)
    bp_e = calc_boxplot(metrics.latency_error_list)
    ol_c = get_outliers(metrics.latency_correct_list, bp_c)[:50]
    ol_e = get_outliers(metrics.latency_error_list, bp_e)[:50]

    charts.append({
        "id": "boxLatency",
        "title": "V1. 延迟分布: Correct vs Error",
        "width": 600,
        "height": 400,
        "option": {
            "tooltip": {"trigger": "item"},
            "xAxis": {"type": "category", "data": ["Correct", "Error"]},
            "yAxis": {"type": "value", "name": "Latency (s)"},
            "series": [
                {
                    "type": "boxplot",
                    "data": [bp_c, bp_e],
                    "itemStyle": {"borderColor": color},
                },
                {
                    "type": "scatter",
                    "data": [[0, v] for v in ol_c] + [[1, v] for v in ol_e],
                    "symbolSize": 5,
                    "itemStyle": {"color": "#ef5350", "opacity": 0.4},
                },
            ],
        },
    })

    # V2: Token inflation
    tk_cats = sorted(metrics.avg_input_tokens_by_step.keys())
    tk_vals = [round(metrics.avg_input_tokens_by_step[k]) for k in tk_cats]
    tk_labels = [f"Step {k}" for k in tk_cats]

    charts.append({
        "id": "lineTokenInflation",
        "title": "V2. 逐步 Input Token 膨胀",
        "width": 600,
        "height": 400,
        "option": {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": tk_labels},
            "yAxis": {"type": "value", "name": "Avg Input Tokens"},
            "series": [{
                "type": "line",
                "smooth": True,
                "data": tk_vals,
                "areaStyle": {"opacity": 0.15, "color": color},
                "lineStyle": {"color": color},
                "itemStyle": {"color": color},
            }],
        },
    })

    # V3: Reasoning bins
    rb_keys = list(metrics.reasoning_bins_accuracy.keys())
    rb_accs = [metrics.reasoning_bins_accuracy[k][0] for k in rb_keys]
    rb_counts = [metrics.reasoning_bins_accuracy[k][1] for k in rb_keys]

    charts.append({
        "id": "barReasoningAcc",
        "title": "V3. 思考长度 vs 准确率",
        "width": 600,
        "height": 400,
        "option": {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": rb_keys},
            "yAxis": [
                {"type": "value", "name": "Accuracy (%)", "max": 100},
                {"type": "value", "name": "Count"},
            ],
            "series": [
                {
                    "type": "bar",
                    "yAxisIndex": 0,
                    "data": rb_accs,
                    "itemStyle": {"color": color},
                    "label": {"show": True, "position": "top", "formatter": "{c}%"},
                },
                {
                    "type": "line",
                    "yAxisIndex": 1,
                    "data": rb_counts,
                    "lineStyle": {"color": "#ff7043"},
                    "itemStyle": {"color": "#ff7043"},
                    "label": {"show": True, "formatter": "n={c}"},
                },
            ],
        },
    })

    # V4: Session error dist
    max_err = max(metrics.session_error_dist.keys()) if metrics.session_error_dist else 0
    sed_cats = list(range(max_err + 1))
    sed_vals = [metrics.session_error_dist.get(k, 0) for k in sed_cats]
    sed_labels = [f"{k} errors" for k in sed_cats]
    sed_colors = ["#43a047", "#66bb6a", "#ffa726", "#ef5350", "#c62828", "#880e4f", "#4a148c"]

    charts.append({
        "id": "barSessionErr",
        "title": "V4. Session 错误 Turn 数分布",
        "width": 600,
        "height": 400,
        "option": {
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": sed_labels},
            "yAxis": {"type": "value", "name": "Sessions"},
            "series": [{
                "type": "bar",
                "data": [
                    {"value": v, "itemStyle": {"color": sed_colors[i] if i < len(sed_colors) else "#999"}}
                    for i, v in enumerate(sed_vals)
                ],
                "label": {"show": True, "position": "top"},
            }],
        },
    })

    # V5: Turn × Steps scatter
    rng = random.Random(42)
    sc_correct = []
    sc_error = []
    for t in turns:
        jitter = (rng.random() - 0.5) * 0.6
        pt = [round(t.turn_idx + jitter, 3), t.num_steps]
        if t.label == "correct":
            sc_correct.append(pt)
        else:
            sc_error.append(pt)

    max_turn_idx = max((t.turn_idx for t in turns), default=3)
    charts.append({
        "id": "scatterSteps",
        "title": "Turn × 步数 散点图",
        "width": 1200,
        "height": 500,
        "option": {
            "tooltip": {"trigger": "item"},
            "xAxis": {"type": "value", "name": "Turn", "min": -0.5, "max": max_turn_idx + 0.5},
            "yAxis": {"type": "value", "name": "Steps"},
            "legend": {"data": ["Correct", "Error"]},
            "series": [
                {
                    "name": "Correct",
                    "type": "scatter",
                    "data": sc_correct[:500],
                    "symbolSize": 6,
                    "itemStyle": {"color": "#43a047", "opacity": 0.5},
                },
                {
                    "name": "Error",
                    "type": "scatter",
                    "data": sc_error[:500],
                    "symbolSize": 6,
                    "itemStyle": {"color": "#e53935", "opacity": 0.5},
                },
            ],
        },
    })

    # A7: Tool Usage Distribution (horizontal bar, top 20)
    tool_items = list(metrics.tool_usage_counter.items())[:20]
    if tool_items:
        tu_names = [item[0] for item in reversed(tool_items)]
        tu_counts = [item[1] for item in reversed(tool_items)]
        charts.append({
            "id": "barToolUsage",
            "title": "A7. 工具使用次数分布 (Top 20)",
            "width": 600,
            "height": max(300, len(tu_names) * 24 + 80),
            "option": {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"left": "35%", "right": "10%", "top": 30, "bottom": 30},
                "xAxis": {"type": "value", "name": "调用次数"},
                "yAxis": {"type": "category", "data": tu_names,
                          "axisLabel": {"fontSize": 11, "width": 180, "overflow": "truncate"}},
                "series": [{
                    "type": "bar",
                    "data": tu_counts,
                    "itemStyle": {"color": color},
                    "label": {"show": True, "position": "right", "fontSize": 11},
                }],
            },
        })

    # A8: Parallel Tool Call Distribution (per-step tool call count)
    pd_data = metrics.parallel_distribution
    if pd_data:
        # Bucket: 0, 1, 2, 3, 4+
        pd_labels = ["0 calls", "1 call", "2 calls", "3 calls", "4+ calls"]
        pd_vals = [
            pd_data.get(0, 0),
            pd_data.get(1, 0),
            pd_data.get(2, 0),
            pd_data.get(3, 0),
            sum(v for k, v in pd_data.items() if k >= 4),
        ]
        pd_colors = ["#bdbdbd", color, "#66bb6a", "#ffa726", "#ef5350"]
        total_steps = sum(pd_vals)
        charts.append({
            "id": "barParallel",
            "title": f"A8. 单步工具调用数量分布 (并行率 {metrics.parallel_ratio:.1f}%)",
            "width": 600,
            "height": 400,
            "option": {
                "tooltip": {
                    "trigger": "axis",
                    "formatter": "{b}: {c} 步",
                },
                "xAxis": {"type": "category", "data": pd_labels},
                "yAxis": {"type": "value", "name": "步数"},
                "series": [{
                    "type": "bar",
                    "data": [
                        {"value": v, "itemStyle": {"color": pd_colors[i]}}
                        for i, v in enumerate(pd_vals)
                    ],
                    "label": {
                        "show": True, "position": "top",
                        "formatter": "{c}",
                    },
                }],
            },
        })

    # A9: Token Total Distribution (boxplot: input/output × correct/error)
    inp_correct = [t.total_input_tokens for t in turns
                   if t.label == "correct" and t.total_input_tokens > 0]
    inp_error = [t.total_input_tokens for t in turns
                 if t.label != "correct" and t.total_input_tokens > 0]
    out_correct = [t.total_output_tokens for t in turns
                   if t.label == "correct" and t.total_output_tokens > 0]
    out_error = [t.total_output_tokens for t in turns
                 if t.label != "correct" and t.total_output_tokens > 0]

    bp_ic = calc_boxplot(inp_correct)
    bp_ie = calc_boxplot(inp_error)
    bp_oc = calc_boxplot(out_correct)
    bp_oe = calc_boxplot(out_error)

    ol_ic = get_outliers(inp_correct, bp_ic)[:30]
    ol_ie = get_outliers(inp_error, bp_ie)[:30]
    ol_oc = get_outliers(out_correct, bp_oc)[:30]
    ol_oe = get_outliers(out_error, bp_oe)[:30]

    avg_inp = round(statistics.mean(metrics.total_input_tokens_list)) if metrics.total_input_tokens_list else 0
    avg_out = round(statistics.mean(metrics.total_output_tokens_list)) if metrics.total_output_tokens_list else 0

    charts.append({
        "id": "boxTokenTotal",
        "title": f"A9. Token 总量分布 (平均 Input: {avg_inp:,} / Output: {avg_out:,})",
        "width": 1200,
        "height": 450,
        "option": {
            "tooltip": {"trigger": "item"},
            "xAxis": {
                "type": "category",
                "data": ["Input\n(Correct)", "Input\n(Error)",
                         "Output\n(Correct)", "Output\n(Error)"],
            },
            "yAxis": {"type": "value", "name": "Tokens"},
            "series": [
                {
                    "type": "boxplot",
                    "data": [bp_ic, bp_ie, bp_oc, bp_oe],
                    "itemStyle": {"borderColor": color},
                },
                {
                    "type": "scatter",
                    "data": (
                        [[0, v] for v in ol_ic] + [[1, v] for v in ol_ie]
                        + [[2, v] for v in ol_oc] + [[3, v] for v in ol_oe]
                    ),
                    "symbolSize": 4,
                    "itemStyle": {"color": "#ef5350", "opacity": 0.3},
                },
            ],
        },
    })

    return charts


def build_comparison_options(m1: ModelMetrics, m2: ModelMetrics,
                              turns1: list[TurnData], turns2: list[TurnData],
                              color1: str = "#5470c6",
                              color2: str = "#91cc75") -> list[dict]:
    """构建双模型对比的 ECharts option dict 列表."""
    charts = []
    pairing = compute_cross_model_pairing(turns1, turns2)
    total = pairing["total"]
    bc = pairing["both_correct"]
    m1o = pairing["m1_only_error"]
    m2o = pairing["m2_only_error"]
    be = pairing["both_error"]
    max_val = max(bc, m1o, m2o, be, 1)

    # V6: Heatmap
    charts.append({
        "id": "heatPaired",
        "title": "V6. 跨模型配对分析",
        "width": 600,
        "height": 450,
        "option": {
            "tooltip": {},
            "xAxis": {"type": "category", "data": [f"{m2.model_name} Correct", f"{m2.model_name} Error"], "position": "top"},
            "yAxis": {"type": "category", "data": [f"{m1.model_name} Error", f"{m1.model_name} Correct"]},
            "visualMap": {
                "min": 0, "max": max_val, "calculable": True,
                "orient": "horizontal", "left": "center", "bottom": 10,
                "inRange": {"color": ["#e8f5e9", "#1b5e20"]},
            },
            "series": [{
                "type": "heatmap",
                "data": [[0, 1, bc], [1, 1, m1o], [0, 0, m2o], [1, 0, be]],
                "label": {"show": True, "fontSize": 16},
            }],
        },
        "extra": {"pairing": pairing},
    })

    # V7: Latency boxplot comparison
    bp_c1 = calc_boxplot(m1.latency_correct_list)
    bp_e1 = calc_boxplot(m1.latency_error_list)
    bp_c2 = calc_boxplot(m2.latency_correct_list)
    bp_e2 = calc_boxplot(m2.latency_error_list)

    charts.append({
        "id": "boxLatencyComp",
        "title": "V7. 延迟对比",
        "width": 600,
        "height": 450,
        "option": {
            "tooltip": {"trigger": "item"},
            "xAxis": {
                "type": "category",
                "data": [
                    f"{m1.model_name}\nCorrect", f"{m1.model_name}\nError",
                    f"{m2.model_name}\nCorrect", f"{m2.model_name}\nError",
                ],
            },
            "yAxis": {"type": "value", "name": "Latency (s)"},
            "series": [{
                "type": "boxplot",
                "data": [bp_c1, bp_e1, bp_c2, bp_e2],
                "itemStyle": {"borderColor": "#5470c6"},
            }],
        },
    })

    # V8: Session error dist comparison
    all_err_keys = sorted(set(m1.session_error_dist.keys()) | set(m2.session_error_dist.keys()))
    sed_labels = [f"{k} errors" for k in all_err_keys]
    sed_m1 = [m1.session_error_dist.get(k, 0) for k in all_err_keys]
    sed_m2 = [m2.session_error_dist.get(k, 0) for k in all_err_keys]

    charts.append({
        "id": "barSessionErrComp",
        "title": "V8. Session 错误分布对比",
        "width": 1200,
        "height": 400,
        "option": {
            "tooltip": {"trigger": "axis"},
            "legend": {"data": [m1.model_name, m2.model_name]},
            "xAxis": {"type": "category", "data": sed_labels},
            "yAxis": {"type": "value", "name": "Sessions"},
            "series": [
                {"name": m1.model_name, "type": "bar", "data": sed_m1, "itemStyle": {"color": color1}},
                {"name": m2.model_name, "type": "bar", "data": sed_m2, "itemStyle": {"color": color2}},
            ],
        },
    })

    return charts


# ─────────────────────────────────────────────
# JSON 导出（供 Node.js SSR 使用）
# ─────────────────────────────────────────────

def export_chart_options_json(charts: list[dict], output_dir: Path, prefix: str = ""):
    """将图表 option 导出为 JSON 文件，供 render_charts.js 消费.

    每个 chart 导出为 {prefix}{id}.json，包含 option + width + height。
    同时生成 manifest.json 索引全部图表。
    """
    manifest = []
    for chart in charts:
        chart_file = f"{prefix}{chart['id']}.json"
        chart_path = output_dir / chart_file
        export_data = {
            "id": chart["id"],
            "title": chart["title"],
            "width": chart.get("width", 800),
            "height": chart.get("height", 400),
            "option": chart["option"],
        }
        chart_path.write_text(json.dumps(export_data, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest.append({
            "id": chart["id"],
            "title": chart["title"],
            "file": chart_file,
            "png": f"{prefix}{chart['id']}.png",
            "width": chart.get("width", 800),
            "height": chart.get("height", 400),
        })

    manifest_path = output_dir / f"{prefix}manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Exported {len(charts)} chart option JSONs → {output_dir}/")
    return manifest


# ─────────────────────────────────────────────
# Node.js SSR 调用
# ─────────────────────────────────────────────

def render_png_via_nodejs(output_dir: Path, prefix: str = ""):
    """调用 render_charts.js 将 JSON option 渲染为 PNG.

    要求 Node.js 已安装，且 echarts + canvas 包可用。
    """
    script_dir = Path(__file__).parent
    render_script = script_dir / "render_charts.js"

    if not render_script.exists():
        print(f"[ERROR] render_charts.js not found at {render_script}")
        print("  Please ensure render_charts.js is in the same directory as this script.")
        return False

    # 检查 node 是否可用
    if not shutil.which("node"):
        print("[ERROR] Node.js not found. Install Node.js to use PNG output.")
        return False

    manifest_path = output_dir / f"{prefix}manifest.json"
    if not manifest_path.exists():
        print(f"[ERROR] Manifest not found: {manifest_path}")
        return False

    cmd = ["node", str(render_script), str(output_dir), prefix]
    print(f"[INFO] Rendering PNGs via Node.js SSR...")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode == 0:
            print(result.stdout.strip() if result.stdout.strip() else "[OK] PNG rendering complete.")
            return True
        else:
            print(f"[ERROR] render_charts.js failed (exit {result.returncode}):")
            print(result.stderr[:500] if result.stderr else "(no stderr)")
            return False
    except subprocess.TimeoutExpired:
        print("[ERROR] render_charts.js timed out (120s)")
        return False
    except FileNotFoundError:
        print("[ERROR] Could not execute render_charts.js")
        return False


# ─────────────────────────────────────────────
# HTML 生成（消费 chart options）
# ─────────────────────────────────────────────

def generate_single_model_html(metrics: ModelMetrics, turns: list[TurnData],
                                output_path: str, color: str = "#5470c6"):
    """生成单模型统计 HTML（含 5 个通用图表 + 汇总表）."""
    charts = build_single_model_options(metrics, turns, color)
    turn_acc = metrics.correct_count / metrics.total_turns * 100 if metrics.total_turns else 0
    session_acc = metrics.session_correct / metrics.total_sessions * 100 if metrics.total_sessions else 0
    avg_in_tok = f"{sum(metrics.total_input_tokens_list) / len(metrics.total_input_tokens_list):.0f}" if metrics.total_input_tokens_list else "N/A"
    avg_out_tok = f"{sum(metrics.total_output_tokens_list) / len(metrics.total_output_tokens_list):.0f}" if metrics.total_output_tokens_list else "N/A"

    # 构建图表初始化 JS
    chart_init_js = ""
    for chart in charts:
        container_id = chart["id"]
        option_json = json.dumps(chart["option"], ensure_ascii=False)
        chart_init_js += f"echarts.init(document.getElementById('{container_id}')).setOption({option_json});\n"

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{metrics.model_name} - Benchmark 统计分析</title>
<script src="{ECHARTS_CDN}"></script>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', sans-serif;
       background: #f0f2f5; color: #333; padding: 24px; }}
.header {{ text-align: center; margin-bottom: 32px; }}
.header h1 {{ font-size: 28px; color: {color}; margin-bottom: 8px; }}
.header .sub {{ font-size: 14px; color: #999; }}
.cards {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
.card {{ background: white; border-radius: 12px; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); text-align: center; }}
.card .label {{ font-size: 13px; color: #888; margin-bottom: 8px; }}
.card .value {{ font-size: 28px; font-weight: 700; color: {color}; }}
.card .unit {{ font-size: 13px; color: #aaa; margin-top: 4px; }}
.chart-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
.chart-box {{ background: white; border-radius: 12px; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
.chart-box h3 {{ font-size: 15px; color: #555; margin-bottom: 12px; border-left: 3px solid {color}; padding-left: 10px; }}
.chart {{ width: 100%; height: 320px; }}
.full-width {{ grid-column: 1 / -1; }}
table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
table th {{ background: #f8f9fa; padding: 10px 12px; text-align: left; border-bottom: 2px solid #e9ecef; }}
table td {{ padding: 10px 12px; border-bottom: 1px solid #f0f0f0; }}
</style>
</head>
<body>
<div class="header">
  <h1>{metrics.model_name}</h1>
  <div class="sub">Benchmark 统计分析 &middot; {metrics.total_sessions} Sessions &middot; {metrics.total_turns} Tasks</div>
</div>

<div class="cards">
  <div class="card"><div class="label">Turn 准确率</div><div class="value">{turn_acc:.1f}%</div><div class="unit">{metrics.correct_count} / {metrics.total_turns}</div></div>
  <div class="card"><div class="label">Session 准确率</div><div class="value">{session_acc:.1f}%</div><div class="unit">{metrics.session_correct} / {metrics.total_sessions}</div></div>
  <div class="card"><div class="label">平均延迟</div><div class="value">{metrics.avg_latency:.1f}s</div><div class="unit">P50: {metrics.p50_latency:.1f}s / P95: {metrics.p95_latency:.1f}s</div></div>
  <div class="card"><div class="label">平均步数</div><div class="value">{metrics.avg_steps:.1f}</div><div class="unit">最多 {max(metrics.steps_distribution.keys()) if metrics.steps_distribution else 0} 步</div></div>
</div>

<div class="chart-row">
  <div class="chart-box"><h3>V1. 延迟分布: Correct vs Error</h3><div id="boxLatency" class="chart"></div></div>
  <div class="chart-box"><h3>V2. 逐步 Input Token 膨胀</h3><div id="lineTokenInflation" class="chart"></div></div>
</div>
<div class="chart-row">
  <div class="chart-box"><h3>V3. 思考长度 vs 准确率</h3><div id="barReasoningAcc" class="chart"></div></div>
  <div class="chart-box"><h3>V4. Session 错误 Turn 数分布</h3><div id="barSessionErr" class="chart"></div></div>
</div>
<div class="chart-row">
  <div class="chart-box"><h3>A7. 工具使用次数分布</h3><div id="barToolUsage" class="chart" style="height:400px"></div></div>
  <div class="chart-box"><h3>A8. 单步工具调用数量分布</h3><div id="barParallel" class="chart"></div></div>
</div>
<div class="chart-row">
  <div class="chart-box full-width"><h3>A9. Token 总量分布: Correct vs Error</h3><div id="boxTokenTotal" class="chart" style="height:380px"></div></div>
</div>
<div class="chart-row">
  <div class="chart-box full-width"><h3>Turn × 步数 散点图</h3><div id="scatterSteps" class="chart" style="height:400px"></div></div>
</div>

<div class="chart-row">
  <div class="chart-box full-width">
    <h3>汇总指标</h3>
    <table>
      <tr><th>指标</th><th>值</th></tr>
      <tr><td>Turn 准确率</td><td>{turn_acc:.1f}% ({metrics.correct_count}/{metrics.total_turns})</td></tr>
      <tr><td>Session 准确率</td><td>{session_acc:.1f}% ({metrics.session_correct}/{metrics.total_sessions})</td></tr>
      <tr><td>平均延迟</td><td>{metrics.avg_latency:.1f}s</td></tr>
      <tr><td>P50 延迟</td><td>{metrics.p50_latency:.1f}s</td></tr>
      <tr><td>P95 延迟</td><td>{metrics.p95_latency:.1f}s</td></tr>
      <tr><td>Correct 平均延迟</td><td>{metrics.avg_latency_correct:.1f}s</td></tr>
      <tr><td>Error 平均延迟</td><td>{metrics.avg_latency_error:.1f}s</td></tr>
      <tr><td>平均步数</td><td>{metrics.avg_steps:.1f}</td></tr>
      <tr><td>工具种类数</td><td>{len(metrics.tool_usage_counter)}</td></tr>
      <tr><td>总工具调用次数</td><td>{metrics.total_tool_calls}</td></tr>
      <tr><td>并行调用比例</td><td>{metrics.parallel_ratio:.1f}%</td></tr>
      <tr><td>平均 Input Token</td><td>{avg_in_tok}</td></tr>
      <tr><td>平均 Output Token</td><td>{avg_out_tok}</td></tr>
    </table>
  </div>
</div>

<script>
{chart_init_js}
</script>
</body></html>"""

    Path(output_path).write_text(html, encoding="utf-8")
    print(f"[OK] Single model HTML → {output_path}")


def generate_comparison_html(m1: ModelMetrics, m2: ModelMetrics,
                              turns1: list[TurnData], turns2: list[TurnData],
                              output_path: str,
                              color1: str = "#5470c6", color2: str = "#91cc75"):
    """生成双模型对比 HTML（含 3 个对比图表）."""
    charts = build_comparison_options(m1, m2, turns1, turns2, color1, color2)
    pairing = charts[0].get("extra", {}).get("pairing", compute_cross_model_pairing(turns1, turns2))
    total = pairing["total"]
    bc = pairing["both_correct"]
    m1o = pairing["m1_only_error"]
    m2o = pairing["m2_only_error"]
    be = pairing["both_error"]

    acc1 = m1.correct_count / m1.total_turns * 100 if m1.total_turns else 0
    acc2 = m2.correct_count / m2.total_turns * 100 if m2.total_turns else 0
    sacc1 = m1.session_correct / m1.total_sessions * 100 if m1.total_sessions else 0
    sacc2 = m2.session_correct / m2.total_sessions * 100 if m2.total_sessions else 0

    # 构建图表初始化 JS
    chart_init_js = ""
    for chart in charts:
        container_id = chart["id"]
        option_json = json.dumps(chart["option"], ensure_ascii=False)
        chart_init_js += f"echarts.init(document.getElementById('{container_id}')).setOption({option_json});\n"

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{m1.model_name} vs {m2.model_name} - 对比分析</title>
<script src="{ECHARTS_CDN}"></script>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', sans-serif;
       background: #f0f2f5; color: #333; padding: 24px; }}
.header {{ text-align: center; margin-bottom: 32px; }}
.header h1 {{ font-size: 28px; color: #333; }}
.header .sub {{ font-size: 14px; color: #999; }}
.chart-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
.chart-box {{ background: white; border-radius: 12px; padding: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
.chart-box h3 {{ font-size: 15px; color: #555; margin-bottom: 12px; border-left: 3px solid #5470c6; padding-left: 10px; }}
.chart {{ width: 100%; height: 360px; }}
.full-width {{ grid-column: 1 / -1; }}
table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
table th {{ background: #f8f9fa; padding: 10px 12px; text-align: left; border-bottom: 2px solid #e9ecef; }}
table td {{ padding: 10px 12px; border-bottom: 1px solid #f0f0f0; }}
</style>
</head>
<body>
<div class="header">
  <h1>{m1.model_name} vs {m2.model_name}</h1>
  <div class="sub">跨模型对比分析 &middot; {total} paired tasks</div>
</div>

<div class="chart-row">
  <div class="chart-box"><h3>V6. 跨模型配对分析</h3><div id="heatPaired" class="chart"></div></div>
  <div class="chart-box"><h3>V7. 延迟对比</h3><div id="boxLatencyComp" class="chart"></div></div>
</div>
<div class="chart-row">
  <div class="chart-box full-width"><h3>V8. Session 错误分布对比</h3><div id="barSessionErrComp" class="chart" style="height:300px"></div></div>
</div>

<div class="chart-row">
  <div class="chart-box full-width">
    <h3>对比汇总</h3>
    <table>
      <tr><th>指标</th><th>{m1.model_name}</th><th>{m2.model_name}</th></tr>
      <tr><td>Turn 准确率</td><td>{acc1:.1f}%</td><td>{acc2:.1f}%</td></tr>
      <tr><td>Session 准确率</td><td>{sacc1:.1f}%</td><td>{sacc2:.1f}%</td></tr>
      <tr><td>平均延迟</td><td>{m1.avg_latency:.1f}s</td><td>{m2.avg_latency:.1f}s</td></tr>
      <tr><td>P50 延迟</td><td>{m1.p50_latency:.1f}s</td><td>{m2.p50_latency:.1f}s</td></tr>
      <tr><td>P95 延迟</td><td>{m1.p95_latency:.1f}s</td><td>{m2.p95_latency:.1f}s</td></tr>
      <tr><td colspan="3" style="font-weight:bold; background:#e3f2fd">配对分析</td></tr>
      <tr><td>Both Correct</td><td colspan="2">{bc} ({bc/total*100:.1f}%)</td></tr>
      <tr><td>{m1.model_name} Only Correct</td><td colspan="2">{m1o} ({m1o/total*100:.1f}%)</td></tr>
      <tr><td>{m2.model_name} Only Correct</td><td colspan="2">{m2o} ({m2o/total*100:.1f}%)</td></tr>
      <tr><td>Both Error</td><td colspan="2">{be} ({be/total*100:.1f}%)</td></tr>
      <tr><td>Cohen's Kappa</td><td colspan="2">{pairing['kappa']}</td></tr>
    </table>
  </div>
</div>

<script>
{chart_init_js}
</script>
</body></html>"""

    Path(output_path).write_text(html, encoding="utf-8")
    print(f"[OK] Comparison HTML → {output_path}")


# ─────────────────────────────────────────────
# bench_profile.json 读写
# ─────────────────────────────────────────────

def load_bench_profile(output_dir: Path) -> dict | None:
    """读取 {output_dir}/bench_profile.json，不存在返回 None."""
    profile_path = output_dir / "bench_profile.json"
    if profile_path.exists():
        with open(profile_path) as f:
            return json.load(f)
    return None


def save_bench_profile(output_dir: Path, profile: dict) -> None:
    """写入 bench_profile.json."""
    profile_path = output_dir / "bench_profile.json"
    profile_path.write_text(
        json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[OK] bench_profile.json → {profile_path}")


def update_bench_profile(output_dir: Path, mapping: dict, mapping_source: str,
                         metrics: "ModelMetrics", file_path: str) -> dict:
    """创建或更新 bench_profile.json，注册模型分析结果."""
    profile = load_bench_profile(output_dir) or {
        "bench_name": "",
        "created_at": datetime.now().isoformat(),
        "updated_at": "",
        "field_mapping": {},
        "mapping_source": "",
        "analyzed_models": [],
    }
    profile["updated_at"] = datetime.now().isoformat()
    profile["field_mapping"] = mapping
    profile["mapping_source"] = mapping_source

    model_record = {
        "model_name": metrics.model_name,
        "safe_name": metrics.model_name.replace("/", "_").replace(" ", "_"),
        "file": str(file_path),
        "analyzed_at": datetime.now().isoformat(),
        "total_turns": metrics.total_turns,
        "correct_count": metrics.correct_count,
        "turn_accuracy": round(
            metrics.correct_count / metrics.total_turns, 3
        ) if metrics.total_turns else 0,
        "total_sessions": metrics.total_sessions,
        "session_correct": metrics.session_correct,
        "session_accuracy": round(
            metrics.session_correct / metrics.total_sessions, 3
        ) if metrics.total_sessions else 0,
    }

    # 同名模型覆盖，新模型 append
    existing_names = [m["model_name"] for m in profile["analyzed_models"]]
    if metrics.model_name in existing_names:
        profile["analyzed_models"] = [
            model_record if m["model_name"] == metrics.model_name else m
            for m in profile["analyzed_models"]
        ]
    else:
        profile["analyzed_models"].append(model_record)

    save_bench_profile(output_dir, profile)
    return profile


# ─────────────────────────────────────────────
# Runner 脚本生成
# ─────────────────────────────────────────────

RUNNER_TEMPLATE = '''#!/usr/bin/env python3
"""Pre-filled benchmark analysis runner.

Auto-generated by bench-analysis-skill. Uses frozen field mapping
so you can analyze new models without re-configuring.

Usage:
    # Analyze a new model (auto-compares with all previously analyzed models)
    python3 {runner_filename} new_model_result.jsonl

    # Analyze without comparison
    python3 {runner_filename} new_model_result.jsonl --no-compare

    # Re-analyze all registered models
    python3 {runner_filename} --all

    # Specify output format
    python3 {runner_filename} new_model_result.jsonl --format png
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

# --- Frozen configuration (auto-generated) ---
MAPPING = {mapping_json}

BENCH_STATS_SCRIPT = "{script_path}"
PROFILE_PATH = Path(__file__).parent / "bench_profile.json"

# --- Import the analysis engine ---
sys.path.insert(0, str(Path(BENCH_STATS_SCRIPT).parent))
from generate_bench_stats import (
    parse_result_jsonl,
    compute_universal_metrics,
    generate_single_model_html,
    generate_comparison_html,
    build_single_model_options,
    build_comparison_options,
    export_chart_options_json,
    render_png_via_nodejs,
    save_bench_profile,
    load_bench_profile,
)


def safe_name(raw: str) -> str:
    return raw.replace("/", "_").replace(" ", "_")


def load_profile() -> dict:
    if PROFILE_PATH.exists():
        with open(PROFILE_PATH) as f:
            return json.load(f)
    return {{"bench_name": "", "created_at": datetime.now().isoformat(),
             "field_mapping": MAPPING, "mapping_source": "runner_generated",
             "analyzed_models": []}}


def save_profile(profile: dict) -> None:
    profile["updated_at"] = datetime.now().isoformat()
    PROFILE_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False),
                            encoding="utf-8")


def register_model(profile: dict, metrics, file_path: str) -> dict:
    record = {{
        "model_name": metrics.model_name,
        "safe_name": safe_name(metrics.model_name),
        "file": str(file_path),
        "analyzed_at": datetime.now().isoformat(),
        "total_turns": metrics.total_turns,
        "correct_count": metrics.correct_count,
        "turn_accuracy": round(metrics.correct_count / metrics.total_turns, 3)
                         if metrics.total_turns else 0,
        "total_sessions": metrics.total_sessions,
        "session_correct": metrics.session_correct,
        "session_accuracy": round(metrics.session_correct / metrics.total_sessions, 3)
                            if metrics.total_sessions else 0,
    }}
    existing = [m["model_name"] for m in profile["analyzed_models"]]
    if metrics.model_name in existing:
        profile["analyzed_models"] = [
            record if m["model_name"] == metrics.model_name else m
            for m in profile["analyzed_models"]
        ]
    else:
        profile["analyzed_models"].append(record)
    return profile


def analyze_file(file_path: str, model_name: str | None,
                 output_dir: Path, fmt: str, color: str) -> tuple:
    turns, sessions = parse_result_jsonl(file_path, MAPPING)
    metrics = compute_universal_metrics(turns, sessions, MAPPING)
    if model_name:
        metrics.model_name = model_name
    sn = safe_name(metrics.model_name)

    want_html = fmt in ("html", "both")
    want_png = fmt in ("png", "both")

    if want_html:
        out_file = output_dir / f"{{sn}}_stats.html"
        generate_single_model_html(metrics, turns, str(out_file), color)
    if want_png:
        chart_options = build_single_model_options(metrics, turns, color)
        export_chart_options_json(chart_options, output_dir, f"{{sn}}_")
        render_png_via_nodejs(output_dir, f"{{sn}}_")

    turn_acc = metrics.correct_count / metrics.total_turns * 100 if metrics.total_turns else 0
    sess_acc = metrics.session_correct / metrics.total_sessions * 100 if metrics.total_sessions else 0
    print(f"\\n{{'='*50}}")
    print(f"Model: {{metrics.model_name}}")
    print(f"  Turn Accuracy: {{turn_acc:.1f}}%  Session Accuracy: {{sess_acc:.1f}}%")

    return turns, metrics


def main():
    parser = argparse.ArgumentParser(description="Benchmark analysis runner")
    parser.add_argument("files", nargs="*", help="JSONL file(s) to analyze")
    parser.add_argument("-n", "--name", help="Model name override")
    parser.add_argument("--no-compare", action="store_true",
                        help="Skip comparison with previous models")
    parser.add_argument("--all", action="store_true",
                        help="Re-analyze all registered models")
    parser.add_argument("--format", choices=["html", "png", "both"],
                        default="html", dest="output_format")
    parser.add_argument("--color", default="#5470c6")
    args = parser.parse_args()

    output_dir = Path(__file__).parent
    profile = load_profile()

    if args.all:
        all_turns_list = []
        all_metrics_list = []
        colors = ["#5470c6", "#91cc75", "#fac858", "#ee6666"]
        for i, model_rec in enumerate(profile["analyzed_models"]):
            print(f"\\n[Re-analyzing] {{model_rec['model_name']}} from {{model_rec['file']}}")
            turns, metrics = analyze_file(
                model_rec["file"], model_rec["model_name"],
                output_dir, args.output_format, colors[i % len(colors)])
            profile = register_model(profile, metrics, model_rec["file"])
            all_turns_list.append(turns)
            all_metrics_list.append(metrics)
        save_profile(profile)
        if len(all_metrics_list) >= 2 and args.output_format in ("html", "both"):
            out_file = output_dir / "comparison_stats.html"
            generate_comparison_html(
                all_metrics_list[0], all_metrics_list[1],
                all_turns_list[0], all_turns_list[1], str(out_file))
        return

    if not args.files:
        parser.error("Provide at least one JSONL file or use --all")

    all_turns_list = []
    all_metrics_list = []
    for fpath in args.files:
        turns, metrics = analyze_file(
            fpath, args.name, output_dir, args.output_format, args.color)
        profile = register_model(profile, metrics, fpath)
        all_turns_list.append(turns)
        all_metrics_list.append(metrics)
    save_profile(profile)

    if not args.no_compare and len(profile["analyzed_models"]) >= 2:
        prev_models = [m for m in profile["analyzed_models"]
                       if m["model_name"] != all_metrics_list[-1].model_name]
        if prev_models:
            prev = prev_models[-1]
            print(f"\\n[Comparing] {{all_metrics_list[-1].model_name}} vs {{prev['model_name']}}")
            prev_turns, prev_metrics = analyze_file(
                prev["file"], prev["model_name"],
                output_dir, "html", "#91cc75")
            if args.output_format in ("html", "both"):
                out_file = output_dir / "comparison_stats.html"
                generate_comparison_html(
                    all_metrics_list[-1], prev_metrics,
                    all_turns_list[-1], prev_turns, str(out_file))


if __name__ == "__main__":
    main()
'''


def generate_runner_script(output_dir: Path, mapping: dict,
                           script_path: str) -> None:
    """生成预填好的 run_analysis.py runner 脚本."""
    runner_path = output_dir / "run_analysis.py"
    if runner_path.exists():
        return  # 不覆盖已有的 runner

    mapping_json = json.dumps(mapping, indent=4, ensure_ascii=False)
    runner_filename = "run_analysis.py"

    content = RUNNER_TEMPLATE.format(
        mapping_json=mapping_json,
        script_path=script_path,
        runner_filename=runner_filename,
    )
    runner_path.write_text(content, encoding="utf-8")
    os.chmod(runner_path, 0o755)
    print(f"[OK] Runner 脚本 → {runner_path}")


# ─────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="通用 Benchmark 结果统计分析元工具",
        epilog="方法论参考: references/metrics-methodology.md",
    )
    parser.add_argument(
        "-f", "--files", nargs="+", required=True,
        help="结果 JSONL 文件路径（1个=单模型，2个=双模型对比）",
    )
    parser.add_argument(
        "-n", "--names", nargs="+",
        help="模型名称（与 --files 一一对应，不指定则从文件中读取）",
    )
    parser.add_argument(
        "-o", "--output-dir", default=".",
        help="输出目录（默认当前目录）",
    )
    parser.add_argument(
        "--format", choices=["html", "png", "both"], default="html",
        dest="output_format",
        help="输出格式: html=交互式 HTML, png=Node.js SSR 渲染 PNG, both=两者都输出（默认 html）",
    )
    parser.add_argument(
        "--mapping", type=str, default=None,
        help="自定义字段映射 JSON 文件路径（不指定则使用默认映射）",
    )
    parser.add_argument(
        "--color1", default="#5470c6", help="模型1颜色",
    )
    parser.add_argument(
        "--color2", default="#91cc75", help="模型2颜色",
    )
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 映射解析（三级优先级：CLI 显式 → bench_profile.json → 默认）
    if args.mapping:
        mapping = DEFAULT_MAPPING.copy()
        with open(args.mapping) as f:
            mapping.update(json.load(f))
        mapping_source = "cli_explicit"
        print(f"[MAPPING] 从 CLI 指定文件加载映射: {args.mapping}")
    else:
        profile = load_bench_profile(out_dir)
        if profile and profile.get("field_mapping"):
            mapping = DEFAULT_MAPPING.copy()
            mapping.update(profile["field_mapping"])
            mapping_source = "bench_profile"
            print(f"[MAPPING] 从 bench_profile.json 加载映射")
        else:
            mapping = DEFAULT_MAPPING.copy()
            mapping_source = "default"
            print(f"[MAPPING] 使用默认映射 (WildToolBench)")

    want_html = args.output_format in ("html", "both")
    want_png = args.output_format in ("png", "both")

    # 解析所有文件
    all_turns = []
    all_metrics = []
    for i, fpath in enumerate(args.files):
        turns, sessions = parse_result_jsonl(fpath, mapping)
        metrics = compute_universal_metrics(turns, sessions, mapping)
        if args.names and i < len(args.names):
            metrics.model_name = args.names[i]
        all_turns.append(turns)
        all_metrics.append(metrics)

        # 打印摘要
        turn_acc = metrics.correct_count / metrics.total_turns * 100 if metrics.total_turns else 0
        sess_acc = metrics.session_correct / metrics.total_sessions * 100 if metrics.total_sessions else 0
        print(f"\n{'='*50}")
        print(f"Model: {metrics.model_name}")
        print(f"  Turns: {metrics.total_turns}, Sessions: {metrics.total_sessions}")
        print(f"  Turn Accuracy: {turn_acc:.1f}% ({metrics.correct_count}/{metrics.total_turns})")
        print(f"  Session Accuracy: {sess_acc:.1f}% ({metrics.session_correct}/{metrics.total_sessions})")
        print(f"  Avg Latency: {metrics.avg_latency:.1f}s (P50: {metrics.p50_latency:.1f}s, P95: {metrics.p95_latency:.1f}s)")
        print(f"  Avg Steps: {metrics.avg_steps:.1f}")
        print(f"  Tool Types: {len(metrics.tool_usage_counter)}, Total Tool Calls: {metrics.total_tool_calls}")
        print(f"  Parallel Ratio: {metrics.parallel_ratio:.1f}%")
        if metrics.total_input_tokens_list:
            avg_in = sum(metrics.total_input_tokens_list) / len(metrics.total_input_tokens_list)
            avg_out = sum(metrics.total_output_tokens_list) / len(metrics.total_output_tokens_list) if metrics.total_output_tokens_list else 0
            print(f"  Avg Input Token: {avg_in:.0f}, Avg Output Token: {avg_out:.0f}")

    # 生成单模型输出
    colors = [args.color1, args.color2, "#fac858", "#ee6666"]
    for i, (metrics, turns) in enumerate(zip(all_metrics, all_turns)):
        safe_name = metrics.model_name.replace("/", "_").replace(" ", "_")
        c = colors[i % len(colors)]

        if want_html:
            out_file = out_dir / f"{safe_name}_stats.html"
            generate_single_model_html(metrics, turns, str(out_file), c)

        if want_png:
            chart_options = build_single_model_options(metrics, turns, c)
            prefix = f"{safe_name}_"
            export_chart_options_json(chart_options, out_dir, prefix)
            render_png_via_nodejs(out_dir, prefix)

    # 双模型对比
    if len(all_metrics) >= 2:
        if want_html:
            out_file = out_dir / "comparison_stats.html"
            generate_comparison_html(
                all_metrics[0], all_metrics[1],
                all_turns[0], all_turns[1],
                str(out_file), args.color1, args.color2,
            )

        if want_png:
            comp_options = build_comparison_options(
                all_metrics[0], all_metrics[1],
                all_turns[0], all_turns[1],
                args.color1, args.color2,
            )
            export_chart_options_json(comp_options, out_dir, "comparison_")
            render_png_via_nodejs(out_dir, "comparison_")

    # 更新 bench_profile.json（注册模型分析结果）
    for metrics, fpath in zip(all_metrics, args.files):
        update_bench_profile(out_dir, mapping, mapping_source, metrics, fpath)

    # 首次生成 runner 脚本
    runner_path = out_dir / "run_analysis.py"
    if not runner_path.exists():
        generate_runner_script(out_dir, mapping, str(Path(__file__).resolve()))
        print(f"[OK] Runner 脚本已生成 → {runner_path}")


if __name__ == "__main__":
    main()
