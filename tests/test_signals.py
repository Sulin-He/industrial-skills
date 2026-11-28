# -*- coding: utf-8 -*-
"""Cepstrum, FIR design and band selection.

Every case here has a known answer computed by hand or by construction, because
the whole point of adding these methods was to stop guessing.
"""

import math
import unittest

import _bootstrap  # noqa: F401

from vibzero import dsp, kurtogram

FS = 12000


def impulse_train(period, n, freq=3000.0, decay=40.0, amp=1.0):
    """A string of decaying bursts, the textbook bearing-fault model."""
    x = [0.0] * n
    k = 0
    while k < n:
        for i in range(int(4 * decay)):
            idx = k + i
            if idx >= n:
                break
            x[idx] += amp * math.exp(-i / decay) * math.sin(2.0 * math.pi * freq * i / FS)
        k += period
    return x


class TestFirDesign(unittest.TestCase):
    def test_dc_gain_is_one(self):
        kernel = dsp.fir_bandpass(33, 0.0, 0.25)
        self.assertAlmostEqual(sum(kernel), 1.0, places=9)

    def test_rejects_inverted_band(self):
        with self.assertRaises(ValueError):
            dsp.fir_bandpass(33, 0.3, 0.2)

    def test_rejects_tiny_kernel(self):
        with self.assertRaises(ValueError):
            dsp.fir_bandpass(3, 0.1, 0.2)

    def test_lowpass_passes_dc_and_stops_high(self):
        kernel = dsp.fir_bandpass(65, 0.0, 0.1)
        dc = [1.0] * 512
        high = [1.0 if i % 2 == 0 else -1.0 for i in range(512)]  # Nyquist
        self.assertGreater(abs(dsp.convolve_same(dc, kernel)[256]), 0.9)
        self.assertLess(abs(dsp.convolve_same(high, kernel)[256]), 0.1)


class TestConvolution(unittest.TestCase):
    def test_full_length(self):
        self.assertEqual(len(dsp.convolve([1, 2, 3], [1, 1])), 4)

    def test_known_result(self):
        self.assertEqual(dsp.convolve([1, 2, 3], [0, 1, 0.5]), [0, 1, 2.5, 4, 1.5])

    def test_same_length(self):
        self.assertEqual(len(dsp.convolve_same([1, 2, 3, 4], [1, 1, 1])), 4)


class TestCepstrum(unittest.TestCase):
    def test_locates_injected_period(self):
        period = 112  # 107.1 Hz at 12 kHz
        x = impulse_train(period, 8192)
        quefrency, amps = dsp.real_cepstrum(x, FS)
        rep, q, _amp = dsp.cepstrum_peak(quefrency, amps, f_min=50, f_max=200)
        self.assertAlmostEqual(rep, FS / period, delta=0.03 * FS / period)
        self.assertAlmostEqual(q * FS, period, delta=2.0)

    def test_quefrency_axis_starts_at_requested_floor(self):
        x = impulse_train(112, 4096)
        quefrency, _ = dsp.real_cepstrum(x, FS, min_quefrency=0.001)
        self.assertGreaterEqual(quefrency[0], 0.001)

    def test_empty_peak_search_is_safe(self):
        self.assertEqual(dsp.cepstrum_peak([], []), (0.0, 0.0, 0.0))

    def test_rejects_bad_rate(self):
        with self.assertRaises(ValueError):
            dsp.real_cepstrum([1.0] * 256, 0)


class TestKurtogram(unittest.TestCase):
    def test_finds_band_limited_impulses(self):
        """The selected band must cover the band the impulses live in."""
        import random

        rng = random.Random(11)
        lo, hi = 3000.0, 4000.0
        src = [0.0] * 8192
        for k in range(0, 8192, 112):
            src[k] = 1.0
        kernel = dsp.fir_bandpass(65, lo / FS, hi / FS)
        band = dsp.convolve_same(src, kernel)
        peak = max(abs(v) for v in band) or 1.0
        x = [v / peak * 3.0 + rng.gauss(0.0, 1.0) for v in band]

        fc, bw, k = kurtogram.select_band(x, FS, max_level=4)
        centre = (lo + hi) / 2
        self.assertLessEqual(fc - bw / 2, centre)
        self.assertGreaterEqual(fc + bw / 2, centre)
        self.assertGreater(k, 1.0)

    def test_flat_noise_has_low_kurtosis(self):
        import random

        rng = random.Random(5)
        x = [rng.gauss(0.0, 1.0) for _ in range(4096)]
        result = kurtogram.kurtogram(x, FS, max_level=3)
        self.assertLess(result["best"]["kurtosis"], 1.5)

    def test_map_shape_is_a_dyadic_tree(self):
        x = impulse_train(112, 4096)
        result = kurtogram.kurtogram(x, FS, max_level=3)
        self.assertEqual([len(row) for row in result["rows"]], [1, 2, 4, 8])

    def test_bandwidth_halves_each_level(self):
        x = impulse_train(112, 4096)
        result = kurtogram.kurtogram(x, FS, max_level=2)
        wider = result["rows"][0][0]["bw"]
        narrower = result["rows"][2][0]["bw"]
        self.assertAlmostEqual(wider / narrower, 4.0, places=6)

    def test_empty_signal_rejected(self):
        with self.assertRaises(ValueError):
            kurtogram.kurtogram([], FS)


class TestCorrelation(unittest.TestCase):
    def test_identical_series(self):
        a = [1.0, 2.0, 3.0, 4.0, 5.0]
        self.assertAlmostEqual(dsp.correlation_coefficient(a, a), 1.0, places=9)

    def test_inverted_series(self):
        a = [1.0, 2.0, 3.0, 4.0, 5.0]
        b = [-v for v in a]
        self.assertAlmostEqual(dsp.correlation_coefficient(a, b), -1.0, places=9)

    def test_constant_series_is_zero_not_error(self):
        self.assertEqual(dsp.correlation_coefficient([1.0] * 8, [1.0] * 8), 0.0)


if __name__ == "__main__":
    unittest.main()
