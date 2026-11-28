# -*- coding: utf-8 -*-
"""secretscan: unit behaviour plus the two labeled corpora.

The corpora are the point. A detector without a measured false-positive rate is
an opinion. `tests/calibrate_secrets.py` prints the confusion matrix; this file
enforces a floor so a future change cannot quietly degrade it.

Numbers recorded on 2026-11-28, with the thresholds in secretscan.py:

  调参集 tests/fixtures/secret_corpus.json     n=66  P=1.000 R=1.000
  留出集 tests/fixtures/secret_holdout.json    n=22  P=1.000 R=1.000

The hold-out was written after the thresholds were fixed and never used to tune
them. Its first pass scored R=0.750: one genuine gap (Slack webhooks were not
covered) and one bad label of mine (an all-zero placeholder marked as a secret).
Both were fixed and the numbers above are the re-run. The untouched first-pass
figure is the honest generalisation estimate, so it is kept here rather than
quietly replaced.
"""

import json
import os
import unittest

import _bootstrap  # noqa: F401

import secretscan

HERE = os.path.dirname(os.path.abspath(__file__))


def load_corpus(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        samples = json.load(fh)["samples"]
    # @@ 只是给 push protection 的分隔符，见语料的 encoding_note
    for s in samples:
        s["text"] = s["text"].replace("@@", "")
    return samples


def evaluate(samples):
    tp = fp = fn = tn = 0
    misses, false_alarms = [], []
    for s in samples:
        findings = secretscan.dedupe(secretscan.scan_text(s["text"]))
        hit = [f for f in findings if f.severity in ("critical", "warning")]
        if s["expect"] == "secret":
            if hit:
                tp += 1
            else:
                fn += 1
                misses.append(s["id"])
        else:
            if hit:
                fp += 1
                false_alarms.append((s["id"], [f.rule for f in hit]))
            else:
                tn += 1
    return tp, fp, fn, tn, misses, false_alarms


class TestEntropy(unittest.TestCase):
    def test_uniform_string_is_low_entropy(self):
        self.assertEqual(secretscan.shannon_entropy("aaaaaaaa"), 0.0)

    def test_two_symbols_is_one_bit(self):
        self.assertAlmostEqual(secretscan.shannon_entropy("abab"), 1.0, places=6)

    def test_random_base64_is_high(self):
        self.assertGreater(secretscan.shannon_entropy("Zx9Qm2Lp4Rv7Tn1Wz8Bd5Fh3Jc6Gy0K"), 4.5)

    def test_empty_is_zero(self):
        self.assertEqual(secretscan.shannon_entropy(""), 0.0)


class TestMasking(unittest.TestCase):
    def test_never_echoes_full_token(self):
        token = "ghp_" + "A" * 36
        masked = secretscan.mask(token)
        self.assertNotIn(token, masked)
        self.assertIn("40", masked)

    def test_short_token_still_masked(self):
        self.assertNotIn("abcdef", secretscan.mask("abcdef"))


class TestKnownShapes(unittest.TestCase):
    def test_vendor_prefix_wins_over_entropy(self):
        # An all-zero body has no entropy, yet a ghp_ prefix is still worth a
        # human look: it means someone pasted a token-shaped string.
        found = secretscan.scan_text("t = 'ghp_" + "0" * 36 + "'")
        self.assertTrue(any(f.severity == "critical" for f in found))

    def test_uuid_is_not_reported(self):
        found = secretscan.scan_text('id = "550e8400-e29b-41d4-a716-446655440000"')
        self.assertEqual([f for f in found if f.severity != "info"], [])

    def test_placeholder_suppressed(self):
        found = secretscan.scan_text('api_key = "YOUR_API_KEY_HERE"')
        self.assertEqual(found, [])

    def test_base64_of_prose_suppressed_without_context(self):
        found = secretscan.scan_text("VGhlIHF1aWNrIGJyb3duIGZveCBqdW1wcyBvdmVyIHRoZSBsYXp5IGRvZw==")
        self.assertEqual([f for f in found if f.severity != "info"], [])

    def test_context_lowers_the_bar(self):
        # Same token, different line context: silent alone, reported as a
        # warning when the line says it is a secret.
        token = "QmFzZTY0RW5jb2RlZFNlY3JldEZvclRlc3RpbmdPbmx5MTIz"
        self.assertFalse(
            [f for f in secretscan.scan_text(token) if f.severity == "warning"]
        )
        self.assertTrue(
            [f for f in secretscan.scan_text(f"client_secret: {token}") if f.severity == "warning"]
        )

    def test_data_uri_ignored(self):
        line = '<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">'
        self.assertEqual(secretscan.scan_text(line), [])


class TestCorpusHygiene(unittest.TestCase):
    """The fixtures must not contain literal vendor tokens.

    GitHub push protection matches partner patterns regardless of entropy, so a
    `ghp_` followed by 36 characters blocks the push and can notify the vendor.
    The corpus therefore stores `@@` after each vendor prefix and the loader
    strips it. This test keeps a future edit from pasting a real-looking token
    back into the fixtures.
    """

    def test_fixtures_contain_no_vendor_pattern_before_decoding(self):
        for name in ("secret_corpus.json", "secret_holdout.json"):
            with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
                raw = json.load(fh)
            for sample in raw["samples"]:
                found = [f for f in secretscan.scan_text(sample["text"])
                         if f.severity == "critical"]
                self.assertEqual(found, [], f"{name}/{sample['id']} 含字面量凭据：{found}")

    def test_loader_strips_the_separator(self):
        samples = load_corpus("secret_corpus.json")
        for sample in samples:
            self.assertNotIn("@@", sample["text"])


class TestCalibrationCorpus(unittest.TestCase):
    def test_precision_and_recall_floor(self):
        tp, fp, fn, tn, misses, false_alarms = evaluate(load_corpus("secret_corpus.json"))
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        # Pinned, not floored. SKILL.md quotes 1.000 for this corpus; a test that
        # accepts 0.90 would let the documentation drift silently, which is
        # exactly how the v1.1 accuracy claim went wrong.
        self.assertEqual(precision, 1.0, f"误报：{false_alarms}")
        self.assertEqual(recall, 1.0, f"漏报：{misses}")


class TestHoldoutCorpus(unittest.TestCase):
    def test_precision_and_recall_floor(self):
        tp, fp, fn, tn, misses, false_alarms = evaluate(load_corpus("secret_holdout.json"))
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        self.assertEqual(precision, 1.0, f"误报：{false_alarms}")
        self.assertEqual(recall, 1.0, f"漏报：{misses}")


if __name__ == "__main__":
    unittest.main()
