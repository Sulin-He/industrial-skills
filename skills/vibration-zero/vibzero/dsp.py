# -*- coding: utf-8 -*-
"""Pure-standard-library DSP primitives.

Everything here runs on a stock Python interpreter. No NumPy, no SciPy.

The FFT is an iterative radix-2 Cooley-Tukey implementation. For 4096 points
it takes roughly 30 ms on a typical laptop, versus under 1 ms with NumPy.
That is the price of zero dependency, and it is acceptable for single-record
teaching and diagnosis.
"""

from __future__ import annotations

import cmath
import math

# Sentinel ratio returned when the local noise floor is numerically zero.
# Large but finite, so it survives JSON serialisation and sorts correctly.
ZERO_FLOOR_RATIO = 1e6


class NotPowerOfTwoError(ValueError):
    """Raised when a signal length is not a power of two."""


def next_pow2(n: int) -> int:
    """Smallest power of two >= n."""
    if n <= 0:
        raise ValueError("n must be positive")
    p = 1
    while p < n:
        p <<= 1
    return p


def _check_pow2(n: int) -> None:
    if n <= 0:
        raise ValueError("length must be positive")
    if n & (n - 1) != 0:
        raise NotPowerOfTwoError(
            f"length {n} is not a power of two; call next_pow2() and zero-pad first"
        )


def fft(x) -> list[complex]:
    """In-place-style radix-2 FFT. Returns the full complex spectrum."""
    n = len(x)
    _check_pow2(n)

    a = [complex(v) for v in x]

    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]

    size = 2
    while size <= n:
        half = size >> 1
        w_step = cmath.exp(-2j * math.pi / size)
        for start in range(0, n, size):
            w = 1 + 0j
            for k in range(start, start + half):
                u = a[k]
                v = a[k + half] * w
                a[k] = u + v
                a[k + half] = u - v
                w *= w_step
        size <<= 1

    return a


def ifft(X) -> list[complex]:
    """Inverse FFT via conjugation trick."""
    n = len(X)
    _check_pow2(n)
    conj = [complex(v).conjugate() for v in X]
    y = fft(conj)
    return [v.conjugate() / n for v in y]


def hann_window(n: int) -> list[float]:
    """Periodic-friendly Hann window. Requires n >= 2."""
    if n < 2:
        raise ValueError("window length must be >= 2")
    return [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n - 1))) for i in range(n)]


def amplitude_spectrum(x, fs: float, apply_window: bool = True):
    """Single-sided amplitude spectrum.

    Returns (freqs, amps) for bins 0..n//2-1.

    When a Hann window is applied, the amplitude is rescaled by the window's
    coherent gain (0.5) so that a pure tone still reads its true amplitude.
    """
    n = len(x)
    _check_pow2(n)
    if fs <= 0:
        raise ValueError("sampling rate must be positive")

    sig = [float(v) for v in x]
    scale = 1.0
    if apply_window:
        win = hann_window(n)
        sig = [sig[i] * win[i] for i in range(n)]
        scale = 2.0  # compensate coherent gain 0.5

    X = fft(sig)
    half = n // 2
    freqs = [i * fs / n for i in range(half)]
    amps = [abs(X[i]) * 2.0 / n * scale for i in range(half)]
    if amps:
        amps[0] /= 2.0  # DC is not doubled
    return freqs, amps


def hilbert(x) -> list[complex]:
    """Analytic signal via FFT. Used to extract the envelope."""
    n = len(x)
    _check_pow2(n)
    X = fft(x)

    h = [0j] * n
    h[0] = 1 + 0j
    if n % 2 == 0:
        h[n // 2] = 1 + 0j
        for i in range(1, n // 2):
            h[i] = 2 + 0j
    else:
        for i in range(1, (n + 1) // 2):
            h[i] = 2 + 0j

    return ifft([X[i] * h[i] for i in range(n)])


def envelope(x) -> list[float]:
    """Amplitude envelope of a real signal."""
    return [abs(c) for c in hilbert(x)]


def envelope_spectrum(x, fs: float, apply_window: bool = True):
    """Spectrum of the envelope. The workhorse for bearing fault detection."""
    env = envelope(x)
    # Remove the DC trend of the envelope before transforming; otherwise the
    # zero-frequency bin dominates and masks the fault harmonics.
    mean = sum(env) / len(env) if env else 0.0
    centered = [v - mean for v in env]
    return amplitude_spectrum(centered, fs, apply_window=apply_window)


def pad_to_pow2(x, target: int | None = None):
    """Zero-pad a real signal to the next power of two."""
    n = len(x)
    if n == 0:
        raise ValueError("signal is empty")
    m = target if target is not None else next_pow2(n)
    if m < n:
        raise ValueError("target length is smaller than the signal")
    return list(x) + [0.0] * (m - n)


def dominant_peaks(freqs, amps, count: int = 5, min_freq: float = 1.0):
    """Return the `count` strongest local maxima above `min_freq`.

    A simple three-point local-maximum test. Returns a list of
    (frequency, amplitude) sorted by amplitude descending.
    """
    if len(freqs) != len(amps):
        raise ValueError("freqs and amps must have equal length")
    if len(amps) < 3:
        return []

    candidates = []
    for i in range(1, len(amps) - 1):
        if freqs[i] < min_freq:
            continue
        if amps[i] > amps[i - 1] and amps[i] >= amps[i + 1]:
            candidates.append((freqs[i], amps[i]))

    candidates.sort(key=lambda p: -p[1])
    return candidates[:count]


def band_ratio(freqs, amps, center: float, rel_tol: float = 0.02):
    """Ratio of the peak amplitude near `center` to the local noise floor.

    Used as evidence strength: a fault frequency that barely rises above its
    neighbours is not evidence, no matter how close it lands to the theoretical
    value. Returns (ratio, actual_frequency, peak_amplitude).

    Edge case: when the local floor is numerically zero the spectrum is
    cleaner than any real measurement. That is the strongest possible evidence,
    not the absence of it, so a large finite sentinel is returned instead of
    0.0. A finite value is used rather than inf so the result stays JSON-safe.
    """
    if center <= 0:
        raise ValueError("center frequency must be positive")

    lo = center * (1.0 - rel_tol)
    hi = center * (1.0 + rel_tol)

    in_band = [(f, a) for f, a in zip(freqs, amps) if lo <= f <= hi]
    if not in_band:
        return 0.0, 0.0, 0.0

    peak_f, peak_a = max(in_band, key=lambda p: p[1])

    # Local floor: median of a wider neighbourhood, excluding the band itself.
    wide_lo = center * 0.7
    wide_hi = center * 1.3
    floor_vals = [
        a for f, a in zip(freqs, amps) if wide_lo <= f <= wide_hi and not (lo <= f <= hi)
    ]
    if not floor_vals:
        return 0.0, peak_f, peak_a

    floor_vals.sort()
    mid = len(floor_vals) // 2
    median = floor_vals[mid] if len(floor_vals) % 2 else (
        0.5 * (floor_vals[mid - 1] + floor_vals[mid])
    )
    if median <= 1e-15:
        # Floor is at numerical-noise level: the peak is unopposed.
        return ZERO_FLOOR_RATIO, peak_f, peak_a

    return peak_a / median, peak_f, peak_a
