# -*- coding: utf-8 -*-
"""Multi-channel diagnosis and channel agreement.

A single accelerometer answers "is something knocking". Two or three answer
"where", and more importantly they answer "is this real". A defect shows up in
the channel facing the load zone and fades in the one opposite it; electrical
noise or a loose cable does not respect that pattern.

What this module does, and does not do:

- it does run the single-channel diagnosis on every channel
- it does combine the verdicts with an explicit, auditable voting rule
- it does report the envelope correlation between channels, because a common
  envelope across two radial directions points at a stationary source (outer
  race) while a rotating source (inner race) modulates each direction
  differently
- it does NOT claim to locate the defect. Turning channel agreement into a
  bearing position needs geometry, load direction and a phase reference, none
  of which a two-channel record provides.

The voting rule is deliberately blunt: one disagreement is enough to downgrade
the result to "conflict". A tool that averages conflicting channels into a
confident answer is worse than one that says "they disagree".
"""

from __future__ import annotations

from . import diagnosis, dsp, kurtogram

FAULT_LABELS = {"outer": "外圈", "inner": "内圈", "ball": "滚动体"}


def envelope_correlation(a, b, fs: float, band=None):
    """Zero-lag correlation of two envelopes.

    Needs the two records to be sampled in step, which is why the CSV loader
    refuses ragged columns.

    Both are zero-padded to a common power of two first. `dsp.envelope` is built
    on an FFT and rejects other lengths outright, and a CSV is under no
    obligation to contain 4096 samples. Without this the multi-channel path
    crashed on any record length that was not a power of two — a case the CWRU
    fixtures never exercised because they are 4096 points by construction.
    """
    if band:
        fc, bw = band
        a = kurtogram.bandpass_to_band(a, fs, fc, bw)
        b = kurtogram.bandpass_to_band(b, fs, fc, bw)

    n = dsp.next_pow2(max(len(a), len(b)))
    ea = dsp.envelope(dsp.pad_to_pow2(a, n))
    eb = dsp.envelope(dsp.pad_to_pow2(b, n))
    return dsp.correlation_coefficient(ea, eb)


def consensus(reports: dict[str, dict]) -> dict:
    """Combine per-channel verdicts into one verdict plus its dissent."""
    fault_votes: dict[str, list[str]] = {}
    normal_channels = []
    uncertain_channels = []

    for name, report in reports.items():
        verdict = report.get("verdict", "uncertain")
        if verdict == "normal":
            normal_channels.append(name)
        elif verdict == "uncertain":
            uncertain_channels.append(name)
        else:
            fault_votes.setdefault(verdict, []).append(name)

    if not fault_votes:
        if normal_channels and not uncertain_channels:
            return {
                "verdict": "normal",
                "confidence": "medium" if len(normal_channels) == 1 else "high",
                "agreeing": normal_channels,
                "dissenting": {},
                "note": "所有通道都未见故障特征",
            }
        return {
            "verdict": "uncertain",
            "confidence": "low",
            "agreeing": [],
            "dissenting": {},
            "note": "通道之间没有一致的结论，证据不足",
        }

    if len(fault_votes) == 1:
        fault, channels = next(iter(fault_votes.items()))
        return {
            "verdict": fault,
            "confidence": "high" if len(channels) >= 2 else "medium",
            "agreeing": channels,
            "dissenting": {k: v for k, v in fault_votes.items() if k != fault},
            "note": (
                f"{len(channels)} 个通道指向{FAULT_LABELS.get(fault, fault)}故障"
            ),
        }

    return {
        "verdict": "conflict",
        "confidence": "low",
        "agreeing": [],
        "dissenting": fault_votes,
        "note": "通道之间的故障类型互相矛盾，不能合并成一个结论",
    }


def diagnose_channels(channels: dict[str, list[float]], fs: float, rpm: float, geom,
                      band=None, deconvolve: bool = False):
    """Run each channel, then combine. Returns a report with a `consensus` key.

    With `band="auto"` the demodulation band is chosen once, from the channel
    whose selected band has the highest kurtosis, and then applied to every
    channel. Choosing a band per channel would make the evidence incomparable
    and would compute the cross-channel correlation over a different band from
    the one the verdict came from.
    """
    if not channels:
        raise ValueError("没有可用的通道")
    lengths = {name: len(values) for name, values in channels.items()}
    if len(set(lengths.values())) > 1:
        raise ValueError(f"通道长度不一致：{lengths}")

    band_used = band
    if band == "auto":
        best = None
        for values in channels.values():
            fc, bw, k = kurtogram.select_band(values, fs)
            if best is None or k > best[2]:
                best = (fc, bw, k)
        band_used = (best[0], best[1])

    reports = {}
    for name, values in channels.items():
        reports[name] = diagnosis.diagnose(
            values, fs, rpm, geom, band=band_used, deconvolve=deconvolve
        )

    names = list(channels.keys())
    correlations = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            corr = envelope_correlation(
                channels[names[i]], channels[names[j]], fs, band=band_used
            )
            correlations.append(
                {
                    "pair": f"{names[i]}–{names[j]}",
                    "envelope_correlation": round(corr, 3),
                }
            )

    return {
        "channels": reports,
        "consensus": consensus(reports),
        "envelope_correlations": correlations,
        "band_used": (
            {"fc": round(band_used[0], 2), "bw": round(band_used[1], 2)}
            if band_used else None
        ),
        "channel_count": len(channels),
        "sampling_rate": fs,
        "rpm": rpm,
    }


def render_multichannel(report: dict) -> str:
    lines = []
    lines.append("=" * 56)
    lines.append(f"多通道轴承诊断（{report['channel_count']} 通道）")
    lines.append("=" * 56)

    cons = report["consensus"]
    label = FAULT_LABELS.get(cons["verdict"], cons["verdict"])
    conf_cn = {"high": "高", "medium": "中", "low": "低"}.get(cons["confidence"], "?")
    lines.append(f"合并结论：{label}    置信度：{conf_cn}")
    lines.append(f"说明：{cons['note']}")
    band_used = report.get("band_used")
    if band_used:
        lines.append(
            f"统一解调频带：{band_used['fc']:.0f} Hz ± {band_used['bw'] / 2:.0f} Hz"
            "（各通道共用，便于横向比较）"
        )
    lines.append("")

    for name, rep in report["channels"].items():
        lines.append(
            f"[{name}] {rep['label']}  {rep['confidence']}  "
            f"得分 {rep['best_score']:.2f}  倒谱 {rep['cepstrum']['repetition_hz']:.2f} Hz"
        )
    lines.append("")

    if report["envelope_correlations"]:
        lines.append("-- 通道间包络相关 --")
        for item in report["envelope_correlations"]:
            note = ""
            if item["envelope_correlation"] >= 0.5:
                note = "  同源性强，指向固定位置的冲击源"
            elif item["envelope_correlation"] <= 0.15:
                note = "  相关性低，可能来自旋转部件或不同传递路径"
            lines.append(
                f"    {item['pair']}  r = {item['envelope_correlation']:.3f}{note}"
            )
        lines.append("")
        lines.append("注：相关只作旁证。判定缺陷位置需要几何、载荷方向与相位基准。")

    return "\n".join(lines)
