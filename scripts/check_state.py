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
import json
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


PLACEHOLDER_VALUES = {
    "待补", "待生成", "待定", "待记录", "待填写", "待首块完成", "待完成",
    "暂无", "……", "...", "…", "—", "-", "?", "？",
}
BLOCK_DONE_RE = re.compile(r"^第\s*\d+\s*块后$")


def is_placeholder(value: str) -> bool:
    """判断字段是否仍是没有实际内容的占位文本。"""
    v = value.strip()
    if not v:
        return True
    if v in PLACEHOLDER_VALUES:
        return True
    core = v.strip("（）()【】[] ").strip()
    if core in PLACEHOLDER_VALUES:
        return True
    if (v.startswith("（待") and v.endswith("）")) or (v.startswith("(待") and v.endswith(")")):
        return True
    if v.startswith("待") and len(v) <= 6:
        return True
    if "YYYY" in v:
        return True
    return False


def get_section(text: str, heading: str) -> str | None:
    """取某个顶层 `## heading` 到下一个 `## ` 之间的内容。"""
    m = re.search(rf"^## {re.escape(heading)}\s*$", text, re.M)
    if not m:
        return None
    tail = text[m.end():]
    nxt = re.search(r"^## ", tail, re.M)
    return tail[:nxt.start()] if nxt else tail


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
    is_template = "progress — study-tutor 进度（空白模板）" in text
    m = re.search(r"上次同步日期：\s*(\d{4}-\d{2}-\d{2})", text)
    if m:
        try:
            dt.date.fromisoformat(m.group(1))
        except ValueError:
            errors.append(f"progress.md：上次同步日期格式无效：{m.group(1)}")
    elif is_template and "上次同步日期：" in text:
        pass  # 空白模板允许占位符
    else:
        errors.append("progress.md：找不到有效的「上次同步日期：YYYY-MM-DD」")
    return errors, summary


