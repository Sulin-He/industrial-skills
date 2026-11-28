# -*- coding: utf-8 -*-
"""Minimum entropy deconvolution (MED).

The problem this solves: the vibration path from a bearing defect to the
accelerometer is a low-pass channel. Impacts arrive smeared, and if several
resonances overlap, the periodicity gets buried. MED designs a filter that
maximises the kurtosis of its output, which is the same as saying "make the
signal as impulsive as possible". What comes out is closer to the original
impact train than what went in.

Algorithm (Wiggins 1978, applied to bearings by Sawalhi 2007):

    y  = f * x                       filter the record
    b  = sum_n y[n]^3 x[n - j + L/2] gradient of kurtosis w.r.t. f
    R  = Toeplitz(autocorrelation of x)
    f  = R^-1 b                      new filter
    repeat until the kurtosis stops rising

The Toeplitz solve uses Gaussian elimination with partial pivoting instead of a
Levinson recursion. At a filter length of 20 the two produce the same answer to
machine precision, and elimination is far easier to verify. The cost is
irrelevant at this size.

Known failure modes, documented rather than hidden: MED assumes one dominant
impulse source. With two sources at comparable strength it latches onto one and
suppresses the other, and with pure Gaussian noise it amplifies whatever random
fluctuation happens to be most impulsive.
"""

from __future__ import annotations

import math

from . import dsp, features


class DeconvolutionError(ValueError):
    """Raised when the input cannot support a meaningful deconvolution."""


def solve_toeplitz(r, b):
    """Solve T f = b for symmetric Toeplitz T whose first column is r."""
    n = len(r)
    if n != len(b):
        raise ValueError("r and b must have the same length")
    if n == 0:
        return []
    if r[0] <= 0:
        raise DeconvolutionError("autocorrelation at lag 0 must be positive")

    # Build the dense matrix; n is small (tens), so clarity beats cleverness.
    a = [[r[abs(i - j)] for j in range(n)] + [b[i]] for i in range(n)]

    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(a[row][col]))
        if abs(a[pivot][col]) < 1e-14:
            raise DeconvolutionError("Toeplitz 矩阵接近奇异，无法求解")
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        inv = 1.0 / a[col][col]
        for row in range(col + 1, n):
            factor = a[row][col] * inv
            if factor == 0.0:
                continue
            for k in range(col, n + 1):
                a[row][k] -= factor * a[col][k]

    f = [0.0] * n
    for row in range(n - 1, -1, -1):
        acc = a[row][n]
        for k in range(row + 1, n):
            acc -= a[row][k] * f[k]
        f[row] = acc / a[row][row]
    return f


def kurtosis(x):
    """Thin wrapper so callers do not import features just to score a signal."""
    return features.kurtosis(x)


def med(x, filt_len: int = 20, max_iter: int = 25, tol: float = 1e-3):
    """Run MED. Returns (filter, filtered_signal, kurtosis_history).

    `filt_len` is the FIR order. 20 is enough for the exponential channel
    shapes seen in bearing records; longer filters fit noise as well as impacts.
    """
    n = len(x)
    if n < 4 * filt_len:
        raise DeconvolutionError(
            f"信号 {n} 点太短，至少需要 {4 * filt_len} 点才能估计 {filt_len} 阶滤波器"
        )

    shift = filt_len // 2
    kernel = [0.0] * filt_len
    kernel[shift] = 1.0

    y = dsp.convolve_same(x, kernel)
    prev = kurtosis(y)
    history = [round(prev, 4)]

    r = dsp.autocorrelation(x, filt_len - 1)
    # A ridge term keeps the system solvable when the record is nearly
    # periodic, which makes the autocorrelation matrix close to singular.
    r = list(r)
    r[0] *= 1.0 + 1e-9

    for _ in range(max_iter):
        y3 = [v * v * v for v in y]
        b = [0.0] * filt_len
        for j in range(filt_len):
            d = shift - j
            acc = 0.0
            lo = max(0, -d)
            hi = min(n, n - d)
            for idx in range(lo, hi):
                acc += y3[idx] * x[idx + d]
            b[j] = acc

        try:
            kernel = solve_toeplitz(r, b)
        except DeconvolutionError:
            break

        norm = math.sqrt(sum(v * v for v in kernel))
        if norm <= 0:
            break
        kernel = [v / norm for v in kernel]
        y = dsp.convolve_same(x, kernel)

        current = kurtosis(y)
        history.append(round(current, 4))
        if abs(current - prev) < tol:
            prev = current
            break
        prev = current

    return kernel, y, history


def med_filter(x, kernel):
    """Apply an existing MED kernel."""
    return dsp.convolve_same(x, kernel)
