#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export small CWRU fixtures from the original .mat archives.

Developer tool, not part of the shipped analysis path. It exists so the
validation numbers in the README can be reproduced: anyone can point this at a
directory of CWRU .mat files and regenerate references/cwru/ byte for byte.

    python scripts/export_cwru.py --mat-dir E:/tmp/cwru

The fixture format is deliberately dumb: one float per line, 8 decimal places,
8192 samples per record. Dumb is what makes it reviewable in a diff.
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

from vibzero import matfile  # noqa: E402

# File numbers verified against the CWRU 12k drive-end table on 2026-11-28.
# 97 is from the normal baseline page; 98 is the same baseline, but its file has
# no RPM variable, so the dataset's 0 hp convention (1797 rpm) is used and the
# manifest says so.
RECORDS = [
    ("97", "normal", None, "Normal_0"),
    ("98", "normal", None, "Normal_1"),
    ("105", "inner", 0.007, "IR007_0"),
    ("106", "inner", 0.007, "IR007_1"),
    ("108", "inner", 0.007, "IR007_3"),
    ("169", "inner", 0.014, "IR014_0"),
    ("118", "ball", 0.007, "B007_0"),
    ("119", "ball", 0.007, "B007_1"),
    ("185", "ball", 0.014, "B014_0"),
    ("186", "ball", 0.014, "B014_1"),
    ("130", "outer", 0.007, "OR007@6_0"),
    ("131", "outer", 0.007, "OR007@6_1"),
    ("144", "outer", 0.007, "OR007@3_0"),
    ("197", "outer", 0.014, "OR014@6_0"),
    ("198", "outer", 0.014, "OR014@6_1"),
]

DEFAULT_RPM = 1797

SOURCE = "https://engineering.case.edu/bearingdatacenter/12k-drive-end-bearing-fault-data"
FS = 12000
SAMPLES = 4096
# Four non-overlapping slices per record. The first version shipped one 8192-point
# slice, which made it impossible to tell a real detection rate from a lucky
# window; the review found that 197_outer's verdict changes with the offset.
# Four slices cost the same bytes and answer the question the single slice could not.
OFFSETS = (20000, 30000, 40000, 50000)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="导出 CWRU 小样本固定数据")
    p.add_argument("--mat-dir", required=True, help="包含 *.mat 的目录")
    p.add_argument("--out", default=os.path.join(ROOT, "references", "cwru"))
    p.add_argument("--samples", type=int, default=SAMPLES)
    args = p.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    # Clear old fixtures so a re-export cannot leave stale files behind.
    for name in os.listdir(args.out):
        if name.endswith(".txt"):
            os.remove(os.path.join(args.out, name))

    manifest = {
        "source": SOURCE,
        "dataset": "CWRU 12k drive end, 0 hp unless noted",
        "sampling_rate_hz": FS,
        "samples_per_slice": args.samples,
        "offsets": list(OFFSETS),
        "note": (
            "Each fixture is a contiguous slice of the drive-end accelerometer "
            "record, not the whole file. Amplitude units are g, as distributed. "
            "Four slices per record exist so detection rate can be reported as a "
            "distribution instead of a single draw."
        ),
        "records": [],
    }

    for file_id, fault, size, label in RECORDS:
        path = os.path.join(args.mat_dir, f"{file_id}.mat")
        if not os.path.isfile(path):
            print(f"跳过 {file_id}：缺少 {path}", file=sys.stderr)
            continue

        data = matfile.loadmat(path)
        var = next((k for k in data if k.endswith("_DE_time")), None)
        if var is None:
            print(f"跳过 {file_id}：没有驱动端通道", file=sys.stderr)
            continue
        signal = data[var]
        if len(signal) < OFFSETS[-1] + args.samples:
            print(f"跳过 {file_id}：记录只有 {len(signal)} 点", file=sys.stderr)
            continue

        # The shaft speed is recorded by the rig, so read it instead of
        # trusting the rounded value on the data centre's page.
        rpm = next(
            (v[0] for k, v in data.items() if "RPM" in k.upper() and isinstance(v, list) and v),
            None,
        )
        rpm_source = "file"
        if rpm is None:
            rpm, rpm_source = DEFAULT_RPM, "assumed"

        slices = []
        for index, offset in enumerate(OFFSETS):
            chunk = signal[offset: offset + args.samples]
            name = f"{file_id}_{fault}_s{index}.txt"
            with open(os.path.join(args.out, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(f"{v:.8f}" for v in chunk))
                fh.write("\n")
            slices.append({"file": name, "offset": offset})

        manifest["records"].append(
            {
                "id": f"{file_id}_{fault}",
                "source_file": f"{file_id}.mat",
                "variable": var,
                "fault": fault,
                "fault_size_in": size,
                "rpm": rpm,
                "rpm_source": rpm_source,
                "cwru_label": label,
                "slices": slices,
            }
        )
        print(f"写出 {file_id}_{fault}  {len(slices)} 个切片 × {args.samples} 点  rpm={rpm}")

    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"清单写入 {os.path.join(args.out, 'manifest.json')}，共 {len(manifest['records'])} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
