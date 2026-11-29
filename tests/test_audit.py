# -*- coding: utf-8 -*-
"""Auditor correctness, including deliberate-failure fixtures."""

import os
import tempfile
import unittest

import _bootstrap  # noqa: F401

import audit
import yamlite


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
        meta, body = yamlite.loads_frontmatter(GOOD_SKILL)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["name"], "demo-skill")
        self.assertIn("演示", meta["description"])
        self.assertIn("# Demo", body)

    def test_no_frontmatter_returns_none(self):
        meta, body = yamlite.loads_frontmatter("# Just a heading\n")
        self.assertIsNone(meta)
        self.assertEqual(body, "# Just a heading\n")

    def test_unterminated_frontmatter_is_loud(self):
        """An open frontmatter block is a real defect, not a missing block.

        The old parser returned None and the audit reported 'missing
        frontmatter', which pointed the author at the wrong fix.
        """
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads_frontmatter("---\nname: x\n")

    def test_block_scalar(self):
        text = "---\nname: x\ndescription: >\n  第一行\n  第二行\n---\nbody\n"
        meta, _ = yamlite.loads_frontmatter(text)
        self.assertIn("第一行", meta["description"])
        self.assertIn("第二行", meta["description"])

    def test_nested_structure_survives(self):
        meta, _ = yamlite.loads_frontmatter(
            "---\nname: x\ndescription: y\nmeta:\n  tags:\n    - 制图\n    - 公差\n---\n"
        )
        self.assertEqual(meta["meta"]["tags"], ["制图", "公差"])

    def test_quoted_value_keeps_colon(self):
        meta, _ = yamlite.loads_frontmatter(
            '---\nname: x\ndescription: "工具: 是的"\n---\n'
        )
        self.assertEqual(meta["description"], "工具: 是的")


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
                fh.write("x = 1\n" * 800000)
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


class TestInlineIgnore(unittest.TestCase):
    """A8 and A9 must be suppressible per line, or the tool punishes documentation."""

    def _skill(self, body: str) -> str:
        return GOOD_SKILL + "\n" + body + "\n"

    def test_ignore_suppresses_secret_on_that_line(self):
        fake = "ghp_" + "A" * 36
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(self._skill(f'pattern = "{fake}"  # audit:ignore A8'))
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("A8", [i.code for i in result.issues])

    def test_ignore_does_not_leak_to_next_line(self):
        fake = "ghp_" + "A" * 36
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(self._skill(f"# audit:ignore A8\n真家伙 {fake}"))
            result = audit.audit_skill(skill_dir)
            self.assertIn("A8", [i.code for i in result.issues])


class TestFrontmatterDefects(unittest.TestCase):
    def test_duplicate_key_reports_a14(self):
        text = "---\nname: demo-skill\nname: other\ndescription: 当用户需要演示时使用至少六十个字符的说明文字以便通过长度检查\n---\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(text)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A14", [i.code for i in result.issues])

    def test_numeric_name_reports_a3(self):
        text = "---\nname: 123\ndescription: 当用户需要演示时使用至少六十个字符的说明文字以便通过长度检查\n---\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(text)
            result = audit.audit_skill(skill_dir)
            a3 = [i for i in result.issues if i.code == "A3"]
            self.assertTrue(any("类型" in i.message for i in a3), a3)


class TestFlagConsistency(unittest.TestCase):
    """A13: a flag printed in SKILL.md that argparse does not define."""

    SCRIPT = (
        "import argparse\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--real', action='store_true')\n"
        "p.add_argument('--json', action='store_true')\n"
        "p.parse_args()\n"
    )

    def _run(self, usage: str):
        body = GOOD_SKILL + f"\n```bash\npython {usage}\n```\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write(self.SCRIPT)
            return audit.audit_skill(skill_dir)

    def test_undocumented_flag_is_flagged(self):
        result = self._run("scripts/run.py --bogus")
        self.assertIn("A13", [i.code for i in result.issues])

    def test_declared_flags_pass(self):
        result = self._run("scripts/run.py --real --json")
        self.assertNotIn("A13", [i.code for i in result.issues])


