# -*- coding: utf-8 -*-
"""MED, multi-channel consensus, and the bundled CWRU fixtures."""

import json
import unittest

import _bootstrap  # noqa: F401

from vibzero import bearing, cwru, deconv, diagnosis, multichannel

GEOM = bearing.KNOWN_BEARINGS["6205"]
FS = 12000


class TestToeplitzSolve(unittest.TestCase):
    def test_matches_brute_force(self):
        """Two independent solvers must agree; a silent sign error would not."""
        r = [4.0, 2.0, 1.0, 0.5]
        b = [1.0, 2.0, 3.0, 4.0]

        f = deconv.solve_toeplitz(r, b)

        # Independent reference: build the matrix and solve by Gauss-Jordan.
        n = len(r)
        a = [[[r[abs(i - j)] for j in range(n)] + [b[i]] for i in range(n)]]
        m = a[0]
        for col in range(n):
            piv = max(range(col, n), key=lambda row: abs(m[row][col]))
            m[col], m[piv] = m[piv], m[col]
            inv = 1.0 / m[col][col]
            m[col] = [v * inv for v in m[col]]
            for row in range(n):
                if row == col:
                    continue
                factor = m[row][col]
                m[row] = [m[row][k] - factor * m[col][k] for k in range(n + 1)]
        ref = [m[i][n] for i in range(n)]

        for got, want in zip(f, ref):
            self.assertAlmostEqual(got, want, places=8)

    def test_singular_system_raises(self):
        with self.assertRaises(deconv.DeconvolutionError):
            deconv.solve_toeplitz([0.0, 0.0], [1.0, 2.0])


class TestMed(unittest.TestCase):
    def test_raises_kurtosis_and_keeps_periodicity(self):
        import math
        import random

        rng = random.Random(3)
        period = 112
        src = [0.0] * 4096
        for k in range(0, 4096, period):
            src[k] = 1.0
        # A smearing channel: exponential decay, then noise.
        channel = [math.exp(-i / 12.0) for i in range(24)]
        y = [0.0] * 4096
        for i, v in enumerate(src):
            if v == 0.0:
                continue
            for j, h in enumerate(channel):
                if i + j < 4096:
                    y[i + j] += v * h
        x = [v + rng.gauss(0.0, 0.05) for v in y]

        kernel, filtered, history = deconv.med(x, filt_len=16, max_iter=20)
        self.assertGreater(history[-1], history[0] * 1.2)
        self.assertEqual(len(kernel), 16)
        self.assertEqual(len(filtered), len(x))

    def test_short_signal_refused(self):
        with self.assertRaises(deconv.DeconvolutionError):
            deconv.med([1.0] * 20, filt_len=20)


class TestConsensus(unittest.TestCase):
    def test_unanimous_fault_is_high_confidence(self):
        reports = {
            "a": {"verdict": "outer"},
            "b": {"verdict": "outer"},
        }
        result = multichannel.consensus(reports)
        self.assertEqual(result["verdict"], "outer")
        self.assertEqual(result["confidence"], "high")

    def test_single_fault_vote_is_medium(self):
        result = multichannel.consensus({"a": {"verdict": "inner"}, "b": {"verdict": "normal"}})
        self.assertEqual(result["verdict"], "inner")
        self.assertEqual(result["confidence"], "medium")

    def test_disagreement_is_reported_not_averaged(self):
        result = multichannel.consensus(
            {"a": {"verdict": "outer"}, "b": {"verdict": "inner"}}
        )
        self.assertEqual(result["verdict"], "conflict")
        self.assertIn("outer", result["dissenting"])

    def test_all_normal(self):
        result = multichannel.consensus({"a": {"verdict": "normal"}, "b": {"verdict": "normal"}})
        self.assertEqual(result["verdict"], "normal")
        self.assertEqual(result["confidence"], "high")

    def test_mixed_normal_and_uncertain_is_uncertain(self):
        result = multichannel.consensus(
            {"a": {"verdict": "normal"}, "b": {"verdict": "uncertain"}}
        )
        self.assertEqual(result["verdict"], "uncertain")


