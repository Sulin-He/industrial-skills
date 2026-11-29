#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-audit: check an Agent Skill directory against the SKILL.md conventions.

Static checks:
  A0  the auditor itself completed (a crash is reported, not swallowed)
  A1  SKILL.md exists and is within the size budget
  A2  YAML frontmatter present and parseable (full parser, see yamlite.py)
  A3  frontmatter has name and description, both strings
  A4  name matches the directory name
  A5  description is long enough to be triggered, and contains trigger cues
  A6  SKILL.md is under the recommended line budget
  A7  every referenced file exists and stays inside the skill directory
  A8  no credentials, by vendor pattern or by entropy with context
  A9  no absolute personal paths
  A10 every Python file under scripts/ parses
  A11 total directory size under budget (critical when the scan cannot finish)
  A12 no single oversized file is scanned blindly
  A13 every flag shown in SKILL.md exists in the script's argparse
  A14 no duplicate keys in frontmatter
  A15 referenced data files are valid JSON / YAML

Behaviour checks (opt-in, `--dynamic`; they run code from the audited directory):
  D1  every script named in SKILL.md returns 0 for `--help`
  D2  no script hangs past the timeout
  D3  no traceback in the `--help` output
  D4  every JSON file parses
  D5  every YAML file parses

Standard library only.

Usage:
    python audit.py <skill-dir>
    python audit.py <skill-dir> --json
    python audit.py <skills-root> --recursive
    python audit.py <skill-dir> --dynamic
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict

import dynamic
import secretscan
import yamlite

MAX_SKILL_LINES = 500
MIN_DESCRIPTION_CHARS = 60
# Two different budgets, for two different risks. A11 protects the clone and the
# auditor's memory, so it can be generous. A17 protects the context window per
# file, so it stays strict. Mixing them into one number would make the data-heavy
# skill fail for a reason that does not apply to it.
MAX_DIR_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024        # skip content scan above this
MAX_PARSE_BYTES = 512 * 1024        # skip ast.parse above this
MAX_INFO_PER_FILE = 5               # cap high-entropy noise per file

URL_PATTERN = re.compile(r"https?://\S+")

SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}

ABS_PATH_PATTERN = re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9_.\-]+")

REF_PATTERN = re.compile(r"(?:\.\.?/)?(?:references|scripts|assets)/[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+")

# Inline exemption: a line that defines a detection pattern, or that documents
# what a bad value looks like, is not itself a leak. Without this, the auditor
# flags its own rule table and any README that shows an example key.
IGNORE_RE = re.compile(r"audit:ignore\s+([A-Za-z0-9,\s]+)")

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


def iter_files(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "node_modules"}]
        for name in filenames:
            yield os.path.join(dirpath, name)


def rel(root: str, path: str) -> str:
    return os.path.relpath(path, root).replace("\\", "/")


_RULE_CACHE = None


