#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把外部技能仓库装进本机各个 Agent 宿主。

为什么不是"全装"：每个技能的 description 都会进宿主的系统提示，装得越多，
每个技能的触发概率越低。31 个全塞进去，真正想用的那个反而叫不出来。
所以默认只装与本项目相关的 17 个，其余保留在源目录里，加名字就能装。

    python tools/import_skills.py --list
    python tools/import_skills.py --source D:/tmp/skills-repo --targets workbuddy dsh
    python tools/import_skills.py --source ... --only tdd code-review
    python tools/import_skills.py --source ... --all
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

HOME = os.path.expanduser("~")

TARGETS = {
    "workbuddy": os.path.join(HOME, ".workbuddy", "skills"),
    "dsh": os.path.join(HOME, ".dsh", "skills"),
    "claude": os.path.join(HOME, ".claude", "skills"),
}

# 与工程/教学相关、且不绑定作者个人工作流的那些
DEFAULT_SELECTION = [
    "engineering/code-review",
    "engineering/codebase-design",
    "engineering/diagnosing-bugs",
    "engineering/domain-modeling",
    "engineering/implement",
    "engineering/implement-spec",
    "engineering/improve-codebase-architecture",
    "engineering/prototype",
    "engineering/research",
    "engineering/tdd",
    "engineering/triage",
    "productivity/teach",
    "productivity/handoff",
    "productivity/writing-for-agents",
    "productivity/wait-what",
    "misc/git-guardrails-claude-code",
    "misc/setup-pre-commit",
]


def discover(source: str):
    """Return {relative_path: skill_dir} for every SKILL.md under source."""
    root = os.path.join(source, "skills")
    if not os.path.isdir(root):
        root = source
    found = {}
    for dirpath, dirnames, filenames in os.walk(root):
        if "SKILL.md" in filenames:
            rel = os.path.relpath(dirpath, root).replace("\\", "/")
            found[rel] = dirpath
            dirnames[:] = []
    return found


def install(src_dir: str, dest_root: str, name: str):
    dest = os.path.join(dest_root, name)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src_dir, dest)
    return dest


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="安装外部技能到各 Agent 宿主")
    p.add_argument("--source", help="技能仓库根目录（含 skills/ 或直接是技能目录）")
    p.add_argument("--targets", nargs="+", default=["workbuddy", "dsh"],
                   choices=list(TARGETS))
    p.add_argument("--only", nargs="+", help="只装这些（写相对路径或技能名）")
    p.add_argument("--all", action="store_true", help="装全部，忽略默认筛选")
    p.add_argument("--list", action="store_true", help="只列出源里的技能")
    args = p.parse_args(argv)

    if not args.source:
        p.print_help()
        return 1

    found = discover(args.source)
    if not found:
        print(f"在 {args.source} 下没找到 SKILL.md")
        return 2

    if args.list:
        for rel in sorted(found):
            mark = "*" if rel in DEFAULT_SELECTION else " "
            print(f" {mark} {rel}")
        print(f"\n共 {len(found)} 个，* 为默认安装的 {len(DEFAULT_SELECTION)} 个")
        return 0

    if args.all:
        chosen = sorted(found)
    elif args.only:
        chosen = []
        for token in args.only:
            hit = [r for r in found if r == token or r.endswith("/" + token)]
            if not hit:
                print(f"没有这个技能：{token}")
                return 2
            chosen.extend(hit)
    else:
        chosen = [r for r in DEFAULT_SELECTION if r in found]

    manifest = {
        "source": os.path.abspath(args.source),
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "skills": chosen,
    }
    total = 0
    for target in args.targets:
        root = TARGETS[target]
        os.makedirs(root, exist_ok=True)
        for rel in chosen:
            name = rel.split("/")[-1]
            install(found[rel], root, name)
            total += 1
        with open(os.path.join(root, "_imported.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print(f"{target}: {len(chosen)} 个 → {root}")

    print(f"共安装 {total} 个副本")
    return 0


if __name__ == "__main__":
    sys.exit(main())
