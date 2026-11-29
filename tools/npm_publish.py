#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布 @sulin-he/dsh-industrial-skills 到 npm（登录后执行）。

前置：本人已完成 npm 登录，令牌在本机 ~/.npmrc。
脚本会先确认登录身份，再跑 29 项体检，全部通过才调用 npm publish。
不读取、不打印、不保存任何令牌。

    python tools/npm_publish.py --check   # 只看状态，不发布
    python tools/npm_publish.py           # 正式发布
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "dsh-plugin")
REGISTRY = "https://registry.npmjs.org"

# Windows 上 Python 的 CreateProcess 不会按 PATHEXT 找 npm，
# 必须解析成 npm.CMD 的绝对路径。
NPM = shutil.which("npm") or shutil.which("npm.cmd")
if not NPM:
    raise RuntimeError("找不到 npm，请确认 Node.js 已安装")


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查，不发布")
    args = ap.parse_args(argv)

    # 1 登录身份
    code, out, err = run([NPM, "whoami", "--registry=" + REGISTRY])
    if code != 0:
        print("尚未登录 npm。先看 docs/npm-login-guide.html 完成登录。")
        print("错误:", (err or out)[:200])
        return 2
    print("npm 身份:", out)

    # 2 包名与版本
    with open(os.path.join(PLUGIN, "package.json"), encoding="utf-8") as fh:
        pkg = json.load(fh)
    print("包:", pkg["name"] + "@" + pkg["version"])

    # 3 体检
    code, out, err = run([sys.executable, os.path.join(ROOT, "tools", "preflight_plugin.py")], cwd=ROOT)
    print(out.splitlines()[-2] if out else "")
    if code != 0:
        print("体检未通过，禁止发布")
        return 3
    print("体检: 29 项通过")

    # 4 是否已存在同名版本
    code, out, err = run([NPM, "view", pkg["name"], "version", "--registry=" + REGISTRY])
    if code == 0 and out == pkg["version"]:
        print(f"版本 {pkg['version']} 已存在，npm 不允许覆盖。请先在 package.json 升版本号。")
        return 4
    if code == 0:
        print("远端已有版本:", out)
    else:
        print("包名尚未占用，可以发布")

    if args.check:
        print("\n检查完成，未发布。去掉 --check 即正式发布。")
        return 0

    # 5 发布
    print("\n开始发布…")
    code, out, err = run(
        [NPM, "publish", "--access", "public", "--registry=" + REGISTRY],
        cwd=PLUGIN,
    )
    print((out or "")[-800:])
    if err:
        print("stderr:", err[-400:])
    if code != 0:
        print("发布失败，退出码", code)
        return 5

    code, out, _ = run([NPM, "view", pkg["name"], "version", "--registry=" + REGISTRY])
    print("远端版本:", out)
    print("安装命令:")
    print(f"  dsh plugin --profile web add {pkg['name']}@{pkg['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
