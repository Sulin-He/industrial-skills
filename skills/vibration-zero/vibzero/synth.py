# -*- coding: utf-8 -*-
"""Synthetic vibration signal generator.

Purpose: let someone run a complete diagnosis without downloading a 200 MB
dataset. The impulse model is the textbook one — a periodic impact exciting a
structural resonance, with exponential decay. Real signals are messier; that
gap is documented rather than hidden.
"""

from __future__ import annotations

import math
import random

from .bearing import BearingGeometry, fault_frequencies

FAULTS = ("normal", "outer", "inner", "ball")

# Physical sanity bounds. Without these, an out-of-range rpm makes the impulse
# period shorter than the sampling interval and the placement loop degenerates
# into tens of millions of iterations (see CODE-REVIEW C2).
MAX_RPM = 200_000.0
MIN_PERIOD_SAMPLES = 1.0


def _impulse_template(fs: float, resonance_hz: float, decay: float, duration: float):
    """One exponentially decaying resonance burst."""
    n = max(1, int(duration * fs))
    out = []
    for k in range(n):
        t = k / fs
        out.append(math.exp(-decay * t) * math.sin(2.0 * math.pi * resonance_hz * t))
    return out


def _place_periodic(n: int, fs: float, period: float, template, amplitude_fn=None):
    """Sum a template at a fixed period, optionally modulating amplitude."""
    out = [0.0] * n
    if period <= 0:
        raise ValueError("period must be positive")
    if period * fs < MIN_PERIOD_SAMPLES:
        raise ValueError(
            f"impulse period {period:.3e} s is shorter than one sample at "
            f"fs={fs:g} Hz; the requested rpm is too high for this sampling rate"
        )

    total_time = n / fs
    t = 0.0
    while t < total_time:
        idx = int(round(t * fs))
        amp = 1.0 if amplitude_fn is None else amplitude_fn(t)
        for k, v in enumerate(template):
            pos = idx + k
            if pos >= n:
                break
            out[pos] += amp * v
        t += period
    return out


def _add_noise(sig, snr_db: float, rng: random.Random):
    if not sig:
        return sig
    power = sum(v * v for v in sig) / len(sig)
    if power <= 0:
        return list(sig)
    noise_power = power / (10.0 ** (snr_db / 10.0))
    sigma = math.sqrt(noise_power)
    return [v + rng.gauss(0.0, sigma) for v in sig]


def synthesize(
    fault: str = "outer",
    fs: float = 12000.0,
    duration: float = 1.0,
    rpm: float = 1797.0,
    geom: BearingGeometry | None = None,
    snr_db: float = 10.0,
    resonance_hz: float = 3000.0,
    decay: float = 800.0,
    imbalance: float = 0.3,
    seed: int = 42,
) -> dict:
    """Generate a synthetic signal and return it with its ground truth.

    Returns a dict: {"signal": [...], "fs": float, "truth": str, "rpm": float,
                     "freqs": {...}}
    """
    if fault not in FAULTS:
        raise ValueError(f"fault must be one of {FAULTS}")
    if fs <= 0:
        raise ValueError("sampling rate must be positive")
    if duration <= 0:
        raise ValueError("duration must be positive")
    if rpm <= 0:
        raise ValueError("rpm must be greater than zero")
    if rpm > MAX_RPM:
        raise ValueError(
            f"rpm {rpm:g} exceeds the supported maximum {MAX_RPM:g}; "
            "check for an extra zero in the input"
        )

    if geom is None:
        from .bearing import CWRU_6205_2RS

        geom = CWRU_6205_2RS

    n = int(fs * duration)
    if n < 16:
        raise ValueError("signal too short; increase duration or sampling rate")

    freqs = fault_frequencies(geom, rpm)
    fr = freqs["1X"]
    rng = random.Random(seed)

    # Baseline: shaft rotation component plus broadband noise.
    t_axis = [i / fs for i in range(n)]
    sig = [imbalance * math.sin(2.0 * math.pi * fr * t) for t in t_axis]

    template = _impulse_template(fs, resonance_hz, decay, duration=0.006)

    if fault == "outer":
        # Impacts at BPFO; stationary defect, so no amplitude modulation.
        impact = _place_periodic(n, fs, 1.0 / freqs["BPFO"], template)
    elif fault == "inner":
        # Impacts at BPFI, amplitude-modulated by shaft rotation: the defect
        # moves in and out of the load zone once per revolution.
        def mod(t, _fr=fr):
            return 1.0 + 0.8 * math.cos(2.0 * math.pi * _fr * t)

        impact = _place_periodic(n, fs, 1.0 / freqs["BPFI"], template, amplitude_fn=mod)
    elif fault == "ball":
        # Impacts at BSF, modulated by the cage frequency FTF.
        def mod_cage(t, _ftf=freqs["FTF"]):
            return 1.0 + 0.6 * math.cos(2.0 * math.pi * _ftf * t)

        impact = _place_periodic(n, fs, 1.0 / freqs["BSF"], template, amplitude_fn=mod_cage)
    else:
        impact = [0.0] * n

    scale = 1.0 if fault == "normal" else 2.5
    sig = [sig[i] + scale * impact[i] for i in range(n)]
    sig = _add_noise(sig, snr_db, rng)

    return {
        "signal": sig,
        "fs": fs,
        "truth": fault,
        "rpm": rpm,
        "freqs": freqs,
        "bearing": geom.name,
    }
