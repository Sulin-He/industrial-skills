#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成发布数据看板 docs/stats.html。

数据来自 GitHub API（凭据从 git credential helper 取，只在内存里用）。
双击 docs/stats.html 看快照；想刷新就双击桌面上的「项目数据」图标，
或运行：python tools/release_stats.py --open

    python tools/release_stats.py
    python tools/release_stats.py --open     # 生成后自动用浏览器打开
    python tools/release_stats.py --json     # 只打印数据
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import time
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "stats.html")
sys.path.insert(0, os.path.join(ROOT, "tools"))

from publish_api import REPO, PLUGIN_REPO, api, token  # noqa: E402


def gather():
    tok = token()
    if not tok:
        raise RuntimeError("没取到 GitHub 凭据，无法读取流量数据")
    data = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "repos": []}
    for repo, label in ((REPO, "主仓库"), (PLUGIN_REPO, "插件仓库")):
        item = {"repo": repo, "label": label}
        try:
            d = api("GET", f"/repos/{repo}", tok=tok)
            item.update({
                "url": d["html_url"],
                "star": d["stargazers_count"],
                "fork": d["forks_count"],
                "watch": d["subscribers_count"],
                "created": d["created_at"][:10],
                "pushed": d["pushed_at"][:19].replace("T", " "),
                "description": d.get("description") or "",
            })
            topics = api("GET", f"/repos/{repo}/topics", tok=tok)
            item["topics"] = topics.get("names", [])
            for ep, key in (("traffic/clones", "clones"), ("traffic/views", "views")):
                try:
                    t = api("GET", f"/repos/{repo}/{ep}", tok=tok)
                    item[key] = {"count": t.get("count", 0), "uniques": t.get("uniques", 0),
                                 "daily": [(x["timestamp"][:10], x["count"], x["uniques"])
                                           for x in t.get(key, [])]}
                except Exception as exc:
                    item[key] = {"error": str(exc)[:80]}
        except Exception as exc:
            item["error"] = str(exc)[:120]
        data["repos"].append(item)
    return data


