#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DSH 插件发布前体检。

依据 dsh-plugin-publisher 的四步向导思路：不可逆的发布动作之前，先把清单、
入口、依赖文件、敏感串、体积全部在本机查一遍。有一项 fail 就不该发。

    python tools/preflight_plugin.py
    python tools/preflight_plugin.py --dir dsh-plugin --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, "dsh-plugin")

SECRET_PATTERNS = [
    (r"gh[pousr]_[A-Za-z0-9]{16,}", "GitHub token 形状"),
    (r"github_pat_[A-Za-z0-9_]{20,}", "GitHub PAT 形状"),
    (r"AKIA[0-9A-Z]{16}", "AWS key 形状"),
    (r"sk-ant-[A-Za-z0-9_\-]{16,}", "Anthropic key 形状"),
    (r"xox[baprs]-[0-9A-Za-z-]{10,}", "Slack token 形状"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "私钥块"),
    (r"[A-Za-z]:\\Users\\[^\s\"']+", "本机绝对个人路径"),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=DEFAULT)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    base = os.path.abspath(args.dir)
    checks = []

    def add(label, ok, detail="", warn=False):
        checks.append({"label": label, "ok": bool(ok), "detail": detail, "warn": warn})

    def path(rel):
        return os.path.join(base, rel)

    def text(rel):
        with open(path(rel), encoding="utf-8") as fh:
            return fh.read()

    # 1 清单
    exists = os.path.isfile(path("package.json"))
    add("package.json 存在", exists)
    pkg = {}
    if exists:
        try:
            pkg = json.load(open(path("package.json"), encoding="utf-8"))
            add("package.json 可解析", True)
        except Exception as exc:
            add("package.json 可解析", False, str(exc))

    add("name 与 version 齐全", bool(pkg.get("name")) and bool(pkg.get("version")),
        f"{pkg.get('name', '—')}@{pkg.get('version', '—')}")
    add("声明 MIT 许可", pkg.get("license") == "MIT", str(pkg.get("license")))

    # 2 bundle 与 client
    dsh = pkg.get("dsh", {}) if isinstance(pkg.get("dsh"), dict) else {}
    patch = (dsh.get("bundle") or {}).get("patch")
    add("声明 dsh.bundle.patch", bool(patch), str(patch))
    if patch:
        add("patch 文件存在", os.path.isfile(path(patch.lstrip("./"))), patch)
    client = dsh.get("client") or {}
    add("dsh.client.platform = web", client.get("platform") == "web", str(client.get("platform")))
    add("声明 client.inject", bool(client.get("inject")), f"{len(client.get('inject', []))} 项")

    # 3 入口
    exports = pkg.get("exports") or {}
    for key, rel in ((".", "lib/index.js"), ("./client", "lib/client.js")):
        add(f"exports {key} 指向存在的文件",
            key in exports and os.path.isfile(path(rel)), rel)
    try:
        host = text("lib/index.js")
        add("宿主半导出 name 与 apply",
            re.search(r"export\s+(?:const|function)\s+name\b", host) is not None
            and re.search(r"export\s+function\s+apply\b", host) is not None)
    except Exception as exc:
        add("宿主半导出 name 与 apply", False, str(exc))
    try:
        cli = text("lib/client.js")
        add("浏览器半导出 apply", re.search(r"export\s+function\s+apply\b", cli) is not None)
    except Exception as exc:
        add("浏览器半导出 apply", False, str(exc))

    # 4 patch 行
    try:
        y = text("cordis.patch.yml")
        add("patch 含 insert 行", "- insert:" in y)
        add("patch 的 name 与 package.json 一致",
            bool(pkg.get("name")) and f"name: '{pkg['name']}'" in y)
    except Exception as exc:
        add("patch 可读取", False, str(exc))

    # 5 随包资源
    for rel in ("wizard/wizard.html", "wizard/wizard.js", "wizard/data.js",
                "wizard/vib.js", "locale/en.json", "locale/zh.json",
                "assets/icon.svg", "README.md", "COMPATIBILITY.md", "LICENSE"):
        add(f"随包文件 {rel}", os.path.isfile(path(rel)))
    for rel in ("locale/en.json", "locale/zh.json"):
        if os.path.isfile(path(rel)):
            try:
                json.load(open(path(rel), encoding="utf-8"))
                add(f"{rel} 可解析", True)
            except Exception as exc:
                add(f"{rel} 可解析", False, str(exc))
    try:
        add("README 有 dsh plugin 安装命令", "dsh plugin" in text("README.md"))
    except Exception as exc:
        add("README 有 dsh plugin 安装命令", False, str(exc))

    # 6 敏感串与体积
    hits = []
    total = 0
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in {"node_modules", "__pycache__"}]
        for name in files:
            p = os.path.join(root, name)
            total += os.path.getsize(p)
            try:
                body = open(p, encoding="utf-8").read()
            except Exception:
                continue
            for pattern, label in SECRET_PATTERNS:
                if re.search(pattern, body):
                    hits.append(f"{os.path.relpath(p, base)}: {label}")
    add("无凭据/本机绝对路径", not hits, "；".join(hits[:4]) if hits else "")
    add("体积 < 2 MB", total < 2 * 1024 * 1024, f"{total / 1024:.0f} KB")

    failed = [c for c in checks if not c["ok"]]
    if args.json:
        print(json.dumps({"ok": not failed, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        for c in checks:
            mark = "PASS" if c["ok"] else "FAIL"
            print(f"{mark}  {c['label']}" + (f"　· {c['detail']}" if c["detail"] else ""))
        print(f"\n{len(checks) - len(failed)}/{len(checks)} 通过")
        print("可以发布" if not failed else f"有 {len(failed)} 项未通过，禁止发布")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