@unittest.skipUnless(cwru.available(), "CWRU 固定样本未随仓库分发")
class TestCwruFixtures(unittest.TestCase):
    def test_fixtures_are_present(self):
        self.assertTrue(cwru.available())
        self.assertEqual(len(cwru.records()), 15)

    def test_every_record_has_four_slices(self):
        for entry in cwru.records():
            self.assertEqual(len(entry["slices"]), 4, entry["id"])

    def test_every_slice_loads_with_the_right_length(self):
        cases = list(cwru.cases())
        self.assertEqual(len(cases), 60)
        for samples, meta in cases:
            self.assertEqual(len(samples), 4096, meta["id"])

    def test_rpm_comes_from_the_recording(self):
        """Only the normal-baseline files lack an RPM variable."""
        assumed = [e["id"] for e in cwru.records() if e.get("rpm_source") != "file"]
        self.assertEqual(sorted(assumed), ["98_normal"])

    def test_slice_offsets_do_not_overlap(self):
        for entry in cwru.records():
            offsets = [s["offset"] for s in entry["slices"]]
            self.assertEqual(offsets, sorted(offsets))
            for a, b in zip(offsets, offsets[1:]):
                self.assertGreaterEqual(b - a, 4096, entry["id"])

    def test_classes_are_covered(self):
        classes = {entry["fault"] for entry in cwru.records()}
        self.assertEqual(classes, {"normal", "inner", "outer", "ball"})

    def test_normal_record_is_not_impulsive(self):
        samples, _ = cwru.load("97_normal")
        report = diagnosis.diagnose(samples, FS, 1796, GEOM)
        self.assertLess(report["features"]["kurtosis"], 4.0)
        self.assertNotEqual(report["verdict"], "outer")

    def test_strong_inner_record_is_detected(self):
        samples, meta = cwru.load("105_inner")
        report = diagnosis.diagnose(samples, FS, meta["rpm"], GEOM)
        self.assertEqual(report["code"], "inner")

    def test_strong_outer_record_is_detected(self):
        samples, meta = cwru.load("130_outer")
        report = diagnosis.diagnose(samples, FS, meta["rpm"], GEOM)
        self.assertEqual(report["code"], "outer")


class TestMultiChannelBoundaries(unittest.TestCase):
    """The multi-channel path must survive record lengths that are not 2^n."""

    def _channels(self, n):
        return {
            "a": [0.01 * ((i % 11) - 5) for i in range(n)],
            "b": [0.01 * ((i % 11) - 5) for i in range(n)],
        }

    def test_non_power_of_two_length(self):
        channels = self._channels(600)
        corr = multichannel.envelope_correlation(channels["a"], channels["b"], FS)
        self.assertAlmostEqual(corr, 1.0, places=6)

    def test_full_diagnosis_on_600_samples(self):
        report = multichannel.diagnose_channels(self._channels(600), FS, 1797, GEOM)
        self.assertEqual(report["channel_count"], 2)
        self.assertIn("consensus", report)

    def test_auto_band_is_shared(self):
        report = multichannel.diagnose_channels(
            self._channels(2048), FS, 1797, GEOM, band="auto"
        )
        self.assertIsNotNone(report["band_used"])
        bands = {json.dumps(r["band"], sort_keys=True) for r in report["channels"].values()}
        self.assertEqual(len(bands), 1, "各通道必须共用同一个解调频带")


@unittest.skipUnless(cwru.available(), "CWRU 固定样本未随仓库分发")
class TestDocumentedDistribution(unittest.TestCase):
    """Pin the numbers the documentation quotes.

    If this test fails, README.md, README.zh-CN.md, SKILL.md and CHANGELOG.md
    are quoting stale figures. Update the four documents in the same commit —
    a green suite next to a wrong percentage is how v1.1 shipped a wrong causal
    claim in the first place.
    """

    def test_distribution_across_all_slices(self):
        hits = 0
        per_record = {}
        verdicts = {}
        for samples, meta in cwru.cases():
            report = diagnosis.diagnose(samples, FS, meta["rpm"], GEOM)
            ok = report["code"] == meta["fault"]
            hits += 1 if ok else 0
            per_record.setdefault(meta["id"], []).append(ok)
            verdicts.setdefault(meta["id"], []).append(report["code"])

        self.assertEqual(len(per_record), 15)
        self.assertEqual(len(verdicts), 15)
        self.assertEqual(hits, 36, "60 例中的命中数变了，四份文档里的 36/60 需要同步")

        # 稳定检出的九条
        for stable in ("97_normal", "98_normal", "105_inner", "106_inner", "108_inner",
                       "169_inner", "130_outer", "131_outer", "144_outer"):
            self.assertEqual(per_record[stable], [True] * 4, stable)

        # 稳定漏检的六条
        for stable in ("118_ball", "119_ball", "185_ball", "186_ball", "197_outer", "198_outer"):
            self.assertEqual(per_record[stable], [False] * 4, stable)

        # 197 的判定在 inner 与 normal 之间摆动，这正是不能报单点准确率的原因
        self.assertGreaterEqual(len(set(verdicts["197_outer"])), 2)


if __name__ == "__main__":
    unittest.main()
