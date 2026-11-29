#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pack the skill data into web/data.js so the page works from file://.

A page opened by double-clicking cannot `fetch()` a neighbouring JSON file: the
browser treats every file:// URL as its own origin. Inlining the data into a
script avoids a local server, which is the whole point of "double-click and it
works".
"""

from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DT = os.path.join(ROOT, "skills", "drawing-tutor", "references")


def read(name):
    with open(os.path.join(DT, name), encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    errors = read("errors.json")
    standards = read("standards.json")
    fields = read("inspection_fields.json")

    payload = {
        "errors": errors["errors"],
        "categories": errors["categories"],
        "mappings": standards["mappings"],
        "divergences": standards["divergences"],
        "verified_on": standards.get("verified_on", ""),
        "sections": fields["sections"],
        "meta": {
            "knowledge_count": len(errors["errors"]),
            "mapping_count": len(standards["mappings"]),
            "divergence_count": len(standards["divergences"]),
            "field_count": sum(len(s["fields"]) for s in fields["sections"]),
        },
    }

    out = os.path.join(HERE, "data.js")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("// 由 build_data.py 生成，请不要手改。\n")
        fh.write("// 源文件：skills/drawing-tutor/references/*.json\n")
        fh.write("window.II_DATA = ")
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write(";\n")

    size = os.path.getsize(out)
    print(f"写出 {out}  {size / 1024:.1f} KB")
    print(f"  知识库 {payload['meta']['knowledge_count']} 条，"
          f"采标 {payload['meta']['mapping_count']} 条，"
          f"差异 {payload['meta']['divergence_count']} 条，"
          f"观测字段 {payload['meta']['field_count']} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
