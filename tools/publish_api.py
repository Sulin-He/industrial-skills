#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub API 发布通道（git push 被网络阻断时的替代路径）。

凭据从 git credential helper 读取，只在内存里用，绝不写进仓库、绝不打印。
发布前会先校验 API 身份与 git 提交者一致，确保「以仓库主人的身份发布」。

    python tools/publish_api.py verify     # 校验身份
    python tools/publish_api.py main       # 把工作树快照推到 main
    python tools/publish_api.py plugin     # 建独立插件仓库并上架 topic
    python tools/publish_api.py status     # 查远端状态
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "Sulin-He/industrial-skills"
PLUGIN_REPO = "Sulin-He/dsh-industrial-skills"
API = "https://api.github.com"


def git(*args, binary=False):
    p = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True)
    if p.returncode:
        raise RuntimeError("git " + " ".join(args) + ": " + p.stderr.decode("utf-8", "replace")[:200])
    return p.stdout if binary else p.stdout.decode("utf-8", "replace").strip()


def token():
    p = subprocess.run(["git", "credential", "fill"], cwd=ROOT,
                       input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True)
    kv = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
    return kv.get("password", "")


def opener():
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"https": proxy, "http": proxy} if proxy else {})
    )


def api(method, path, payload=None, tok="", extra=None):
    url = API + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "User-Agent": "industrial-skills-release",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    if extra:
        headers.update(extra)
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    for attempt in range(3):
        try:
            with opener().open(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (409, 422, 502, 503) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"{method} {path} → HTTP {exc.code}: {body}") from exc
    raise RuntimeError("重试耗尽")


def identity(tok):
    me = api("GET", "/user", tok=tok)
    login = me.get("login", "")
    local = git("config", "user.name")
    print(f"API 身份: {login} | git 提交者: {local} | id: {me.get('id')}")
    if login != local:
        raise RuntimeError("身份不一致，拒绝发布")
    return login


def blob(tok, repo, content: bytes):
    return api("POST", f"/repos/{repo}/git/blobs", {
        "content": base64.b64encode(content).decode("ascii"),
        "encoding": "base64",
    }, tok)["sha"]


def build_tree(tok, repo, files, base_tree=None):
    entries = []
    for rel, mode, content in files:
        entry = {"path": rel, "mode": mode, "type": "blob"}
        if content is None:
            entry["sha"] = None
        else:
            entry["sha"] = blob(tok, repo, content)
        entries.append(entry)
    payload = {"tree": entries}
    if base_tree:
        payload["base_tree"] = base_tree
    return api("POST", f"/repos/{repo}/git/trees", payload, tok)["sha"]


def read_committed(rel):
    # 读 git 对象而不是工作树：工作树是 CRLF，仓库里是 LF。
    # 用工作树会让发布出去的内容与本地提交不一致。
    return git("show", "HEAD:" + rel, binary=True)


def mode_of(rel):
    out = git("ls-files", "-s", "--", rel)
    if not out:
        return "100644"
    return out.split()[0]


def publish_main(tok):
    identity(tok)
    ref = api("GET", f"/repos/{REPO}/git/ref/heads/main", tok=tok)
    remote_sha = ref["object"]["sha"]
    remote_tree = api("GET", f"/repos/{REPO}/git/commits/{remote_sha}", tok=tok)["tree"]["sha"]
    print(f"远端 main: {remote_sha[:8]} | tree: {remote_tree[:8]}")

    # API 创建的 commit 不在本地对象库里，不能直接拿它做 diff 基准。
    # 沿父提交链往回走，找到本地存在的那个共同祖先。
    ancestor = remote_sha
    for _ in range(30):
        try:
            git("cat-file", "-e", ancestor + "^{commit}")
            break
        except RuntimeError:
            parents = api("GET", f"/repos/{REPO}/git/commits/{ancestor}", tok=tok).get("parents", [])
            if not parents:
                raise RuntimeError("找不到本地已有的共同祖先")
            ancestor = parents[0]["sha"]
    print("本地共同祖先:", ancestor[:8])

    # 以这个祖先为基准取全部变更；base_tree 用当前远端 tree，重复条目是幂等的。
    diff = git("diff", "--raw", "-z", ancestor, "HEAD")
    parts = diff.split("\0")
    files, seen = [], set()
    i = 0
    while i < len(parts):
        line = parts[i]
        if not line.startswith(":"):
            i += 1
            continue
        meta, path = line.split("\t", 1) if "\t" in line else (line, "")
        # --raw -z 里路径在下一个字段
        if not path and i + 1 < len(parts):
            path = parts[i + 1]
        if not path or path in seen:
            i += 2
            continue
        seen.add(path)
        status = meta.split()[-1]
        if status == "D":
            files.append((path, "100644", None))
        elif os.path.isfile(os.path.join(ROOT, path)):
            files.append((path, mode_of(path), read_committed(path)))
        i += 2
    print(f"变更文件 {len(files)} 个（新增/修改/删除）")
    if not files:
        print("没有变更，跳过")
        return

    tree_sha = build_tree(tok, REPO, files, base_tree=remote_tree)
    print("新 tree:", tree_sha[:8])

    name = git("config", "user.name")
    email = git("config", "user.email")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S") + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
    who = {"name": name, "email": email, "date": stamp}
    commit = api("POST", f"/repos/{REPO}/git/commits", {
        "message": "release: v1.2 + MCP + 交互工具台 + DSH 原生插件\n\n"
                   "知识库 60 条、CWRU 60 例、规则插件、MCP 服务器、"
                   "四步向导与 DeepSeek Harness 设置页插件；含六张实测截图与发布方案。",
        "tree": tree_sha,
        "parents": [remote_sha],
        "author": who,
        "committer": who,
    }, tok)
    print("新 commit:", commit["sha"][:8])

    api("PATCH", f"/repos/{REPO}/git/refs/heads/main", {"sha": commit["sha"], "force": False}, tok)
    check = api("GET", f"/repos/{REPO}/git/ref/heads/main", tok=tok)
    print("远端 main 已更新:", check["object"]["sha"][:8])
    if check["object"]["sha"] != commit["sha"]:
        raise RuntimeError("ref 更新校验失败")


