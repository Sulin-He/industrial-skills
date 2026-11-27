# -*- coding: utf-8 -*-
"""Bearing fault diagnosis from a vibration record.

Method: envelope-spectrum evidence matching against theoretical fault
frequencies. The rule is deliberately conservative — a fault is only reported
when the envelope spectrum shows a peak at the characteristic frequency that
clearly exceeds its local noise floor. This mirrors the discipline used in
industrial condition monitoring: never label a fault without spectral evidence.
"""

from __future__ import annotations

from . import dsp, features
from .bearing import BearingGeometry, fault_frequencies

# Amplitude ratio (peak / local median) required before a peak counts as evidence.
EVIDENCE_THRESHOLD = 3.0
STRONG_THRESHOLD = 6.0

FAULT_ORDER = ("BPFO", "BPFI", "BSF")
FAULT_LABEL = {
    "BPFO": "外圈故障",
    "BPFI": "内圈故障",
    "BSF": "滚动体故障",
}

# Machine-readable code, aligned with the labels used by synth.FAULTS.
FAULT_CODE = {
    "BPFO": "outer",
    "BPFI": "inner",
    "BSF": "ball",
    "normal": "normal",
    "uncertain": "uncertain",
}


def _evaluate_candidate(freqs, amps, f0, harmonics_count=2):
    """Collect evidence for one characteristic frequency and its harmonics."""
    details = []
    ratios = []

    for k in range(1, harmonics_count + 1):
        target = f0 * k
        nyquist = freqs[-1] if freqs else 0.0
        if target >= nyquist:
            continue
        ratio, actual, amp = dsp.band_ratio(freqs, amps, target, rel_tol=0.03)
        details.append(
            {
                "harmonic": k,
                "target": round(target, 2),
                "actual": round(actual, 2),
                "ratio": round(ratio, 2),
                "amplitude": round(amp, 6),
            }
        )
        ratios.append(ratio)

    if not ratios:
        return {"score": 0.0, "details": details}

    # The fundamental carries the most weight; harmonics corroborate.
    score = ratios[0] if len(ratios) == 1 else 0.7 * ratios[0] + 0.3 * max(ratios[1:])
    return {"score": round(score, 2), "details": details}


def _harmonic_conflicts(candidates, char_freqs, tol=0.03):
    """Flag evidence peaks that another fault's harmonic explains equally well.

    Bearing characteristic frequencies are not mutually irrational: with the
    CWRU 6205 at 1797 rpm, BPFO x 3 = 322.08 Hz and BPFI x 2 = 324.38 Hz, a
    0.7% gap. A genuine outer-race peak therefore gets credited to the inner
    race as well (observed: inner-race score 20.49 on a pure outer-race signal).

    This reports the overlap instead of auto-correcting it, because which
    attribution is "real" depends on information the spectrum alone does not
    carry. Surfacing it lets the caller discount or investigate.
    """
    conflicts: dict[str, list[dict]] = {}
    for key, info in candidates.items():
        for detail in info["details"]:
            actual = detail.get("actual", 0.0)
            if actual <= 0:
                continue
            for other in FAULT_ORDER:
                if other == key:
                    continue
                for order in range(2, 7):
                    target = char_freqs[other] * order
                    if target <= 0:
                        continue
                    if abs(actual - target) / target <= tol:
                        conflicts.setdefault(key, []).append(
                            {
                                "harmonic": detail["harmonic"],
                                "actual_hz": round(actual, 2),
                                "explained_by": f"{other} x{order}",
                            }
                        )
    return conflicts


