# -*- coding: utf-8 -*-
"""Feature definitions are checked against closed-form values for known signals."""

import math
import random
import unittest

import _bootstrap  # noqa: F401

from vibzero import features


class TestTimeDomainFeatures(unittest.TestCase):
    def test_rms_of_sine(self):
        n = 4096
        amp = 2.0
        sig = [amp * math.sin(2 * math.pi * 10 * i / n) for i in range(n)]
        self.assertAlmostEqual(features.rms(sig), amp / math.sqrt(2), places=3)

    def test_peak_of_sine(self):
        n = 4096
        amp = 3.0
        sig = [amp * math.sin(2 * math.pi * 8 * i / n) for i in range(n)]
        self.assertAlmostEqual(features.peak(sig), amp, places=2)

    def test_crest_factor_of_sine(self):
        n = 4096
        sig = [math.sin(2 * math.pi * 6 * i / n) for i in range(n)]
        self.assertAlmostEqual(features.crest_factor(sig), math.sqrt(2), places=3)

    def test_kurtosis_of_gaussian_noise(self):
        rng = random.Random(7)
        sig = [rng.gauss(0, 1) for _ in range(20000)]
        self.assertAlmostEqual(features.kurtosis(sig), 3.0, places=1)

    def test_kurtosis_of_constant_signal(self):
        sig = [5.0] * 16
        self.assertEqual(features.kurtosis(sig), 0.0)

    def test_skewness_of_symmetric_signal(self):
        sig = [math.sin(2 * math.pi * 5 * i / 512) for i in range(512)]
        self.assertAlmostEqual(features.skewness(sig), 0.0, places=2)

    def test_skewness_positive_for_right_tailed(self):
        sig = [0.0] * 90 + [10.0] * 10
        self.assertGreater(features.skewness(sig), 0.0)

    def test_empty_signal_raises(self):
        with self.assertRaises(ValueError):
            features.rms([])

    def test_too_short_signal_raises(self):
        with self.assertRaises(ValueError):
            features.kurtosis([1.0, 2.0, 3.0])

    def test_all_features_keys(self):
        sig = [random.Random(3).uniform(-1, 1) for _ in range(64)]
        out = features.all_features(sig)
        expected = {
            "mean", "rms", "peak", "peak_to_peak", "std",
            "skewness", "kurtosis", "crest_factor",
            "shape_factor", "impulse_factor", "clearance_factor",
        }
        self.assertTrue(expected.issubset(out.keys()))

    def test_health_hint_branches(self):
        self.assertIn("高斯", features.health_hint({"kurtosis": 3.0, "crest_factor": 3.2}))
        self.assertIn("强冲击", features.health_hint({"kurtosis": 9.0, "crest_factor": 6.0}))


if __name__ == "__main__":
    unittest.main()
