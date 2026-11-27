#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""drawing-tutor: diagnose common errors in mechanical engineering drawings.

Standard library only. No third-party packages required.

Usage:
    python diagnose.py --symptom "剖视图里肋板画了剖面线"
    python diagnose.py --symptom "尺寸数字被剖面线穿过" --top 5
    python diagnose.py --list
    python diagnose.py --category section
    python diagnose.py --id SE-01
    python diagnose.py --symptom "半径漏写R" --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_FILE = os.path.join(BASE_DIR, "references", "errors.json")

SEVERITY_LABEL = {"high": "高", "medium": "中", "low": "低"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _force_utf8_stdout() -> None:
    """Windows consoles default to cp936; Chinese output would be mojibake."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def load_knowledge(path: str = KNOWLEDGE_FILE) -> dict:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"knowledge base not found: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if "errors" not in data or not isinstance(data["errors"], list):
        raise ValueError("knowledge base is malformed: missing 'errors' list")
    return data


def score(symptoms: list[str], text: str) -> tuple[float, list[str]]:
    """Score one entry against free text.

    Two factors:
      coverage - what fraction of the entry's symptom characters appear in the text
      depth    - how many distinct symptoms matched

    Coverage alone over-rewards short symptom lists; depth alone over-rewards
    entries with many symptoms. Blend both.
    """
    haystack = text.lower()
    matched: list[str] = []
    hit_chars = 0

    for symptom in symptoms:
        if symptom.lower() in haystack:
            matched.append(symptom)
            hit_chars += len(symptom)

    total_chars = sum(len(s) for s in symptoms)
    if total_chars == 0 or not symptoms:
        return 0.0, matched

    coverage = hit_chars / total_chars
    depth = len(matched) / len(symptoms)
    return round(0.6 * coverage + 0.4 * depth, 4), matched


def diagnose(text: str, data: dict, top_k: int = 3, min_score: float = 0.15) -> list[dict]:
    results = []
    for entry in data["errors"]:
        sc, matched = score(entry.get("symptoms", []), text)
        if sc < min_score:
            continue
        results.append(
            {
                "score": sc,
                "matched": matched,
                "entry": entry,
            }
        )

    results.sort(key=lambda r: (-r["score"], SEVERITY_ORDER.get(r["entry"].get("severity", "low"), 9)))
    return results[:top_k]


def render_text(results: list[dict], data: dict) -> str:
    if not results:
        return (
            "未匹配到已知错误模式。\n"
            "建议：换用更具体的描述（说明是哪个视图、哪类标注、什么现象），"
            "或用 --list 查看全部条目。"
        )

    categories = data.get("categories", {})
    lines = [f"匹配到 {len(results)} 条可能原因", ""]

    for idx, item in enumerate(results, start=1):
        e = item["entry"]
        cat = categories.get(e.get("category", ""), e.get("category", ""))
        sev = SEVERITY_LABEL.get(e.get("severity", ""), e.get("severity", ""))
        lines.append(f"[{idx}] {e['id']}  匹配度 {item['score']:.2f}")
        lines.append(f"    {e['title']}")
        lines.append(f"    类别：{cat}    严重度：{sev}")
        if item["matched"]:
            lines.append(f"    命中症状：{' / '.join(item['matched'])}")
        lines.append(f"    成因：{e['cause']}")
        lines.append(f"    修正：{e['fix']}")
        lines.append(f"    依据：{e.get('standard', '—')}")
        lines.append("")

    lines.append("提示：本工具用于自查，判定以国家标准原文为准。")
    return "\n".join(lines)


def cmd_list(data: dict) -> str:
    categories = data.get("categories", {})
    lines = [f"知识库共 {len(data['errors'])} 条", ""]
    by_cat: dict[str, list[dict]] = {}
    for e in data["errors"]:
        by_cat.setdefault(e.get("category", "other"), []).append(e)

    for cat_key, entries in by_cat.items():
        lines.append(f"## {categories.get(cat_key, cat_key)}")
        for e in entries:
            sev = SEVERITY_LABEL.get(e.get("severity", ""), "?")
            lines.append(f"  {e['id']}  [{sev}]  {e['title']}")
        lines.append("")
    return "\n".join(lines)


def cmd_category(data: dict, category: str) -> str:
    entries = [e for e in data["errors"] if e.get("category") == category]
    if not entries:
        known = ", ".join(data.get("categories", {}).keys())
        return f"未找到类别：{category}\n可用类别：{known}"
    lines = [f"类别 {category} 共 {len(entries)} 条", ""]
    for e in entries:
        lines.append(f"{e['id']}  {e['title']}")
        lines.append(f"  成因：{e['cause']}")
        lines.append(f"  修正：{e['fix']}")
        lines.append("")
    return "\n".join(lines)


def cmd_id(data: dict, error_id: str) -> str:
    for e in data["errors"]:
        if e["id"].upper() == error_id.upper():
            return json.dumps(e, ensure_ascii=False, indent=2)
    return f"未找到条目：{error_id}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="诊断机械制图中的常见错误（GB/T 4458 系列）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--symptom", "-s", help="症状描述，例如：剖视图里肋板画了剖面线")
    p.add_argument("--top", "-t", type=int, default=3, help="返回条数，默认 3")
    p.add_argument("--min-score", type=float, default=0.15, help="最低匹配度，默认 0.15")
    p.add_argument("--list", "-l", action="store_true", help="列出全部条目")
    p.add_argument("--category", "-c", help="按类别浏览")
    p.add_argument("--id", help="查看单条详情")
    p.add_argument("--json", action="store_true", help="以 JSON 输出（供 Agent 调用）")
    p.add_argument("--knowledge", default=KNOWLEDGE_FILE, help="知识库路径")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    try:
        data = load_knowledge(args.knowledge)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"加载知识库失败：{exc}", file=sys.stderr)
        return 2

    if args.list:
        print(cmd_list(data))
        return 0

    if args.category:
        print(cmd_category(data, args.category))
        return 0

    if args.id:
        print(cmd_id(data, args.id))
        return 0

    if args.symptom:
        results = diagnose(args.symptom, data, top_k=args.top, min_score=args.min_score)
        if args.json:
            payload = {
                "query": args.symptom,
                "count": len(results),
                "results": [
                    {
                        "id": r["entry"]["id"],
                        "title": r["entry"]["title"],
                        "score": r["score"],
                        "matched": r["matched"],
                        "cause": r["entry"]["cause"],
                        "fix": r["entry"]["fix"],
                        "standard": r["entry"].get("standard"),
                        "severity": r["entry"].get("severity"),
                    }
                    for r in results
                ],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(render_text(results, data))
        return 0

    build_parser().print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
