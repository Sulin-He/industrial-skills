#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""standards: look up how GB, ISO and ASME line up on a given topic.

Every row carries its verification status. That is the point of the tool: an
answer that says "MOD 修改采用" is worth trusting, an answer that says
"unverified" tells you to open the standard yourself.

    python scripts/standards.py --list
    python scripts/standards.py --divergence DIV-02
    python scripts/standards.py --compare 粗糙度
    python scripts/standards.py --list --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STANDARDS_FILE = os.path.join(BASE_DIR, "references", "standards.json")

STATUS_LABEL = {
    "verified": "已核实",
    "system_level": "体系惯例，未引用条款号",
    "unverified": "未核实，使用前请查标准前言",
}


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def load() -> dict:
    with open(STANDARDS_FILE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _width(text: str) -> int:
    """Display width: Chinese characters occupy two columns in a terminal."""
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def render_table(data: dict) -> str:
    lines = ["采标对照（截至 " + data.get("verified_on", "?") + "）", ""]
    cols = (("主题", 20), ("GB", 24), ("ISO", 30), ("关系", 22), ("状态", 8))
    lines.append("".join(_pad(name, w) for name, w in cols))
    lines.append("-" * sum(w for _, w in cols))
    for row in data["mappings"]:
        status = STATUS_LABEL.get(row.get("status", ""), row.get("status", ""))
        lines.append(
            _pad(row["topic"], 20)
            + _pad(row["gb"], 24)
            + _pad(row["iso"], 30)
            + _pad(row["relation"], 22)
            + status
        )
    lines.append("")
    lines.append("体系差异：")
    for div in data["divergences"]:
        lines.append(
            f"    {div['id']}  {div['topic']}（影响：{div.get('impact', '?')}，"
            f"{STATUS_LABEL.get(div.get('status', ''), div.get('status', ''))}）"
        )
    return "\n".join(lines)


def render_divergence(div: dict) -> str:
    lines = [f"[{div['id']}] {div['topic']}", ""]
    lines.append(f"GB   ：{div.get('gb', '—')}")
    lines.append(f"ISO  ：{div.get('iso', '—')}")
    lines.append(f"ASME ：{div.get('asme', '—')}")
    lines.append("")
    lines.append(f"会出什么事：{div.get('what_happens', '—')}")
    lines.append(f"怎么核对：{div.get('how_to_check', '—')}")
    if div.get("note"):
        lines.append(f"补充：{div['note']}")
    lines.append("")
    lines.append(f"核实状态：{STATUS_LABEL.get(div.get('status', ''), div.get('status', ''))}")
    return "\n".join(lines)


def search(data: dict, keyword: str) -> list[dict]:
    hits = []
    for div in data["divergences"]:
        blob = " ".join(str(v) for v in div.values() if isinstance(v, str))
        if keyword in blob:
            hits.append(div)
    return hits


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="GB / ISO / ASME 制图标准对照查询")
    p.add_argument("--list", "-l", action="store_true", help="打印采标对照表")
    p.add_argument("--divergence", "-d", help="查看单条体系差异，例如 DIV-02")
    p.add_argument("--compare", "-c", help="按关键词搜索体系差异")
    p.add_argument("--json", action="store_true", help="以 JSON 输出")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)
    data = load()

    if args.divergence:
        target = args.divergence.upper()
        for div in data["divergences"]:
            if div["id"] == target:
                print(json.dumps(div, ensure_ascii=False, indent=2) if args.json
                      else render_divergence(div))
                return 0
        print(f"没有 {target} 这条差异。可用：" + "、".join(d["id"] for d in data["divergences"]))
        return 1

    if args.compare:
        hits = search(data, args.compare)
        if not hits:
            print(f"没有匹配「{args.compare}」的差异条目。")
            return 1
        if args.json:
            print(json.dumps(hits, ensure_ascii=False, indent=2))
        else:
            for div in hits:
                print(render_divergence(div))
                print()
        return 0

    if args.list:
        print(json.dumps(data, ensure_ascii=False, indent=2) if args.json
              else render_table(data))
        return 0

    build_parser().print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
