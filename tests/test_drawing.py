# -*- coding: utf-8 -*-
"""Rule-based drawing diagnosis: matching quality and failure modes."""

import contextlib
import io
import os
import unittest

import _bootstrap  # noqa: F401

import diagnose as drawing


class TestKnowledgeBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = drawing.load_knowledge()

    def test_has_errors(self):
        self.assertGreaterEqual(len(self.data["errors"]), 20)

    def test_ids_unique(self):
        ids = [e["id"] for e in self.data["errors"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_entry_has_required_fields(self):
        for entry in self.data["errors"]:
            for key in ("id", "category", "title", "symptoms", "cause", "fix", "severity"):
                self.assertIn(key, entry, f"{entry.get('id')} missing {key}")
            self.assertGreaterEqual(len(entry["symptoms"]), 3, f"{entry['id']} needs >=3 symptoms")
            self.assertIn(entry["severity"], ("high", "medium", "low"))

    def test_categories_match_definitions(self):
        known = set(self.data["categories"].keys())
        for entry in self.data["errors"]:
            self.assertIn(entry["category"], known)


class TestDiagnosisRanking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = drawing.load_knowledge()

    def test_rib_section_line_ranks_first(self):
        results = drawing.diagnose("剖视图里肋板画了剖面线", self.data, top_k=3)
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0]["entry"]["id"], "SE-01")

    def test_radius_missing_r(self):
        results = drawing.diagnose("半径漏写 R", self.data, top_k=3)
        self.assertGreater(len(results), 0)
        ids = [r["entry"]["id"] for r in results]
        self.assertIn("DI-02", ids)

    def test_unrelated_text_returns_nothing(self):
        results = drawing.diagnose("今天天气不错", self.data)
        self.assertEqual(results, [])

    def test_empty_query_returns_nothing(self):
        results = drawing.diagnose("", self.data)
        self.assertEqual(results, [])

    def test_top_k_is_respected(self):
        results = drawing.diagnose("剖视图 剖面线 公差 尺寸", self.data, top_k=2)
        self.assertLessEqual(len(results), 2)

    def test_results_sorted_by_score(self):
        results = drawing.diagnose("剖视图 剖面线 肋板 尺寸", self.data, top_k=5)
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))


class TestScoring(unittest.TestCase):
    def test_no_symptoms_scores_zero(self):
        score, matched = drawing.score([], "anything")
        self.assertEqual(score, 0.0)
        self.assertEqual(matched, [])

    def test_full_match_scores_high(self):
        symptoms = ["肋板", "剖面线"]
        score, matched = drawing.score(symptoms, "肋板画了剖面线")
        self.assertAlmostEqual(score, 1.0, places=4)
        self.assertEqual(len(matched), 2)

    def test_partial_match_scores_between(self):
        symptoms = ["肋板", "剖面线", "剖视"]
        score, _ = drawing.score(symptoms, "剖面线")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)

    def test_case_insensitive_for_latin(self):
        score, matched = drawing.score(["Ra"], "ra 值漏标")
        self.assertEqual(len(matched), 1)
        self.assertGreater(score, 0.0)


class TestKnowledgeLoading(unittest.TestCase):
    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            drawing.load_knowledge("does/not/exist.json")


class TestCliExitCodes(unittest.TestCase):
    """CLI paths are exercised with stdout captured.

    Without the redirect these tests dump the whole knowledge base into the
    test runner output, burying the summary line (CODE-REVIEW M4).
    """

    @staticmethod
    def _run(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = drawing.main(argv)
        return rc, buf.getvalue()

    def test_bad_knowledge_path_returns_2(self):
        rc, _ = self._run(["--symptom", "肋板", "--knowledge", "missing.json"])
        self.assertEqual(rc, 2)

    def test_list_command_succeeds(self):
        rc, out = self._run(["--list"])
        self.assertEqual(rc, 0)
        self.assertIn("知识库共", out)

    def test_unknown_category_reports_known_ones(self):
        data = drawing.load_knowledge()
        text = drawing.cmd_category(data, "not-a-category")
        self.assertIn("未找到类别", text)


if __name__ == "__main__":
    unittest.main()


class TestRetrievalQuality(unittest.TestCase):
    """Guard the retrieval floor.

    Query each entry with its own title and check where it lands. Substring
    matching on symptoms cannot separate entries that describe the same feature
    (SE-03 and SE-11 are both about cutting-plane symbols), so the floor is a
    measurable compromise rather than a perfect score.
    """

    def test_self_hit_rate(self):
        data = drawing.load_knowledge()
        entries = data["errors"]
        top1 = top3 = 0
        misses = []
        for entry in entries:
            hits = drawing.diagnose(entry["title"], data, top_k=3, min_score=0.0)
            ids = [h["entry"]["id"] for h in hits[:3]]
            if ids and ids[0] == entry["id"]:
                top1 += 1
            else:
                misses.append((entry["id"], ids[:2]))
            if entry["id"] in ids:
                top3 += 1
        self.assertGreaterEqual(top1, 50, f"首位命中下降：{top1}/{len(entries)}，例如 {misses[:5]}")
        self.assertGreaterEqual(top3, 54, f"前三命中下降：{top3}/{len(entries)}")