def load_rule_plugins():
    """Load optional rule modules from scripts/rules/.

    A plugin is a module exposing CODE, TITLE, SEVERITY, DESCRIPTION and
    check(skill_dir) -> [(location, message, advice)]. Plugins live next to the
    auditor, never inside the directory being audited: an auditor that imports
    code from its input has handed the input control over the verdict.

    A plugin that fails to import is reported rather than skipped, because a
    silently missing check looks exactly like a passing check.
    """
    global _RULE_CACHE
    if _RULE_CACHE is not None:
        return _RULE_CACHE

    plugins = []
    rules_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules")
    if os.path.isdir(rules_dir):
        for name in sorted(os.listdir(rules_dir)):
            if not name.endswith(".py") or name.startswith("_"):
                continue
            path = os.path.join(rules_dir, name)
            try:
                spec = importlib.util.spec_from_file_location(f"_audit_rule_{name[:-3]}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
            except Exception as exc:  # noqa: BLE001 - a bad plugin must not kill the run
                plugins.append(("__error__", name, f"{type(exc).__name__}: {exc}"))
                continue
            missing = [
                attr for attr in ("CODE", "TITLE", "SEVERITY", "check")
                if not hasattr(module, attr)
            ]
            if missing:
                plugins.append(("__error__", name, "缺少必需属性：" + "、".join(missing)))
                continue
            plugins.append(module)

    _RULE_CACHE = plugins
    return plugins


def run_rule_plugins(skill_dir: str, result: "AuditResult") -> None:
    for plugin in load_rule_plugins():
        if isinstance(plugin, tuple):
            _, name, message = plugin
            result.add(
                "A0", "warning", f"rules/{name}",
                f"规则插件加载失败：{message}",
                "修好插件或删掉它；加载失败的规则不会执行，看起来像通过",
            )
            continue
        try:
            issues = plugin.check(skill_dir)
        except Exception as exc:  # noqa: BLE001
            result.add(
                "A0", "warning", f"rules/{plugin.CODE}",
                f"规则 {plugin.CODE} 执行出错：{type(exc).__name__}: {exc}",
                "这是规则本身的缺陷；修好前它不会报告任何问题",
            )
            continue
        for location, message, advice in issues or []:
            if _plugin_issue_exempt(skill_dir, plugin.CODE, location):
                continue
            result.add(plugin.CODE, plugin.SEVERITY, location, message, advice)


def _plugin_issue_exempt(skill_dir: str, code: str, location: str) -> bool:
    """Honour `audit:ignore A16` on the line a plugin points at.

    A rule that scans prose will eventually match the sentence that documents
    the rule. Supporting the same exemption as A8/A9 keeps the author from
    having to contort the wording, and keeps the mechanism uniform.
    """
    if ":" not in location:
        return False
    name, _, lineno = location.rpartition(":")
    if not lineno.isdigit():
        return False
    path = os.path.join(skill_dir, name)
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return False
    exempt = ignored_lines(text)
    line = int(lineno)
    skip = exempt.get(line, set())
    return code in skip or "ALL" in skip


def ignored_lines(text: str) -> dict[int, set[str]]:
    """Map line number -> rule codes exempted by `audit:ignore A8,A9`."""
    out: dict[int, set[str]] = {}
    for lineno, line in enumerate(text.split("\n"), start=1):
        m = IGNORE_RE.search(line)
        if not m:
            continue
        codes = {c.upper() for c in re.findall(r"A\d+|all", m.group(1), re.I)}
        if codes:
            out[lineno] = codes
    return out


def audit_skill(skill_dir: str, run_dynamic: bool = False) -> AuditResult:
    result = AuditResult(target=skill_dir)
    skill_dir = os.path.abspath(skill_dir)

    if not os.path.isdir(skill_dir):
        result.add("A1", "critical", skill_dir, "目录不存在", "确认路径是否正确")
        return result

    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        result.add("A1", "critical", "SKILL.md", "缺少 SKILL.md", "每个 Skill 必须有 SKILL.md 入口文件")
        return result

    # The size budget must be checked before this read, not after. A 45 MB
    # SKILL.md used to reach a 180 MB peak by being read, parsed and re-read by
    # the walk loop, while still reporting zero criticals.
    try:
        skill_md_size = os.path.getsize(skill_md)
    except OSError as exc:
        result.add("A1", "critical", "SKILL.md", f"无法读取 SKILL.md：{exc}")
        return result
    if skill_md_size > MAX_FILE_BYTES:
        result.add(
            "A12",
            "critical",
            "SKILL.md",
            f"SKILL.md 本身 {skill_md_size / 1048576:.1f} MB，超过 {MAX_FILE_BYTES // 1048576} MB 上限，拒绝读取",
            "SKILL.md 是入口文件，几百 KB 已经异常；把内容移到 references/",
        )
        return result

    with open(skill_md, "r", encoding="utf-8-sig", errors="replace") as fh:
        content = fh.read()

    line_count = content.count("\n") + 1
    result.stats["skill_md_lines"] = line_count

    try:
        meta, body = yamlite.loads_frontmatter(content)
        parse_error = None
    except yamlite.YamlError as exc:
        meta, body, parse_error = None, content, exc
    except RecursionError:
        # yamlite caps nesting, but a future change could reintroduce a path
        # that exhausts the interpreter stack. An auditor must survive its
        # input, so this is caught separately from YamlError.
        result.add(
            "A2", "critical", "SKILL.md",
            "frontmatter 嵌套过深，解析器栈溢出",
            "frontmatter 只该放元数据；把结构移到正文或 references/",
        )
        return result

    if parse_error is not None:
        detail = str(parse_error)
        code = "A14" if "重复的键" in detail else "A2"
        result.add(
            code, "critical", f"SKILL.md:{parse_error.line or 1}",
            f"frontmatter 解析失败：{detail}",
            "按 YAML 规范修正缩进、引号或重复键；工具不再猜测意图",
        )
    elif meta is None:
        result.add("A2", "critical", "SKILL.md:1", "缺少 YAML frontmatter", "文件必须以 --- 开头的元数据块起始")
    else:
        result.stats["frontmatter_keys"] = len(meta)
        raw_name = meta.get("name", "")
        raw_desc = meta.get("description", "")

        # Types matter: `name: 123` parses as an int and would break matching.
        if raw_name != "" and not isinstance(raw_name, str):
            result.add(
                "A3", "critical", "SKILL.md frontmatter",
                f"name 类型为 {type(raw_name).__name__}，应为字符串",
                "加引号，或改成不含冒号、井号的纯文本",
            )
        if raw_desc != "" and not isinstance(raw_desc, str):
            result.add(
                "A3", "critical", "SKILL.md frontmatter",
                f"description 类型为 {type(raw_desc).__name__}，应为字符串",
                "description 通常是多行文本，用 > 或 | 块标量书写",
            )

        name = raw_name.strip() if isinstance(raw_name, str) else ""
        desc = raw_desc.strip() if isinstance(raw_desc, str) else ""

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
        candidate = os.path.normpath(os.path.join(skill_dir, ref.removeprefix("./")))
        if not (candidate + os.sep).startswith(skill_dir + os.sep) and candidate != skill_dir:
            # `../references/x.json` would otherwise let a skill probe for files
            # outside its own directory. Only existence is checked, but an
            # existence oracle is still an oracle.
            result.add(
                "A7",
                "critical",
                "SKILL.md",
                f"引用越出技能目录：{ref}",
                "技能只应引用自己目录内的文件；需要外部文件请复制进来或改成说明文字",
            )
            continue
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
    scanned: list[str] = []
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
            # This is critical, not a warning. The audit did not finish, so it
            # cannot certify anything. Reporting "warning" while exiting 0 makes
            # "no critical = clean" false, and that promise is the entire value
            # of an audit tool.
            done = set(scanned)
            remaining = [
                rel(skill_dir, p) for p in iter_files(skill_dir) if p not in done
            ][:5]
            result.add(
                "A11",
                "critical",
                skill_dir,
                f"目录体积超过 {MAX_DIR_BYTES // 1048576} MB，扫描在第 {file_count} 个文件处中止，"
                f"其余文件未被检查（例如：{'、'.join(remaining) if remaining else '—'}）",
                "移除大文件后重跑；未扫完的目录不能当作通过",
            )
            result.stats["scan_incomplete"] = True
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

        scanned.append(path)

        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            result.add("A8", "info", rel(skill_dir, path), f"无法读取：{exc}")
            continue

        exempt = ignored_lines(text)
        findings = secretscan.dedupe(secretscan.scan_text(text))
        info_shown = 0
        info_total = 0
        for finding in findings:
            skip = exempt.get(finding.line, set())
            if "A8" in skip or "ALL" in skip:
                continue
            if finding.severity == "info":
                # Hashes and IDs are legitimately high entropy. Cap the noise at
                # five per file so a lockfile cannot bury the real findings, and
                # say how many were hidden instead of dropping them silently.
                info_total += 1
                if info_shown >= MAX_INFO_PER_FILE:
                    continue
                info_shown += 1
                result.add(
                    "A8",
                    "info",
                    rel(skill_dir, path),
                    f"高熵值字符串（第 {finding.line} 行 {secretscan.mask(finding.token)}）",
                    finding.reason,
                )
            else:
                result.add(
                    "A8",
                    finding.severity,
                    rel(skill_dir, path),
                    f"疑似凭据：{finding.rule}（第 {finding.line} 行 "
                    f"{secretscan.mask(finding.token)}）",
                    finding.reason + "。确认后立刻撤销该凭据并从文件中移除",
                )

        if info_total > info_shown:
            result.add(
                "A8",
                "info",
                rel(skill_dir, path),
                f"另有 {info_total - info_shown} 条高熵值字符串未逐条列出",
                "都是无密钥上下文的哈希或 ID；需要看全量请用 --json",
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

    # A13: flags printed in SKILL.md must exist in the script's argparse.
    for code, severity, location, message in dynamic.undocumented_flags(skill_dir, content):
        result.add(code, severity, location, message, "改文档或改脚本，两者必须一致")

    run_rule_plugins(skill_dir, result)

    if run_dynamic:
        results, problems = dynamic.smoke_scripts(skill_dir, content)
        for code, severity, location, message in problems:
            result.add(code, severity, location, message, "修复后重新跑一次 --dynamic")
        data_problems = dynamic.check_data_files(skill_dir)
        for code, severity, location, message in data_problems:
            result.add(code, severity, location, message, "修正数据文件；它会被下游直接读取")
        result.stats["smoke"] = results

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

    smoke = stats.get("smoke") if stats else None
    if smoke:
        lines.append("-- 冒烟测试 --")
        for item in smoke:
            lines.append(f"    {item['script']:<34} {item['status']}")
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="审计 Agent Skill 目录")
    p.add_argument("target", help="Skill 目录，或配合 --recursive 时作为根目录")
    p.add_argument("--recursive", "-r", action="store_true", help="递归审计子目录中的每个 Skill")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--strict", action="store_true", help="warning 也视为失败（退出码 1）")
    p.add_argument(
        "--dynamic",
        action="store_true",
        help="执行 SKILL.md 里出现的脚本（--help）并解析数据文件；会运行目标目录的代码，默认关闭",
    )
    p.add_argument("--timeout", type=float, default=10.0, help="单个脚本超时秒数，默认 10")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    args = build_parser().parse_args(argv)

    if args.dynamic:
        dynamic.DEFAULT_TIMEOUT = args.timeout
        print(
            "注意：--dynamic 会以子进程执行被审计目录中的脚本（--help）。"
            "只对你信得过的目录使用；在 CI 里对第三方技能开启等于让它在你机器上跑代码。",
            file=sys.stderr,
        )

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

    results = []
    for t in targets:
        try:
            results.append(audit_skill(t, run_dynamic=args.dynamic))
        except Exception as exc:  # noqa: BLE001 - one bad skill must not stop the batch
            broken = AuditResult(target=t)
            broken.add(
                "A0",
                "critical",
                t,
                f"审计过程异常中止：{type(exc).__name__}: {exc}",
                "这是审计器的缺陷而非被审对象的缺陷；保留输入并报告",
            )
            results.append(broken)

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