def check_new_rules(root: Path) -> list[str]:
    """检查新规则需要的结构字段；语义正确性仍靠 checklist 人工核对。"""
    errors: list[str] = []
    path = root / "state" / "progress.md"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    required = {
        "## 学习记录": "缺少「## 学习记录」栏目",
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
    """按项目检查学习路线契约、学习记录与路线校准记录。"""
    errors: list[str] = []
    path = root / "state" / "progress.md"
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    is_template = "progress — study-tutor 进度（空白模板）" in text

    # ---- 学习记录表 ----
    learning_by_project: dict[str, list[list[str]]] = collections.defaultdict(list)
    learning_section = get_section(text, "学习记录")
    if learning_section is None:
        errors.append("progress.md：缺少顶层「## 学习记录」栏目")
    else:
        learning_cols = ["项目", "块", "结果", "首测正确", "重讲次数", "提示次数", "错题概念/错因", "费曼", "复测/欠账"]
        lines = learning_section.splitlines()
        hi = next((i for i, ln in enumerate(lines) if (table_cells(ln) or [""])[0] == "项目"), -1)
        header = table_cells(lines[hi]) if hi >= 0 else None
        if not header:
            errors.append("progress.md：学习记录缺少表头「| 项目 | 块 | 结果 | 首测正确 | 重讲次数 | 提示次数 | 错题概念/错因 | 费曼 | 复测/欠账 |」")
        elif header != learning_cols:
            errors.append("progress.md：学习记录表头必须是 项目 / 块 / 结果 / 首测正确 / 重讲次数 / 提示次数 / 错题概念\\/错因 / 费曼 / 复测\\/欠账 九列")
        elif not is_template:
            for ln in lines[hi + 1:]:
                cells = table_cells(ln)
                if not cells or all(set(c) <= set("-: ") for c in cells):
                    continue
                if cells[0] == "项目" or cells[0].startswith(("（", "(")):
                    continue
                if len(cells) != 9:
                    errors.append(f"progress.md：学习记录行不是 9 列：{ln.strip()}")
                    continue
                if any(is_placeholder(c) for c in cells):
                    errors.append(f"progress.md：学习记录行存在空值或占位符：{ln.strip()}")
                    continue
                m = re.fullmatch(r"(\d+)/(\d+)", cells[3])
                if not m or int(m.group(1)) > int(m.group(2)):
                    errors.append(f"progress.md：学习记录「首测正确」必须写成 答对/总题数（如 5/6）：{ln.strip()}")
                if not re.fullmatch(r"\d+", cells[4]):
                    errors.append(f"progress.md：学习记录「重讲次数」必须是非负整数：{ln.strip()}")
                if not re.fullmatch(r"\d+", cells[5]):
                    errors.append(f"progress.md：学习记录「提示次数」必须是非负整数：{ln.strip()}")
                learning_by_project[cells[0].strip()].append(cells)

    # ---- 路线校准记录表 ----
    cal_by_project: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    cal_section = get_section(text, "路线校准记录")
    if cal_section is None:
        errors.append("progress.md：缺少顶层「## 路线校准记录」栏目")
    else:
        cal_cols = ["校准时已完成块", "项目", "类型", "触发", "依据记录", "调整", "新预计"]
        lines = cal_section.splitlines()
        hi = next((i for i, ln in enumerate(lines) if (table_cells(ln) or [""])[0] == "校准时已完成块"), -1)
        header = table_cells(lines[hi]) if hi >= 0 else None
        if not header:
            errors.append("progress.md：路线校准记录缺少表头「| 校准时已完成块 | 项目 | 类型 | 触发 | 依据记录 | 调整 | 新预计 |」")
        elif header != cal_cols:
            errors.append("progress.md：路线校准记录表头必须是 校准时已完成块 / 项目 / 类型 / 触发 / 依据记录 / 调整 / 新预计 七列")
        elif not is_template:
            for ln in lines[hi + 1:]:
                cells = table_cells(ln)
                if not cells or all(set(c) <= set("-: ") for c in cells):
                    continue
                if cells[0] == "校准时已完成块" or cells[0].startswith(("（", "(")):
                    continue
                if len(cells) != 7:
                    errors.append(f"progress.md：路线校准记录行不是 7 列：{ln.strip()}")
                    continue
                if any(is_placeholder(c) for c in cells):
                    errors.append(f"progress.md：路线校准记录行存在空值或占位符：{ln.strip()}")
                    continue
                marker, project, kind, trigger, basis, adjust, new_eta = cells
                if not BLOCK_DONE_RE.fullmatch(marker):
                    errors.append(f"progress.md：路线校准记录「校准时已完成块」必须写「第 N 块后」，不写日期：{ln.strip()}")
                if kind not in ("轻校准", "整校准"):
                    errors.append(f"progress.md：路线校准记录「类型」只能是 轻校准 / 整校准：{ln.strip()}")
                elif kind == "轻校准" and "每完成 1 块" not in trigger:
                    errors.append(f"progress.md：轻校准的触发必须是「每完成 1 块」：{ln.strip()}")
                elif kind == "整校准" and not ("每完成 3 个新块" in trigger or "阶段末" in trigger):
                    errors.append(f"progress.md：整校准的触发必须是「每完成 3 个新块」或「阶段末」：{ln.strip()}")
                cal_by_project[(project.strip(), kind)].add(marker.strip())

    m = re.search(r"^## 学习路线契约\s*$", text, re.M)
    if not m:
        return errors + ["progress.md：缺少「## 学习路线契约」栏目"]
    tail = text[m.end():]
    nxt = re.search(r"^## ", tail, re.M)
    section = tail[:nxt.start()] if nxt else tail
    projects = _route_projects(section)
    if not projects:
        return errors + ["progress.md：学习路线契约下没有「### 项目名」路线块"]

    top_labels = (
        "范围：", "总块数：", "启动日：", "路线容量：", "每日新块上限：", "复测预算：",
        "排程校验：", "新学红线：", "结课验收：", "本周已开新块：", "内容画像：", "路线阶段：",
        "自动记录来源：", "校准节拍：", "下次校准：", "上次轻校准：", "上次整校准：", "状态：",
    )
    profile_labels = (
        "专项目标与验收：", "内容块与概念清单：", "前置依赖：", "块负荷（初始估计）：",
        "过关证据：", "复测制度：", "排班约束：", "自动记录与校准：",
    )

    for project_name, project_text in projects:
        prefix = f"progress.md：学习路线契约「{project_name}」"
        values: dict[str, str] = {}
        for label in top_labels:
            line = _route_field(project_text, label)
            if line is None:
                errors.append(f"{prefix}缺少字段「{label}」")
                continue
            value = _route_value(line, label)
            values[label] = value
            if label == "内容画像：":
                continue
            if not is_template:
                if not value:
                    errors.append(f"{prefix}字段「{label}」为空")
                elif is_placeholder(value):
                    errors.append(f"{prefix}字段「{label}」仍是占位符：{value}")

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
                if not is_template:
                    if not value:
                        errors.append(f"{prefix}内容画像字段「{label}」为空")
                    elif is_placeholder(value):
                        errors.append(f"{prefix}内容画像字段「{label}」仍是占位符：{value}")
        else:
            errors.append(f"{prefix}缺少「内容画像：」小标题")

        if is_template:
            continue

        start_val = values.get("启动日：", "").strip()
        start_match = re.match(r"^(\d{4}-\d{2}-\d{2})(?!\d)", start_val)
        if not start_match:
            errors.append(f"{prefix}启动日必须以具体日期 YYYY-MM-DD 开头：{start_val}")
        else:
            try:
                dt.date.fromisoformat(start_match.group(1))
            except ValueError:
                errors.append(f"{prefix}启动日日期无效：{start_match.group(1)}")
        cap_val = values.get("路线容量：", "").strip()
        if not re.search(r"每周\s*\d+", cap_val) or "波次" not in cap_val:
            errors.append(f"{prefix}路线容量必须写「每周 N 个波次 = N 个新块槽位」：{cap_val}")
        if not re.search(r"\d+", values.get("每日新块上限：", "")):
            errors.append(f"{prefix}每日新块上限必须包含数字")
        if not re.search(r"\d+\s*组", values.get("复测预算：", "")):
            errors.append(f"{prefix}复测预算必须包含「N 组」：{values.get('复测预算：', '')}")
        schedule_check = values.get("排程校验：", "")
        if (
            "复测峰值" not in schedule_check
            or "日历跨度" not in schedule_check
            or "阶段测验" not in schedule_check
            or ("阶段大卷" not in schedule_check and "阶段小测" not in schedule_check)
        ):
            errors.append(
                f"{prefix}排程校验必须写复测峰值、阶段测验场次（阶段小测 / 阶段大卷）和日历跨度（由 plan_route.py 输出）：{schedule_check}"
            )

        stage = values.get("路线阶段：", "").strip()
        if stage not in ("内容快速路线初稿", "专项个人路线（已校准）"):
            errors.append(f"{prefix}路线阶段只能写 内容快速路线初稿 或 专项个人路线（已校准），不能带日期、斜杠或说明：{stage}")
        last_light = values.get("上次轻校准：", "").strip()
        last_full = values.get("上次整校准：", "").strip()
        for label, val in (("上次轻校准：", last_light), ("上次整校准：", last_full)):
            if val != "未校准" and not BLOCK_DONE_RE.fullmatch(val):
                errors.append(f"{prefix}{label}只能写 未校准 或 第 N 块后：{val}")
        if stage == "专项个人路线（已校准）":
            if not BLOCK_DONE_RE.fullmatch(last_full) or last_full == "未校准":
                errors.append(f"{prefix}已校准路线必须写「上次整校准：第 N 块后」")
            if not BLOCK_DONE_RE.fullmatch(last_light):
                errors.append(f"{prefix}已校准路线必须写「上次轻校准：第 N 块后」")
            if project_name not in learning_by_project:
                errors.append(f"{prefix}标为已校准但「学习记录」中没有该项目的真实记录")
            if last_full not in cal_by_project.get((project_name, "整校准"), set()):
                errors.append(f"{prefix}上次整校准「{last_full}」在「路线校准记录」中没有对应的真实整校准行")
        elif last_full != "未校准":
            errors.append(f"{prefix}路线阶段仍为初稿时，上次整校准不能写「{last_full}」")

        if last_light != "未校准" and last_light not in cal_by_project.get((project_name, "轻校准"), set()):
            errors.append(f"{prefix}上次轻校准「{last_light}」在「路线校准记录」中没有对应的真实轻校准行")

        cadence = values.get("校准节拍：", "")
        if "每完成 1 块" not in cadence or not re.search(r"每(?:累计)?完成\s*3\s*个新块", cadence):
            errors.append(f"{prefix}校准节拍必须写「每完成 1 块轻校准；每完成（累计）3 个新块整校准」")
        if "自然日" in cadence and "不按自然日" not in cadence:
            errors.append(f"{prefix}校准节拍不能按自然日触发；只按完成度")
        if re.search(r"每\s*(?:7|30)\s*天", cadence):
            errors.append(f"{prefix}校准节拍不能写「每 7 天 / 每 30 天」这类时间触发；只按完成块")

        next_cal = values.get("下次校准：", "")
        if "第" not in next_cal or "块后" not in next_cal:
            errors.append(f"{prefix}下次校准必须写「完成第 N 块后」")

        m2 = re.search(r"本周已开新块：\s*(\d+)\s*/\s*(\d+)", project_text)
        if not m2:
            errors.append(f"{prefix}本周已开新块必须写成 数字/数字（如 0/8）")
        else:
            used, cap = int(m2.group(1)), int(m2.group(2))
            if used > cap:
                errors.append(f"{prefix}本周已开新块 {used}/{cap} 超过容量")

        for label in ("新学红线：", "结课验收："):
            value = values.get(label, "")
            dates = re.findall(r"\d{4}-\d{2}-\d{2}", value)
            if not dates:
                errors.append(f"{prefix}{label}必须写具体日期")
            for d in dates:
                try:
                    dt.date.fromisoformat(d)
                except ValueError:
                    errors.append(f"{prefix}{label}日期格式无效：{d}")

    return errors


def check_mastery_model(root: Path, concept_statuses: dict[str, str]) -> list[str]:
    """检查 mastery-model.json 的结构、概率范围与知识档案同步状态。"""
    errors: list[str] = []
    path = root / "state" / "mastery-model.json"
    if not path.exists():
        return [f"缺少文件：{path}（运行 python3 scripts/mastery_model.py --root {root} sync）"]
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"mastery-model.json 不是合法 JSON：{exc}"]
    if not isinstance(model, dict):
        return ["mastery-model.json 顶层必须是对象"]
    if model.get("version") != 1:
        errors.append("mastery-model.json 的 version 必须是 1")
    concepts = model.get("concepts")
    if not isinstance(concepts, dict):
        errors.append("mastery-model.json 的 concepts 必须是对象")
        return errors
    for cid, item in concepts.items():
        if not isinstance(item, dict):
            errors.append(f"mastery-model {cid}：条目必须是对象")
            continue
        if cid not in concept_statuses:
            errors.append(f"mastery-model {cid}：概念 ID 在 knowledge-map 中不存在")
            continue
        p = item.get("p_mastery")
        if not isinstance(p, (int, float)) or isinstance(p, bool) or not (0 <= p <= 1):
            errors.append(f"mastery-model {cid}：p_mastery 必须是 0–1 的数字")
        h = item.get("half_life_days")
        if not isinstance(h, (int, float)) or isinstance(h, bool) or h <= 0 or h > 365:
            errors.append(f"mastery-model {cid}：half_life_days 必须在 (0, 365] 天")
        updates = item.get("updates")
        if not isinstance(updates, int) or isinstance(updates, bool) or updates < 0:
            errors.append(f"mastery-model {cid}：updates 必须是非负整数")
        last_seen = item.get("last_seen")
        if last_seen is not None:
            if not isinstance(last_seen, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", last_seen):
                errors.append(f"mastery-model {cid}：last_seen 必须是 YYYY-MM-DD 或 null")
            else:
                try:
                    dt.date.fromisoformat(last_seen)
                except ValueError:
                    errors.append(f"mastery-model {cid}：last_seen 日期无效：{last_seen}")
        if item.get("status") != concept_statuses.get(cid):
            errors.append(f"mastery-model {cid}：状态与 knowledge-map 不一致（先运行 sync）")
        if not str(item.get("block", "")).strip():
            errors.append(f"mastery-model {cid}：缺少 block")
        if not str(item.get("last_result", "")).strip():
            errors.append(f"mastery-model {cid}：缺少 last_result")
        if updates > 0 and last_seen is None:
            errors.append(f"mastery-model {cid}：updates>0 但 last_seen 为空")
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
    errors += check_mastery_model(root, statuses)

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
    print("\n✅ check_state 通过：概念状态、前置关系、题库列数、题号唯一性、概念引用、进度基础字段、逐项目学习路线契约（含内容画像 8 项 / 路线阶段 / 自动记录 / 完成度校准字段）、学习记录表、路线校准记录、学习小结 / 间隔调整记录 / 月度抽测 / 预猜生效边界、掌握模型（概率范围 / 半衰期 / 知识档案同步）均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
