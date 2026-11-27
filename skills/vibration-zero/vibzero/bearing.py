# -*- coding: utf-8 -*-
"""Rolling-element bearing fault frequency calculation.

Formulas follow the standard kinematic relations (Randall & Antoni, 2011).
All diameters must use the same unit; the result is independent of that choice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class BearingGeometry:
    """Kinematic description of a rolling-element bearing."""

    name: str
    n_balls: int
    ball_diameter: float
    pitch_diameter: float
    contact_angle_deg: float = 0.0

    def validate(self) -> None:
        if self.n_balls < 3:
            raise ValueError("n_balls must be at least 3")
        if self.ball_diameter <= 0 or self.pitch_diameter <= 0:
            raise ValueError("diameters must be positive")
        if self.ball_diameter >= self.pitch_diameter:
            raise ValueError("ball diameter must be smaller than pitch diameter")
        if not (0.0 <= self.contact_angle_deg < 90.0):
            raise ValueError("contact angle must be in [0, 90) degrees")


# Geometries published by the CWRU Bearing Data Center.
CWRU_6205_2RS = BearingGeometry(
    name="CWRU 6205-2RS JEM SKF (drive end)",
    n_balls=9,
    ball_diameter=0.3126,
    pitch_diameter=1.537,
    contact_angle_deg=0.0,
)

CWRU_6203_2RS = BearingGeometry(
    name="CWRU 6203-2RS JEM SKF (fan end)",
    n_balls=8,
    ball_diameter=0.2656,
    pitch_diameter=1.122,
    contact_angle_deg=0.0,
)

KNOWN_BEARINGS = {
    "6205": CWRU_6205_2RS,
    "6203": CWRU_6203_2RS,
}


def shaft_frequency(rpm: float) -> float:
    """Shaft rotation frequency in Hz."""
    if rpm < 0:
        raise ValueError("rpm cannot be negative")
    return rpm / 60.0


def fault_frequencies(geom: BearingGeometry, rpm: float) -> dict[str, float]:
    """Characteristic defect frequencies in Hz.

    Returns a dict with BPFO, BPFI, BSF, FTF and the shaft frequency 1X.
    """
    geom.validate()
    fr = shaft_frequency(rpm)
    if fr == 0:
        raise ValueError("rpm must be greater than zero")

    angle = math.radians(geom.contact_angle_deg)
    ratio = (geom.ball_diameter / geom.pitch_diameter) * math.cos(angle)

    bpfo = (geom.n_balls / 2.0) * fr * (1.0 - ratio)
    bpfi = (geom.n_balls / 2.0) * fr * (1.0 + ratio)
    bsf = (geom.pitch_diameter / (2.0 * geom.ball_diameter)) * fr * (1.0 - ratio ** 2)
    ftf = 0.5 * fr * (1.0 - ratio)

    return {
        "1X": round(fr, 4),
        "BPFO": round(bpfo, 4),
        "BPFI": round(bpfi, 4),
        "BSF": round(bsf, 4),
        "FTF": round(ftf, 4),
    }


def harmonics(freq: float, count: int = 3) -> list[float]:
    """First `count` integer harmonics of a base frequency."""
    if freq <= 0:
        raise ValueError("frequency must be positive")
    if count < 1:
        raise ValueError("count must be at least 1")
    return [round(freq * k, 4) for k in range(1, count + 1)]


def describe(geom: BearingGeometry, rpm: float) -> str:
    """Human-readable fault frequency table."""
    freqs = fault_frequencies(geom, rpm)
    lines = [
        f"轴承型号：{geom.name}",
        f"转速：{rpm:.0f} rpm    转频：{freqs['1X']:.2f} Hz",
        "",
        f"BPFO（外圈）：{freqs['BPFO']:.2f} Hz",
        f"BPFI（内圈）：{freqs['BPFI']:.2f} Hz",
        f"BSF （滚动体）：{freqs['BSF']:.2f} Hz",
        f"FTF （保持架）：{freqs['FTF']:.2f} Hz",
    ]
    return "\n".join(lines)
