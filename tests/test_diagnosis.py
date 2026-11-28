# -*- coding: utf-8 -*-
"""End-to-end diagnosis tests on synthetic signals.

Caveat that matters: these signals are produced by the same impulse-response
model that the detector is built around. Passing here proves the pipeline is
wired correctly; it does NOT prove performance on real measurements.
"""

import unittest

import _bootstrap  # noqa: F401

from vibzero import bearing, diagnosis, dsp, synth


class TestDiagnosisAccuracy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geom = bearing.CWRU_6205_2RS

    def _run(self, fault, snr=10.0):
        data = synth.synthesize(
            fault=fault, fs=12000, duration=0.5, rpm=1797, snr_db=snr, seed=7
        )
        return diagnosis.diagnose(data["signal"], data["fs"], data["rpm"], self.geom)

    def test_normal_verdict(self):
        report = self._run("normal")
        self.assertEqual(report["code"], "normal")

    def test_outer_verdict(self):
        report = self._run("outer")
        self.assertEqual(report["code"], "outer")
        self.assertIn(report["confidence"], ("medium", "high"))

    def test_inner_verdict(self):
        report = self._run("inner")
        self.assertEqual(report["code"], "inner")

    def test_ball_verdict(self):
        report = self._run("ball")
        self.assertEqual(report["code"], "ball")

    def test_report_shape(self):
        report = self._run("outer")
        for key in (
            "verdict", "code", "label", "confidence", "best_score",
            "features", "characteristic_freqs", "evidence",
            "sampling_rate", "rpm", "samples", "padded_to",
        ):
            self.assertIn(key, report)
        self.assertEqual(len(report["evidence"]), 3)

    def test_render_does_not_crash(self):
        report = self._run("outer")
        text = diagnosis.render_report(report)
        self.assertIn("轴承振动诊断报告", text)


class TestDiagnosisBoundaries(unittest.TestCase):
    def test_empty_signal_rejected(self):
        with self.assertRaises(ValueError):
            diagnosis.diagnose([], 12000, 1797, bearing.CWRU_6205_2RS)

    def test_short_signal_rejected(self):
        with self.assertRaises(ValueError):
            diagnosis.diagnose([0.1] * 100, 12000, 1797, bearing.CWRU_6205_2RS)

    def test_non_power_of_two_length_is_padded(self):
        data = synth.synthesize(fault="outer", fs=12000, duration=0.1, rpm=1797)
        report = diagnosis.diagnose(data["signal"], 12000, 1797, bearing.CWRU_6205_2RS)
        n = report["padded_to"]
        self.assertEqual(n & (n - 1), 0)


class TestSynthGuards(unittest.TestCase):
    def test_unknown_fault_rejected(self):
        with self.assertRaises(ValueError):
            synth.synthesize(fault="not-a-fault")

    def test_zero_fs_rejected(self):
        with self.assertRaises(ValueError):
            synth.synthesize(fs=0)

    def test_negative_duration_rejected(self):
        with self.assertRaises(ValueError):
            synth.synthesize(duration=-1.0)

    def test_seed_reproducibility(self):
        a = synth.synthesize(fault="outer", seed=11, duration=0.2)
        b = synth.synthesize(fault="outer", seed=11, duration=0.2)
        self.assertEqual(a["signal"][:50], b["signal"][:50])

    def test_rpm_above_max_rejected(self):
        """Regression for CODE-REVIEW C2: uncapped rpm caused runaway loops."""
        with self.assertRaises(ValueError):
            synth.synthesize(fault="outer", rpm=250000, duration=0.1)

    def test_rpm_near_max_accepted(self):
        rpm = synth.MAX_RPM * 0.99
        data = synth.synthesize(fault="outer", rpm=rpm, duration=0.05)
        self.assertAlmostEqual(data["rpm"], rpm)


class TestOperatingEnvelope(unittest.TestCase):
    """Coverage the review asked for: low SNR and the zero-padding zone."""

    GEOM = bearing.KNOWN_BEARINGS["6205"]

    def test_low_snr_does_not_crash_or_invent_confidence(self):
        """At 0 and -5 dB the verdict may be wrong; it may not be confidently wrong."""
        for snr in (0, -5):
            for fault in ("outer", "inner", "ball", "normal"):
                with self.subTest(snr=snr, fault=fault):
                    data = synth.synthesize(
                        fault=fault, fs=12000, duration=1.0, rpm=1797, snr_db=snr
                    )
                    report = diagnosis.diagnose(
                        data["signal"], data["fs"], data["rpm"], self.GEOM
                    )
                    self.assertIn(report["code"], ("outer", "inner", "ball", "normal", "uncertain"))
                    # A wrong verdict at -5 dB is a data problem; claiming high
                    # confidence on top of it is a tool problem.
                    if report["confidence"] == "high":
                        self.assertGreaterEqual(report["best_score"], 6.0)

    def test_short_signals_in_the_padding_zone(self):
        """256 to 512 samples used to be the untested zero-padding range."""
        for n in (256, 300, 384, 511):
            with self.subTest(n=n):
                data = synth.synthesize(
                    fault="outer", fs=12000, duration=n / 12000.0, rpm=1797, snr_db=10
                )
                report = diagnosis.diagnose(
                    data["signal"][:n], 12000, 1797, self.GEOM
                )
                self.assertEqual(report["padded_to"], dsp.next_pow2(n))
                self.assertIn("cepstrum", report)

    def test_below_minimum_rejected(self):
        with self.assertRaises(ValueError):
            diagnosis.diagnose([0.0] * 255, 12000, 1797, self.GEOM)


if __name__ == "__main__":
    unittest.main()
