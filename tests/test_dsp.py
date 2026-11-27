# -*- coding: utf-8 -*-
"""FFT correctness is established by comparison against a brute-force DFT.

This is the only honest way to test a transform: the fast algorithm and the
definition must agree to floating-point precision.
"""

import cmath
import math
import random
import unittest

import _bootstrap  # noqa: F401

from vibzero import dsp


def brute_dft(x):
    n = len(x)
    out = []
    for k in range(n):
        acc = 0j
        for t in range(n):
            acc += x[t] * cmath.exp(-2j * math.pi * k * t / n)
        out.append(acc)
    return out


class TestFFT(unittest.TestCase):
    def test_matches_bruteforce_random(self):
        rng = random.Random(1234)
        for n in (8, 16, 64):
            signal = [rng.uniform(-1, 1) for _ in range(n)]
            got = dsp.fft(signal)
            want = brute_dft(signal)
            for a, b in zip(got, want):
                self.assertAlmostEqual(a.real, b.real, places=8)
                self.assertAlmostEqual(a.imag, b.imag, places=8)

    def test_single_tone_bin(self):
        n = 64
        k0 = 5
        signal = [math.cos(2 * math.pi * k0 * i / n) for i in range(n)]
        spectrum = dsp.fft(signal)
        mags = [abs(c) for c in spectrum]

        # A real-valued input produces a symmetric two-sided spectrum: the tone
        # appears at both k0 and its mirror n-k0 with equal magnitude. Asserting
        # a unique peak was wrong -- floating-point noise decides which mirror
        # wins a bare max().
        self.assertAlmostEqual(mags[k0], n / 2, places=6)
        self.assertAlmostEqual(mags[n - k0], n / 2, places=6)
        self.assertLessEqual(max(mags), n / 2 + 1e-6)

    def test_rejects_non_power_of_two(self):
        with self.assertRaises(dsp.NotPowerOfTwoError):
            dsp.fft([1.0, 2.0, 3.0])

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            dsp.fft([])

    def test_ifft_roundtrip(self):
        rng = random.Random(99)
        signal = [rng.uniform(-2, 2) for _ in range(32)]
        spectrum = dsp.fft(signal)
        back = dsp.ifft(spectrum)
        for original, restored in zip(signal, back):
            self.assertAlmostEqual(original, restored.real, places=8)
            self.assertAlmostEqual(0.0, restored.imag, places=8)


class TestEnvelope(unittest.TestCase):
    def test_envelope_of_am_signal(self):
        fs = 4096.0
        n = 4096
        carrier = 500.0
        mod = 20.0
        depth = 0.5
        signal = [
            (1.0 + depth * math.cos(2 * math.pi * mod * i / fs))
            * math.cos(2 * math.pi * carrier * i / fs)
            for i in range(n)
        ]
        env = dsp.envelope(signal)
        mid = env[n // 4 : 3 * n // 4]
        mean_env = sum(mid) / len(mid)
        self.assertAlmostEqual(mean_env, 1.0, places=1)

    def test_envelope_spectrum_finds_modulation(self):
        fs = 4096.0
        n = 4096
        carrier = 800.0
        mod = 40.0
        signal = [
            (1.0 + 0.8 * math.cos(2 * math.pi * mod * i / fs))
            * math.cos(2 * math.pi * carrier * i / fs)
            for i in range(n)
        ]
        freqs, amps = dsp.envelope_spectrum(signal, fs)
        peak_freq = max(zip(freqs, amps), key=lambda p: p[1] if p[0] > 5 else 0)[0]
        self.assertLess(abs(peak_freq - mod), 3.0)


class TestHelpers(unittest.TestCase):
    def test_next_pow2(self):
        self.assertEqual(dsp.next_pow2(1), 1)
        self.assertEqual(dsp.next_pow2(5), 8)
        self.assertEqual(dsp.next_pow2(1024), 1024)
        with self.assertRaises(ValueError):
            dsp.next_pow2(0)

    def test_pad_to_pow2(self):
        padded = dsp.pad_to_pow2([1.0, 2.0, 3.0])
        self.assertEqual(len(padded), 4)
        self.assertEqual(padded[3], 0.0)

    def test_band_ratio_rejects_bad_center(self):
        with self.assertRaises(ValueError):
            dsp.band_ratio([1.0, 2.0, 3.0], [1.0, 1.0, 1.0], 0.0)

    def test_band_ratio_on_flat_spectrum(self):
        freqs = [float(i) for i in range(100, 200)]
        amps = [1.0] * 100
        ratio, _, _ = dsp.band_ratio(freqs, amps, 150.0, rel_tol=0.02)
        self.assertAlmostEqual(ratio, 1.0, places=6)

    def test_band_ratio_zero_floor_returns_strong_evidence(self):
        """Regression for CODE-REVIEW C1.

        A numerically-zero floor used to return 0.0, which reads as "no
        evidence" when it is in fact the strongest possible evidence.
        """
        freqs = [float(i) for i in range(1, 1001)]
        amps = [0.0] * 1000
        amps[499] = 1.0
        amps[0] = 1e-20
        ratio, peak_f, peak_a = dsp.band_ratio(freqs, amps, 500.0)
        self.assertGreater(ratio, 1e5)
        self.assertAlmostEqual(peak_f, 500.0)
        self.assertAlmostEqual(peak_a, 1.0)


if __name__ == "__main__":
    unittest.main()
