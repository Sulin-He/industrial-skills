# -*- coding: utf-8 -*-
"""Fault frequencies are checked against values published in the literature.

CWRU 6205-2RS at 1797 rpm is the canonical reference point: BPFO 107.36 Hz,
BPFI 162.19 Hz, BSF 70.58 Hz, FTF 11.93 Hz. Independent implementations
(Viblearn, Aalto OpenConMo) report the same figures, which makes this a
meaningful regression anchor rather than a self-consistent tautology.
"""

import unittest

import _bootstrap  # noqa: F401

from vibzero import bearing


class TestFaultFrequencies(unittest.TestCase):
    def test_cwru_6205_at_1797rpm(self):
        freqs = bearing.fault_frequencies(bearing.CWRU_6205_2RS, 1797)
        self.assertAlmostEqual(freqs["1X"], 29.95, places=2)
        self.assertAlmostEqual(freqs["BPFO"], 107.36, places=1)
        self.assertAlmostEqual(freqs["BPFI"], 162.19, places=1)
        self.assertAlmostEqual(freqs["BSF"], 70.58, places=1)
        self.assertAlmostEqual(freqs["FTF"], 11.93, places=2)

    def test_cwru_6203_at_1797rpm(self):
        freqs = bearing.fault_frequencies(bearing.CWRU_6203_2RS, 1797)
        # The 6203 has 8 balls and a smaller pitch diameter than the 6205.
        # Hand check: 4 * 29.95 * (1 - 0.2656/1.122) = 91.44 Hz.
        # So its BPFO is LOWER than the 6205's 107.36 Hz, not higher.
        self.assertAlmostEqual(freqs["BPFO"], 91.44, places=1)
        ref = bearing.fault_frequencies(bearing.CWRU_6205_2RS, 1797)
        self.assertLess(freqs["BPFO"], ref["BPFO"])

    def test_bpfo_plus_bpfi_equals_n_times_fr(self):
        freqs = bearing.fault_frequencies(bearing.CWRU_6205_2RS, 1500)
        fr = 1500 / 60.0
        self.assertAlmostEqual(freqs["BPFO"] + freqs["BPFI"], 9 * fr, places=2)

    def test_zero_rpm_rejected(self):
        with self.assertRaises(ValueError):
            bearing.fault_frequencies(bearing.CWRU_6205_2RS, 0)

    def test_negative_rpm_rejected(self):
        with self.assertRaises(ValueError):
            bearing.shaft_frequency(-10)

    def test_invalid_geometry_rejected(self):
        bad = bearing.BearingGeometry("bad", n_balls=1, ball_diameter=1.0, pitch_diameter=2.0)
        with self.assertRaises(ValueError):
            bad.validate()

    def test_ball_larger_than_pitch_rejected(self):
        bad = bearing.BearingGeometry("bad", n_balls=8, ball_diameter=3.0, pitch_diameter=2.0)
        with self.assertRaises(ValueError):
            bad.validate()

    def test_harmonics(self):
        self.assertEqual(bearing.harmonics(100.0, 3), [100.0, 200.0, 300.0])
        with self.assertRaises(ValueError):
            bearing.harmonics(0.0)

    def test_known_bearings_registry(self):
        self.assertIn("6205", bearing.KNOWN_BEARINGS)
        self.assertIn("6203", bearing.KNOWN_BEARINGS)


if __name__ == "__main__":
    unittest.main()
