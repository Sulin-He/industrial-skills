# -*- coding: utf-8 -*-
"""A16: unfinished markers left in SKILL.md.

A skill is often published straight after it works, which is the moment the
author's own notes are still in the file. `TODO` in an entry document is read by
whoever loads the skill, and it reads as "this is not finished".

Plugin contract, see rules/__init__.py:
    CODE, TITLE, SEVERITY, DESCRIPTION, check(skill_dir) -> [(location, message, advice)]
"""

import os

CODE = "A16"
TITLE = "存在未完成标记"
SEVERITY = "warning"
DESCRIPTION = "SKILL.md 里留有 TODO / FIXME / 待补 之类的作者笔记"

# "占位" 不在列表里：它在"占位符"这类正常叙述中太常见，第一条规则上线时
# 就误报了作者自己的文档。标记词只在明显是作者笔记时才该出现。
MARKERS = ("TODO", "FIXME", "TBD", "XXX", "待补", "待定")

# Markdown code fences are where an author legitimately writes a placeholder
# inside an example. Only prose is checked.
FENCE = "```"


def check(skill_dir):
    issues = []
    path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(path):
        return issues

    in_fence = False
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, start=1):
            if line.strip().startswith(FENCE):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            upper = line.upper()
            for marker in MARKERS:
                if marker.upper() in upper:
                    issues.append(
                        (
                            f"SKILL.md:{lineno}",
                            f"出现未完成标记 {marker!r}",
                            "发布前清掉；如果确实未完成，写进「已知限制」而不是留标记",
                        )
                    )
                    break
    return issues