def render(data):
    def esc(s):
        return html.escape(str(s))

    def num(v):
        return esc(v) if isinstance(v, int) else "—"

    cards = []
    for r in data["repos"]:
        if r.get("error"):
            cards.append(f'<div class="card"><h2>{esc(r["label"])}</h2><p class="bad">读取失败：{esc(r["error"])}</p></div>')
            continue
        cl, vw = r.get("clones", {}), r.get("views", {})
        daily = cl.get("daily", [])
        nonzero = [d for d in daily if d[1] or d[2]]
        rows = "".join(
            f"<tr><td>{esc(d)}</td><td>{c}</td><td>{u}</td></tr>" for d, c, u in nonzero
        ) or "<tr><td colspan='3' class='muted'>14 天内没有克隆记录</td></tr>"
        topics = "".join(f'<span class="chip">{esc(t)}</span>' for t in r.get("topics", []))
        cards.append(f"""
<div class="card">
  <h2>{esc(r['label'])} · <a href="{esc(r['url'])}" target="_blank">{esc(r['repo'])}</a></h2>
  <p class="muted">{esc(r['description'])}</p>
  <div class="grid">
    <div class="metric"><b>{num(r['star'])}</b><span>Star（收藏）</span></div>
    <div class="metric"><b>{num(r['fork'])}</b><span>Fork</span></div>
    <div class="metric"><b>{num(r['watch'])}</b><span>Watch（关注）</span></div>
    <div class="metric"><b>{num(cl.get('count'))}</b><span>14 天克隆</span></div>
    <div class="metric"><b>{num(cl.get('uniques'))}</b><span>独立克隆来源</span></div>
    <div class="metric"><b>{num(vw.get('count'))}</b><span>14 天页面浏览</span></div>
  </div>
  <p class="muted">创建 {esc(r['created'])} · 最后推送 {esc(r['pushed'])}</p>
  <p>{topics}</p>
  <h3>有克隆的日期</h3>
  <table><tr><th>日期</th><th>次数</th><th>独立来源</th></tr>{rows}</table>
</div>""")

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>发布数据 · industrial-skills</title>
<style>
 :root{{--bg:#f6f7f9;--card:#fff;--ink:#1a1d21;--muted:#5c6570;--line:#e2e6eb;--accent:#2563eb;--warn:#b45309}}
 *{{box-sizing:border-box}}
 body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.7 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif}}
 header{{background:var(--card);border-bottom:1px solid var(--line);padding:22px 26px}}
 .wrap{{max-width:920px;margin:0 auto}} h1{{font-size:21px;margin:0 0 4px}}
 .sub{{color:var(--muted);font-size:13px;margin:0}}
 main{{max-width:920px;margin:0 auto;padding:22px 26px 60px}}
 .card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px}}
 h2{{font-size:16px;margin:0 0 6px}} h3{{font-size:14px;margin:16px 0 6px}}
 a{{color:var(--accent);text-decoration:none}} a:hover{{text-decoration:underline}}
 .muted{{color:var(--muted);font-size:13px}} .bad{{color:#b91c1c}}
 .grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0}}
 @media(max-width:700px){{.grid{{grid-template-columns:repeat(2,1fr)}}}}
 .metric{{background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:12px}}
 .metric b{{display:block;font-size:24px;line-height:1.2}}
 .metric span{{font-size:12.5px;color:var(--muted)}}
 .chip{{display:inline-block;background:#eef2f7;border-radius:5px;padding:1px 8px;font-size:12px;color:var(--muted);margin:2px 4px 2px 0}}
 table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}}
 th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}}
 th{{color:var(--muted);font-size:12px}}
 .note{{background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:12px 14px;font-size:13.5px;color:#78350f}}
</style></head><body>
<header><div class="wrap"><h1>发布数据看板</h1>
<p class="sub">数据来自 GitHub API · 生成于 {esc(data['generated'])} · 双击桌面「项目数据」图标可刷新</p>
</div></header><main>
<div class="card"><h2>怎么读这些数字</h2>
<ul class="muted">
<li><b>Star / Fork / Watch</b> 是别人主动收藏、复刻、关注的动作，市场卡片上显示的也是这些。</li>
<li><b>14 天克隆</b> 是有人把仓库下载到本地的次数，独立来源是去重后的数量。这是「别人下载」最接近的指标。</li>
<li>DeepSeek Harness 插件市场是<b>目录站</b>：不托管源码、不记录下载，安装时从 GitHub 取。所以站内看不到下载数，要看这里。</li>
<li>GitHub 流量数据可能有数小时到一天延迟，且只保留 14 天；刚发布就查到 0 属正常。</li>
<li>如果克隆只出现在仓库创建当天、发布之后全是 0，那多半是早期自己 clone 的记录，不能当成别人用了我们的成果。</li>
<li>市场收录要等社区抓取的下一轮刷新，状态先是 unconfirmed，人工核实后才变 verified。</li>
</ul>
</div>
{''.join(cards)}
<div class="card"><h2>手动核对是否已被市场收录</h2>
<p class="muted">在下面站点里搜 <b>dsh-industrial-skills</b> 或 <b>Sulin-He</b>。收录由对方刷新周期决定，我们这边查不到实时状态。</p>
<p><a href="https://deepseek1024.com" target="_blank">1024 Store</a> ·
<a href="https://dshhub.org" target="_blank">DSH Hub</a> ·
<a href="https://dsh-plugin.org" target="_blank">DSH Plugin Hub</a> ·
<a href="https://github.com/Sulin-He/dsh-industrial-skills/stargazers" target="_blank">谁点了 Star</a> ·
<a href="https://github.com/Sulin-He/industrial-skills/graphs/traffic" target="_blank">GitHub 流量页</a></p>
<div class="note">页面是静态快照，不会自动更新。想看最新数字就重新生成一次。</div>
</div>
</main></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    data = gather()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(data))
    print("已生成", OUT)
    for r in data["repos"]:
        if not r.get("error"):
            print(f"  {r['label']}: star={r['star']} fork={r['fork']} watch={r['watch']} "
                  f"克隆={r['clones'].get('count')} 浏览={r['views'].get('count')}")
    if args.open:
        webbrowser.open("file:///" + OUT.replace("\\", "/"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