def diagnose(
    signal,
    fs: float,
    rpm: float,
    geom: BearingGeometry,
    harmonics_count: int = 2,
) -> dict:
    """Run a full diagnosis. Returns a structured report."""
    if not signal:
        raise ValueError("signal is empty")
    if len(signal) < 256:
        raise ValueError("signal too short for reliable diagnosis (need >= 256 samples)")

    target_len = dsp.next_pow2(len(signal))
    padded = dsp.pad_to_pow2(signal, target_len)

    time_features = features.all_features(padded[: len(signal)])
    freqs, amps = dsp.envelope_spectrum(padded, fs)

    char_freqs = fault_frequencies(geom, rpm)

    candidates = {}
    for key in FAULT_ORDER:
        candidates[key] = _evaluate_candidate(
            freqs, amps, char_freqs[key], harmonics_count=harmonics_count
        )

    best_key = max(candidates, key=lambda k: candidates[k]["score"])
    best_score = candidates[best_key]["score"]

    conflicts = _harmonic_conflicts(candidates, char_freqs)

    kurt = time_features.get("kurtosis", 0.0)

    if best_score >= STRONG_THRESHOLD:
        verdict, confidence = best_key, "high"
    elif best_score >= EVIDENCE_THRESHOLD:
        verdict, confidence = best_key, "medium"
    elif kurt < 3.5:
        verdict, confidence = "normal", "medium"
    else:
        verdict, confidence = "uncertain", "low"

    evidence_lines = []
    for key in FAULT_ORDER:
        info = candidates[key]
        hit = info["score"] >= EVIDENCE_THRESHOLD
        mark = "命中" if hit else "未达阈值"
        evidence_lines.append(
            {
                "fault": key,
                "label": FAULT_LABEL[key],
                "score": info["score"],
                "hit": hit,
                "mark": mark,
                "details": info["details"],
                "conflicts": conflicts.get(key, []),
            }
        )

    return {
        "verdict": verdict,
        "code": FAULT_CODE.get(verdict, verdict),
        "label": FAULT_LABEL.get(verdict, "未见明显故障" if verdict == "normal" else "证据不足"),
        "confidence": confidence,
        "best_score": best_score,
        "features": time_features,
        "characteristic_freqs": char_freqs,
        "evidence": evidence_lines,
        "sampling_rate": fs,
        "rpm": rpm,
        "samples": len(signal),
        "padded_to": target_len,
    }


def render_report(report: dict) -> str:
    """Plain-text report for terminal output."""
    lines = []
    lines.append("=" * 56)
    lines.append("轴承振动诊断报告")
    lines.append("=" * 56)

    verdict = report["verdict"]
    conf_cn = {"high": "高", "medium": "中", "low": "低"}.get(report["confidence"], "?")
    lines.append(f"结论：{report['label']}    置信度：{conf_cn}")
    lines.append(
        f"采样：{report['samples']} 点 @ {report['sampling_rate']:.0f} Hz"
        f"（补零至 {report['padded_to']}）    转速：{report['rpm']:.0f} rpm"
    )
    lines.append("")

    lines.append("-- 时域特征 --")
    f = report["features"]
    lines.append(
        f"RMS {f['rms']:.4f}   峰值 {f['peak']:.4f}   峭度 {f['kurtosis']:.2f}   "
        f"峰值因子 {f['crest_factor']:.2f}"
    )
    lines.append(f"读数：{features.health_hint(f)}")
    lines.append("")

    lines.append("-- 包络谱证据 --")
    for ev in report["evidence"]:
        lines.append(f"{ev['label']:<6} 得分 {ev['score']:.2f}  [{ev['mark']}]")
        for d in ev["details"]:
            lines.append(
                f"    {d['harmonic']}X 目标 {d['target']:.1f} Hz  "
                f"实测 {d['actual']:.1f} Hz  峰/底噪 {d['ratio']:.2f}"
            )
        for c in ev.get("conflicts", []):
            lines.append(
                f"    ! {c['harmonic']}X 峰值 {c['actual_hz']:.1f} Hz 亦可由 "
                f"{c['explained_by']} 解释，证据归属存疑"
            )
    lines.append("")

    lines.append("-- 特征频率 --")
    cf = report["characteristic_freqs"]
    lines.append(
        f"1X {cf['1X']:.2f}   BPFO {cf['BPFO']:.2f}   BPFI {cf['BPFI']:.2f}   "
        f"BSF {cf['BSF']:.2f}   FTF {cf['FTF']:.2f}"
    )
    lines.append("")

    if report["confidence"] == "low":
        lines.append("注意：证据强度不足，不能据此判定故障。建议延长采样时间或降低噪声后复测。")
    lines.append("说明：本工具用于教学与自查，不替代现场检测与专业判断。")

    return "\n".join(lines)
