#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-audit: check an Agent Skill directory against the SKILL.md conventions.

Checks performed:
  A1  SKILL.md exists
  A2  YAML frontmatter present and parseable
  A3  frontmatter has name and description
  A4  name matches the directory name
  A5  description is long enough to be triggered, and contains trigger cues
  A6  SKILL.md is under the recommended line budget
  A7  every referenced file (scripts/, references/, assets/) actually exists
  A8  no obvious secrets in any text file
  A9  no absolute personal paths
  A10 every Python file under scripts/ parses
  A11 total directory size under budget

Standard library only.

Usage:
    python audit.py <skill-dir>
    python audit.py <skill-dir> --json
    python audit.py <skills-root> --recursive
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict

MAX_SKILL_LINES = 500
MIN_DESCRIPTION_CHARS = 60
MAX_DIR_BYTES = 2 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024        # skip content scan above this
MAX_PARSE_BYTES = 512 * 1024        # skip ast.parse above this

URL_PATTERN = re.compile(r"https?://\S+")

SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}

SECRET_PATTERNS = [
    (r"gh[pousr]_[A-Za-z0-9]{16,}", "GitHub token"),
    (r"github_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained PAT"),
    (r"sk-[A-Za-z0-9]{20,}", "OpenAI-style API key"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key id"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block"),
    (r"xox[baprs]-[A-Za-z0-9-]{10,}", "Slack token"),
]

ABS_PATH_PATTERN = re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9_.\-]+")

REF_PATTERN = re.compile(r"(?:\.\.?/)?(?:references|scripts|assets)/[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+")

TRIGGER_CUES = ("当用户", "触发", "使用本", "when the user", "use when", "trigger")

TEXT_EXTS = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".sh", ".ps1", ".toml"}


@dataclass
class Issue:
    code: str
    severity: str
    location: str
    message: str
    advice: str = ""


@dataclass
class AuditResult:
    target: str
    issues: list[Issue] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def add(self, code, severity, location, message, advice=""):
        self.issues.append(Issue(code, severity, location, message, advice))

    def counts(self) -> dict:
        out = {"critical": 0, "warning": 0, "info": 0}
        for i in self.issues:
            out[i.severity] = out.get(i.severity, 0) + 1
        return out

    def sorted_issues(self) -> list[Issue]:
        return sorted(self.issues, key=lambda i: (SEVERITY_RANK.get(i.severity, 9), i.code))


def parse_frontmatter(text: str):
    """Minimal YAML frontmatter reader.

    Only handles the two shapes SKILL.md actually uses: `key: value` on one
    line, and `key: >` / `key: |` followed by an indented block.
    Returns (dict, body) or (None, text) when no frontmatter is present.
    """
    if not text.startswith("---"):
        return None, text

    lines = text.split("\n")
    if len(lines) < 3:
        return None, text

    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return None, text

    meta: dict[str, str] = {}
    current_key = None
    buffer: list[str] = []

    for raw in lines[1:end]:
        if not raw.strip():
            continue
        stripped = raw.strip()

        if current_key and (raw.startswith(" ") or raw.startswith("\t")):
            buffer.append(stripped)
            continue

        if current_key and buffer:
            meta[current_key] = " ".join(buffer).strip()
            buffer = []
            current_key = None

        if ":" in stripped:
            key, _, value = stripped.partition(":")
            key = key.strip()
            value = value.strip()
            if value in (">", "|", ">-", "|-"):
                current_key = key
                buffer = []
            else:
                meta[key] = value
                current_key = None

    if current_key and buffer:
        meta[current_key] = " ".join(buffer).strip()

    body = "\n".join(lines[end + 1 :])
    return meta, body


def iter_files(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "node_modules"}]
        for name in filenames:
            yield os.path.join(dirpath, name)


def rel(root: str, path: str) -> str:
    return os.path.relpath(path, root).replace("\\", "/")


