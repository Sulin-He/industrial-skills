# -*- coding: utf-8 -*-
"""A17: a single reference file that is too large to read in one go.

A skill's references are loaded into a model's context. One 400 KB JSON is not
just heavy, it is unusable: the agent will either truncate it or skip it. The
limit here is lower than A12's 1 MB on purpose — A12 is about memory, this is
about whether the file can be read at all.
"""

import os

CODE = "A17"
TITLE = "单个参考文件过大"
SEVERITY = "info"
DESCRIPTION = "references/ 下存在超过 200 KB 的单文件，读入上下文时会被截断"

LIMIT_BYTES = 200 * 1024


def check(skill_dir):
    issues = []
    refs = os.path.join(skill_dir, "references")
    if not os.path.isdir(refs):
        return issues

    for dirpath, dirnames, filenames in os.walk(refs):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git"}]
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size <= LIMIT_BYTES:
                continue
            rel = os.path.relpath(path, skill_dir).replace("\\", "/")
            issues.append(
                (
                    rel,
                    f"{size / 1024:.0f} KB，超过 {LIMIT_BYTES // 1024} KB",
                    "按主题拆成若干小文件，并在 SKILL.md 里说明何时读哪一个",
                )
            )
    return issues
