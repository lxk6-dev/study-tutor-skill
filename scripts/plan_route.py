#!/usr/bin/env python3
"""按内容结构试排学习路线，并把复测与阶段测验负荷纳入约束（只读输入文件，不修改状态）。

输入 JSON（由 AI 根据内容画像自动生成，不要求用户填写）：
{
  "project": "示例课程",
  "weeks_available": 4,                 // 可选；用于反推每周路线容量与最晚日历日
  "phases": ["阶段一", "阶段二"],        // 可选；不写则按首次出现顺序
  "review_policy": {                    // 可选；不写则用默认值
    "offsets": [1, 3, 7, 14, 30],       // 复测偏移：D+1 / D+3 / ...
    "daily_budget_groups": 3,           // 每日最多复测组数；默认 2，极速路线最高 3
    "merge_blocks_per_group": 2,        // 同日最多 2 个块的复测合并为 1 组（4–6 题）
    "study_days_per_week": 7            // 每周可安排学习活动的天数；不是每周新块数
  },
  "exam_policy": {                      // 可选；不写则启用标准阶段测验
    "enabled": true,
    "stage_quiz_every_blocks": 5,       // 每完成 5 个块触发一次阶段小测；0 = 关闭
    "big_exam_at_phase_end": true,      // 每个阶段末触发一次阶段大卷
    "stage_quiz_replaces_review": false,// 阶段小测日不替代普通复测；若当日复测超预算则顺延
    "big_exam_replaces_review": true    // 阶段大卷日替代普通复测，当日复测顺延到后续有容量日
  },
  "blocks": [
    {"id": "1", "phase": "阶段一", "difficulty": "★", "prereqs": []},
    {"id": "4", "phase": "阶段一", "difficulty": "★★★", "prereqs": ["3"]}
  ]
}

槽位规则：★ / ★★ = 1 个槽位；★★★ 拆 A/B = 2 个槽位（也可直接用 "slots": 1 或 2）。
约束：
- 每个波次最多 2 个槽位，且一天最多 1 个波次；
- 前置块必须排在更早波次；不跨阶段混排；
- 新块只能排在“学习日”（按 study_days_per_week 的固定占位节奏，不代表个人实际日程）；
- 每个块过关后自动生成 D+1 / D+3 / D+7 / D+14 / D+30 复测任务；
- 每日复测组数 = ceil(当日到期块数 / merge_blocks_per_group)，不得超过 daily_budget_groups；
- 每完成 5 块触发阶段小测；每个阶段末触发阶段大卷；两者各占一个专属学习日，不排新块；
- 阶段小测日保留普通复测；若当日复测会超预算，则小测向后找有容量的日子；
- 阶段大卷日替代普通复测，当日到期复测顺延到后续有容量的学习日，不跳过、不删除；
- 若某天复测负荷会超预算，新块波次自动向后找下一天；不是压缩复测。
输出：满足阶段、先修、槽位、复测负荷与阶段测验约束的紧凑排程、复测负荷表、考试表与峰值。

用法：
    python3 scripts/plan_route.py --input state/route-input.json
    python3 scripts/plan_route.py --input references/route-input.example.json
    python3 scripts/plan_route.py --input state/route-input.json --json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path


DEFAULT_REVIEW_POLICY = {
    "offsets": [1, 3, 7, 14, 30],
    "daily_budget_groups": 2,
    "merge_blocks_per_group": 2,
    "study_days_per_week": 7,
    "max_new_slots_per_day": 2,
}

DEFAULT_EXAM_POLICY = {
    "enabled": True,
    "stage_quiz_every_blocks": 5,
    "big_exam_at_phase_end": True,
    "big_exam_phase_groups": None,
    "stage_quiz_replaces_review": False,
    "big_exam_replaces_review": True,
}


class RouteError(ValueError):
    pass


def load_review_policy(data: dict) -> dict:
    raw = data.get("review_policy", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise RouteError("review_policy 必须是对象")
    policy = dict(DEFAULT_REVIEW_POLICY)
    policy.update(raw)

    offsets = policy.get("offsets")
    if not isinstance(offsets, list) or not offsets:
        raise RouteError("review_policy.offsets 必须是非空数组，例如 [1, 3, 7, 14, 30]")
    parsed_offsets: list[int] = []
    for x in offsets:
        if not isinstance(x, int) or isinstance(x, bool) or x <= 0:
            raise RouteError("review_policy.offsets 每项必须是正整数")
        parsed_offsets.append(x)
    if len(set(parsed_offsets)) != len(parsed_offsets):
        raise RouteError("review_policy.offsets 不能有重复值")
    policy["offsets"] = sorted(parsed_offsets)

    for key, low, high in (
        ("daily_budget_groups", 1, 6),
        ("merge_blocks_per_group", 1, 4),
        ("study_days_per_week", 1, 7),
        ("max_new_slots_per_day", 1, 2),
    ):
        val = policy.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or not (low <= val <= high):
            raise RouteError(f"review_policy.{key} 必须是 {low}–{high} 的整数")
    return policy


def load_exam_policy(data: dict, phases: list[str]) -> dict:
    raw = data.get("exam_policy", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise RouteError("exam_policy 必须是对象")
    policy = dict(DEFAULT_EXAM_POLICY)
    policy.update(raw)

    for key in ("enabled", "big_exam_at_phase_end", "stage_quiz_replaces_review", "big_exam_replaces_review"):
        if not isinstance(policy.get(key), bool):
            raise RouteError(f"exam_policy.{key} 必须是布尔值 true/false")
    val = policy.get("stage_quiz_every_blocks")
    if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= 100):
        raise RouteError("exam_policy.stage_quiz_every_blocks 必须是 0–100 的整数（0 表示关闭阶段小测）")
    if policy["enabled"] and not policy["big_exam_at_phase_end"] and policy["stage_quiz_every_blocks"] == 0:
        raise RouteError("exam_policy 已启用但阶段小测和阶段大卷都关闭；请至少保留一种阶段测验，或把 enabled 设为 false")

    groups = policy.get("big_exam_phase_groups")
    if groups is not None:
        if not isinstance(groups, list) or not groups:
            raise RouteError("exam_policy.big_exam_phase_groups 必须是非空数组，例如 [[\"阶段一\"], [\"阶段二\"], [\"阶段三\"], [\"阶段四\", \"阶段五\"]]")
        if not policy["big_exam_at_phase_end"]:
            raise RouteError("exam_policy.big_exam_phase_groups 仅在 big_exam_at_phase_end=true 时可用")
        normalized: list[list[str]] = []
        seen_groups: set[str] = set()
        for idx, group in enumerate(groups, 1):
            if not isinstance(group, list) or not group:
                raise RouteError(f"exam_policy.big_exam_phase_groups 第 {idx} 组必须是非空阶段名数组")
            names = [str(x).strip() for x in group]
            if len(set(names)) != len(names):
                raise RouteError(f"exam_policy.big_exam_phase_groups 第 {idx} 组有重复阶段")
            for name in names:
                if name not in phases:
                    raise RouteError(f"exam_policy.big_exam_phase_groups 含未知阶段：{name}")
                if name in seen_groups:
                    raise RouteError(f"exam_policy.big_exam_phase_groups 阶段重复：{name}")
                seen_groups.add(name)
            if len(set(phases.index(n) for n in names)) != len(names):
                raise RouteError(f"exam_policy.big_exam_phase_groups 第 {idx} 组阶段顺序无效")
            normalized.append(names)
        missing = [p for p in phases if p not in seen_groups]
        if missing:
            raise RouteError(f"exam_policy.big_exam_phase_groups 未覆盖阶段：{', '.join(missing)}")
        # 组必须按阶段顺序连续；允许把连续阶段合并成大卷范围，但不能跳阶段。
        flat = [p for group in normalized for p in group]
        if flat != phases:
            raise RouteError("exam_policy.big_exam_phase_groups 必须按 phases 的原始顺序分组，且每组内的阶段必须连续")
        policy["big_exam_phase_groups"] = normalized
    return policy


def load_blocks(data: dict) -> tuple[str, list[dict], list[str], int | None]:
    project = str(data.get("project") or "未命名项目").strip()
    raw_blocks = data.get("blocks")
    if not isinstance(raw_blocks, list) or not raw_blocks:
        raise RouteError("blocks 必须是非空数组")

    phases = data.get("phases")
    if phases is None:
        phases = []
        for b in raw_blocks:
            p = str(b.get("phase", "")).strip()
            if p and p not in phases:
                phases.append(p)
    if not isinstance(phases, list) or not phases:
        raise RouteError("phases 必须是非空数组")
    phases = [str(p).strip() for p in phases]
    if len(set(phases)) != len(phases):
        raise RouteError("phases 中有重复阶段")

    blocks: list[dict] = []
    seen: set[str] = set()
    for idx, raw in enumerate(raw_blocks, 1):
        if not isinstance(raw, dict):
            raise RouteError(f"第 {idx} 个 block 必须是对象")
        bid = str(raw.get("id", "")).strip()
        if not bid:
            raise RouteError(f"第 {idx} 个 block 缺少 id")
        if bid in seen:
            raise RouteError(f"block id 重复：{bid}")
        seen.add(bid)
        phase = str(raw.get("phase", "")).strip()
        if phase not in phases:
            raise RouteError(f"block {bid} 的 phase 不在 phases 中：{phase}")

        if "slots" in raw:
            slots = raw["slots"]
            if not isinstance(slots, int) or isinstance(slots, bool) or slots not in (1, 2):
                raise RouteError(f"block {bid} 的 slots 只能是 1 或 2")
        else:
            difficulty = str(raw.get("difficulty", "")).strip()
            if difficulty not in ("★", "★★", "★★★"):
                raise RouteError(f"block {bid} 需要 difficulty（★/★★/★★★）或 slots（1/2）")
            slots = 2 if difficulty == "★★★" else 1

        prereqs = raw.get("prereqs", [])
        if prereqs is None:
            prereqs = []
        if not isinstance(prereqs, list):
            raise RouteError(f"block {bid} 的 prereqs 必须是数组")
        prereqs = [str(p).strip() for p in prereqs if str(p).strip()]
        blocks.append({
            "id": bid,
            "phase": phase,
            "slots": slots,
            "prereqs": prereqs,
            "order": idx,
        })

    known = {b["id"] for b in blocks}
    phase_idx = {p: i for i, p in enumerate(phases)}
    by_id = {b["id"]: b for b in blocks}
    for b in blocks:
        for p in b["prereqs"]:
            if p not in known:
                raise RouteError(f"block {b['id']} 的前置不存在：{p}")
            if phase_idx[by_id[p]["phase"]] > phase_idx[b["phase"]]:
                raise RouteError(f"block {b['id']}（{b['phase']}）依赖更晚阶段的前置 {p}（{by_id[p]['phase']}）")
        if b["id"] in b["prereqs"]:
            raise RouteError(f"block {b['id']} 不能依赖自己")

    state: dict[str, int] = {}

    def visit(bid: str, stack: list[str]) -> None:
        state[bid] = 1
        stack.append(bid)
        for p in by_id[bid]["prereqs"]:
            if state.get(p, 0) == 1:
                cycle = " -> ".join(stack[stack.index(p):] + [p])
                raise RouteError(f"前置关系有环：{cycle}")
            if state.get(p, 0) == 0:
                visit(p, stack)
        stack.pop()
        state[bid] = 2

    for b in blocks:
        if state.get(b["id"], 0) == 0:
            visit(b["id"], [])

    weeks = data.get("weeks_available")
    if weeks is not None:
        if not isinstance(weeks, int) or isinstance(weeks, bool) or weeks <= 0:
            raise RouteError("weeks_available 必须是正整数")
    return project, blocks, phases, weeks


def schedule_phase_into_waves(phase_blocks: list[dict], by_id: dict[str, dict]) -> tuple[list[list[dict]], int]:
    """返回该阶段的波次（每波 block 列表）和理论下界（波次数）。"""
    same_phase_ids = {b["id"] for b in phase_blocks}
    memo: dict[str, int] = {}

    def chain_len(bid: str) -> int:
        if bid in memo:
            return memo[bid]
        preds = [p for p in by_id[bid]["prereqs"] if p in same_phase_ids]
        memo[bid] = 1 + max((chain_len(p) for p in preds), default=0)
        return memo[bid]

    lower = max(
        math.ceil(sum(b["slots"] for b in phase_blocks) / 2),
        max(chain_len(b["id"]) for b in phase_blocks),
    )

    pending = list(phase_blocks)
    done: set[str] = set()
    waves: list[list[dict]] = []
    while pending:
        ready = [
            b for b in pending
            if all(p not in same_phase_ids or p in done for p in b["prereqs"])
        ]
        if not ready:
            raise RouteError("阶段内无法继续排程：存在未满足的前置（可能是环）")
        two = next((b for b in ready if b["slots"] == 2), None)
        if two is not None:
            chosen = [two]
        else:
            chosen = ready[:2]
        waves.append(chosen)
        done.update(b["id"] for b in chosen)
        pending = [b for b in pending if b["id"] not in done]
    return waves, lower


def build_unplaced_waves(blocks: list[dict], phases: list[str], by_id: dict[str, dict]) -> tuple[list[dict], list[dict], int]:
    unplaced: list[dict] = []
    phase_summary: list[dict] = []
    total_lower = 0
    for phase in phases:
        phase_blocks = [b for b in blocks if b["phase"] == phase]
        if not phase_blocks:
            raise RouteError(f"阶段「{phase}」没有 block")
        waves, lower = schedule_phase_into_waves(phase_blocks, by_id)
        phase_entry = {
            "phase": phase,
            "blocks": len(phase_blocks),
            "slots": sum(b["slots"] for b in phase_blocks),
            "waves": len(waves),
            "lower_bound": lower,
        }
        phase_summary.append(phase_entry)
        total_lower += lower
        for wave in waves:
            unplaced.append({
                "phase": phase,
                "blocks": [b["id"] for b in wave],
                "slots": sum(b["slots"] for b in wave),
            })
    return unplaced, phase_summary, total_lower


def build_exam_nodes(unplaced: list[dict], phases: list[str], policy: dict) -> tuple[dict[int, list[dict]], dict]:
    """为每个波次后生成阶段测验节点；测验按波次边界触发，不拆散同日学习的块。"""
    nodes_after: dict[int, list[dict]] = defaultdict(list)
    summary = {
        "enabled": bool(policy["enabled"]),
        "stage_quiz_count": 0,
        "stage_exam_count": 0,
    }
    if not policy["enabled"]:
        return nodes_after, summary

    phase_order = {p: i for i, p in enumerate(phases)}
    groups = policy.get("big_exam_phase_groups") or [[p] for p in phases]
    group_of_phase: dict[str, int] = {}
    for g_idx, group in enumerate(groups):
        for p in group:
            group_of_phase[p] = g_idx
    last_wave_index_for_group: dict[int, int] = {}
    for idx, wave in enumerate(unplaced, 1):
        last_wave_index_for_group[group_of_phase[wave["phase"]]] = idx

    cumulative_blocks = 0
    next_quiz_at = policy["stage_quiz_every_blocks"]
    quiz_no = 0
    big_no = 0
    for idx, wave in enumerate(unplaced, 1):
        cumulative_blocks += len(wave["blocks"])
        if policy["stage_quiz_every_blocks"] > 0:
            while next_quiz_at > 0 and cumulative_blocks >= next_quiz_at:
                quiz_no += 1
                nodes_after[idx].append({
                    "type": "stage_quiz",
                    "label": "阶段小测",
                    "phase": wave["phase"],
                    "phase_label": wave["phase"],
                    "after_wave": idx,
                    "after_blocks": cumulative_blocks,
                    "trigger_block": next_quiz_at,
                    "index_in_phase": sum(
                        1 for e in nodes_after[idx]
                        if e["type"] == "stage_quiz" and e["phase"] == wave["phase"]
                    ),
                    "number": quiz_no,
                })
                summary["stage_quiz_count"] += 1
                next_quiz_at += policy["stage_quiz_every_blocks"]
        if policy["big_exam_at_phase_end"] and last_wave_index_for_group.get(group_of_phase[wave["phase"]]) == idx:
            group = groups[group_of_phase[wave["phase"]]]
            big_no += 1
            nodes_after[idx].append({
                "type": "stage_exam",
                "label": "阶段大卷",
                "phase": wave["phase"],
                "phase_label": " + ".join(group),
                "after_wave": idx,
                "after_blocks": cumulative_blocks,
                "phase_order": phase_order.get(wave["phase"], 0) + 1,
                "number": big_no,
            })
            summary["stage_exam_count"] += 1

    return nodes_after, summary


def build_route(data: dict) -> dict:
    project, blocks, phases, weeks = load_blocks(data)
    policy = load_review_policy(data)
    exam_policy = load_exam_policy(data, phases)
    by_id = {b["id"]: b for b in blocks}
    unplaced, phase_summary, total_lower = build_unplaced_waves(blocks, phases, by_id)
    exam_nodes_after, exam_summary = build_exam_nodes(unplaced, phases, exam_policy)

    study_days = policy["study_days_per_week"]
    max_due_blocks_per_day = policy["daily_budget_groups"] * policy["merge_blocks_per_group"]
    offsets = policy["offsets"]

    for wave in unplaced:
        if wave["slots"] > policy["max_new_slots_per_day"]:
            raise RouteError(
                f"波次 {wave['blocks']} 需要 {wave['slots']} 个新块槽位，超过每日上限 {policy['max_new_slots_per_day']}"
            )
        # 同一波内的块同日过关，会在每个相同偏移日同时产生 len(wave) 个到期块。
        if len(wave["blocks"]) > max_due_blocks_per_day:
            raise RouteError(
                f"波次 {wave['blocks']} 含 {len(wave['blocks'])} 个块，同日复测最多容纳 {max_due_blocks_per_day} 个块"
                f"（{policy['daily_budget_groups']} 组 × 每组最多合并 {policy['merge_blocks_per_group']} 块）；"
                "即使无限延长日历也无法排下，请提高每日复测预算 / 合并块数，或把波次拆成 1 块"
            )

    def is_study_day(day: int) -> bool:
        return study_days == 7 or ((day - 1) % 7) < study_days

    def next_study_day(day: int) -> int:
        while not is_study_day(day):
            day += 1
        return day

    max_day = weeks * 7 if weeks is not None else None
    search_limit = max_day if max_day is not None else max(365, len(blocks) * 40 + 60)
    weeks_capacity = math.ceil(len(unplaced) / weeks) if weeks is not None else None

    # 基准：只排波次（无复测、无阶段测验），但仍遵守每周路线容量和可学习日。
    baseline_day = 0
    baseline_week_counts: dict[int, int] = defaultdict(int)
    for _ in unplaced:
        candidate = baseline_day + 1
        while True:
            candidate = next_study_day(candidate)
            if weeks_capacity is not None:
                wk = (candidate - 1) // 7
                if baseline_week_counts[wk] >= weeks_capacity:
                    candidate = (wk + 1) * 7 + 1
                    continue
            break
        baseline_day = candidate
        if weeks_capacity is not None:
            baseline_week_counts[(candidate - 1) // 7] += 1
    baseline_finish = baseline_day

    # 第二基准：波次 + 阶段测验，但不排复测；用于区分“阶段测验占用”与“复测负荷造成”的等待。
    baseline_exam_day = 0
    baseline_exam_week_counts: dict[int, int] = defaultdict(int)
    baseline_with_exams_new_finish = 0
    for wave_index, _ in enumerate(unplaced, 1):
        candidate = baseline_exam_day + 1
        while True:
            candidate = next_study_day(candidate)
            if weeks_capacity is not None:
                wk = (candidate - 1) // 7
                if baseline_exam_week_counts[wk] >= weeks_capacity:
                    candidate = (wk + 1) * 7 + 1
                    continue
            break
        baseline_exam_day = candidate
        baseline_with_exams_new_finish = candidate
        if weeks_capacity is not None:
            baseline_exam_week_counts[(candidate - 1) // 7] += 1
        for _exam_node in exam_nodes_after.get(wave_index, []):
            baseline_exam_day = next_study_day(baseline_exam_day + 1)
    baseline_with_exams_finish = baseline_exam_day

    due_counts: dict[int, int] = defaultdict(int)
    review_origins: list[dict] = []
    placed_waves: list[dict] = []
    exams: list[dict] = []
    blocked_days: set[int] = set()
    weekly_wave_counts: dict[int, int] = defaultdict(int)
    review_skipped_study_days = 0
    exam_extra_wait_days = 0
    weekly_cap_wait_days = 0
    prev_day = 0

    def review_groups_on(day: int) -> int:
        due = due_counts.get(day, 0)
        return math.ceil(due / policy["merge_blocks_per_group"]) if due else 0

    def shift_review_blocks_from_exam(exam_day: int, blocks_count: int) -> int:
        """阶段大卷日替代普通复测：把当天到期块顺延到后续有容量的学习日，不删除。"""
        if blocks_count <= 0:
            return 0
        remaining = blocks_count
        target = exam_day + 1
        shifted = 0
        guard = 0
        while remaining > 0:
            guard += 1
            if guard > 4000:
                raise RouteError("阶段大卷顺延普通复测时找不到可用学习日")
            target = next_study_day(target)
            if target in blocked_days:
                target += 1
                continue
            cap = max_due_blocks_per_day - due_counts.get(target, 0)
            if cap <= 0:
                target += 1
                continue
            take = min(remaining, cap)
            due_counts[target] += take
            remaining -= take
            shifted += take
            review_origins.append({
                "original_day": exam_day,
                "actual_day": target,
                "blocks": take,
                "reason": "阶段大卷当天替代普通复测，顺延",
            })
            target += 1
        return shifted

    for wave_index, wave in enumerate(unplaced, 1):
        candidate = prev_day + 1
        if max_day is not None and candidate > max_day:
            raise RouteError(
                f"排程无法在 {weeks} 周（{max_day} 个日历日）内完成：第 {wave_index} 个波次已没有可用学习日"
            )

        placed = False
        while candidate <= search_limit:
            candidate = next_study_day(candidate)
            if candidate > search_limit:
                break
            if candidate in blocked_days:
                candidate += 1
                continue
            if weeks_capacity is not None:
                wk = (candidate - 1) // 7
                if weekly_wave_counts[wk] >= weeks_capacity:
                    next_week_first = (wk + 1) * 7 + 1
                    if next_week_first > candidate:
                        weekly_cap_wait_days += 1
                    candidate = next_week_first
                    continue

            # 把这一波所有块在 future day 产生的复测到期块数一次性检查。
            add_by_day: dict[int, int] = defaultdict(int)
            n_blocks = len(wave["blocks"])
            for off in offsets:
                add_by_day[candidate + off] += n_blocks

            # 等于 max_due_blocks_per_day 是允许的；只有严格超过才算超预算。
            overloaded = any(
                due_counts[due_day] + add > max_due_blocks_per_day
                for due_day, add in add_by_day.items()
            )
            if overloaded:
                review_skipped_study_days += 1
                candidate += 1
                continue

            for due_day, add in add_by_day.items():
                due_counts[due_day] += add

            due_today = due_counts.get(candidate, 0)
            placed_waves.append({
                "day": candidate,
                "study_day": wave_index,
                "phase": wave["phase"],
                "blocks": wave["blocks"],
                "slots": wave["slots"],
                "due_blocks_today": due_today,
                "review_groups_today": review_groups_on(candidate),
            })
            if weeks_capacity is not None:
                weekly_wave_counts[(candidate - 1) // 7] += 1
            prev_day = candidate
            placed = True
            break

        if not placed:
            where = f"在 {weeks} 周（{max_day} 个日历日）内" if weeks is not None else f"在 {search_limit} 个日历日内"
            raise RouteError(
                f"{where}排不下第 {wave_index} 个波次（{wave['phase']} {wave['blocks']}）："
                f"叠加 D+1/D+3/D+7/D+14/D+30 复测后，每日复测预算 {policy['daily_budget_groups']} 组不够；"
                "请放宽每日复测预算 / 合并规则、增加每周学习日或增加周数"
            )

        # 本波完成后的阶段小测 / 阶段大卷，各自占一个专属学习日。
        for exam_node in exam_nodes_after.get(wave_index, []):
            exam_type = exam_node["type"]
            replaces_review = (
                exam_type == "stage_exam" and exam_policy["big_exam_replaces_review"]
            ) or (
                exam_type == "stage_quiz" and exam_policy["stage_quiz_replaces_review"]
            )
            e_candidate = prev_day + 1
            exam_placed = False
            while e_candidate <= search_limit:
                e_candidate = next_study_day(e_candidate)
                if e_candidate > search_limit:
                    break
                if e_candidate <= prev_day:
                    e_candidate = prev_day + 1
                    continue
                if e_candidate in blocked_days:
                    e_candidate += 1
                    continue

                if not replaces_review:
                    # 阶段小测日不替代普通复测：若当日复测超预算，小测顺延到有容量的学习日。
                    if review_groups_on(e_candidate) > policy["daily_budget_groups"]:
                        exam_extra_wait_days += 1
                        e_candidate += 1
                        continue

                replaced_blocks = 0
                shifted_blocks = 0
                if replaces_review:
                    replaced_blocks = due_counts.pop(e_candidate, 0)
                    shifted_blocks = shift_review_blocks_from_exam(e_candidate, replaced_blocks)

                review_blocks_today = due_counts.get(e_candidate, 0)
                exams.append({
                    "day": e_candidate,
                    "type": exam_type,
                    "label": exam_node["label"],
                    "phase": exam_node["phase"],
                    "phase_label": exam_node.get("phase_label", exam_node["phase"]),
                    "after_wave": wave_index,
                    "after_blocks": exam_node["after_blocks"],
                    "blocks_covered": list(wave["blocks"]),
                    "number": exam_node["number"],
                    "review_blocks_today": review_blocks_today,
                    "review_groups_today": review_groups_on(e_candidate),
                    "replaces_ordinary_review": replaces_review,
                    "replaced_review_blocks": replaced_blocks,
                    "shifted_review_blocks": shifted_blocks,
                })
                blocked_days.add(e_candidate)
                prev_day = e_candidate
                exam_placed = True
                break
            if not exam_placed:
                where = f"在 {weeks} 周（{max_day} 个日历日）内" if weeks is not None else f"在 {search_limit} 个日历日内"
                raise RouteError(
                    f"{where}排不下第 {wave_index} 个波次后的{exam_node['label']}（{exam_node['phase']}）："
                    "阶段测验也必须占用时间，不能省；请增加可用周数 / 学习日，或调整课程期限"
                )

    new_learning_finish_day = max((w["day"] for w in placed_waves), default=0)
    exam_finish_day = max((e["day"] for e in exams), default=0)
    finish_day = max(new_learning_finish_day, exam_finish_day)
    total_waves = len(placed_waves)

    # 阶段摘要改成实际日历日，并挂上阶段测验统计。
    by_phase: dict[str, list[dict]] = defaultdict(list)
    for w in placed_waves:
        by_phase[w["phase"]].append(w)
    exam_by_phase: dict[str, list[dict]] = defaultdict(list)
    for e in exams:
        exam_by_phase[e["phase"]].append(e)
    for p in phase_summary:
        ws = by_phase[p["phase"]]
        es = exam_by_phase[p["phase"]]
        p["first_day"] = ws[0]["day"]
        p["last_day"] = ws[-1]["day"]
        p["actual_span"] = ws[-1]["day"] - ws[0]["day"] + 1
        p["stage_quiz_count"] = sum(1 for e in es if e["type"] == "stage_quiz")
        p["stage_exam_count"] = sum(1 for e in es if e["type"] == "stage_exam")
        p["exam_days"] = [e["day"] for e in es]
        p["exam_finish_day"] = max((e["day"] for e in es), default=None)

    review_load: list[dict] = []
    peak_groups = 0
    peak_day = 0
    peak_due_blocks = 0
    total_review_blocks_after_shift = 0
    for d in sorted(due_counts):
        due_blocks = due_counts[d]
        if due_blocks <= 0:
            continue
        total_review_blocks_after_shift += due_blocks
        groups = math.ceil(due_blocks / policy["merge_blocks_per_group"])
        if groups > peak_groups or (groups == peak_groups and d > peak_day):
            peak_groups = groups
            peak_day = d
            peak_due_blocks = due_blocks
        review_load.append({
            "day": d,
            "due_blocks": due_blocks,
            "review_groups": groups,
            "within_budget": groups <= policy["daily_budget_groups"],
            "shifted_from_exam": any(
                x["actual_day"] == d
                for x in review_origins
            ),
        })

    expected_review_obligations = len(blocks) * len(offsets)
    if total_review_blocks_after_shift != expected_review_obligations:
        raise RouteError(
            f"内部复测任务数不一致：应有 {expected_review_obligations} 块·次，实际 {total_review_blocks_after_shift} 块·次"
        )

    if weeks is not None:
        if finish_day > max_day:
            raise RouteError(
                f"排程需要到第 {finish_day} 个日历日（{total_waves} 个波次 + {len(exams)} 场阶段测验），"
                f"超过 {weeks} 周内最多 {max_day} 个日历日；请放宽期限或减少块"
            )
        if weeks_capacity > study_days:
            raise RouteError(
                f"每周需要 {weeks_capacity} 个波次，但 study_days_per_week={study_days} 不足以完成；请增加每周学习日或放宽期限"
            )

    exam_overhead_days = baseline_with_exams_new_finish - baseline_finish
    review_extra_days = new_learning_finish_day - baseline_with_exams_new_finish
    compact_reason = []
    if total_waves == total_lower:
        compact_reason.append("波次等于阶段/先修/槽位下界")
    else:
        compact_reason.append("波次数高于理论下界或未能证明")
    if review_skipped_study_days == 0 and review_extra_days == 0:
        compact_reason.append("复测负荷未推迟新学")
    else:
        compact_reason.append(
            f"复测负荷跳过候选学习日 {review_skipped_study_days} 个；"
            f"新学相对含阶段测验的无复测基准多 {review_extra_days} 天"
        )
    if exam_overhead_days > 0:
        compact_reason.append(f"阶段测验使新学相对纯波次基准多 {exam_overhead_days} 个学习日")
    if exam_extra_wait_days == 0:
        compact_reason.append("阶段测验未因复测预算额外等待")
    else:
        compact_reason.append(f"阶段测验因复测预算额外等待 {exam_extra_wait_days} 个学习日")
    if len(exams) > 0:
        compact_reason.append(f"阶段测验 {len(exams)} 场已占用 {len(exams)} 个专属学习日")

    exam_summary.update({
        "total_exam_days": len(exams),
        "last_exam_day": exam_finish_day,
        "first_exam_day": min((e["day"] for e in exams), default=0),
        "big_exam_replaced_review_blocks": sum(e["replaced_review_blocks"] for e in exams),
        "big_exam_shifted_review_blocks": sum(e["shifted_review_blocks"] for e in exams),
        "exam_extra_wait_days": exam_extra_wait_days,
    })

    return {
        "project": project,
        "total_blocks": len(blocks),
        "total_slots": sum(b["slots"] for b in blocks),
        "total_waves": total_waves,
        "lower_bound": total_lower,
        "proven_compact": (
            total_waves == total_lower
            and review_extra_days == 0
            and exam_extra_wait_days == 0
        ),
        "compact_detail": "；".join(compact_reason),
        "weeks_available": weeks,
        "weekly_wave_capacity": weeks_capacity,
        "review_policy": policy,
        "exam_policy": exam_policy,
        "study_days": study_days,
        "max_due_blocks_per_day": max_due_blocks_per_day,
        "finish_day": finish_day,
        "new_learning_finish_day": new_learning_finish_day,
        "exam_finish_day": exam_finish_day,
        "baseline_finish_day": baseline_finish,
        "baseline_with_exams_new_finish_day": baseline_with_exams_new_finish,
        "baseline_with_exams_finish_day": baseline_with_exams_finish,
        "exam_overhead_days": exam_overhead_days,
        "review_extra_days": review_extra_days,
        "review_skipped_study_days": review_skipped_study_days,
        "weekly_cap_wait_days": weekly_cap_wait_days,
        "exam_days": len(exams),
        "exam_summary": exam_summary,
        "exams": exams,
        "review_peak_groups": peak_groups,
        "review_peak_day": peak_day,
        "review_peak_due_blocks": peak_due_blocks,
        "review_within_budget": peak_groups <= policy["daily_budget_groups"],
        "last_review_day": max(due_counts) if due_counts else 0,
        "total_review_obligations": len(blocks) * len(offsets),
        "total_review_blocks_after_shift": total_review_blocks_after_shift,
        "review_shift_records": review_origins,
        "phases": phase_summary,
        "waves": placed_waves,
        "review_load": review_load,
    }


def render_markdown(result: dict) -> str:
    policy = result["review_policy"]
    exam_policy = result["exam_policy"]
    exam_summary = result["exam_summary"]
    lines = [f"【路线排程结果｜{result['project']}】"]
    lines.append(
        f"总块数：{result['total_blocks']}；总槽位：{result['total_slots']}；阶段数：{len(result['phases'])}；"
        f"复测任务：{result['total_review_obligations']} 块·次（每块 {len(policy['offsets'])} 次）"
    )
    if result["proven_compact"]:
        compact_note = "已证明在阶段边界 / 先修 / 每波≤2槽位约束下波次最少，且复测未推迟新学、阶段测验未因复测预算等待"
    elif result["total_waves"] == result["lower_bound"]:
        compact_note = (
            f"波次已达内容下界，但复测使新学相对含阶段测验基准多 {result['review_extra_days']} 个学习日、"
            f"阶段测验因复测预算等待 {exam_summary['exam_extra_wait_days']} 个学习日"
        )
    else:
        compact_note = "紧凑排程（未证明全局最优）"
    lines.append(
        f"最少学习日（波次）：{result['total_waves']}（{compact_note}）；"
        f"新学完成：第 {result['new_learning_finish_day']} 天；"
        f"阶段测验结束：第 {result['exam_finish_day']} 天；"
        f"路线日历跨度：第 1–{result['finish_day']} 天；最后复测到第 {result['last_review_day']} 天"
    )
    lines.append(
        f"排程依据：{result['compact_detail']}；基准：纯波次新学第 {result['baseline_finish_day']} 天，"
        f"含阶段测验无复测新学第 {result['baseline_with_exams_new_finish_day']} 天"
    )
    if result["weekly_wave_capacity"] is not None:
        lines.append(
            f"每周路线容量：按 {result['weeks_available']} 周排完，需 {result['weekly_wave_capacity']} 个波次日/周"
            f"（study_days_per_week={result['study_days']}，每周最多 7 个日历日；阶段测验日占非新块日）"
        )
    else:
        lines.append("每周路线容量：未给可用周数；先按最少学习日执行，再由路线卡确定每周上限")
    lines.append(
        "复测政策："
        f"D+{'/D+'.join(str(x) for x in policy['offsets'])}；"
        f"每日预算 {policy['daily_budget_groups']} 组；"
        f"同日最多 {policy['merge_blocks_per_group']} 块合并为 1 组；"
        f"每日最多 {result['max_due_blocks_per_day']} 个块到期"
    )
    if exam_policy["enabled"]:
        groups = exam_policy.get("big_exam_phase_groups") or [[p] for p in result["phases"]]
        group_note = "；大卷阶段分组：" + " / ".join("+".join(g) for g in groups) if exam_policy["big_exam_at_phase_end"] else ""
        lines.append(
            "阶段测验政策："
            f"每 {exam_policy['stage_quiz_every_blocks']} 块阶段小测；阶段末阶段大卷；"
            f"阶段小测{'替代' if exam_policy['stage_quiz_replaces_review'] else '不替代'}普通复测；"
            f"阶段大卷{'替代' if exam_policy['big_exam_replaces_review'] else '不替代'}普通复测{group_note}"
        )
    else:
        lines.append("阶段测验政策：已关闭（不推荐用于正式路线）")
    lines.append(
        f"复测峰值：第 {result['review_peak_day']} 天 {result['review_peak_groups']} 组"
        f"（{result['review_peak_due_blocks']} 个块到期；预算 {policy['daily_budget_groups']} 组）"
        f" → {'✅ 不超预算' if result['review_within_budget'] else '❌ 超预算'}；"
        f"复测负荷跳过候选学习日：{result['review_skipped_study_days']} 个"
        f"（新学相对含阶段测验的无复测基准多 {result['review_extra_days']} 天；"
        f"阶段测验本身使新学相对纯波次基准多 {result['exam_overhead_days']} 天）"
    )
    lines.append(
        f"阶段测验：阶段小测 {exam_summary['stage_quiz_count']} 场 / 阶段大卷 {exam_summary['stage_exam_count']} 场；"
        f"共占 {exam_summary['total_exam_days']} 个专属学习日；"
        f"阶段大卷替代普通复测 {exam_summary['big_exam_replaced_review_blocks']} 块·次、"
        f"顺延 {exam_summary['big_exam_shifted_review_blocks']} 块·次；"
        f"因复测预算额外等待 {exam_summary['exam_extra_wait_days']} 个学习日"
    )
    lines.append("")
    lines.append("阶段明细：")
    for p in result["phases"]:
        extra = ""
        if p.get("stage_quiz_count") or p.get("stage_exam_count"):
            extra = (
                f"；阶段小测 {p.get('stage_quiz_count', 0)} 场 / 阶段大卷 {p.get('stage_exam_count', 0)} 场"
                f"（考试日 {p.get('exam_days', [])}）"
            )
        lines.append(
            f"- {p['phase']}：{p['blocks']} 块 / {p['slots']} 槽位 / {p['waves']} 波次"
            f"（第 {p['first_day']}–{p['last_day']} 天；下界 {p['lower_bound']}）{extra}"
        )
    lines.append("")
    lines.append("波次表：")
    lines.append("| 日历日 | 波次 | 阶段 | 块 | 槽位 | 当日到期块 | 当日复测组 |")
    lines.append("|---:|---:|---|---|---:|---:|---:|")
    for w in result["waves"]:
        lines.append(
            f"| {w['day']} | {w['study_day']} | {w['phase']} | {', '.join(w['blocks'])} |"
            f" {w['slots']} | {w['due_blocks_today']} | {w['review_groups_today']} |"
        )
    lines.append("")
    if result["exams"]:
        lines.append("阶段测验表：")
        lines.append("| 日历日 | 类型 | 阶段 | 覆盖到第几块 | 触发波次 | 当日普通复测组 | 备注 |")
        lines.append("|---:|---|---|---:|---:|---:|---|")
        for e in result["exams"]:
            note = "替代普通复测" if e["replaces_ordinary_review"] else "保留普通复测"
            if e["replaces_ordinary_review"]:
                note += f"；顺延 {e['shifted_review_blocks']} 块·次"
            lines.append(
                f"| {e['day']} | {e['label']} | {e['phase_label']} | {e['after_blocks']} |"
                f" {e['after_wave']} | {e['review_groups_today']} | {note} |"
            )
        lines.append("")
    lines.append("复测负荷（只列有到期复测的天；合并组后均 ≤ 预算）：")
    lines.append("| 日历日 | 到期块 | 复测组 / 预算 | 是否超预算 |")
    lines.append("|---:|---:|---:|---|")
    for r in result["review_load"]:
        lines.append(
            f"| {r['day']} | {r['due_blocks']} | {r['review_groups']} / {policy['daily_budget_groups']} |"
            f" {'✅' if r['within_budget'] else '❌'} |"
        )
    if result["review_shift_records"]:
        lines.append("")
        lines.append("阶段大卷顺延复测记录：")
        for s in result["review_shift_records"]:
            lines.append(
                f"- 第 {s['original_day']} 天 → 第 {s['actual_day']} 天：{s['blocks']} 块·次（{s['reason']}）"
            )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="按内容结构试排 study-tutor 学习路线（含复测与阶段测验负荷）")
    parser.add_argument("--input", required=True, type=Path, help="route-input.json 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON（默认输出 Markdown）")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise RouteError("输入必须是 JSON 对象")
        result = build_route(data)
    except (OSError, json.JSONDecodeError, RouteError) as exc:
        print(f"❌ 路线排程失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
