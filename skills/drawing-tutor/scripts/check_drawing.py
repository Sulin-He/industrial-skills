#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""drawing-tutor inspect: judge a drawing from a structured observation list.

The tool cannot see. That is a fact, not an apology. What it can do is refuse to
let a reader half-look: it hands over a fixed checklist, accepts only facts, and
applies the same rules every time. The reading is still done by whoever (or
whatever) can actually see the sheet; the judging is deterministic and
auditable, which free-form "describe your symptom" is not.

    python scripts/inspect.py --checklist
    python scripts/inspect.py --template > obs.json
    python scripts/inspect.py --input obs.json
    python scripts/inspect.py --input obs.json --json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS_FILE = os.path.join(BASE_DIR, "references", "inspection_fields.json")
ERRORS_FILE = os.path.join(BASE_DIR, "references", "errors.json")
STANDARDS_FILE = os.path.join(BASE_DIR, "references", "standards.json")

SEVERITY_LABEL = {"high": "高", "medium": "中", "low": "低"}

# A judgement needs enough of the checklist filled in. Below this share of the
# fields the tool says "evidence insufficient" instead of "no known errors",
# because the second sentence is the one a reader will quote.
MIN_ANSWERED_RATIO = 0.6


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def _load(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_fields() -> dict:
    return _load(FIELDS_FILE)


def field_index(fields: dict) -> dict:
    out = {}
    for section in fields["sections"]:
        for spec in section["fields"]:
            out[spec["key"]] = dict(spec, section=section["id"])
    return out


def load_rules() -> list[dict]:
    """Collect every machine-checkable rule, tagged with where it came from."""
    rules = []
    for entry in _load(ERRORS_FILE)["errors"]:
        if "detect" in entry:
            rules.append(
                {
                    "code": entry["id"],
                    "kind": "defect",
                    "title": entry["title"],
                    "severity": entry.get("severity", "medium"),
                    "cause": entry.get("cause", ""),
                    "fix": entry.get("fix", ""),
                    "standard": entry.get("standard", ""),
                    "detect": entry["detect"],
                }
            )
    for div in _load(STANDARDS_FILE)["divergences"]:
        if "detect" in div:
            rules.append(
                {
                    "code": div["id"],
                    "kind": "cross_system",
                    "title": div["topic"],
                    "severity": {"高": "high", "中": "medium", "低": "low"}.get(
                        div.get("impact", "中"), "medium"
                    ),
                    "cause": div.get("what_happens", ""),
                    "fix": div.get("how_to_check", ""),
                    "standard": f"GB {div.get('gb')} / ISO {div.get('iso')} / ASME {div.get('asme')}",
                    "detect": div["detect"],
                }
            )
    return rules


def validate(observations: dict, index: dict):
    """Return (errors, warnings). Errors block judging; warnings do not."""
    errors = []
    warnings = []

    if not isinstance(observations, dict):
        return ["观测文件必须是一个 JSON 对象"], []

    for key, value in observations.items():
        if key not in index:
            warnings.append(f"未知字段 {key!r}，已忽略（检查拼写或更新清单）")
            continue
        spec = index[key]
        ftype = spec["type"]
        if value is None:
            warnings.append(f"{key} 未填，依赖它的规则会被跳过")
            continue
        if ftype == "bool" and not isinstance(value, bool):
            errors.append(f"{key} 应为 true/false，实际是 {type(value).__name__}")
        elif ftype == "enum" and value not in spec["values"]:
            errors.append(f"{key} 取值 {value!r} 不在 {spec['values']} 内")
        elif ftype == "list":
            if not isinstance(value, list) or any(v not in spec["values"] for v in value):
                errors.append(f"{key} 应为列表，元素取自 {spec['values']}")
        elif ftype == "list_number":
            if not isinstance(value, list) or any(
                not isinstance(v, (int, float)) for v in value
            ):
                errors.append(f"{key} 应为数字列表")
        elif ftype == "string" and not isinstance(value, str):
            errors.append(f"{key} 应为字符串")
    return errors, warnings


def _check(cond: dict, observations: dict) -> bool:
    """Evaluate one condition. A missing field makes the condition false."""
    field = cond.get("field")
    if field not in observations:
        return False
    value = observations[field]
    if value is None:
        return False
    op = cond.get("op", "eq")
    want = cond.get("value")

    if op == "eq":
        return value == want
    if op == "ne":
        return value != want
    if op == "in":
        return value in (want or [])
    if op == "contains_any":
        if not isinstance(value, list):
            return False
        return any(v in (want or []) for v in value)
    if op == "empty":
        return value in ("", [], None)
    if op == "not_empty":
        return value not in ("", [], None)
    raise ValueError(f"未知的比较方式 {op!r}")


def matches(detect: dict, observations: dict) -> bool:
    if "all" in detect and not all(_check(c, observations) for c in detect["all"]):
        return False
    if "any" in detect and not any(_check(c, observations) for c in detect["any"]):
        return False
    return bool(detect.get("all") or detect.get("any"))


def evaluate(observations: dict, rules: list[dict]) -> list[dict]:
    return [rule for rule in rules if matches(rule["detect"], observations)]


def checklist_text(fields: dict) -> str:
    lines = ["看图清单：逐项填写，看不清填 null，不要猜。", ""]
    for section in fields["sections"]:
        lines.append(f"## {section['title']}")
        lines.append(f"   {section['why']}")
        for spec in section["fields"]:
            kind = spec["type"]
            if kind == "bool":
                hint = "true / false"
            elif kind == "enum":
                hint = " / ".join(spec["values"])
            elif kind == "list":
                hint = "多选，" + " / ".join(spec["values"])
            elif kind == "list_number":
                hint = "数字列表"
            else:
                hint = "文本"
            lines.append(f"   - {spec['key']}（{hint}）")
            lines.append(f"     {spec['question']}")
        lines.append("")
    return "\n".join(lines)


def template(fields: dict) -> dict:
    out = {}
    for section in fields["sections"]:
        for spec in section["fields"]:
            out[spec["key"]] = None
    return out


def render(triggered: list[dict], observations: dict, warnings: list[str]) -> str:
    lines = []
    if not triggered:
        lines.append("按已填写的观测，没有触发任何已知错误规则。")
        lines.append("注意：这只说明规则库里没有对应项，不等于图纸正确。")
        return "\n".join(lines + ([f"\n提示：{len(warnings)} 个字段未填或未知。"] if warnings else []))

    defects = [r for r in triggered if r["kind"] == "defect"]
    cross = [r for r in triggered if r["kind"] == "cross_system"]

    if defects:
        lines.append(f"发现 {len(defects)} 处制图错误：")
        lines.append("")
        for rule in defects:
            sev = SEVERITY_LABEL.get(rule["severity"], rule["severity"])
            lines.append(f"[{rule['code']}] {rule['title']}（严重度 {sev}）")
            lines.append(f"    成因：{rule['cause']}")
            lines.append(f"    修正：{rule['fix']}")
            lines.append(f"    依据：{rule['standard']}")
            lines.append("")

    if cross:
        lines.append(f"另有 {len(cross)} 条跨体系提示（不影响 GB 图纸本身的对错）：")
        lines.append("")
        for rule in cross:
            lines.append(f"[{rule['code']}] {rule['title']}")
            lines.append(f"    差异：{rule['cause']}")
            lines.append(f"    怎么核对：{rule['fix']}")
            lines.append("")

    if warnings:
        lines.append("-- 提示与未判定字段 --")
        for w in warnings:
            lines.append(f"    {w}")
        lines.append("")
        lines.append("未填的字段不参与判定。判定结论只覆盖已填部分。")

    return "\n".join(lines)


def render_insufficient(answered: int, total: int, minimum: int) -> str:
    return "\n".join(
        [
            f"证据不足：只看清了 {answered}/{total} 项，低于判定所需的 {minimum} 项。",
            "",
            "这种情况下不下结论。填得少不等于图纸没问题，只等于没看清。",
            "补齐清单后重跑，或把没看清的原因写进观测文件备查。",
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="按观测清单判定工程图错误（GB/ISO/ASME）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--checklist", action="store_true", help="打印看图清单")
    p.add_argument("--template", action="store_true", help="输出空白观测 JSON")
    p.add_argument("--input", "-i", help="填好的观测 JSON 文件")
    p.add_argument("--json", action="store_true", help="以 JSON 输出判定结果")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    fields = load_fields()

    if args.checklist:
        print(checklist_text(fields))
        return 0

    if args.template:
        print(json.dumps(template(fields), ensure_ascii=False, indent=2))
        return 0

    if not args.input:
        build_parser().print_help()
        return 1

    try:
        observations = _load(args.input)
    except FileNotFoundError:
        print(f"找不到观测文件：{args.input}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"观测文件不是合法 JSON：{exc}", file=sys.stderr)
        return 2

    index = field_index(fields)
    errors, warnings = validate(observations, index)
    if errors:
        print("观测文件校验失败：", file=sys.stderr)
        for item in errors:
            print(f"    {item}", file=sys.stderr)
        return 3

    triggered = evaluate(observations, load_rules())
    answered = sum(1 for key in index if observations.get(key) is not None)
    minimum = math.ceil(len(index) * MIN_ANSWERED_RATIO)
    sufficient = answered >= minimum

    if args.json:
        print(
            json.dumps(
                {
                    "verdict": "judged" if sufficient else "insufficient_evidence",
                    "triggered": [
                        {
                            "code": r["code"],
                            "kind": r["kind"],
                            "title": r["title"],
                            "severity": r["severity"],
                            "cause": r["cause"],
                            "fix": r["fix"],
                            "standard": r["standard"],
                        }
                        for r in triggered
                    ] if sufficient else [],
                    "warnings": warnings,
                    "answered": answered,
                    "total_fields": len(index),
                    "minimum_required": minimum,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif not sufficient:
        print(render_insufficient(answered, len(index), minimum))
    else:
        print(render(triggered, observations, warnings))

    return 0 if sufficient else 4


if __name__ == "__main__":
    sys.exit(main())
