#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnose bearing condition from a CSV vibration record.

The loader accepts one amplitude column, or several. Multi-column input is read
as multi-channel, with two exceptions handled for you:

- a header row is used for channel names when present
- a first column that increases monotonically with a constant step is treated
  as a time axis, not as a channel

    python scripts/diagnose.py --csv record.csv --fs 12000 --rpm 1797
    python scripts/diagnose.py --csv two_channels.csv --fs 12000 --rpm 1797
    python scripts/diagnose.py --csv record.csv --fs 12000 --rpm 1797 --band auto
    python scripts/diagnose.py --csv record.csv --fs 12000 --rpm 1797 --med --json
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

from vibzero import bearing, diagnosis, multichannel  # noqa: E402


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def _split_fields(line: str):
    return [p.strip() for p in line.replace(";", ",").replace("\t", ",").split(",") if p.strip()]


def _is_time_axis(values) -> bool:
    """A monotonically increasing column with a near-constant step looks like time."""
    if len(values) < 8:
        return False
    diffs = [values[i + 1] - values[i] for i in range(min(len(values) - 1, 32))]
    if not diffs or any(d <= 0 for d in diffs):
        return False
    mean = sum(diffs) / len(diffs)
    if mean == 0:
        return False
    return all(abs(d - mean) <= 0.02 * abs(mean) for d in diffs)


TIME_HINT_WORDS = ("time", "timestamp", "sec", "second", "ms", "t_", "时间", "时刻")


def _name_says_time(name: str) -> bool:
    low = (name or "").strip().lower()
    return any(h in low for h in TIME_HINT_WORDS)


def load_csv_channels(path: str, time_col: int | None = None):
    """Read a CSV into ({channel_name: samples}, notes).

    Dropping a column is a destructive decision, so it is never taken on the
    shape of the data alone. A monotonic column with a constant step is treated
    as a time axis only when it is unnamed or its header says so; an explicitly
    named channel such as `displacement` is kept as a channel even if it ramps.
    Pass `time_col` to decide yourself.
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(f"CSV not found: {path}")

    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        raw_lines = [ln.strip() for ln in fh if ln.strip() and not ln.strip().startswith("#")]
    if not raw_lines:
        raise ValueError("CSV 为空")

    header = _split_fields(raw_lines[0])
    names = None
    try:
        [float(p) for p in header]
        body = raw_lines
    except ValueError:
        names = header
        body = raw_lines[1:]

    rows = []
    for line in body:
        fields = _split_fields(line)
        try:
            rows.append([float(p) for p in fields])
        except ValueError:
            continue
    if not rows:
        raise ValueError("没有解析到数值样本；CSV 应至少包含一列幅值")

    width = len(rows[0])
    if any(len(r) != width for r in rows):
        raise ValueError("列数不一致，无法判断通道对齐关系")

    columns = [[r[c] for r in rows] for c in range(width)]
    notes = []

    drop = None
    if time_col is not None:
        if not 0 <= time_col < width:
            raise ValueError(f"--time-col {time_col} 越界，文件只有 {width} 列")
        drop = time_col
        notes.append(f"按 --time-col 丢弃第 {time_col} 列")
    elif width > 1 and _is_time_axis(columns[0]):
        first_name = names[0] if names else ""
        if not names or _name_says_time(first_name):
            drop = 0
            notes.append("第 0 列单调等步长，按时间轴处理（如判断错误，用 --time-col 指定）")
        else:
            notes.append(
                f"第 0 列（{first_name}）看起来像时间轴，但列名不像，已保留为通道；"
                "若它确实是时间，请加 --time-col 0"
            )

    kept = [(i, c) for i, c in enumerate(columns) if i != drop]
    if names and len(names) == width:
        kept_names = [names[i] for i, _ in kept]
    else:
        kept_names = [f"ch{i}" for i, _ in kept]

    channels = {name: values for name, (_, values) in zip(kept_names, kept)}
    if len(channels) > 1:
        notes.append(f"识别为 {len(channels)} 个通道，将输出多通道报告")
    return channels, notes


def parse_band(text: str):
    if text in (None, "", "none", "off"):
        return None
    if text == "auto":
        return "auto"
    parts = text.replace(":", ",").split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("频带格式应为 fc,bw 或 auto")
    try:
        return (float(parts[0]), float(parts[1]))
    except ValueError:
        raise argparse.ArgumentTypeError("频带的两端必须是数字")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="从 CSV 振动数据诊断轴承状态")
    p.add_argument("--csv", required=True, help="CSV 文件路径（单列或多列）")
    p.add_argument("--fs", type=float, required=True, help="采样率 Hz")
    p.add_argument("--rpm", type=float, required=True, help="转速 rpm")
    p.add_argument("--bearing", default="6205", choices=sorted(bearing.KNOWN_BEARINGS))
    p.add_argument("--channel", help="只分析指定通道（多列 CSV 时）")
    p.add_argument(
        "--time-col",
        type=int,
        default=None,
        help="显式指定时间列并丢弃（默认只在无表头或列名像时间时才自动判断）",
    )
    p.add_argument(
        "--band",
        type=parse_band,
        default=None,
        help="解调频带：auto 用峭度图自动选带，或 fc,bw 指定；默认全带",
    )
    p.add_argument("--med", action="store_true", help="先用 MED 解卷积再包络")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    try:
        channels, notes = load_csv_channels(args.csv, time_col=args.time_col)
    except (FileNotFoundError, ValueError) as exc:
        print(f"读取数据失败：{exc}", file=sys.stderr)
        return 2

    for note in notes:
        print(f"提示：{note}", file=sys.stderr)

    if args.channel:
        if args.channel not in channels:
            print(
                f"通道不存在：{args.channel}（可用：{', '.join(channels)}）", file=sys.stderr
            )
            return 2
        channels = {args.channel: channels[args.channel]}

    geom = bearing.KNOWN_BEARINGS[args.bearing]

    try:
        if len(channels) == 1:
            name, values = next(iter(channels.items()))
            report = diagnosis.diagnose(
                values, args.fs, args.rpm, geom, band=args.band, deconvolve=args.med
            )
            report["channel"] = name
            text = diagnosis.render_report(report)
        else:
            report = multichannel.diagnose_channels(
                channels, args.fs, args.rpm, geom, band=args.band, deconvolve=args.med
            )
            text = multichannel.render_multichannel(report)
    except ValueError as exc:
        print(f"诊断失败：{exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(text)

    return 0


if __name__ == "__main__":
    sys.exit(main())
