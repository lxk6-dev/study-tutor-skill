#!/usr/bin/env python3
"""按内容结构试排学习路线（只读输入文件，不修改状态）。

输入 JSON（由 AI 根据内容画像自动生成，不要求用户填写）：
{
  "project": "示例课程",
  "weeks_available": 2,                 // 可选；用于反推每周路线容量
  "phases": ["阶段一", "阶段二"],        // 可选；不写则按首次出现顺序
  "blocks": [
    {"id": "1", "phase": "阶段一", "difficulty": "★", "prereqs": []},
    {"id": "4", "phase": "阶段一", "difficulty": "★★★", "prereqs": ["3"]}
  ]
}

槽位规则：★ / ★★ = 1 个槽位；★★★ 拆 A/B = 2 个槽位（也可直接用 "slots": 1 或 2）。
约束：每个波次最多 2 个槽位；前置块必须排在更早波次；不跨阶段混排。
输出：紧凑排程、每阶段波次、总学习日、给定周数时的每周路线容量。

用法：
    python3 scripts/plan_route.py --input state/route-input.json
    python3 scripts/plan_route.py --input references/route-input.example.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


class RouteError(ValueError):
    pass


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
            if not isinstance(slots, int) or slots not in (1, 2):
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

    # 全图环检测（跨阶段依赖已经拒绝，阶段内也检查）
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
        if not isinstance(weeks, int) or weeks <= 0:
            raise RouteError("weeks_available 必须是正整数")
    return project, blocks, phases, weeks


def schedule_phase(phase_blocks: list[dict], by_id: dict[str, dict]) -> tuple[list[list[dict]], int]:
    """返回该阶段的波次（每波 block 列表）和理论下界。"""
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
        chosen: list[dict] = []
        # 2 槽位块单独占满一波；否则双 1 槽位块拼一波。
        two = next((b for b in ready if b["slots"] == 2), None)
        if two is not None:
            chosen = [two]
        else:
            chosen = ready[:2]
        waves.append(chosen)
        done.update(b["id"] for b in chosen)
        pending = [b for b in pending if b["id"] not in done]
    return waves, lower


def build_route(data: dict) -> dict:
    project, blocks, phases, weeks = load_blocks(data)
    by_id = {b["id"]: b for b in blocks}

    all_waves: list[dict] = []
    phase_summary: list[dict] = []
    day = 0
    total_lower = 0
    for phase in phases:
        phase_blocks = [b for b in blocks if b["phase"] == phase]
        if not phase_blocks:
            raise RouteError(f"阶段「{phase}」没有 block")
        waves, lower = schedule_phase(phase_blocks, by_id)
        start = day + 1
        for wave in waves:
            day += 1
            all_waves.append({
                "day": day,
                "phase": phase,
                "blocks": [b["id"] for b in wave],
                "slots": sum(b["slots"] for b in wave),
            })
        phase_summary.append({
            "phase": phase,
            "blocks": len(phase_blocks),
            "slots": sum(b["slots"] for b in phase_blocks),
            "waves": len(waves),
            "lower_bound": lower,
            "first_day": start,
            "last_day": day,
        })
        total_lower += lower

    total_slots = sum(b["slots"] for b in blocks)
    weeks_capacity = None
    if weeks is not None:
        weeks_capacity = math.ceil(day / weeks)
        if weeks_capacity > 7 or day > weeks * 7:
            raise RouteError(
                f"排程至少需要 {day} 个学习日，超过 {weeks} 周内最多 {weeks * 7} 个学习日；请放宽期限或减少块"
            )

    return {
        "project": project,
        "total_blocks": len(blocks),
        "total_slots": total_slots,
        "total_waves": day,
        "lower_bound": total_lower,
        "proven_compact": day == total_lower,
        "weeks_available": weeks,
        "weekly_wave_capacity": weeks_capacity,
        "phases": phase_summary,
        "waves": all_waves,
    }


def render_markdown(result: dict) -> str:
    lines = [f"【路线排程结果｜{result['project']}】"]
    lines.append(f"总块数：{result['total_blocks']}；总槽位：{result['total_slots']}；阶段数：{len(result['phases'])}")
    compact_note = "已证明在阶段边界 / 先修 / 每波≤2槽位约束下最少" if result["proven_compact"] else "紧凑排程（未证明全局最优）"
    lines.append(f"最少学习日（波次）：{result['total_waves']}（{compact_note}）")
    if result["weekly_wave_capacity"] is not None:
        lines.append(
            f"每周路线容量：按 {result['weeks_available']} 周排完，需 {result['weekly_wave_capacity']} 个波次日/周（每周最多 7 个学习日）"
        )
    else:
        lines.append("每周路线容量：未给可用周数；先按最少学习日执行，再由路线卡确定每周上限")
    lines.append("")
    lines.append("阶段明细：")
    for p in result["phases"]:
        lines.append(
            f"- {p['phase']}：{p['blocks']} 块 / {p['slots']} 槽位 / {p['waves']} 波次（第 {p['first_day']}–{p['last_day']} 学习日；下界 {p['lower_bound']}）"
        )
    lines.append("")
    lines.append("波次表：")
    lines.append("| 学习日 | 阶段 | 块 | 槽位 |")
    lines.append("|---:|---|---|---:|")
    for w in result["waves"]:
        lines.append(f"| {w['day']} | {w['phase']} | {', '.join(w['blocks'])} | {w['slots']} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="按内容结构试排 study-tutor 学习路线")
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
