# -*- coding: utf-8 -*-
"""Time-domain features used in vibration condition monitoring.

All features follow the conventional definitions used in ISO 13373 and in the
bearing-diagnostics literature. Kurtosis here is the raw fourth moment ratio
(≈3 for Gaussian noise), not the excess kurtosis.
"""

from __future__ import annotations

import math


def _mean(x: list[float]) -> float:
    return sum(x) / len(x)


def rms(x: list[float]) -> float:
    if not x:
        raise ValueError("empty signal")
    return math.sqrt(sum(v * v for v in x) / len(x))


def peak(x: list[float]) -> float:
    if not x:
        raise ValueError("empty signal")
    return max(abs(v) for v in x)


def peak_to_peak(x: list[float]) -> float:
    if not x:
        raise ValueError("empty signal")
    return max(x) - min(x)


def mean_abs(x: list[float]) -> float:
    if not x:
        raise ValueError("empty signal")
    return sum(abs(v) for v in x) / len(x)


def variance(x: list[float]) -> float:
    if len(x) < 2:
        raise ValueError("need at least two samples")
    m = _mean(x)
    return sum((v - m) ** 2 for v in x) / len(x)


def std(x: list[float]) -> float:
    return math.sqrt(variance(x))


def skewness(x: list[float]) -> float:
    if len(x) < 3:
        raise ValueError("need at least three samples")
    m = _mean(x)
    s = std(x)
    if s == 0:
        return 0.0
    return sum(((v - m) / s) ** 3 for v in x) / len(x)


def kurtosis(x: list[float]) -> float:
    if len(x) < 4:
        raise ValueError("need at least four samples")
    m = _mean(x)
    s = std(x)
    if s == 0:
        return 0.0
    return sum(((v - m) / s) ** 4 for v in x) / len(x)


def crest_factor(x: list[float]) -> float:
    r = rms(x)
    if r == 0:
        return 0.0
    return peak(x) / r


def shape_factor(x: list[float]) -> float:
    ma = mean_abs(x)
    if ma == 0:
        return 0.0
    return rms(x) / ma


def impulse_factor(x: list[float]) -> float:
    ma = mean_abs(x)
    if ma == 0:
        return 0.0
    return peak(x) / ma


def clearance_factor(x: list[float]) -> float:
    """Peak divided by the squared mean of the square-root amplitude."""
    if not x:
        raise ValueError("empty signal")
    root_mean = sum(math.sqrt(abs(v)) for v in x) / len(x)
    denom = root_mean ** 2
    if denom == 0:
        return 0.0
    return peak(x) / denom


def all_features(x: list[float]) -> dict[str, float]:
    """Compute the standard ten features plus basic statistics."""
    if len(x) < 4:
        raise ValueError("need at least four samples for a meaningful feature set")

    return {
        "mean": round(_mean(x), 6),
        "rms": round(rms(x), 6),
        "peak": round(peak(x), 6),
        "peak_to_peak": round(peak_to_peak(x), 6),
        "std": round(std(x), 6),
        "skewness": round(skewness(x), 4),
        "kurtosis": round(kurtosis(x), 4),
        "crest_factor": round(crest_factor(x), 4),
        "shape_factor": round(shape_factor(x), 4),
        "impulse_factor": round(impulse_factor(x), 4),
        "clearance_factor": round(clearance_factor(x), 4),
    }


def health_hint(features: dict[str, float]) -> str:
    """One-line plain-language reading of the feature set."""
    k = features.get("kurtosis", 0.0)
    c = features.get("crest_factor", 0.0)

    if k < 3.5 and c < 4.0:
        return "接近高斯噪声，未见明显冲击成分"
    if k < 5.0:
        return "存在轻度冲击成分，建议结合包络谱确认"
    if k < 8.0:
        return "冲击成分明显，多为局部缺陷（点蚀、剥落）的早期特征"
    return "强冲击，典型局部剥落或严重磨损，建议尽快复检"
