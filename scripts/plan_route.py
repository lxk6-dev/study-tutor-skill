#!/usr/bin/env python3
"""按内容结构试排学习路线，并把复测负荷纳入约束（只读输入文件，不修改状态）。

输入 JSON（由 AI 根据内容画像自动生成，不要求用户填写）：
{
  "project": "示例课程",
  "weeks_available": 2,                 // 可选；用于反推每周路线容量与最晚日历日
  "phases": ["阶段一", "阶段二"],        // 可选；不写则按首次出现顺序
  "review_policy": {                    // 可选；不写则用默认值
    "offsets": [1, 3, 7, 14, 30],       // 复测偏移：D+1 / D+3 / ...
    "daily_budget_groups": 2,           // 每日最多复测组数；极速路线最高 3
    "merge_blocks_per_group": 2,        // 同日最多 2 个块的复测合并为 1 组（4–6 题）
    "study_days_per_week": 7            // 每周可开新块的学习日数；如 4 表示每周 4 天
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
- 若某天复测负荷会超预算，新块波次自动向后找下一天；不是压缩复测。
输出：满足阶段、先修、槽位和复测负荷约束的紧凑排程、复测负荷表、峰值、总学习日/日历跨度。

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


def build_route(data: dict) -> dict:
    project, blocks, phases, weeks = load_blocks(data)
    policy = load_review_policy(data)
    by_id = {b["id"]: b for b in blocks}
    unplaced, phase_summary, total_lower = build_unplaced_waves(blocks, phases, by_id)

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

    # 先算一条完全不管复测的基准排程，用于识别复测负荷造成的额外推迟。
    baseline_day = 0
    for _ in unplaced:
        baseline_day = next_study_day(baseline_day + 1)
    baseline_finish = baseline_day

    due_counts: dict[int, int] = defaultdict(int)
    placed_waves: list[dict] = []
    review_skipped_study_days = 0
    prev_day = 0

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
                "review_groups_today": math.ceil(due_today / policy["merge_blocks_per_group"]) if due_today else 0,
            })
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

    finish_day = prev_day
    total_waves = len(placed_waves)

    # 阶段摘要改成实际日历日。
    by_phase: dict[str, list[dict]] = defaultdict(list)
    for w in placed_waves:
        by_phase[w["phase"]].append(w)
    for p in phase_summary:
        ws = by_phase[p["phase"]]
        p["first_day"] = ws[0]["day"]
        p["last_day"] = ws[-1]["day"]
        p["actual_span"] = ws[-1]["day"] - ws[0]["day"] + 1

    review_load: list[dict] = []
    peak_groups = 0
    peak_day = 0
    peak_due_blocks = 0
    for d in sorted(due_counts):
        due_blocks = due_counts[d]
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
        })

    weeks_capacity = None
    if weeks is not None:
        weeks_capacity = math.ceil(total_waves / weeks)
        if finish_day > max_day:
            raise RouteError(
                f"排程需要 {finish_day} 个日历日（{total_waves} 个波次），超过 {weeks} 周内最多 {max_day} 个日历日；请放宽期限或减少块"
            )
        if weeks_capacity > study_days:
            raise RouteError(
                f"每周需要 {weeks_capacity} 个波次，但 study_days_per_week={study_days} 不足以完成；请增加每周学习日或放宽期限"
            )

    review_extra_days = finish_day - baseline_finish
    compact_reason = []
    if total_waves == total_lower:
        compact_reason.append("波次等于阶段/先修/槽位下界")
    else:
        compact_reason.append("波次数高于理论下界或未能证明")
    if review_skipped_study_days == 0:
        compact_reason.append("复测负荷未造成额外等待")
    else:
        compact_reason.append(f"复测负荷造成额外等待 {review_skipped_study_days} 个学习日")

    return {
        "project": project,
        "total_blocks": len(blocks),
        "total_slots": sum(b["slots"] for b in blocks),
        "total_waves": total_waves,
        "lower_bound": total_lower,
        "proven_compact": total_waves == total_lower and review_skipped_study_days == 0,
        "compact_detail": "；".join(compact_reason),
        "weeks_available": weeks,
        "weekly_wave_capacity": weeks_capacity,
        "review_policy": policy,
        "study_days": study_days,
        "max_due_blocks_per_day": max_due_blocks_per_day,
        "finish_day": finish_day,
        "baseline_finish_day": baseline_finish,
        "review_extra_days": review_extra_days,
        "review_skipped_study_days": review_skipped_study_days,
        "review_peak_groups": peak_groups,
        "review_peak_day": peak_day,
        "review_peak_due_blocks": peak_due_blocks,
        "review_within_budget": peak_groups <= policy["daily_budget_groups"],
        "last_review_day": max(due_counts) if due_counts else 0,
        "total_review_obligations": len(blocks) * len(offsets),
        "phases": phase_summary,
        "waves": placed_waves,
        "review_load": review_load,
    }


def render_markdown(result: dict) -> str:
    policy = result["review_policy"]
    lines = [f"【路线排程结果｜{result['project']}】"]
    lines.append(
        f"总块数：{result['total_blocks']}；总槽位：{result['total_slots']}；阶段数：{len(result['phases'])}；"
        f"复测任务：{result['total_review_obligations']} 组（每块 {len(policy['offsets'])} 次）"
    )
    if result["proven_compact"]:
        compact_note = "已证明在阶段边界 / 先修 / 每波≤2槽位约束下波次最少，且复测负荷未造成额外等待"
    elif result["total_waves"] == result["lower_bound"]:
        compact_note = f"波次已达内容下界，但复测负荷造成额外等待 {result['review_skipped_study_days']} 个学习日"
    else:
        compact_note = "紧凑排程（未证明全局最优）"
    lines.append(
        f"最少学习日（波次）：{result['total_waves']}（{compact_note}）；"
        f"日历跨度：第 1–{result['finish_day']} 学习日（最后复测到第 {result['last_review_day']} 天）"
    )
    lines.append(f"排程依据：{result['compact_detail']}")
    if result["weekly_wave_capacity"] is not None:
        lines.append(
            f"每周路线容量：按 {result['weeks_available']} 周排完，需 {result['weekly_wave_capacity']} 个波次日/周"
            f"（study_days_per_week={result['study_days']}，每周最多 7 个日历日）"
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
    lines.append(
        f"复测峰值：第 {result['review_peak_day']} 天 {result['review_peak_groups']} 组"
        f"（{result['review_peak_due_blocks']} 个块到期；预算 {policy['daily_budget_groups']} 组）"
        f" → {'✅ 不超预算' if result['review_within_budget'] else '❌ 超预算'}；"
        f"复测造成额外等待：{result['review_skipped_study_days']} 个学习日（日历多 {result['review_extra_days']} 天）"
    )
    lines.append("")
    lines.append("阶段明细：")
    for p in result["phases"]:
        lines.append(
            f"- {p['phase']}：{p['blocks']} 块 / {p['slots']} 槽位 / {p['waves']} 波次"
            f"（第 {p['first_day']}–{p['last_day']} 天；下界 {p['lower_bound']}）"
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
    lines.append("复测负荷（只列有到期复测的天；合并组后均 ≤ 预算）：")
    lines.append("| 日历日 | 到期块 | 复测组 / 预算 | 是否超预算 |")
    lines.append("|---:|---:|---:|---|")
    for r in result["review_load"]:
        lines.append(
            f"| {r['day']} | {r['due_blocks']} | {r['review_groups']} / {policy['daily_budget_groups']} |"
            f" {'✅' if r['within_budget'] else '❌'} |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="按内容结构试排 study-tutor 学习路线（含复测负荷）")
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
