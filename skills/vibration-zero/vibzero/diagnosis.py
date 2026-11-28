# -*- coding: utf-8 -*-
"""Bearing fault diagnosis from a vibration record.

Method: envelope-spectrum evidence matching against theoretical fault
frequencies. The rule is deliberately conservative — a fault is only reported
when the envelope spectrum shows a peak at the characteristic frequency that
clearly exceeds its local noise floor. This mirrors the discipline used in
industrial condition monitoring: never label a fault without spectral evidence.
"""

from __future__ import annotations

from . import deconv, dsp, features, kurtogram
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
                # A zero noise floor makes the ratio meaningless rather than
                # large. Measured across 28 CWRU slices and synthetic signals
                # from 10 to 80 dB SNR the ratio never exceeds ~160, so this
                # flag is a guard, not a regular path. When it does fire the
                # report says so instead of printing 1000000.00.
                "saturated": ratio >= dsp.ZERO_FLOOR_RATIO * 0.5,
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


def _cepstrum_evidence(signal, fs, char_freqs, harmonics_count=2, band=(20.0, 500.0)):
    """Locate the impact repetition rate without using the shaft speed.

    The envelope spectrum needs rpm to know where to look. The cepstrum does
    not: a knock repeating every T seconds produces one peak at quefrency T,
    whatever the shaft is doing.

    Two things this deliberately does not do.

    First, it does not report the global cepstral maximum. Every real record has
    a low-quefrency ridge from the overall shape of its spectrum, and that ridge
    is always the tallest peak. On CWRU 105_inner the global maximum sits at
    6 Hz while the actual repetition sits at 162 Hz in seventh place. The
    standard remedy is liftering: ignore quefrencies that correspond to more
    than 500 Hz, which is far above any bearing repetition rate.

    Second, it does not pretend the result is fault-specific. Three peaks are
    reported, and a peak only becomes evidence when it lands near a theoretical
    frequency. The cepstrum is measurably better at outer-race repetition than
    at inner-race repetition, because an inner-race defect is modulated by the
    shaft and slips more between impacts.
    """
    env = dsp.envelope(signal)
    mean = sum(env) / len(env) if env else 0.0
    centered = [v - mean for v in env]
    quefrency, amps = dsp.real_cepstrum(centered, fs)

    f_lo, f_hi = band
    peaks = []
    for i in range(1, len(amps) - 1):
        q = quefrency[i]
        if q <= 0:
            continue
        f = 1.0 / q
        if not (f_lo <= f <= f_hi):
            continue
        if amps[i] > amps[i - 1] and amps[i] >= amps[i + 1]:
            peaks.append((amps[i], f, q))
    peaks.sort(reverse=True)
    peaks = peaks[:3]

    matches = []
    for amp, f, q in peaks:
        for key in ("1X", "BPFO", "BPFI", "BSF", "FTF"):
            target = char_freqs.get(key, 0.0)
            if target <= 0:
                continue
            for order in range(1, harmonics_count + 2):
                cand = target * order
                if abs(f - cand) / cand <= 0.05:
                    matches.append(
                        {
                            "peak_hz": round(f, 2),
                            "target": key,
                            "order": order,
                            "theoretical_hz": round(cand, 2),
                            "relative_error": round(abs(f - cand) / cand, 4),
                        }
                    )
                    break
            else:
                continue
            break

    primary = peaks[0] if peaks else (0.0, 0.0, 0.0)
    return {
        "repetition_hz": round(primary[1], 2),
        "period_ms": round(primary[2] * 1000.0, 3),
        "peak_amplitude": round(primary[0], 6),
        "search_band_hz": [f_lo, f_hi],
        "top_peaks": [round(f, 2) for _, f, _ in peaks],
        "matches": matches,
    }