def publish_plugin(tok):
    identity(tok)
    try:
        repo = api("GET", f"/repos/{PLUGIN_REPO}", tok=tok)
        print("插件仓库已存在:", repo["html_url"])
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
        repo = api("POST", "/user/repos", {
            "name": PLUGIN_REPO.split("/")[1],
            "description": "四步向导式工业工具台 · DeepSeek Harness 原生插件（制图诊断 / 振动诊断 / Skill 审计）",
            "private": False,
            "has_issues": True,
            "license_template": "mit",
        }, tok)
        print("插件仓库已创建:", repo["html_url"])

    plugin_dir = os.path.join(ROOT, "dsh-plugin")
    files = []
    for dirpath, dirnames, filenames in os.walk(plugin_dir):
        dirnames[:] = [d for d in dirnames if d not in {"node_modules", "__pycache__"}]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, plugin_dir).replace("\\", "/")
            files.append((rel, "100644", read_committed("dsh-plugin/" + rel)))
    print(f"插件文件 {len(files)} 个，合计 {sum(len(c) for _, _, c in files) / 1024:.0f} KB")
    tree_sha = build_tree(tok, PLUGIN_REPO, files)
    name = git("config", "user.name")
    email = git("config", "user.email")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S") + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
    who = {"name": name, "email": email, "date": stamp}
    # license_template 会让 GitHub 自动带一个 LICENSE 初始提交；
    # 有父提交时必须把新提交接在后面，否则 ref 更新会被判非快进。
    parents = []
    try:
        parents = [api("GET", f"/repos/{PLUGIN_REPO}/git/ref/heads/main", tok=tok)["object"]["sha"]]
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
    commit = api("POST", f"/repos/{PLUGIN_REPO}/git/commits", {
        "message": "feat: 工业工具台 DSH 原生插件（四步向导）",
        "tree": tree_sha, "parents": parents, "author": who, "committer": who,
    }, tok)
    if parents:
        api("PATCH", f"/repos/{PLUGIN_REPO}/git/refs/heads/main",
            {"sha": commit["sha"], "force": False}, tok)
        print("已更新 main:", parents[0][:8], "→", commit["sha"][:8])
    else:
        api("POST", f"/repos/{PLUGIN_REPO}/git/refs",
            {"ref": "refs/heads/main", "sha": commit["sha"]}, tok)
        print("已创建 main:", commit["sha"][:8])

    api("PUT", f"/repos/{PLUGIN_REPO}/topics", {
        "names": ["dsh-plugin", "deepseek-harness", "agent-skills", "mechanical-engineering", "vibration-analysis"]
    }, tok, extra={"Accept": "application/vnd.github+json"})
    topics = api("GET", f"/repos/{PLUGIN_REPO}/topics", tok=tok)
    print("topic:", topics.get("names"))
    print("仓库地址:", f"https://github.com/{PLUGIN_REPO}")


def status(tok):
    identity(tok)
    for r in (REPO, PLUGIN_REPO):
        try:
            d = api("GET", f"/repos/{r}", tok=tok)
            print(f"{r}: {d['html_url']} | 私有={d['private']} | 星={d['stargazers_count']}")
            t = api("GET", f"/repos/{r}/topics", tok=tok)
            print("   topic:", t.get("names"))
        except RuntimeError as exc:
            print(f"{r}: {str(exc)[:120]}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["verify", "main", "plugin", "status"])
    args = ap.parse_args(argv)
    tok = token()
    if not tok:
        print("没取到 git 凭据，无法以你的身份发布")
        return 2
    try:
        {"verify": lambda: identity(tok),
         "main": lambda: publish_main(tok),
         "plugin": lambda: publish_plugin(tok),
         "status": lambda: status(tok)}[args.action]()
    except Exception as exc:
        print("失败:", type(exc).__name__, str(exc)[:400])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