def audit_skill(skill_dir: str) -> AuditResult:
    result = AuditResult(target=skill_dir)
    skill_dir = os.path.abspath(skill_dir)

    if not os.path.isdir(skill_dir):
        result.add("A1", "critical", skill_dir, "目录不存在", "确认路径是否正确")
        return result

    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        result.add("A1", "critical", "SKILL.md", "缺少 SKILL.md", "每个 Skill 必须有 SKILL.md 入口文件")
        return result

    with open(skill_md, "r", encoding="utf-8-sig", errors="replace") as fh:
        content = fh.read()

    line_count = content.count("\n") + 1
    result.stats["skill_md_lines"] = line_count

    meta, body = parse_frontmatter(content)

    if meta is None:
        result.add("A2", "critical", "SKILL.md:1", "缺少 YAML frontmatter", "文件必须以 --- 开头的元数据块起始")
    else:
        name = meta.get("name", "").strip()
        desc = meta.get("description", "").strip()

        if not name:
            result.add("A3", "critical", "SKILL.md frontmatter", "缺少 name 字段", "填写 skill 的短名，建议与目录同名")
        elif name != os.path.basename(skill_dir.rstrip(os.sep)):
            result.add(
                "A4",
                "warning",
                "SKILL.md frontmatter",
                f"name '{name}' 与目录名 '{os.path.basename(skill_dir)}' 不一致",
                "保持一致，避免安装后检索混乱",
            )

        if not desc:
            result.add("A3", "critical", "SKILL.md frontmatter", "缺少 description 字段", "description 决定 Skill 能否被自动触发")
        else:
            result.stats["description_chars"] = len(desc)
            if len(desc) < MIN_DESCRIPTION_CHARS:
                result.add(
                    "A5",
                    "warning",
                    "SKILL.md frontmatter",
                    f"description 仅 {len(desc)} 字符，低于建议的 {MIN_DESCRIPTION_CHARS}",
                    "写清「当用户…时使用」并列出触发词",
                )
            if not any(cue.lower() in desc.lower() for cue in TRIGGER_CUES):
                result.add(
                    "A5",
                    "warning",
                    "SKILL.md frontmatter",
                    "description 缺少触发提示（如「当用户…时使用」）",
                    "模型依赖这些线索判断何时加载本 Skill",
                )

    if line_count > MAX_SKILL_LINES:
        result.add(
            "A6",
            "warning",
            "SKILL.md",
            f"正文 {line_count} 行，超过建议上限 {MAX_SKILL_LINES}",
            "把细节移到 references/，SKILL.md 只留入口与规则",
        )

    # Strip URLs before looking for local references. A link such as
    # https://github.com/x/y/blob/main/scripts/run.py would otherwise match
    # REF_PATTERN and be reported as a missing local file (see CODE-REVIEW M1).
    content_no_urls = URL_PATTERN.sub("", content)

    seen_refs = set()
    for match in REF_PATTERN.finditer(content_no_urls):
        ref = match.group(0)
        if ref in seen_refs:
            continue
        seen_refs.add(ref)
        # removeprefix, not lstrip: lstrip takes a character set and would eat
        # legitimate leading dots (see CODE-REVIEW M2).
        candidate = os.path.join(skill_dir, ref.removeprefix("./"))
        if not os.path.exists(candidate):
            result.add(
                "A7",
                "critical",
                "SKILL.md",
                f"引用的文件不存在：{ref}",
                "补上该文件，或从文档里删掉引用",
            )

    total_bytes = 0
    file_count = 0
    for path in iter_files(skill_dir):
        file_count += 1
        try:
            size = os.path.getsize(path)
        except OSError:
            continue

        total_bytes += size
        # Abort the walk as soon as the budget is blown. Reading everything
        # first and checking the total afterwards lets one huge file exhaust
        # memory before the guard ever runs (CODE-REVIEW C3).
        if total_bytes > MAX_DIR_BYTES:
            result.add(
                "A11",
                "warning",
                skill_dir,
                f"目录体积超过 {MAX_DIR_BYTES // 1048576} MB，已停止扫描",
                "移除大文件；数据集请按需下载而不是随仓库分发",
            )
            break

        ext = os.path.splitext(path)[1].lower()
        if ext not in TEXT_EXTS:
            continue

        if size > MAX_FILE_BYTES:
            result.add(
                "A12",
                "warning",
                rel(skill_dir, path),
                f"单文件 {size / 1048576:.2f} MB 超过 {MAX_FILE_BYTES // 1048576} MB，已跳过内容扫描",
                "移除或拆分该文件",
            )
            continue

        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            result.add("A8", "info", rel(skill_dir, path), f"无法读取：{exc}")
            continue

        for pattern, label in SECRET_PATTERNS:
            if re.search(pattern, text):
                result.add(
                    "A8",
                    "critical",
                    rel(skill_dir, path),
                    f"疑似泄露凭据：{label}",
                    "立刻撤销该凭据并从文件中移除",
                )

        if ABS_PATH_PATTERN.search(text):
            result.add(
                "A9",
                "warning",
                rel(skill_dir, path),
                "包含绝对个人路径（C:\\Users\\...）",
                "改用 %USERPROFILE% 或相对路径",
            )

        if ext == ".py" and size <= MAX_PARSE_BYTES:
            try:
                ast.parse(text)
            except SyntaxError as exc:
                result.add(
                    "A10",
                    "critical",
                    rel(skill_dir, path),
                    f"Python 语法错误：第 {exc.lineno} 行 {exc.msg}",
                    "修复语法后再发布",
                )

    result.stats["total_bytes"] = total_bytes
    result.stats["file_count"] = file_count

    if not result.issues:
        result.add("OK", "info", skill_dir, "未发现问题", "保持")

    return result


