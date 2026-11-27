# -*- coding: utf-8 -*-
"""Auditor correctness, including deliberate-failure fixtures."""

import os
import tempfile
import unittest

import _bootstrap  # noqa: F401

import audit


GOOD_SKILL = """---
name: demo-skill
description: 当用户需要演示时使用。触发词：演示、demo、样例。
---

# Demo

## 怎么用

运行 `scripts/run.py`。
"""


class TestFrontmatterParsing(unittest.TestCase):
    def test_parses_simple_keys(self):
        meta, body = audit.parse_frontmatter(GOOD_SKILL)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["name"], "demo-skill")
        self.assertIn("演示", meta["description"])
        self.assertIn("# Demo", body)

    def test_no_frontmatter_returns_none(self):
        meta, body = audit.parse_frontmatter("# Just a heading\n")
        self.assertIsNone(meta)
        self.assertEqual(body, "# Just a heading\n")

    def test_unterminated_frontmatter_returns_none(self):
        meta, _ = audit.parse_frontmatter("---\nname: x\n")
        self.assertIsNone(meta)

    def test_block_scalar(self):
        text = "---\nname: x\ndescription: >\n  第一行\n  第二行\n---\nbody\n"
        meta, _ = audit.parse_frontmatter(text)
        self.assertIn("第一行", meta["description"])
        self.assertIn("第二行", meta["description"])


class TestAuditGoodSkill(unittest.TestCase):
    def test_clean_skill_has_no_critical(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL)
            with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write("print('ok')\n")

            result = audit.audit_skill(skill_dir)
            counts = result.counts()
            self.assertEqual(counts.get("critical", 0), 0, result.sorted_issues())


class TestAuditFailures(unittest.TestCase):
    def test_missing_skill_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = audit.audit_skill(tmp)
            self.assertEqual(result.counts().get("critical"), 1)
            self.assertEqual(result.sorted_issues()[0].code, "A1")

    def test_missing_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write("# no frontmatter\n")
            result = audit.audit_skill(tmp)
            self.assertIn("A2", [i.code for i in result.issues])

    def test_name_directory_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "real-name")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A4", [i.code for i in result.issues])

    def test_broken_reference(self):
        body = GOOD_SKILL.replace("scripts/run.py", "scripts/missing.py")
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A7", [i.code for i in result.issues])

    def test_secret_detected(self):
        fake = "ghp_" + "A" * 36
        text = GOOD_SKILL + f"\n令牌：{fake}\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(text)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A8", [i.code for i in result.issues])

    def test_absolute_path_detected(self):
        text = GOOD_SKILL + "\n存到 C:\\Users\\someone\\out 下\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(text)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A9", [i.code for i in result.issues])

    def test_python_syntax_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL)
            with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n")
            result = audit.audit_skill(skill_dir)
            self.assertIn("A10", [i.code for i in result.issues])


class TestResourceGuards(unittest.TestCase):
    """Regression for CODE-REVIEW C3: size checks must precede file reads."""

    def test_oversized_single_file_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL)
            big = os.path.join(skill_dir, "scripts", "big.py")
            with open(big, "w", encoding="utf-8") as fh:
                fh.write("x = 1\n" * 200000)
            result = audit.audit_skill(skill_dir)
            codes = [i.code for i in result.issues]
            self.assertIn("A12", codes)
            # The oversized file must not be parsed; a syntax-clean filler file
            # would otherwise pass silently. A10 absent proves the skip worked.
            self.assertNotIn("A10", codes)

    def test_oversized_directory_aborts_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL)
            with open(os.path.join(skill_dir, "scripts", "huge.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n" * 400000)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A11", [i.code for i in result.issues])


class TestSeverityOrdering(unittest.TestCase):
    def test_critical_sorts_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(GOOD_SKILL.replace("scripts/run.py", "scripts/missing.py"))
            result = audit.audit_skill(skill_dir)
            order = [i.severity for i in result.sorted_issues()]
            ranks = [audit.SEVERITY_RANK[s] for s in order]
            self.assertEqual(ranks, sorted(ranks))


class TestRealSkillsInRepo(unittest.TestCase):
    """The three shipped skills must pass their own audit."""

    def test_all_shipped_skills_pass(self):
        root = os.path.join(_bootstrap.ROOT, "skills")
        for name in ("drawing-tutor", "vibration-zero", "skill-audit"):
            skill_dir = os.path.join(root, name)
            result = audit.audit_skill(skill_dir)
            criticals = [i for i in result.issues if i.severity == "critical"]
            self.assertEqual(criticals, [], f"{name}: {criticals}")


if __name__ == "__main__":
    unittest.main()
