#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate the diagnosis against the bundled CWRU fixtures.

This is the honest counterpart to `demo.py`. The demo runs on signals generated
by the same model the detector assumes, so it proves the wiring is connected.
These records come from a real test rig.

Each record ships four non-overlapping slices. The report is a distribution, not
a single number: the first version printed one verdict per record, and a review
showed that a weak fault's verdict changes with the window. A point estimate
from one window is not an accuracy.

    python scripts/validate_cwru.py
    python scripts/validate_cwru.py --band auto
    python scripts/validate_cwru.py --med --band auto
    python scripts/validate_cwru.py --csv
"""

from __future__ import annotations

import argparse
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vibzero import bearing, cwru, diagnosis  # noqa: E402

FS = 12000
GEOM = bearing.KNOWN_BEARINGS["6205"]


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def run(band=None, deconvolve=False):
    """Run every slice of every record. Returns one row per slice."""
    rows = []
    for samples, meta in cwru.cases():
        report = diagnosis.diagnose(
            samples, FS, meta["rpm"], GEOM, band=band, deconvolve=deconvolve
        )
        rows.append(
            {
                "id": meta["id"],
                "slice": meta["slice_index"],
                "offset": meta["offset"],
                "truth": meta["fault"],
                "verdict": report["code"],
                "confidence": report["confidence"],
                "score": report["best_score"],
                "hit": report["code"] == meta["fault"],
            }
        )
    return rows


def summarize(rows):
    """Aggregate to (total, correct, per_record, per_class)."""
    total = len(rows)
    correct = sum(1 for r in rows if r["hit"])

    per_record = collections.OrderedDict()
    per_class = collections.OrderedDict()
    for r in rows:
        rec = per_record.setdefault(
            r["id"], {"truth": r["truth"], "n": 0, "ok": 0, "dist": collections.Counter()}
        )
        rec["n"] += 1
        rec["ok"] += 1 if r["hit"] else 0
        rec["dist"][r["verdict"]] += 1

        cls = per_class.setdefault(r["truth"], {"n": 0, "ok": 0})
        cls["n"] += 1
        cls["ok"] += 1 if r["hit"] else 0
    return total, correct, per_record, per_class


def main(argv=None) -> int:
    _force_utf8_stdout()
    p = argparse.ArgumentParser(description="用 CWRU 实测数据检验诊断方法")
    p.add_argument("--band", default="none", help="none | auto | fc,bw")
    p.add_argument("--med", action="store_true", help="先做 MED 解卷积")
    p.add_argument("--csv", action="store_true", help="以 CSV 输出，便于汇总")
    args = p.parse_args(argv)

    band = None
    if args.band == "auto":
        band = "auto"
    elif args.band not in ("none", ""):
        fc, bw = args.band.split(",")
        band = (float(fc), float(bw))

    if not cwru.available():
        print("找不到 CWRU 固定样本，先运行 scripts/export_cwru.py", file=sys.stderr)
        return 2

    rows = run(band=band, deconvolve=args.med)

    if args.csv:
        print("id,slice,offset,truth,verdict,confidence,score,hit")
        for r in rows:
            print(
                f"{r['id']},{r['slice']},{r['offset']},{r['truth']},{r['verdict']},"
                f"{r['confidence']},{r['score']},{int(r['hit'])}"
            )
        return 0

    total, correct, per_record, per_class = summarize(rows)
    per_record_slices = max((rec["n"] for rec in per_record.values()), default=1)

    print("=" * 78)
    print(f"CWRU 实测验证    预处理：band={args.band}  med={args.med}")
    print(f"每条记录 {per_record_slices} 个切片，共 {total} 例")
    print("=" * 78)
    print(f"{'记录':<14}{'真值':<9}{'命中':<8}{'判定分布'}")
    for rid, rec in per_record.items():
        dist = "  ".join(f"{k}:{c}" for k, c in rec["dist"].most_common())
        print(f"{rid:<14}{rec['truth']:<9}{rec['ok']}/{rec['n']:<5} {dist}")

    print("-" * 78)
    print(f"切片级命中：{correct}/{total} = {correct / total * 100:.1f}%")
    for name, cls in per_class.items():
        print(f"    {name:<8} {cls['ok']}/{cls['n']}")
    print()
    print("说明：7 条记录来自 7 个工况，28 个切片不是 28 台设备。")
    print("     分布比单点准确率有用：它区分「稳定检出」「稳定漏检」「在阈值附近摆动」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
