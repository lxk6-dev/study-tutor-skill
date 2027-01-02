#!/usr/bin/env python3
"""检查 study-tutor 状态文件的一致性。

用法：
    python3 scripts/check_state.py
    python3 scripts/check_state.py --root /path/to/study-tutor

不修改任何文件，只读检查；发现错误时退出码为 1。
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import re
import sys
from pathlib import Path

ALLOWED_STATES = {"⬜ 未学", "📖 已讲未测", "⚠️ 薄弱", "✅ 已掌握", "⏭️ 免修"}
CONCEPT_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+$")
QUESTION_ID_RE = re.compile(r"^[A-Z]+-[A-Z0-9-]+$")


def table_cells(line: str) -> list[str] | None:
    if not line.strip().startswith("|") or not line.strip().endswith("|"):
        return None
    # 这些文件里的 Markdown 表格不使用转义竖线；若以后要用，请先扩展解析器。
    return [c.strip() for c in line.strip()[1:-1].split("|")]


def parse_date(text: str) -> dt.date | None:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    if not m:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def check_knowledge_map(root: Path) -> tuple[list[str], dict[str, str], dict[str, list[str]], int]:
    errors: list[str] = []
    path = root / "state" / "knowledge-map.md"
    if not path.exists():
        return [f"缺少文件：{path}"], {}, {}, 0

    concepts: dict[str, dict] = {}
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        c = table_cells(line)
        if not c or len(c) != 6 or not CONCEPT_ID_RE.fullmatch(c[0]):
            continue
        cid, block, concept, prereq_text, status, evidence = c
        if cid in concepts:
            errors.append(f"knowledge-map 第 {line_no} 行：概念ID 重复：{cid}")
            continue
        if status not in ALLOWED_STATES:
            errors.append(f"knowledge-map 第 {line_no} 行 {cid}：非法状态「{status}」")
        concepts[cid] = {
            "line": line_no,
            "block": block,
            "prereq_text": prereq_text,
            "status": status,
            "evidence": evidence,
        }

    # 前置引用存在性 + 有向图
    graph: dict[str, list[str]] = {}
    for cid, item in concepts.items():
        prereq_text = item["prereq_text"].strip()
        prereqs = [] if prereq_text in ("", "无", "—") else [
            p.strip() for p in re.split(r"[、,，\s]+", prereq_text) if p.strip() and p.strip() not in ("无", "—")
        ]
        graph[cid] = prereqs
        for p in prereqs:
            if CONCEPT_ID_RE.fullmatch(p) and p not in concepts:
                errors.append(f"knowledge-map 第 {item['line']} 行 {cid}：前置 ID 不存在：{p}")

    # 环检测
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if nxt not in concepts:
                continue
            if state.get(nxt, 0) == 1:
                cycle = stack[stack.index(nxt):] + [nxt]
                errors.append("knowledge-map 前置关系有环：" + " -> ".join(cycle))
            elif state.get(nxt, 0) == 0:
                dfs(nxt)
        stack.pop()
        state[node] = 2

    for cid in concepts:
        if state.get(cid, 0) == 0:
            dfs(cid)

    # 跨块前置状态检查；归档概念跳过，避免旧记录误报。
    for cid, item in concepts.items():
        if "归档" in item["block"]:
            continue
        own_block = cid.rsplit("-", 1)[0]
        for p in graph.get(cid, []):
            if p not in concepts:
                continue
            p_block = p.rsplit("-", 1)[0]
            if p_block == own_block:
                continue  # 同块先修：按块内顺序，不要求提前 ✅
            st = concepts[p]["status"]
            if st not in ("✅ 已掌握", "⏭️ 免修"):
                errors.append(
                    f"knowledge-map 第 {item['line']} 行 {cid}：跨块前置 {p} 状态是「{st}」，必须是 ✅ 已掌握 或 ⏭️ 免修"
                )

    return errors, {k: v["status"] for k, v in concepts.items()}, graph, len(concepts)


def check_question_bank(root: Path, concept_ids: set[str]) -> tuple[list[str], list[list[str]], list[list[str]]]:
    errors: list[str] = []
    path = root / "state" / "question-bank.md"
    if not path.exists():
        return [f"缺少文件：{path}"], [], []

    rows: list[list[str]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        c = table_cells(line)
        if not c:
            continue
        first = c[0]
        # 跳过表头和说明/映射表（映射行含 ～ 或中文）
        if first in ("题号", "旧题号", "块") or "～" in first or any("\u4e00" <= ch <= "\u9fff" for ch in first):
            continue
        if not (first.startswith("Q-") or first.startswith("D-") or first.startswith("P-") or first.startswith("（示例）")):
            continue
        if len(c) != 12:
            errors.append(f"question-bank 第 {line_no} 行 {first}：列数 {len(c)}，应为 12")
            continue
        rows.append(c)

    seen_ids: set[str] = set()
    family_keys: dict[tuple[str, str, str], str] = {}
    by_block: collections.defaultdict[str, list[list[str]]] = collections.defaultdict(list)
    active_rows: list[list[str]] = []

    for c in rows:
        qid, block, concepts, qtype, level, family, variant, question, answer, points, uses, recent = c
        if qid in seen_ids:
            errors.append(f"question-bank：题号重复：{qid}")
        seen_ids.add(qid)
        if qid.startswith("（示例）"):
            continue
        if level not in ("★", "★★", "★★★"):
            errors.append(f"question-bank {qid}：非法难度「{level}」")
        if not re.fullmatch(r"V\d+", variant):
            errors.append(f"question-bank {qid}：非法变式「{variant}」")
        if not family.startswith("TF-"):
            errors.append(f"question-bank {qid}：题族ID 应以 TF- 开头，实际「{family}」")
        if not re.fullmatch(r"\d+", uses):
            errors.append(f"question-bank {qid}：使用次数不是非负整数「{uses}」")
        if not recent.strip():
            errors.append(f"question-bank {qid}：最近结果为空")
        key = (block, family, variant)
        if key in family_keys and family_keys[key] != qid:
            errors.append(f"question-bank {qid}：题族+变式重复：{block} {family} {variant} 与 {family_keys[key]}")
        family_keys[key] = qid
        if "费曼" in qtype:
            for mark in ("①", "②", "③", "④"):
                if mark not in points:
                    errors.append(f"question-bank {qid}：费曼题评分点缺少 {mark}")
                    break
        by_block[block].append(c)
        # 归档题的概念列允许写主题文字而非概念ID；当前题必须全部能解析到 knowledge-map。
        if not block.startswith("归档"):
            active_rows.append(c)
            for cid in [x.strip() for x in re.split(r"[、,，\s]+", concepts) if x.strip()]:
                if cid not in concept_ids:
                    errors.append(f"question-bank {qid}：概念ID 在 knowledge-map 中不存在：{cid}")

    return errors, active_rows, [r for b, rs in by_block.items() for r in rs]


def check_progress(root: Path) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    path = root / "state" / "progress.md"
    if not path.exists():
        return [f"缺少文件：{path}"], {}
    text = path.read_text(encoding="utf-8")
    summary: dict[str, int] = {}
    m = re.search(r"抽查计数：\s*(\d+)\s*/\s*3", text)
    if m:
        n = int(m.group(1))
        summary["抽查计数"] = n
        if n > 3:
            errors.append(f"progress.md：抽查计数 {n}/3 超过 3")
    else:
        errors.append("progress.md：找不到「抽查计数：x/3」")
    m = re.search(r"上次同步日期：\s*(\d{4}-\d{2}-\d{2})", text)
    if m:
        try:
            dt.date.fromisoformat(m.group(1))
        except ValueError:
            errors.append(f"progress.md：上次同步日期格式无效：{m.group(1)}")
    elif "上次同步日期：" in text and ("填写" in text or "YYYY" in text):
        pass  # 空白模板允许占位符
    else:
        errors.append("progress.md：找不到「上次同步日期：YYYY-MM-DD」")
    return errors, summary


def check_new_rules(root: Path) -> list[str]:
    """检查新规则需要的结构字段；语义正确性仍靠 checklist 人工核对。"""
    errors: list[str] = []
    path = root / "state" / "progress.md"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    required = {
        "## 学习小结": "缺少「## 学习小结」栏目",
        "## 间隔调整记录": "缺少「## 间隔调整记录」栏目",
        "月度抽测": "找不到「月度抽测」规则",
        "预猜规则生效日": "找不到「预猜规则生效日」",
        "旧块免预猜": "找不到「旧块免预猜」说明",
    }
    for needle, msg in required.items():
        if needle not in text:
            errors.append(f"progress.md：{msg}")
    return errors


def _route_projects(section: str) -> list[tuple[str, str]]:
    """把「## 学习路线契约」按 ### 项目标题拆成独立项目块。"""
    projects: list[tuple[str, str]] = []
    name: str | None = None
    buf: list[str] = []
    for line in section.splitlines():
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            if name is not None:
                projects.append((name, "\n".join(buf)))
            name = m.group(1).strip()
            buf = []
        elif name is not None:
            buf.append(line)
    if name is not None:
        projects.append((name, "\n".join(buf)))
    return projects


