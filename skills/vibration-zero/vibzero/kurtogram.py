# -*- coding: utf-8 -*-
"""Spectral kurtosis band selection (a dyadic kurtogram).

The problem this solves: envelope analysis needs a demodulation band, and the
band is usually chosen by hand. Pick too wide and the noise wins; pick too
narrow and the impulses smear. Antoni's kurtogram automates the choice by
scoring the kurtosis of the complex envelope in every candidate band; the peak
of that map is the band where the impulses stand out most.

This implementation is a two-channel filter bank on a dyadic (1/2) tree, which
is the binary half of Antoni's 1/2-1/3 structure. The ternary rows are not
included: they refine the bandwidth estimate by a factor of three at each level
and cost three times the work, so they are documented as missing rather than
approximated. The band returned here is quantised to fs/2^(k+1), which is why
the report prints the bandwidth next to the centre frequency.

Reference for the method (not the code):
    J. Antoni, "Fast computation of the kurtogram for the detection of
    transient faults", Mechanical Systems and Signal Processing 21 (2007)
    108-124.
"""

from __future__ import annotations

from . import dsp

MIN_SAMPLES = 256

# Two different filter lengths on purpose, and the difference is worth stating
# because it looks like an inconsistency otherwise.
#
# ANALYSIS_TAPS is used inside the tree, where one more tap costs 2^level extra
# convolutions. 33 was measured: 16 taps scored 4/5 on a five-band test, 33 and
# 65 both scored 5/5, and 33 runs in 0.9 s against 1.7 s for 65.
#
# EXTRACT_TAPS is used once, to pull the chosen band out of the full-rate signal.
# There is no cost argument there, so it takes the sharper filter: the band edges
# are what the envelope spectrum will actually see.
ANALYSIS_TAPS = 33
EXTRACT_TAPS = 64


def envelope_kurtosis(sig):
    """K = E|c|^4 / (E|c|^2)^2 - 2 for the complex envelope (Antoni's kurt2)."""
    if not sig:
        return 0.0
    p2 = 0.0
    p4 = 0.0
    for v in sig:
        a2 = (v.real * v.real + v.imag * v.imag) if isinstance(v, complex) else v * v
        p2 += a2
        p4 += a2 * a2
    p2 /= len(sig)
    p4 /= len(sig)
    if p2 <= 0:
        return 0.0
    return p4 / (p2 * p2) - 2.0


def _decimate(sig):
    return sig[::2]


def _split(sig, kernel):
    """Split a complex signal into its lower and upper half-band.

    The upper branch is shifted down by fs/4 before the same low-pass is
    applied, which is the standard two-channel analysis filter bank.
    """
    lower = _decimate(dsp.filter_signal(sig, kernel))
    shifted = []
    for n, v in enumerate(sig):
        # exp(j*pi*n/2) cycles through 1, j, -1, -j.
        rot = (1.0, 1j, -1.0, -1j)[n & 3]
        shifted.append(v * rot)
    upper = _decimate(dsp.filter_signal(shifted, kernel))
    return lower, upper


def kurtogram(x, fs: float, max_level: int = 4, taps: int = ANALYSIS_TAPS):
    """Compute the kurtogram.

    Returns a dict with `rows` (one per level, each a list of band entries),
    `best` (the entry with the highest kurtosis that still has enough samples),
    and `levels_tested`.
    """
    if not x:
        raise ValueError("signal is empty")
    if fs <= 0:
        raise ValueError("sampling rate must be positive")
    if max_level < 0:
        raise ValueError("max_level must be non-negative")

    kernel = dsp.fir_bandpass(taps, 0.0, 0.25)
    current = [(0, [complex(v, 0.0) for v in x])]
    rows = []

    for level in range(max_level + 1):
        row = []
        bw = fs / (2.0 ** (level + 1))
        for index, sig in current:
            entry = {
                "level": level,
                "index": index,
                "fc": round((index + 0.5) * bw, 2),
                "bw": round(bw, 2),
                "kurtosis": round(envelope_kurtosis(sig), 3),
                "samples": len(sig),
            }
            row.append(entry)
        rows.append(row)

        if level == max_level:
            break
        if len(current[0][1]) // 2 < MIN_SAMPLES:
            break
        nxt = []
        for index, sig in current:
            lower, upper = _split(sig, kernel)
            nxt.append((index * 2, lower))
            nxt.append((index * 2 + 1, upper))
        current = nxt

    candidates = [
        entry for row in rows for entry in row if entry["samples"] >= MIN_SAMPLES
    ]
    best = max(candidates, key=lambda e: e["kurtosis"]) if candidates else None
    return {"rows": rows, "best": best, "levels_tested": len(rows) - 1}


def select_band(x, fs: float, max_level: int = 4, taps: int = ANALYSIS_TAPS):
    """Return (fc, bw, kurtosis) for the most impulsive band."""
    result = kurtogram(x, fs, max_level=max_level, taps=taps)
    best = result["best"]
    if best is None:
        return 0.0, fs / 2.0, 0.0
    return best["fc"], best["bw"], best["kurtosis"]


def bandpass_to_band(x, fs: float, fc: float, bw: float, taps: int = EXTRACT_TAPS):
    """Extract a band from a real signal for downstream envelope analysis."""
    lo = max(0.0, (fc - bw / 2.0) / fs)
    hi = min(0.5, (fc + bw / 2.0) / fs)
    if hi - lo < 1e-6:
        return list(x)
    kernel = dsp.fir_bandpass(taps, lo, hi)
    return dsp.convolve_same(x, kernel)


def render_map(result: dict) -> str:
    """Text rendering of the kurtogram, one line per band."""
    lines = []
    for row in result["rows"]:
        level = row[0]["level"] if row else 0
        lines.append(f"level {level}（带宽 {row[0]['bw']:.0f} Hz，{len(row)} 个频带）"
                     if row else f"level {level}")
        for entry in row:
            mark = " *" if result["best"] and entry is result["best"] else ""
            lines.append(
                f"    fc {entry['fc']:8.0f} Hz   bw {entry['bw']:7.0f} Hz   "
                f"K {entry['kurtosis']:6.2f}{mark}"
            )
    return "\n".join(lines)