class TestDynamicChecks(unittest.TestCase):
    def _skill(self, tmp, script_body: str, usage: str):
        skill_dir = os.path.join(tmp, "demo-skill")
        os.makedirs(os.path.join(skill_dir, "scripts"), exist_ok=True)
        with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(GOOD_SKILL + f"\n```bash\n{usage}\n```\n")
        with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as fh:
            fh.write(script_body)
        return skill_dir

    def test_static_run_does_not_execute(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, "executed")
            script = (
                "open(%r, 'w').write('x')\n"
                "raise SystemExit(3)\n" % marker
            )
            skill_dir = self._skill(tmp, script, "python scripts/run.py --help")
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("D1", [i.code for i in result.issues])
            self.assertFalse(os.path.exists(marker), "静态模式不应执行目标脚本")

    def test_dynamic_runs_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, "raise SystemExit(3)\n", "python scripts/run.py --help")
            result = audit.audit_skill(skill_dir, run_dynamic=True)
            self.assertIn("D1", [i.code for i in result.issues])

    def test_dynamic_accepts_healthy_script(self):
        body = "import argparse\nargparse.ArgumentParser().parse_args()\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body, "python scripts/run.py --help")
            result = audit.audit_skill(skill_dir, run_dynamic=True)
            self.assertNotIn("D1", [i.code for i in result.issues])
            self.assertTrue(result.stats.get("smoke"))

    def test_broken_json_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, "print('ok')\n", "python scripts/run.py --help")
            with open(os.path.join(skill_dir, "references.json"), "w", encoding="utf-8") as fh:
                fh.write("{not json}")
            result = audit.audit_skill(skill_dir, run_dynamic=True)
            self.assertIn("D4", [i.code for i in result.issues])


class TestReferenceScanning(unittest.TestCase):
    """Regression for CODE-REVIEW M1: a URL containing scripts/ is not a local file."""

    def test_url_reference_is_not_reported_missing(self):
        body = GOOD_SKILL + "\n参考 https://github.com/foo/bar/blob/main/scripts/run.py\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write("print('ok')\n")
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("A7", [i.code for i in result.issues])

    def test_real_missing_reference_still_reported(self):
        body = GOOD_SKILL.replace("scripts/run.py", "scripts/absent.py")
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "demo-skill")
            os.makedirs(skill_dir)
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A7", [i.code for i in result.issues])