def _route_field(project_text: str, label: str) -> str | None:
    for line in project_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- ") and label in stripped:
            return stripped
    return None


def _route_value(line: str, label: str) -> str:
    return line.split(label, 1)[1].strip() if label in line else ""


def check_learning_route(root: Path) -> list[str]:
    """按项目检查 progress.md 的「学习路线契约」，并检查顶层路线校准记录。"""
    errors: list[str] = []
    path = root / "state" / "progress.md"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    is_template = "progress — study-tutor 进度（空白模板）" in text
    m = re.search(r"^## 学习路线契约\s*$", text, re.M)
    if not m:
        return ["progress.md：缺少「## 学习路线契约」栏目"]
    tail = text[m.end():]
    nxt = re.search(r"^## ", tail, re.M)
    section = tail[:nxt.start()] if nxt else tail
    projects = _route_projects(section)
    if not projects:
        return ["progress.md：学习路线契约下没有「### 项目名」路线块"]

    top_labels = (
        "范围：", "总块数：", "启动日：", "路线容量：", "每日新块上限：", "复测预算：",
        "新学红线：", "结课验收：", "本周已开新块：", "内容画像：", "路线阶段：",
        "自动记录来源：", "校准节拍：", "上次校准：", "状态：",
    )
    profile_labels = (
        "专项目标与验收：", "内容块与概念清单：", "前置依赖：", "块负荷",
        "过关证据：", "复测制度：", "排班约束：", "自动记录与校准：",
    )

    for project_name, project_text in projects:
        prefix = f"progress.md：学习路线契约「{project_name}」"
        for label in top_labels:
            line = _route_field(project_text, label)
            if line is None:
                errors.append(f"{prefix}缺少字段「{label}」")
                continue
            value = _route_value(line, label)
            if not value and not is_template and label != "内容画像：":
                errors.append(f"{prefix}字段「{label}」为空")

        pm = re.search(r"^- 内容画像：\s*$", project_text, re.M)
        if pm:
            ptail = project_text[pm.end():]
            pnext = re.search(r"^- ", ptail, re.M)
            profile_block = ptail[:pnext.start()] if pnext else ptail
            for label in profile_labels:
                line = next((ln.strip() for ln in profile_block.splitlines() if label in ln), None)
                if line is None:
                    errors.append(f"{prefix}内容画像缺少字段「{label}」")
                    continue
                value = _route_value(line, label)
                if not value and not is_template:
                    errors.append(f"{prefix}内容画像字段「{label}」为空")
        else:
            errors.append(f"{prefix}缺少「内容画像：」小标题")

        stage_line = _route_field(project_text, "路线阶段：")
        stage = _route_value(stage_line, "路线阶段：") if stage_line else ""
        if stage:
            if "初稿" in stage and "已校准" in stage:
                errors.append(f"{prefix}路线阶段不能同时写初稿和已校准，只能选一个")
            elif stage.startswith("内容快速路线初稿"):
                pass
            elif stage.startswith("专项个人路线（已校准"):
                sm = re.search(r"已校准\s*(\d{4}-\d{2}-\d{2})", stage)
                if not sm:
                    errors.append(f"{prefix}「已校准」路线阶段必须写日期：专项个人路线（已校准 YYYY-MM-DD）")
                else:
                    try:
                        dt.date.fromisoformat(sm.group(1))
                    except ValueError:
                        errors.append(f"{prefix}路线阶段已校准日期无效：{sm.group(1)}")
                last = _route_field(project_text, "上次校准：")
                last_val = _route_value(last, "上次校准：") if last else ""
                if not re.search(r"\d{4}-\d{2}-\d{2}", last_val):
                    errors.append(f"{prefix}标为已校准时，上次校准必须写具体日期")
            else:
                errors.append(f"{prefix}路线阶段只能写 内容快速路线初稿 或 专项个人路线（已校准 YYYY-MM-DD）")

        last_line = _route_field(project_text, "上次校准：")
        if last_line:
            last_val = _route_value(last_line, "上次校准：")
            date_match = re.search(r"\d{4}-\d{2}-\d{2}", last_val)
            if date_match:
                try:
                    dt.date.fromisoformat(date_match.group(0))
                except ValueError:
                    errors.append(f"{prefix}上次校准日期无效：{date_match.group(0)}")
            elif not any(x in last_val for x in ("未校准", "待校准", "YYYY", "（", "(")):
                errors.append(f"{prefix}上次校准必须写日期或 未校准 / 待校准")

        for m2 in re.finditer(r"本周已开新块：\s*(\d+)\s*/\s*(\d+)", project_text):
            used, cap = int(m2.group(1)), int(m2.group(2))
            if used > cap:
                errors.append(f"{prefix}本周已开新块 {used}/{cap} 超过容量")

        for label in ("新学红线：", "结课验收："):
            line = _route_field(project_text, label)
            if not line:
                continue
            value = _route_value(line, label)
            dates = re.findall(r"\d{4}-\d{2}-\d{2}", value)
            for d in dates:
                try:
                    dt.date.fromisoformat(d)
                except ValueError:
                    errors.append(f"{prefix}{label}日期格式无效：{d}")
            if not dates and not is_template and not any(x in value for x in ("待生成", "YYYY", "（", "(")):
                errors.append(f"{prefix}{label}缺少日期或占位符")

    # 顶层「路线校准记录」必须存在，并且表头含项目列。
    cm = re.search(r"^## 路线校准记录\s*$", text, re.M)
    if not cm:
        errors.append("progress.md：缺少顶层「## 路线校准记录」栏目")
    else:
        ctail = text[cm.end():]
        cnxt = re.search(r"^## ", ctail, re.M)
        csection = ctail[:cnxt.start()] if cnxt else ctail
        header = next((ln for ln in csection.splitlines() if ln.strip().startswith("| 日期")), None)
        cells = table_cells(header) if header else None
        if not cells:
            errors.append("progress.md：路线校准记录缺少表头「| 日期 | 项目 | 触发 | 依据记录 | 调整 | 新预计 |」")
        elif len(cells) < 6 or "项目" not in cells or "日期" not in cells or "触发" not in cells:
            errors.append("progress.md：路线校准记录表头必须含 日期 / 项目 / 触发 / 依据记录 / 调整 / 新预计 六列")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 study-tutor 状态文件")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    root: Path = args.root

    errors: list[str] = []
    km_errors, statuses, graph, n_concepts = check_knowledge_map(root)
    errors += km_errors

    qb_errors, active_rows, all_rows = check_question_bank(root, set(statuses))
    errors += qb_errors

    prog_errors, prog_summary = check_progress(root)
    errors += prog_errors
    errors += check_new_rules(root)
    errors += check_learning_route(root)

    # 题库统计（当前非归档题）
    blocks: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"total": 0, "review": 0, "diagnostic": 0, "d0": 0})
    for c in active_rows:
        block, qtype = c[1], c[3]
        blocks[block]["total"] += 1
        if "复测" in qtype or "重测" in qtype:
            blocks[block]["review"] += 1
        elif qtype == "诊断":
            blocks[block]["diagnostic"] += 1
        else:
            blocks[block]["d0"] += 1
    preguess = sum(1 for c in active_rows if "预猜" in c[3])

    print("=== study-tutor check_state ===")
    print(f"根目录：{root}")
    print(f"概念数：{n_concepts}；状态分布：{dict(collections.Counter(statuses.values()))}")
    print(f"题库总行（含归档/诊断/阶段）：{len(all_rows)}；当前非归档题：{len(active_rows)}")
    for block in sorted(blocks):
        s = blocks[block]
        print(f"  - {block}：共 {s['total']} 题；复测/重测 {s['review']}；诊断 {s['diagnostic']}；当堂/其他 {s['d0']}")
    if prog_summary:
        print(f"进度：抽查计数 {prog_summary.get('抽查计数', '?')}/3")
    print(f"预猜题：{preguess}（新块应有 1–2 道；旧块按「旧块免预猜」豁免）")

    if errors:
        print("\n❌ 校验失败：")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("\n✅ check_state 通过：概念状态、前置关系、题库列数、题号唯一性、概念引用、进度基础字段、逐项目学习路线契约（含内容画像 8 项 / 路线阶段 / 自动记录 / 校准字段）、顶层路线校准记录、学习小结 / 间隔调整记录 / 月度抽测 / 预猜生效边界均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
