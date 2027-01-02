#!/usr/bin/env python3
"""掌握概率 / 遗忘模型（BKT 简化版），供 study-tutor 选择下一块或下一组复测。

数据来源：
- state/knowledge-map.md：概念 ID、块、前置、当前状态、证据；
- state/mastery-model.json：自动维护的 p_mastery、half_life_days、last_seen 等；
- 每次批改后由 AI 调用 `update` 写入一条答题证据（不要求用户填写）。

模型：
1. 每个概念维护掌握概率 p（0–1）与遗忘半衰期 h（天）。
2. 答题结果按 BKT 简化版更新：
   - 答对：P(L|对) = p(1-s) / [p(1-s)+(1-p)g]
   - 答错：P(L|错) = ps / [ps+(1-p)(1-g)]
   - 再按学习转化率 T 更新：p' = p_post + (1-p_post)T
   其中 g = 猜对率，s = 失误率，T = 学习转化率（均可先用默认值，再由延迟测试校准）。
3. 两件事之间按遗忘曲线衰减：p(t+Δt) = p(t)·2^(-Δt/h)。
4. 排名：
   - 复习分 =（上次掌握概率 − 现在保持概率）× 重要性；越忘越优先；
   - 新块分 = 平均[(1−现在掌握概率)×重要性×(1+解锁数)] / 槽位数。
   复测制度仍然优先于新块：有到期复测先做复测。

用法：
    python3 scripts/mastery_model.py --root . sync
    python3 scripts/mastery_model.py --root . update --concept CS-01-01 --result correct --confidence sure --feynman pass --delayed
    python3 scripts/mastery_model.py --root . rank --route-input state/route-input.json
    python3 scripts/mastery_model.py --root . rank --json
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

CONCEPT_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+$")

STATUS_PRIOR = {
    "⬜ 未学": 0.05,
    "📖 已讲未测": 0.35,
    "⚠️ 薄弱": 0.25,
    "✅ 已掌握": 0.85,
    "⏭️ 免修": 0.95,
}
STATUS_HALF_LIFE = {
    "⬜ 未学": 1.0,
    "📖 已讲未测": 2.0,
    "⚠️ 薄弱": 1.5,
    "✅ 已掌握": 14.0,
    "⏭️ 免修": 60.0,
}
DEFAULT_PARAMS = {
    "learn_rate": 0.18,
    "guess": 0.20,
    "slip": 0.10,
    "min_half_life": 0.5,
    "max_half_life": 180.0,
}


class ModelError(ValueError):
    pass


def table_cells(line: str) -> list[str] | None:
    if not line.strip().startswith("|") or not line.strip().endswith("|"):
        return None
    return [c.strip() for c in line.strip()[1:-1].split("|")]


def parse_iso_date(text: str | None) -> dt.date | None:
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        return None


def get_section(text: str, heading: str) -> str | None:
    m = re.search(rf"^## {re.escape(heading)}\s*$", text, re.M)
    if not m:
        return None
    tail = text[m.end():]
    nxt = re.search(r"^## ", tail, re.M)
    return tail[:nxt.start()] if nxt else tail


def parse_knowledge_map(root: Path) -> tuple[dict[str, dict], dict[str, list[str]]]:
    path = root / "state" / "knowledge-map.md"
    if not path.exists():
        raise ModelError(f"缺少文件：{path}")
    text = path.read_text(encoding="utf-8")
    section = get_section(text, "概念级掌握表")
    if section is None:
        raise ModelError("knowledge-map.md 缺少「## 概念级掌握表」")
    concepts: dict[str, dict] = {}
    prereq_graph: dict[str, list[str]] = {}
    for line in section.splitlines():
        cells = table_cells(line)
        if not cells or len(cells) != 6 or not CONCEPT_ID_RE.fullmatch(cells[0]):
            continue
        cid, block, name, prereq_text, status, evidence = cells
        prereq_text = prereq_text.strip()
        prereqs = [] if prereq_text in ("", "无", "—") else [
            p.strip() for p in re.split(r"[、,，\s]+", prereq_text) if p.strip() and p.strip() not in ("无", "—")
        ]
        concepts[cid] = {
            "concept": name,
            "block": block,
            "status": status,
            "evidence": evidence,
            "prereqs": prereqs,
        }
        prereq_graph[cid] = prereqs
    return concepts, prereq_graph


def default_model() -> dict:
    return {
        "version": 1,
        "updated_at": None,
        "params": dict(DEFAULT_PARAMS),
        "concepts": {},
    }


def load_model(path: Path) -> dict:
    if not path.exists():
        return default_model()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ModelError(f"mastery-model.json 不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise ModelError("mastery-model.json 顶层必须是对象")
    base = default_model()
    base.update(data)
    base["params"] = {**DEFAULT_PARAMS, **(data.get("params") or {})}
    if not isinstance(base.get("concepts"), dict):
        raise ModelError("mastery-model.json 的 concepts 必须是对象")
    return base


def save_model(path: Path, model: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sync_model(root: Path, today: str | None = None) -> tuple[dict, dict[str, list[str]], list[str]]:
    concepts, prereq_graph = parse_knowledge_map(root)
    path = root / "state" / "mastery-model.json"
    model = load_model(path)
    old_concepts = model.get("concepts", {})
    new_concepts: dict[str, dict] = {}
    notes: list[str] = []
    for cid, info in concepts.items():
        old = old_concepts.get(cid) if isinstance(old_concepts.get(cid), dict) else None
        status = info["status"]
        if status not in STATUS_PRIOR:
            raise ModelError(f"knowledge-map 概念 {cid} 状态非法：{status}")
        if old is None:
            p = STATUS_PRIOR[status]
            h = STATUS_HALF_LIFE[status]
            new_concepts[cid] = {
                "block": info["block"],
                "concept": info["concept"],
                "status": status,
                "p_mastery": p,
                "half_life_days": h,
                "last_seen": None,
                "updates": 0,
                "last_result": "未测",
                "importance": 1.0,
                "evidence": info["evidence"],
            }
            notes.append(f"新增 {cid}（{status} → p={p:.2f}, h={h:g} 天）")
        else:
            old = dict(old)
            old["block"] = info["block"]
            old["concept"] = info["concept"]
            old["status"] = status
            old["evidence"] = info["evidence"]
            # 没有真实答题更新时，知识档案状态变化就直接重置先验；有更新则保留模型值。
            if int(old.get("updates", 0) or 0) == 0 and old.get("p_mastery") is not None:
                if old.get("last_result") in (None, "未测") or old.get("last_seen") is None:
                    old["p_mastery"] = STATUS_PRIOR[status]
                    old["half_life_days"] = STATUS_HALF_LIFE[status]
            old["p_mastery"] = clamp(float(old.get("p_mastery", STATUS_PRIOR[status])), 0.001, 0.999)
            old["half_life_days"] = clamp(float(old.get("half_life_days", STATUS_HALF_LIFE[status])), 0.5, 180.0)
            new_concepts[cid] = old
    removed = sorted(set(old_concepts) - set(concepts))
    if removed:
        notes.append("从模型移除已不在 knowledge-map 的概念：" + "、".join(removed))
    model["version"] = 1
    model["params"] = {**DEFAULT_PARAMS, **(model.get("params") or {})}
    model["concepts"] = new_concepts
    if today:
        model["updated_at"] = today
    elif not model.get("updated_at"):
        model["updated_at"] = dt.date.today().isoformat()
    save_model(path, model)
    return model, prereq_graph, notes


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def decayed_p(item: dict, today: dt.date) -> tuple[float, float]:
    """返回 (现在的保持概率, 距上次证据天数)。"""
    p = float(item.get("p_mastery", 0.05))
    h = max(float(item.get("half_life_days", 1.0)), 0.01)
    last = parse_iso_date(item.get("last_seen"))
    if last is None:
        return p, 0.0
    days = max((today - last).days, 0)
    return clamp(p * (0.5 ** (days / h)), 0.0, 1.0), float(days)


def update_concept(root: Path, args: argparse.Namespace) -> tuple[dict, str]:
    today = parse_iso_date(args.today) or dt.date.today()
    model, _, _ = sync_model(root, today.isoformat())
    cid = args.concept.strip()
    if cid not in model["concepts"]:
        raise ModelError(f"概念不存在：{cid}（先写入 knowledge-map.md）")
    item = model["concepts"][cid]
    params = model["params"]
    p_now, days_since = decayed_p(item, today)

    g = float(params["guess"])
    s = float(params["slip"])
    T = float(params["learn_rate"])
    if args.result == "correct":
        like_l, like_not = 1.0 - s, g
    elif args.result == "wrong":
        like_l, like_not = s, 1.0 - g
    else:  # partial：用正确/错误似然的几何均值，表示有信息但不强
        like_l, like_not = math.sqrt(max((1.0 - s) * s, 0.0)), math.sqrt(max(g * (1.0 - g), 0.0))
    denom = p_now * like_l + (1.0 - p_now) * like_not
    posterior = (p_now * like_l / denom) if denom > 0 else p_now
    posterior = clamp(posterior, 0.001, 0.999)

    transition_factor = {"correct": 1.0, "partial": 0.5, "wrong": 0.25}[args.result]
    p_new = posterior + (1.0 - posterior) * T * transition_factor
    p_new *= 0.93 ** max(int(args.hints), 0)
    p_new = clamp(p_new, 0.001, 0.999)

    h = float(item.get("half_life_days", 1.0))
    if args.result == "correct":
        h *= 1.05
    elif args.result == "partial":
        h *= 0.92
    else:
        h *= 0.78
    if args.confidence == "sure" and args.result == "wrong":
        h *= 0.75
    if args.confidence == "unsure" and args.result == "correct":
        h *= 0.90
    if args.feynman == "pass":
        h *= 1.06
    elif args.feynman == "partial":
        h *= 0.95
    elif args.feynman == "fail":
        h *= 0.80
    if args.delayed:
        h *= 1.12 if args.result == "correct" else 0.85
    if args.transfer:
        h *= 1.20 if args.result == "correct" else (1.05 if args.result == "partial" else 0.80)
    h *= 0.90 ** max(int(args.hints), 0)
    h = clamp(h, float(params["min_half_life"]), float(params["max_half_life"]))

    item.update({
        "p_mastery": round(p_new, 4),
        "half_life_days": round(h, 3),
        "last_seen": today.isoformat(),
        "last_result": args.result,
        "last_confidence": args.confidence,
        "hints": int(args.hints),
        "feynman": args.feynman,
        "transfer": bool(args.transfer),
        "delayed": bool(args.delayed),
        "updates": int(item.get("updates", 0) or 0) + 1,
        "last_update": today.isoformat(),
    })
    save_model(root / "state" / "mastery-model.json", model)
    msg = (
        f"{cid}：{p_now:.3f} → {p_new:.3f}（{args.result}，衰减 {days_since:g} 天，"
        f"半衰期 {h:.2f} 天；上次 {item.get('last_seen')}）"
    )
    return model, msg


def parse_route_input(route_input: Path | None) -> tuple[list[dict], set[str], list[str]]:
    if route_input is None or not route_input.exists():
        return [], set(), []
    data = json.loads(route_input.read_text(encoding="utf-8"))
    blocks = data.get("blocks") or []
    completed = {str(x).strip() for x in (data.get("completed_blocks") or [])}
    phases = data.get("phases")
    if not isinstance(phases, list) or not phases:
        phases = []
        for b in blocks:
            p = str(b.get("phase", "")).strip()
            if p and p not in phases:
                phases.append(p)
    return blocks, completed, [str(p).strip() for p in phases]


def concept_matches_block(block_label: str, block_id: str) -> bool:
    if block_id in block_label:
        if block_id.isdigit():
            return re.search(rf"(?<!\d){re.escape(block_id)}(?!\d)", block_label) is not None
        return True
    return False


def rank_actions(root: Path, route_input: Path | None = None, today: str | None = None) -> dict:
    day = parse_iso_date(today) or dt.date.today()
    model_path = root / "state" / "mastery-model.json"
    if not model_path.exists():
        model, prereq_graph, _ = sync_model(root, day.isoformat())
    else:
        model = load_model(model_path)
        _, prereq_graph = parse_knowledge_map(root)
    concepts = model.get("concepts", {})
    dependents: dict[str, int] = collections.Counter()
    for cid, prereqs in prereq_graph.items():
        for p in prereqs:
            dependents[p] += 1

    review_rows: list[dict] = []
    concept_state: dict[str, dict] = {}
    for cid, item in concepts.items():
        status = item.get("status", "⬜ 未学")
        p_now, days_since = decayed_p(item, day)
        p_saved = float(item.get("p_mastery", 0.05))
        importance = float(item.get("importance", 1.0) or 1.0)
        unlock = dependents.get(cid, 0)
        concept_state[cid] = {
            "p_now": p_now,
            "p_saved": p_saved,
            "days_since": days_since,
            "importance": importance,
            "unlock": unlock,
            "status": status,
        }
        if status in ("⬜ 未学", "⏭️ 免修") or item.get("last_seen") is None:
            continue
        drop = max(p_saved - p_now, 0.0)
        # 复习分：忘得越多、越重要越优先；没有明显衰减也给很小基础分。
        review_score = (drop * importance) + (0.02 * importance if p_now < 0.75 else 0.0)
        if review_score > 0:
            review_rows.append({
                "concept_id": cid,
                "block": item.get("block", ""),
                "status": status,
                "p_saved": round(p_saved, 3),
                "p_now": round(p_now, 3),
                "days_since": round(days_since, 1),
                "half_life_days": item.get("half_life_days"),
                "review_score": round(review_score, 4),
                "urgent": p_now < 0.55 and drop >= 0.08,
            })
    review_rows.sort(key=lambda x: (-x["review_score"], x["p_now"]))
    review_rows = review_rows[:8]

    blocks, completed, phases = parse_route_input(route_input)
    ready_blocks: list[dict] = []
    block_ids = {str(b.get("id")) for b in blocks}
    # 阶段门：只在最早的尚未完成阶段里选下一块；不能因为后面阶段分数略高就跨阶段跳块。
    remaining_phases = [
        p for p in phases
        if any(str(b.get("phase", "")).strip() == p and str(b.get("id")) not in completed for b in blocks)
    ]
    active_phase = remaining_phases[0] if remaining_phases else None
    for raw in blocks:
        if active_phase is not None and str(raw.get("phase", "")).strip() != active_phase:
            continue
        bid = str(raw.get("id", "")).strip()
        if not bid:
            continue
        prereqs = [str(x).strip() for x in (raw.get("prereqs") or [])]
        # 路线输入只含尚未完成的块：前置若仍在路线输入里且未完成，则未就绪；不在路线输入里视为已完成。
        unready = [p for p in prereqs if p in block_ids and p not in completed]
        if unready:
            continue
        slots = raw.get("slots")
        if slots not in (1, 2):
            difficulty = str(raw.get("difficulty", "")).strip()
            slots = 2 if difficulty == "★★★" else 1
        block_concepts = [
            cid for cid, item in concepts.items()
            if concept_matches_block(str(item.get("block", "")), bid)
        ]
        if block_concepts:
            vals = []
            for cid in block_concepts:
                s = concept_state[cid]
                vals.append((1.0 - s["p_now"]) * s["importance"] * (1.0 + min(3.0, s["unlock"] * 0.5)))
            base = sum(vals) / len(vals)
            known = True
        else:
            # 尚未细化到概念 ID 的新块：用未学先验 p=0.05，避免把“没有数据”误当已掌握。
            base = (1.0 - STATUS_PRIOR["⬜ 未学"]) * 1.0 * (1.0 + 1.0)
            known = False
        unlock_blocks = sum(1 for b in blocks if bid in [str(x) for x in (b.get("prereqs") or [])])
        score = base * (1.0 + min(3.0, unlock_blocks * 0.5)) / float(slots)
        ready_blocks.append({
            "block_id": bid,
            "phase": raw.get("phase", ""),
            "slots": slots,
            "concepts": block_concepts,
            "known_concepts": known,
            "score": round(score, 4),
            "order": len(ready_blocks),
        })
    ready_blocks.sort(key=lambda x: (-x["score"], x["order"]))
    for b in ready_blocks:
        b.pop("order", None)

    summary = {
        "concepts": len(concepts),
        "status_counts": dict(collections.Counter(v.get("status") for v in concepts.values())),
        "average_p_now": round(
            sum(v["p_now"] for k, v in concept_state.items() if v["status"] != "⏭️ 免修") /
            max(1, sum(1 for v in concept_state.values() if v["status"] != "⏭️ 免修")),
            3,
        ) if concept_state else 0.0,
    }
    urgent = review_rows[0] if review_rows and review_rows[0]["urgent"] else None
    if urgent:
        recommendation = f"先做复测：{urgent['concept_id']}（保持概率 {urgent['p_now']:.2f}，已过 {urgent['days_since']:.0f} 天）"
    elif ready_blocks:
        recommendation = f"按考试日程清到期复测；无到期则开新块：第 {ready_blocks[0]['block_id']} 块（新块分 {ready_blocks[0]['score']:.3f}）"
    elif review_rows:
        recommendation = f"先做复习：{review_rows[0]['concept_id']}（复习分 {review_rows[0]['review_score']:.3f}）"
    else:
        recommendation = "没有可排的候选；先检查 route-input.json 或 knowledge-map.md"
    return {
        "date": day.isoformat(),
        "summary": summary,
        "review_priority": review_rows,
        "new_block_priority": ready_blocks[:8],
        "recommendation": recommendation,
    }


def render_rank(result: dict) -> str:
    s = result["summary"]
    lines = [f"【掌握模型排名｜{result['date']}】"]
    lines.append(
        f"概念数：{s['concepts']}；平均当前掌握概率：{s['average_p_now']:.2f}；"
        f"状态分布：{s['status_counts']}"
    )
    lines.append("")
    lines.append("复习优先（复测制度优先于新块；按“上次掌握 − 现在保持”排序）：")
    if result["review_priority"]:
        for i, r in enumerate(result["review_priority"], 1):
            lines.append(
                f"{i}. {r['concept_id']}（{r['block']}）：p 上次 {r['p_saved']:.2f} → 现在 {r['p_now']:.2f}，"
                f"已过 {r['days_since']:.0f} 天，半衰期 {r['half_life_days']} 天，复习分 {r['review_score']:.3f}"
                + ("；⚠️ 优先" if r["urgent"] else "")
            )
    else:
        lines.append("（暂无有证据的概念；先完成一块并调用 update）")
    lines.append("")
    lines.append("新块优先（只列已就绪；分数越高越优先）：")
    if result["new_block_priority"]:
        for i, b in enumerate(result["new_block_priority"], 1):
            concept_note = "已有概念" if b["known_concepts"] else "尚未细化概念（用先验）"
            lines.append(
                f"{i}. 第 {b['block_id']} 块（{b['phase']}，{b['slots']} 槽位）：新块分 {b['score']:.3f}；{concept_note}"
            )
    else:
        lines.append("（没有 route-input.json 或没有就绪的新块）")
    lines.append("")
    lines.append(f"建议：{result['recommendation']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="study-tutor 掌握概率 / 遗忘模型")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent, help="study-tutor 根目录")
    parser.add_argument("--today", help="指定今天日期 YYYY-MM-DD（测试用；默认系统日期）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sync", help="从 knowledge-map.md 同步概念并创建 / 更新 mastery-model.json")

    upd = sub.add_parser("update", help="写入一条答题证据并更新掌握概率 / 半衰期")
    upd.add_argument("--concept", required=True, help="概念 ID，例如 CS-01-01")
    upd.add_argument("--result", required=True, choices=["correct", "partial", "wrong"])
    upd.add_argument("--confidence", default="unknown", choices=["sure", "unsure", "unknown"])
    upd.add_argument("--hints", type=int, default=0, help="提示次数，默认 0")
    upd.add_argument("--feynman", default="na", choices=["pass", "partial", "fail", "na"])
    upd.add_argument("--delayed", action="store_true", help="这是 D+1 或更晚的延迟复测")
    upd.add_argument("--transfer", action="store_true", help="这是迁移 / 综合应用题")

    rnk = sub.add_parser("rank", help="输出下一组复测和下一块的优先级")
    rnk.add_argument("--route-input", type=Path, default=None, help="route-input.json 路径")
    rnk.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    root: Path = args.root
    try:
        if args.command == "sync":
            model, _, notes = sync_model(root, args.today)
            print(f"✅ mastery-model.json 已同步：{len(model['concepts'])} 个概念")
            for n in notes[:12]:
                print(f"  - {n}")
            if len(notes) > 12:
                print(f"  - ……另有 {len(notes) - 12} 条")
        elif args.command == "update":
            _, msg = update_concept(root, args)
            print(f"✅ {msg}")
        elif args.command == "rank":
            result = rank_actions(root, args.route_input, args.today)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(render_rank(result))
    except (OSError, json.JSONDecodeError, ModelError) as exc:
        print(f"❌ 掌握模型失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
