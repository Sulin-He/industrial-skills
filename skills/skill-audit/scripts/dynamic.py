# -*- coding: utf-8 -*-
"""dynamic: checks that actually run the skill, standard library only.

A static audit can prove a skill is well shaped. It cannot prove the commands in
SKILL.md still work. That gap is what "只做静态检查" meant, and it is the one
that bites a reader who follows the documentation.

Two capabilities live here:

1. `check_data_files` parses every JSON and YAML in the skill. Cheap, safe, and
   catches the most common breakage: a reference file that no longer parses.
2. `smoke_scripts` extracts the commands printed in SKILL.md and runs each
   referenced Python script with `--help`, under a timeout.

The second one executes code from the directory being audited. That is a real
security decision, so it never runs implicitly: the caller has to pass
`--dynamic`. An auditor that silently runs untrusted code would be a worse
problem than the one it is trying to find.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import subprocess
import sys

import yamlite

FENCE_RE = re.compile(r"```([A-Za-z0-9_+-]*)\n(.*?)```", re.S)
PY_CMD_RE = re.compile(r"^\s*(?:python3?|py)\s+(.+)$")
FLAG_RE = re.compile(r"--[a-z][a-z0-9-]{1,30}")

DEFAULT_TIMEOUT = 10.0


def check_data_files(skill_dir: str):
    """Parse every JSON and YAML file. Returns a list of (code, severity, path, message)."""
    problems = []
    for dirpath, dirnames, filenames in os.walk(skill_dir):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv"}]
        for name in filenames:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, skill_dir).replace("\\", "/")
            ext = os.path.splitext(name)[1].lower()
            if ext not in (".json", ".yaml", ".yml"):
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size > 4 * 1024 * 1024:
                problems.append(
                    ("D4", "warning", rel, f"{size / 1048576:.1f} MB，超过 4 MB 未做解析检查")
                )
                continue
            try:
                with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                    text = fh.read()
            except OSError as exc:
                problems.append(("D4", "warning", rel, f"无法读取：{exc}"))
                continue
            if ext == ".json":
                try:
                    json.loads(text)
                except json.JSONDecodeError as exc:
                    problems.append(
                        ("D4", "critical", rel, f"JSON 解析失败：第 {exc.lineno} 行 {exc.msg}")
                    )
            else:
                try:
                    yamlite.loads(text)
                except yamlite.YamlError as exc:
                    problems.append(("D5", "critical", rel, f"YAML 解析失败：{exc}"))
    return problems


def _repo_root(skill_dir: str):
    """First ancestor that looks like the repository root, or None.

    A skill's SKILL.md legitimately mentions commands that live one level up:
    running the project's test suite, for example. Resolving only against the
    skill directory would report those as missing files.
    """
    cur = os.path.abspath(skill_dir)
    for _ in range(5):
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent
        if os.path.isdir(os.path.join(cur, ".git")) or os.path.isfile(
            os.path.join(cur, "README.md")
        ):
            return cur
    return None


def resolve_script(skill_dir: str, script: str):
    """Return (absolute_path, display_path) or (None, script)."""
    script = script.strip("\"'")
    if os.path.isabs(script):
        return (script, script) if os.path.isfile(script) else (None, script)

    local = os.path.normpath(os.path.join(skill_dir, script))
    if os.path.isfile(local):
        return local, os.path.relpath(local, skill_dir).replace("\\", "/")

    root = _repo_root(skill_dir)
    if root:
        outer = os.path.normpath(os.path.join(root, script))
        if os.path.isfile(outer):
            rel = os.path.relpath(outer, root).replace("\\", "/")
            return outer, rel
    return None, script


def extract_commands(skill_md_text: str):
    """Pull Python invocations out of fenced code blocks."""
    commands = []
    for lang, body in FENCE_RE.findall(skill_md_text or ""):
        if lang.lower() not in ("", "bash", "sh", "shell", "console", "cmd", "powershell"):
            continue
        for line in body.split("\n"):
            m = PY_CMD_RE.match(line)
            if m:
                commands.append(m.group(1).strip())
    return commands


def _split_command(raw: str):
    try:
        return shlex.split(raw, posix=False)
    except ValueError:
        return raw.split()


def smoke_scripts(skill_dir: str, skill_md_text: str, timeout: float | None = None):
    """Run `--help` for each Python script named in SKILL.md.

    Returns (results, problems). `results` records what ran, so the report can
    show evidence rather than a bare pass.
    """
    if timeout is None:
        timeout = DEFAULT_TIMEOUT
    results = []
    problems = []
    seen = set()

    for raw in extract_commands(skill_md_text):
        parts = _split_command(raw)
        script = next((p for p in parts if p.lower().endswith(".py")), None)
        if not script:
            continue
        path, rel = resolve_script(skill_dir, script)
        if path is None:
            problems.append(("D1", "critical", rel, "SKILL.md 中出现的脚本不存在"))
            continue
        path = os.path.normpath(path)
        if path in seen:
            continue
        seen.add(path)

        try:
            proc = subprocess.run(
                [sys.executable, "-s", path, "--help"],
                cwd=skill_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                env={"PYTHONIOENCODING": "utf-8", "PATH": os.environ.get("PATH", "")},
            )
        except subprocess.TimeoutExpired:
            problems.append(("D2", "critical", rel, f"--help 超过 {timeout:.0f}s 未返回"))
            results.append({"script": rel, "status": "timeout"})
            continue
        except OSError as exc:
            problems.append(("D2", "critical", rel, f"无法启动解释器：{exc}"))
            continue

        out = (proc.stdout or b"").decode("utf-8", "replace")
        err = (proc.stderr or b"").decode("utf-8", "replace")
        results.append(
            {
                "script": rel,
                "status": "ok" if proc.returncode == 0 else "fail",
                "returncode": proc.returncode,
                "stdout_bytes": len(out),
            }
        )
        if proc.returncode != 0:
            tail = (err or out).strip().splitlines()[-3:]
            problems.append(
                ("D1", "critical", rel,
                 f"--help 退出码 {proc.returncode}：" + " / ".join(tail))
            )
        elif "Traceback (most recent call last)" in (out + err):
            problems.append(("D3", "critical", rel, "--help 输出里出现 traceback"))

    return results, problems


def declared_flags(script_path: str):
    """Collect argparse option strings declared in a script, without running it."""
    try:
        with open(script_path, "r", encoding="utf-8", errors="replace") as fh:
            source = fh.read()
    except OSError:
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()

    flags = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = getattr(func, "attr", None) or getattr(func, "id", None)
        if name != "add_argument":
            continue
        # Every positional string argument can be an option string. Reading only
        # the first one made `add_argument("-t", "--top")` report `--top` as an
        # undocumented flag.
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.startswith("-"):
                    flags.add(arg.value)
    return flags


def undocumented_flags(skill_dir: str, skill_md_text: str):
    """Compare flags printed in SKILL.md against the argparse declarations.

    A documented flag that does not exist sends the reader straight into an
    argparse error. Catching it needs no execution, only an AST read.
    """
    problems = []
    for lang, body in FENCE_RE.findall(skill_md_text or ""):
        if lang.lower() not in ("", "bash", "sh", "shell", "console", "cmd", "powershell"):
            continue
        for line in body.split("\n"):
            m = PY_CMD_RE.match(line)
            if not m:
                continue
            raw = m.group(1)
            parts = _split_command(raw)
            script = next((p for p in parts if p.lower().endswith(".py")), None)
            if not script:
                continue
            path, rel = resolve_script(skill_dir, script)
            if path is None:
                continue
            declared = declared_flags(path)
            if not declared:
                continue
            documented = set(FLAG_RE.findall(raw))
            missing = sorted(f for f in documented if f not in declared)
            if missing:
                problems.append(
                    ("A13", "warning", rel, "文档里写了脚本不支持的参数：" + "、".join(missing))
                )
    return problems
