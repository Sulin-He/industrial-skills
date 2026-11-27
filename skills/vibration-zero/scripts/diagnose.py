#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnose bearing condition from a CSV vibration record.

Expected CSV: one amplitude column, optionally preceded by a time column.
A header row is detected and skipped. UTF-8 with or without BOM is accepted.

    python scripts/diagnose.py --csv record.csv --fs 12000 --rpm 1797
    python scripts/diagnose.py --csv record.csv --fs 12000 --rpm 1797 --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vibzero import bearing, diagnosis  # noqa: E402


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def load_csv(path: str) -> list[float]:
    """Read a single-channel vibration record.

    Strategy: for each line, try to parse every comma/space separated field as
    a float. If several fields parse, take the LAST one — this handles the
    common "time, amplitude" layout and also the "index, value" layout.
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(f"CSV not found: {path}")

    samples: list[float] = []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for line_no, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.replace(";", ",").replace("\t", ",").split(",")
            values = []
            for part in parts:
                piece = part.strip()
                if not piece:
                    continue
                try:
                    values.append(float(piece))
                except ValueError:
                    values = []
                    break
            if not values:
                # Header or malformed line; skip silently on line 1, warn later.
                if line_no == 1:
                    continue
                continue
            samples.append(values[-1])

    if not samples:
        raise ValueError(
            "no numeric samples parsed; expected one amplitude column in the CSV"
        )
    return samples


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="从 CSV 振动数据诊断轴承状态")
    p.add_argument("--csv", required=True, help="CSV 文件路径")
    p.add_argument("--fs", type=float, required=True, help="采样率 Hz")
    p.add_argument("--rpm", type=float, required=True, help="转速 rpm")
    p.add_argument("--bearing", default="6205", choices=sorted(bearing.KNOWN_BEARINGS))
    p.add_argument("--json", action="store_true", help="输出 JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    try:
        samples = load_csv(args.csv)
    except (FileNotFoundError, ValueError) as exc:
        print(f"读取数据失败：{exc}", file=sys.stderr)
        return 2

    geom = bearing.KNOWN_BEARINGS[args.bearing]

    try:
        report = diagnosis.diagnose(samples, args.fs, args.rpm, geom)
    except ValueError as exc:
        print(f"诊断失败：{exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(diagnosis.render_report(report))

    return 0


if __name__ == "__main__":
    sys.exit(main())