def diagnose(
    signal,
    fs: float,
    rpm: float,
    geom: BearingGeometry,
    harmonics_count: int = 2,
    band=None,
    deconvolve: bool = False,
) -> dict:
    """Run a full diagnosis. Returns a structured report.

    `band`:
        None        envelope of the full record, the original behaviour
        "auto"      let the kurtogram choose the demodulation band
        (fc, bw)    use an explicit band in Hz
    `deconvolve`:
        run MED before the envelope analysis, to sharpen smeared impacts
    """
    if not signal:
        raise ValueError("signal is empty")
    if len(signal) < 256:
        raise ValueError("signal too short for reliable diagnosis (need >= 256 samples)")

    target_len = dsp.next_pow2(len(signal))
    padded = dsp.pad_to_pow2(signal, target_len)

    working = padded
    band_info = None
    deconv_info = None

    if deconvolve:
        try:
            _kernel, filtered, history = deconv.med(padded, filt_len=20, max_iter=25)
            working = filtered
            deconv_info = {
                "applied": True,
                "kurtosis_before": history[0],
                "kurtosis_after": history[-1],
                "iterations": len(history) - 1,
            }
        except deconv.DeconvolutionError as exc:
            deconv_info = {"applied": False, "reason": str(exc)}

    if band == "auto":
        fc, bw, k = kurtogram.select_band(working, fs)
        working = kurtogram.bandpass_to_band(working, fs, fc, bw)
        band_info = {
            "mode": "auto", "fc": round(fc, 2), "bw": round(bw, 2), "kurtosis": round(k, 3)
        }
    elif isinstance(band, (tuple, list)) and len(band) == 2:
        fc, bw = float(band[0]), float(band[1])
        working = kurtogram.bandpass_to_band(working, fs, fc, bw)
        band_info = {"mode": "explicit", "fc": round(fc, 2), "bw": round(bw, 2)}

    time_features = features.all_features(padded[: len(signal)])
    freqs, amps = dsp.envelope_spectrum(working, fs)

    char_freqs = fault_frequencies(geom, rpm)

    candidates = {}
    for key in FAULT_ORDER:
        candidates[key] = _evaluate_candidate(
            freqs, amps, char_freqs[key], harmonics_count=harmonics_count
        )

    best_key = max(candidates, key=lambda k: candidates[k]["score"])
    best_score = candidates[best_key]["score"]

    conflicts = _harmonic_conflicts(candidates, char_freqs)
    cepstrum = _cepstrum_evidence(working, fs, char_freqs, harmonics_count)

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
        "cepstrum": cepstrum,
        "band": band_info,
        "deconvolution": deconv_info,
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
            tail = "（邻域底噪为 0，比值饱和）" if d.get("saturated") else ""
            lines.append(
                f"    {d['harmonic']}X 目标 {d['target']:.1f} Hz  "
                f"实测 {d['actual']:.1f} Hz  峰/底噪 {d['ratio']:.2f}{tail}"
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

    band = report.get("band")
    deconv = report.get("deconvolution")
    cep = report.get("cepstrum")
    if band or deconv or cep:
        lines.append("-- 预处理与倒谱 --")
        if deconv and deconv.get("applied"):
            lines.append(
                f"MED 解卷积：峭度 {deconv['kurtosis_before']} → {deconv['kurtosis_after']}"
                f"（{deconv['iterations']} 次迭代）"
            )
        elif deconv:
            lines.append(f"MED 未执行：{deconv.get('reason', '')}")
        if band:
            if band["mode"] == "auto":
                lines.append(
                    f"峭度图选带：{band['fc']:.0f} Hz ± {band['bw'] / 2:.0f} Hz"
                    f"（K = {band['kurtosis']}）"
                )
            else:
                lines.append(f"指定频带：{band['fc']:.0f} Hz ± {band['bw'] / 2:.0f} Hz")
        if cep:
            lines.append(
                f"包络倒谱：重复周期 {cep['period_ms']:.2f} ms"
                f" → {cep['repetition_hz']:.2f} Hz"
            )
            if cep["matches"]:
                m = cep["matches"][0]
                lines.append(
                    f"    与 {m['target']} 的 {m['order']} 次谐波差 "
                    f"{m['relative_error'] * 100:.1f}%"
                )
            else:
                lines.append("    未与任何特征频率对上，可能是其他部件或转速不符")
        lines.append("")

    if report["confidence"] == "low":
        lines.append("注意：证据强度不足，不能据此判定故障。建议延长采样时间或降低噪声后复测。")
    lines.append("说明：本工具用于教学与自查，不替代现场检测与专业判断。")

    return "\n".join(lines)
