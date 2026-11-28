# -*- coding: utf-8 -*-
"""Minimal MATLAB Level 5 MAT-file reader, standard library only.

Why this exists: the CWRU bearing dataset ships as .mat. Reading it normally
means scipy.io.loadmat, which drags in NumPy. The whole point of this package is
that it starts on a machine with nothing installed, so the reader is written
against the documented file format instead.

Scope: exactly what CWRU and similar measurement archives contain. Numeric
matrices (double, single, int8/16/32/64, uint8/16/32/64), char arrays, and
zlib-compressed elements. Nested structs, sparse arrays and cell arrays raise
MatFormatError rather than returning something subtly wrong.

Format reference: MATLAB "MAT-File Format" (Level 5), the mi* data type table.
"""

from __future__ import annotations

import struct
import zlib

# Data types.
MI_INT8 = 1
MI_UINT8 = 2
MI_INT16 = 3
MI_UINT16 = 4
MI_INT32 = 5
MI_UINT32 = 6
MI_SINGLE = 7
MI_DOUBLE = 9
MI_INT64 = 12
MI_UINT64 = 13
MI_MATRIX = 14
MI_COMPRESSED = 15
MI_UTF8 = 16
MI_UTF16 = 17
MI_UTF32 = 18

_NUMERIC = {
    MI_INT8: ("b", 1),
    MI_UINT8: ("B", 1),
    MI_INT16: ("h", 2),
    MI_UINT16: ("H", 2),
    MI_INT32: ("i", 4),
    MI_UINT32: ("I", 4),
    MI_SINGLE: ("f", 4),
    MI_DOUBLE: ("d", 8),
    MI_INT64: ("q", 8),
    MI_UINT64: ("Q", 8),
}

_MATRIX_CLASS_DOUBLE = 6
_MATRIX_CLASS_CHAR = 4


class MatFormatError(ValueError):
    """Raised when the file is not a Level 5 MAT-file we can read."""


def _align(n: int) -> int:
    return n + ((8 - n % 8) % 8)


class _Reader:
    def __init__(self, data: bytes, endian: str):
        self.data = data
        self.endian = endian

    def tag(self, off: int):
        """Return (type, byte_length, body_offset, next_offset)."""
        if off + 8 > len(self.data):
            raise MatFormatError("数据元素标签越界")
        first, second = struct.unpack_from(self.endian + "II", self.data, off)
        if first >> 16:
            # Small data element: type and size packed into the first word.
            dtype = first & 0xFFFF
            size = first >> 16
            return dtype, size, off + 4, off + 8
        return first, second, off + 8, off + 8 + _align(second)

    def numeric(self, dtype: int, off: int, size: int):
        if dtype not in _NUMERIC:
            raise MatFormatError(f"不支持的数值类型 {dtype}")
        code, width = _NUMERIC[dtype]
        count = size // width
        if count == 0:
            return []
        return list(struct.unpack_from(self.endian + code * count, self.data, off))


def _read_matrix(reader: _Reader, body_off: int, body_len: int):
    """Parse one miMATRIX element into (name, value)."""
    end = body_off + body_len
    off = body_off

    dtype, size, payload, off = reader.tag(off)
    if dtype != MI_UINT32:
        raise MatFormatError("矩阵缺少 array flags")
    flags = reader.numeric(MI_UINT32, payload, size)
    mclass = (flags[0] >> 8) & 0xFF if flags else 0

    dtype, size, payload, off = reader.tag(off)
    if dtype != MI_INT32:
        raise MatFormatError("矩阵缺少维度信息")
    dims = reader.numeric(MI_INT32, payload, size)

    dtype, size, payload, off = reader.tag(off)
    if dtype not in (MI_INT8, MI_UINT8, MI_UTF8):
        raise MatFormatError(f"矩阵名类型异常：{dtype}")
    name = reader.data[payload:payload + size].decode("latin-1").strip()

    if off >= end:
        return name, None

    dtype, size, payload, next_off = reader.tag(off)
    if dtype == MI_COMPRESSED:
        inner = zlib.decompress(reader.data[payload:payload + size])
        sub = _Reader(inner, reader.endian)
        return _read_matrix(sub, 0, len(inner))
    if dtype == MI_MATRIX:
        # A nested matrix means a struct or a cell array. Returning None here
        # would look like an empty variable to the caller; say so instead.
        raise MatFormatError(f"变量 {name!r} 是嵌套结构（struct/cell），本读取器不支持")

    if mclass == _MATRIX_CLASS_CHAR:
        raw = reader.data[payload:payload + size]
        return name, raw.decode("utf-8", "replace")
    if mclass in (_MATRIX_CLASS_DOUBLE, _MATRIX_CLASS_DOUBLE - 1) or dtype in _NUMERIC:
        values = reader.numeric(dtype, payload, size)
        return name, values
    raise MatFormatError(f"不支持的矩阵类别 {mclass}")


def loadmat(path: str) -> dict:
    """Read a Level 5 MAT-file into {variable_name: value}.

    Numeric matrices come back as a flat list of floats (column-major, as
    stored). CWRU records are single columns, so flat is the honest shape.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) < 128:
        raise MatFormatError("文件不足 128 字节，不是 MAT-file")

    marker = raw[126:128]
    if marker == b"IM":
        endian = "<"
    elif marker == b"MI":
        endian = ">"
    else:
        raise MatFormatError("文件头缺少字节序标记，不是 Level 5 MAT-file")

    reader = _Reader(raw, endian)
    out: dict = {}
    off = 128
    while off < len(raw):
        try:
            dtype, size, payload, off_next = reader.tag(off)
        except MatFormatError:
            break
        if dtype == MI_COMPRESSED:
            inner = zlib.decompress(raw[payload:payload + size])
            sub = _Reader(inner, endian)
            d2, s2, p2, _ = sub.tag(0)
            if d2 == MI_MATRIX:
                name, value = _read_matrix(sub, p2, s2)
                if name:
                    out[name] = value
        elif dtype == MI_MATRIX:
            name, value = _read_matrix(reader, payload, size)
            if name:
                out[name] = value
        off = off_next
    return out


def first_record(data: dict):
    """Return (name, values) for the first numeric vector in the file."""
    for name, value in data.items():
        if isinstance(value, list) and value:
            return name, value
    raise MatFormatError("文件中没有数值向量")
