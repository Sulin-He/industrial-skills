# -*- coding: utf-8 -*-
"""Access to the bundled CWRU fixtures.

Seven records, four 4096-point slices each: 28 independent test cases, about
1 MB. They exist so the validation numbers can be reproduced offline, on a
machine with nothing installed, without a 200 MB download.

Why four slices and not one: the first version shipped a single 8192-point slice
per record. A review showed that 197_outer's verdict changes with the slice
offset, so one slice per record cannot distinguish a detection rate from a lucky
window. Same bytes, four draws instead of one.

Provenance, including the exact CWRU file and the offset of every slice, is in
references/cwru/manifest.json.
"""

from __future__ import annotations

import json
import os

_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references", "cwru"
)


class CwruDataError(RuntimeError):
    """Raised when the bundled fixtures are missing or inconsistent."""


def data_dir() -> str:
    return _DIR


def manifest() -> dict:
    path = os.path.join(_DIR, "manifest.json")
    if not os.path.isfile(path):
        raise CwruDataError(f"找不到数据清单：{path}")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def records():
    """All record descriptors, ordered as in the manifest."""
    return list(manifest().get("records", []))


def _find(record_id: str) -> dict:
    for entry in records():
        if entry["id"] == record_id:
            return entry
    raise CwruDataError(f"没有这条记录：{record_id}")


def _read(path: str) -> list[float]:
    if not os.path.isfile(path):
        raise CwruDataError(f"找不到数据文件：{path}")
    with open(path, "r", encoding="utf-8") as fh:
        return [float(line) for line in fh if line.strip()]


def load(record_id: str, slice_index: int = 0):
    """Return (samples, descriptor) for one slice of one record.

    `descriptor` is the record entry plus `slice_index` and `offset`, so callers
    can report which window produced a verdict.
    """
    entry = _find(record_id)
    slices = entry.get("slices") or []
    if not slices:
        raise CwruDataError(f"{record_id} 没有切片信息，重新运行 export_cwru.py")
    if not 0 <= slice_index < len(slices):
        raise CwruDataError(f"{record_id} 只有 {len(slices)} 个切片，索引 {slice_index} 越界")
    part = slices[slice_index]
    samples = _read(os.path.join(_DIR, part["file"]))
    merged = dict(entry)
    merged["slice_index"] = slice_index
    merged["offset"] = part["offset"]
    merged["slice_file"] = part["file"]
    return samples, merged


def cases():
    """Yield (samples, descriptor) for every slice of every record."""
    for entry in records():
        for index in range(len(entry.get("slices") or [])):
            yield load(entry["id"], index)


def by_class(fault: str):
    return [entry for entry in records() if entry["fault"] == fault]


def available() -> bool:
    return os.path.isfile(os.path.join(_DIR, "manifest.json"))
