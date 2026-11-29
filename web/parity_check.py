#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check that the browser implementation agrees with the Python one.

Two implementations of the same diagnosis is a maintenance risk: they drift, and
the one nobody tests drifts first. This script makes the comparison mechanical.

    python web/parity_check.py            # 合成信号
    python web/parity_check.py --cwru     # 仓库里的实测记录

Needs Node.js on PATH. Without it the script says so and exits 0, because it is
an optional development check rather than part of the runtime.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "skills", "vibration-zero"))

NODE_HARNESS = r"""
const fs = require('fs');
global.window = global;
eval(fs.readFileSync(process.env.VIB_JS, 'utf8'));
const sig = JSON.parse(fs.readFileSync(process.env.SIG_JSON, 'utf8'));
const args = JSON.parse(process.env.ARGS);
const r = window.II_VIB.diagnose(sig, args.fs, args.rpm, args.bearing);
process.stdout.write(JSON.stringify({
  code: r.code, score: r.best_score,
  rms: r.features.rms, kurt: r.features.kurtosis,
  ratios: r.evidence[0].details.map(d => d.ratio),
  bpfo: r.characteristic_freqs.BPFO
}));
"""


def close(a, b, rel=0.02, abs_tol=0.05):
    return abs(a - b) <= max(abs_tol, abs(b) * rel)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="比对浏览器端与 Python 端的诊断结果")
    p.add_argument("--cwru", action="store_true", help="用实测记录而不是合成信号")
    args = p.parse_args(argv)

    node = shutil.which("node")
    if not node:
        print("没有找到 node，跳过比对（这只是开发期检查，不影响使用）")
        return 0

    from vibzero import bearing, cwru, diagnosis, synth

    if args.cwru:
        sig, meta = cwru.load("130_outer", 0)
        fs, rpm = 12000, meta["rpm"]
        source = f"CWRU {meta['id']} 切片 {meta['slice_index']}"
    else:
        data = synth.synthesize(fault="outer", fs=12000, duration=0.5, rpm=1797, snr_db=10)
        sig = data["signal"][:4096]
        fs, rpm = 12000, 1797
        source = "合成信号 outer，10 dB，4096 点"

    report = diagnosis.diagnose(sig, fs, rpm, bearing.KNOWN_BEARINGS["6205"])
    py = {
        "code": report["code"],
        "score": report["best_score"],
        "rms": report["features"]["rms"],
        "kurt": report["features"]["kurtosis"],
        "ratios": [d["ratio"] for d in report["evidence"][0]["details"]],
        "bpfo": report["characteristic_freqs"]["BPFO"],
    }

    with tempfile.TemporaryDirectory() as tmp:
        sig_path = os.path.join(tmp, "sig.json")
        with open(sig_path, "w", encoding="utf-8") as fh:
            json.dump(sig, fh)

        env = dict(os.environ)
        env.update(
            {
                "VIB_JS": os.path.join(HERE, "vib.js"),
                "SIG_JSON": sig_path,
                "ARGS": json.dumps({"fs": fs, "rpm": rpm, "bearing": "6205"}),
            }
        )
        proc = subprocess.run(
            [node, "-e", NODE_HARNESS], capture_output=True, text=True, env=env, timeout=120
        )

    if proc.returncode != 0:
        print("node 执行失败：", proc.stderr.strip()[:400])
        return 1

    js = json.loads(proc.stdout)

    print(f"数据：{source}")
    print(f"{'指标':<10}{'Python':>14}{'浏览器':>14}")
    rows = [
        ("判定", py["code"], js["code"]),
        ("得分", py["score"], js["score"]),
        ("RMS", py["rms"], js["rms"]),
        ("峭度", py["kurt"], js["kurt"]),
        ("BPFO", py["bpfo"], js["bpfo"]),
    ]
    for i, r in enumerate(py["ratios"]):
        rows.append((f"{i + 1}X 峰/底噪", r, js["ratios"][i] if i < len(js["ratios"]) else float("nan")))

    ok = True
    for name, a, b in rows:
        if isinstance(a, str):
            same = a == b
        else:
            same = close(b, a)
        ok = ok and same
        def fmt(v):
            return v if isinstance(v, str) else f"{v:.6g}"
        print(f"{name:<10}{fmt(a):>16}{fmt(b):>16}   {'一致' if same else '不一致'}")

    print("\n两端数值一致" if ok else "\n两端不一致，需要检查 vib.js")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
