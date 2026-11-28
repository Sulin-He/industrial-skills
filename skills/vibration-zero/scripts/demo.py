#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a synthetic fault signal and diagnose it.

This is the shortest path to seeing the whole pipeline run, with no dataset
download required.

    python scripts/demo.py
    python scripts/demo.py --fault inner --snr 5
    python scripts/demo.py --all
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vibzero import bearing, diagnosis, synth  # noqa: E402


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def run_one(fault: str, fs: float, duration: float, rpm: float, snr: float, quiet: bool) -> bool:
    data = synth.synthesize(
        fault=fault, fs=fs, duration=duration, rpm=rpm, snr_db=snr
    )
    report = diagnosis.diagnose(data["signal"], data["fs"], data["rpm"], bearing.CWRU_6205_2RS)

    if not quiet:
        print(diagnosis.render_report(report))
        print()

    ok = report["code"] == data["truth"]
    status = "PASS" if ok else "FAIL"
    print(
        f"[{status}] 注入={data['truth']:<6} 诊断={report['code']:<9} "
        f"置信度={report['confidence']:<6} 得分={report['best_score']:.2f} SNR={snr}dB"
    )
    return ok


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="vibzero 演示：合成故障信号并诊断")
    p.add_argument("--fault", default="outer", choices=list(synth.FAULTS))
    p.add_argument("--all", action="store_true", help="依次跑全部四类")
    p.add_argument("--fs", type=float, default=12000.0)
    p.add_argument("--duration", type=float, default=1.0)
    p.add_argument("--rpm", type=float, default=1797.0)
    p.add_argument("--snr", type=float, default=10.0, help="信噪比 dB")
    p.add_argument("--quiet", "-q", action="store_true", help="只输出结论行")
    p.add_argument("--band", default="none", help="none | auto | fc,bw")
    p.add_argument("--real", action="store_true", help="改用 CWRU 实测样本验证")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    if args.real:
        from vibzero import cwru
        import validate_cwru  # 同目录脚本

        argv2 = ["--band", args.band]
        return validate_cwru.main(argv2)

    targets = list(synth.FAULTS) if args.all else [args.fault]
    results = []

    if not args.quiet and len(targets) == 1:
        results.append(run_one(targets[0], args.fs, args.duration, args.rpm, args.snr, False))
    else:
        for fault in targets:
            results.append(run_one(fault, args.fs, args.duration, args.rpm, args.snr, True))
        passed = sum(1 for r in results if r)
        print(f"\n合计 {passed}/{len(results)} 通过")

    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