class TestHardening(unittest.TestCase):
    """Regressions for the v1.1 review: inputs that used to crash or lie."""

    def _skill(self, tmp, body, extra_files=None):
        skill_dir = os.path.join(tmp, "demo-skill")
        os.makedirs(skill_dir, exist_ok=True)
        with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(body)
        for name, content in (extra_files or {}).items():
            path = os.path.join(skill_dir, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            mode = "wb" if isinstance(content, bytes) else "w"
            with open(path, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as fh:
                fh.write(content)
        return skill_dir

    def test_deep_nesting_is_reported_not_crashed(self):
        body = (
            "---\nname: demo-skill\n"
            "description: 当用户需要演示时使用本技能的说明文字要够六十个字符以上才能通过长度检查\n"
            + "".join("  " * i + f"k{i}:\n" for i in range(600))
            + "---\n正文\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            result = audit.audit_skill(skill_dir)   # 不应抛 RecursionError
            self.assertIn("A2", [i.code for i in result.issues])

    def test_oversized_skill_md_refused_before_read(self):
        body = GOOD_SKILL + "填充。" * (600 * 1024)
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            result = audit.audit_skill(skill_dir)
            codes = {i.code: i.severity for i in result.issues}
            self.assertEqual(codes.get("A12"), "critical")

    def test_incomplete_scan_is_critical(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(
                tmp, GOOD_SKILL, {"a_big.bin": b"\0" * (5 * 1024 * 1024)}
            )
            with open(os.path.join(skill_dir, "z_secret.md"), "w", encoding="utf-8") as fh:
                fh.write("ghp_" + "A" * 36 + "\n")
            result = audit.audit_skill(skill_dir)
            a11 = [i for i in result.issues if i.code == "A11"]
            self.assertTrue(a11)
            self.assertEqual(a11[0].severity, "critical")
            self.assertIn("未", a11[0].message)

    def test_reference_outside_skill_dir_rejected(self):
        body = GOOD_SKILL + "\n参考 ../references/outside.json\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            with open(os.path.join(tmp, "outside.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            result = audit.audit_skill(skill_dir)
            messages = [i.message for i in result.issues if i.code == "A7"]
            self.assertTrue(any("越出" in m for m in messages), messages)

    def test_batch_survives_a_crashing_target(self):
        original = audit.audit_skill
        calls = {"n": 0}

        def boom(target, run_dynamic=False):
            calls["n"] += 1
            raise RuntimeError("模拟内部错误")

        with tempfile.TemporaryDirectory() as tmp:
            self._skill(tmp, GOOD_SKILL)
            audit.audit_skill = boom
            try:
                from contextlib import redirect_stdout
                import io as _io

                buf = _io.StringIO()
                with redirect_stdout(buf):
                    code = audit.main([tmp, "--recursive"])
            finally:
                audit.audit_skill = original

            # 一个技能崩了，整批不能跟着崩；必须报成 A0 critical 并退出 1
            self.assertEqual(code, 1)
            self.assertIn("A0", buf.getvalue())
            self.assertEqual(calls["n"], 1)


class TestRulePlugins(unittest.TestCase):
    """The plugin mechanism, and the two rules that ship with it."""

    def _skill(self, tmp, body, **files):
        skill_dir = os.path.join(tmp, "demo-skill")
        os.makedirs(skill_dir, exist_ok=True)
        with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(body)
        for name, content in files.items():
            path = os.path.join(skill_dir, name.replace("__", "/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return skill_dir

    def test_plugins_are_loaded(self):
        plugins = [p for p in audit.load_rule_plugins() if not isinstance(p, tuple)]
        codes = {p.CODE for p in plugins}
        self.assertIn("A16", codes)
        self.assertIn("A17", codes)

    def test_todo_in_prose_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, GOOD_SKILL + "\n这一段 TODO 补图\n")
            result = audit.audit_skill(skill_dir)
            self.assertIn("A16", [i.code for i in result.issues])

    def test_todo_inside_a_code_fence_is_ignored(self):
        body = GOOD_SKILL + "\n```python\n# TODO: 示例里的待办\n```\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("A16", [i.code for i in result.issues])

    def test_large_reference_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(
                tmp, GOOD_SKILL, references__big="x" * (300 * 1024)
            )
            result = audit.audit_skill(skill_dir)
            self.assertIn("A17", [i.code for i in result.issues])

    def test_small_reference_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, GOOD_SKILL, references__small="x" * 1024)
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("A17", [i.code for i in result.issues])

    def test_plugin_issue_can_be_exempted_per_line(self):
        body = GOOD_SKILL + "\n这一行写 TODO 是故意的 <!-- audit:ignore A16 -->\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            result = audit.audit_skill(skill_dir)
            self.assertNotIn("A16", [i.code for i in result.issues])

    def test_exemption_stays_on_its_own_line(self):
        body = GOOD_SKILL + "\n<!-- audit:ignore A16 -->\n下一行 TODO 仍然要报\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, body)
            result = audit.audit_skill(skill_dir)
            self.assertIn("A16", [i.code for i in result.issues])

    def test_broken_plugin_is_reported_not_skipped(self):
        original = audit._RULE_CACHE
        audit._RULE_CACHE = [("__error__", "bad_rule.py", "SyntaxError: 假的")]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                skill_dir = self._skill(tmp, GOOD_SKILL)
                result = audit.audit_skill(skill_dir)
                codes = [i.code for i in result.issues]
                self.assertIn("A0", codes)
            where = [i.location for i in result.issues if i.code == "A0"]
            self.assertTrue(any("bad_rule.py" in w for w in where), where)
        finally:
            audit._RULE_CACHE = original

    def test_rules_dir_inside_the_audited_skill_is_not_executed(self):
        """Plugins come from the auditor's directory, never from its input."""
        evil = "raise SystemExit('should not run')\n"
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = self._skill(tmp, GOOD_SKILL, rules__evil=evil)
            result = audit.audit_skill(skill_dir)   # 不应执行 evil.py
            self.assertNotIn("A0", [i.code for i in result.issues])


class TestRealSkillsInRepo(unittest.TestCase):
    """The three shipped skills must pass their own audit."""

    def test_all_shipped_skills_pass(self):
        root = os.path.join(_bootstrap.ROOT, "skills")
        for name in ("drawing-tutor", "vibration-zero", "skill-audit"):
            skill_dir = os.path.join(root, name)
            result = audit.audit_skill(skill_dir)
            criticals = [i for i in result.issues if i.severity == "critical"]
            self.assertEqual(criticals, [], f"{name}: {criticals}")

    def test_all_shipped_skills_pass_dynamic(self):
        root = os.path.join(_bootstrap.ROOT, "skills")
        for name in ("drawing-tutor", "vibration-zero", "skill-audit"):
            skill_dir = os.path.join(root, name)
            result = audit.audit_skill(skill_dir, run_dynamic=True)
            criticals = [i for i in result.issues if i.severity == "critical"]
            self.assertEqual(criticals, [], f"{name}: {criticals}")


if __name__ == "__main__":
    unittest.main()
