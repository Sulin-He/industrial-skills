# -*- coding: utf-8 -*-
"""dynamic: command extraction, flag comparison, data-file parsing."""

import os
import tempfile
import unittest

import _bootstrap  # noqa: F401

import dynamic


SKILL = """---
name: demo-skill
description: 当用户需要演示时使用本技能。触发词：演示、demo、样例。
---

# Demo

```bash
python scripts/run.py --symptom "半径漏写R"
python scripts/run.py --json
```

```python
print("这段不是命令行，不应被当成脚本调用")
```
"""


class TestCommandExtraction(unittest.TestCase):
    def test_finds_python_invocations(self):
        cmds = dynamic.extract_commands(SKILL)
        self.assertEqual(len(cmds), 2)
        self.assertIn('scripts/run.py --symptom "半径漏写R"', cmds[0])

    def test_ignores_non_shell_fences(self):
        cmds = dynamic.extract_commands("```python\npython x.py\n```\n")
        self.assertEqual(cmds, [])

    def test_ignores_prose(self):
        self.assertEqual(dynamic.extract_commands("运行 python 脚本即可。"), [])


class TestDeclaredFlags(unittest.TestCase):
    def test_collects_option_strings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(
                    "import argparse\n"
                    "p = argparse.ArgumentParser()\n"
                    "p.add_argument('--top', '-t', type=int)\n"
                    "p.add_argument('--json', action='store_true')\n"
                )
            # Both spellings count. Reading only the first positional argument
            # made `--top` look undefined.
            self.assertEqual(dynamic.declared_flags(path), {"--top", "-t", "--json"})

    def test_broken_source_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n")
            self.assertEqual(dynamic.declared_flags(path), set())


class TestUndocumentedFlags(unittest.TestCase):
    SCRIPT = (
        "import argparse\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--real', action='store_true')\n"
    )

    def _run(self, usage):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "scripts"))
            with open(os.path.join(tmp, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(f"```bash\n{usage}\n```\n")
            with open(os.path.join(tmp, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write(self.SCRIPT)
            return dynamic.undocumented_flags(tmp, "```bash\n" + usage + "\n```\n")

    def test_detects_missing_flag(self):
        problems = self._run("python scripts/run.py --nope")
        self.assertEqual(len(problems), 1)
        self.assertIn("--nope", problems[0][3])

    def test_accepts_declared_flag(self):
        self.assertEqual(self._run("python scripts/run.py --real"), [])


class TestDataFiles(unittest.TestCase):
    def test_broken_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.json"), "w", encoding="utf-8") as fh:
                fh.write("{oops}")
            codes = [p[0] for p in dynamic.check_data_files(tmp)]
            self.assertIn("D4", codes)

    def test_broken_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.yaml"), "w", encoding="utf-8") as fh:
                fh.write("a: 1\na: 2\n")
            codes = [p[0] for p in dynamic.check_data_files(tmp)]
            self.assertIn("D5", codes)

    def test_healthy_files_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.json"), "w", encoding="utf-8") as fh:
                fh.write('{"a": 1}')
            with open(os.path.join(tmp, "b.yaml"), "w", encoding="utf-8") as fh:
                fh.write("a: 1\n")
            self.assertEqual(dynamic.check_data_files(tmp), [])


class TestSmoke(unittest.TestCase):
    def test_missing_script_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            _results, problems = dynamic.smoke_scripts(
                tmp, "```bash\npython scripts/nope.py\n```\n", timeout=5
            )
            self.assertEqual(problems[0][0], "D1")

    def test_healthy_script_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "scripts"))
            with open(os.path.join(tmp, "scripts", "run.py"), "w", encoding="utf-8") as fh:
                fh.write("import argparse\nargparse.ArgumentParser().parse_args()\n")
            results, problems = dynamic.smoke_scripts(
                tmp, "```bash\npython scripts/run.py --help\n```\n", timeout=20
            )
            self.assertEqual(problems, [])
            self.assertEqual(results[0]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