def render(result: AuditResult) -> str:
    counts = result.counts()
    lines = [
        "=" * 60,
        f"Skill 审计：{os.path.basename(result.target.rstrip(os.sep))}",
        f"路径：{result.target}",
        f"结果：{counts.get('critical', 0)} critical / {counts.get('warning', 0)} warning / {counts.get('info', 0)} info",
        "=" * 60,
    ]

    stats = result.stats
    if stats:
        lines.append(
            f"SKILL.md {stats.get('skill_md_lines', '?')} 行    "
            f"description {stats.get('description_chars', '?')} 字符    "
            f"体积 {stats.get('total_bytes', 0) / 1024:.1f} KB    "
            f"文件 {stats.get('file_count', '?')} 个"
        )
        lines.append("")

    for issue in result.sorted_issues():
        tag = {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"}.get(issue.severity, "INFO")
        lines.append(f"[{tag}] {issue.code}  {issue.location}")
        lines.append(f"    {issue.message}")
        if issue.advice:
            lines.append(f"    -> {issue.advice}")
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="审计 Agent Skill 目录")
    p.add_argument("target", help="Skill 目录，或配合 --recursive 时作为根目录")
    p.add_argument("--recursive", "-r", action="store_true", help="递归审计子目录中的每个 Skill")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--strict", action="store_true", help="warning 也视为失败（退出码 1）")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    args = build_parser().parse_args(argv)

    targets = []
    if args.recursive:
        root = os.path.abspath(args.target)
        for name in sorted(os.listdir(root)):
            sub = os.path.join(root, name)
            if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, "SKILL.md")):
                targets.append(sub)
        if not targets:
            print(f"在 {root} 下未找到含 SKILL.md 的子目录", file=sys.stderr)
            return 2
    else:
        targets = [args.target]

    results = [audit_skill(t) for t in targets]

    if args.json:
        print(json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(render(r))
            print()

    worst = 0
    for r in results:
        c = r.counts()
        if c.get("critical", 0) > 0:
            worst = max(worst, 1)
        elif args.strict and c.get("warning", 0) > 0:
            worst = max(worst, 1)

    return worst


if __name__ == "__main__":
    sys.exit(main())
