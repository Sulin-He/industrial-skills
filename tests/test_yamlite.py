# -*- coding: utf-8 -*-
"""yamlite correctness: 60 hand cases, error cases, and a differential fuzz.

The differential section needs PyYAML as an oracle. It is a development-only
dependency: when PyYAML is not importable the class skips itself and the rest of
the suite still runs. Nothing in the shipped tool imports yaml.
"""

import os
import random
import string
import sys
import unittest

import _bootstrap  # noqa: F401

import yamlite


# (name, source, expected). Errors are listed separately.
CASES = [
    ("int", "a: 42", {"a": 42}),
    ("float", "a: 3.5", {"a": 3.5}),
    ("bool-true", "a: true", {"a": True}),
    ("bool-false", "a: False", {"a": False}),
    ("null-tilde", "a: ~", {"a": None}),
    ("null-empty", "a:", {"a": None}),
    ("null-word", "a: null", {"a": None}),
    ("empty-string", 'a: ""', {"a": ""}),
    ("colon-in-quotes", 'a: "x: y"', {"a": "x: y"}),
    ("single-quote-escape", "a: 'it''s'", {"a": "it's"}),
    ("double-quote-escape", 'a: "say \\"hi\\""', {"a": 'say "hi"'}),
    ("unicode", "a: 公差与配合", {"a": "公差与配合"}),
    ("hex-int", "a: 0xff", {"a": 255}),
    ("leading-zero", "a: 007", {"a": 7}),
    ("negative", "a: -17", {"a": -17}),
    ("scientific", "a: 1.5e3", {"a": 1500.0}),
    ("nested-map", "a:\n  b: 1", {"a": {"b": 1}}),
    ("deep-map", "a:\n  b:\n    c:\n      d: 1", {"a": {"b": {"c": {"d": 1}}}}),
    ("seq-scalars", "a:\n  - 1\n  - 2", {"a": [1, 2]}),
    ("seq-same-indent", "a:\n- 1\n- 2", {"a": [1, 2]}),
    ("seq-of-maps", "a:\n  - n: 1\n    v: 2\n  - n: 3\n    v: 4",
     {"a": [{"n": 1, "v": 2}, {"n": 3, "v": 4}]}),
    ("seq-of-seqs", "a:\n  - - 1\n    - 2", {"a": [[1, 2]]}),
    ("seq-inline-nested", "a:\n- - - 1", {"a": [[[1]]]}),
    ("seq-of-block", "a:\n  - |\n    第一行\n    第二行", {"a": ["第一行\n第二行"]}),
    ("block-literal", "a: |\n  l1\n  l2", {"a": "l1\nl2"}),
    ("block-strip", "a: |-\n  l1\n  l2", {"a": "l1\nl2"}),
    ("block-folded", "a: >\n  l1\n  l2", {"a": "l1 l2"}),
    ("block-folded-blank", "a: >\n  l1\n\n  l2", {"a": "l1\nl2"}),
    ("block-hash-is-text", "a: |\n  # 不是注释", {"a": "# 不是注释"}),
    ("comment-trailing", "a: 1  # 说明\nb: 2", {"a": 1, "b": 2}),
    ("comment-full-line", "# 抬头\na: 1", {"a": 1}),
    ("hash-in-quotes", "a: 'x # y'", {"a": "x # y"}),
    ("url-value", "a: http://example.com/x?y=1", {"a": "http://example.com/x?y=1"}),
    ("flow-seq", "a: [1, 2, 3]", {"a": [1, 2, 3]}),
    ("flow-map", "a: {x: 1, y: two}", {"a": {"x": 1, "y": "two"}}),
    ("flow-nested", "a: [1, {b: 2}, 3]", {"a": [1, {"b": 2}, 3]}),
    ("anchor-alias", "a: &x hello\nb: *x", {"a": "hello", "b": "hello"}),
    ("plain-multiline", "a: one two\n  three four", {"a": "one two three four"}),
    ("plain-multiline-blank", "a: one\n\n  two", {"a": "one\ntwo"}),
    ("quoted-multiline-single", "a: 'one\n  two'", {"a": "one two"}),
    ("quoted-multiline-double", 'a: "one\n  two"', {"a": "one two"}),
    ("tag-str", "a: !!str 123", {"a": "123"}),
    ("tag-int", "a: !!int 0x10", {"a": 16}),
    ("key-with-space", "'a b': 1", {"a b": 1}),
    ("yes-is-string", "a: yes", {"a": "yes"}),
    ("on-is-string", "a: on", {"a": "on"}),
    ("date-is-string", "a: 2026-11-28", {"a": "2026-11-28"}),
    ("bare-scalar-doc", "a:b", "a:b"),
    ("doc-marker", "---\na: 1", {"a": 1}),
    ("crlf", "a: 1\r\nb: 2", {"a": 1, "b": 2}),
]

ERRORS = [
    ("duplicate-key", "a: 1\na: 2"),
    ("tab-indent", "a:\n\tb: 1"),
    ("unclosed-quote", 'a: "oops'),
    ("bad-indent", "a: 1\n   b: 2"),
    ("flow-unclosed", "a: [1, 2"),
    ("unknown-anchor", "a: *nope"),
    ("trailing-content", "a: 1\nb"),
]


class TestHandCases(unittest.TestCase):
    def test_parses(self):
        for name, src, want in CASES:
            with self.subTest(case=name):
                self.assertEqual(yamlite.loads(src), want, src)

    def test_errors_raise_with_line(self):
        for name, src in ERRORS:
            with self.subTest(case=name):
                with self.assertRaises(yamlite.YamlError) as ctx:
                    yamlite.loads(src)
                self.assertIsInstance(ctx.exception.line, int)


class TestEmptyInputs(unittest.TestCase):
    def test_empty_string(self):
        self.assertIsNone(yamlite.loads(""))

    def test_only_comments(self):
        self.assertIsNone(yamlite.loads("# 只有注释\n"))

    def test_only_document_marker(self):
        self.assertIsNone(yamlite.loads("---\n"))


class TestFrontmatter(unittest.TestCase):
    def test_basic(self):
        meta, body = yamlite.loads_frontmatter("---\nname: x\n---\n正文\n")
        self.assertEqual(meta, {"name": "x"})
        self.assertEqual(body.strip(), "正文")

    def test_block_scalar_description(self):
        src = "---\nname: x\ndescription: >\n  第一段\n  第二段\n---\n"
        meta, _ = yamlite.loads_frontmatter(src)
        self.assertEqual(meta["description"], "第一段 第二段")

    def test_nested(self):
        src = "---\nname: x\nmeta:\n  tags:\n    - a\n    - b\n---\n"
        meta, _ = yamlite.loads_frontmatter(src)
        self.assertEqual(meta["meta"]["tags"], ["a", "b"])

    def test_missing_close_raises(self):
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads_frontmatter("---\nname: x\n")

    def test_non_mapping_raises(self):
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads_frontmatter("---\n- a\n- b\n---\n")

    def test_no_frontmatter(self):
        meta, body = yamlite.loads_frontmatter("# 标题\n")
        self.assertIsNone(meta)
        self.assertEqual(body, "# 标题\n")

    def test_bom_is_stripped(self):
        meta, _ = yamlite.loads_frontmatter("\ufeff---\nname: x\n---\n")
        self.assertEqual(meta, {"name": "x"})


# --- differential fuzz against PyYAML (development oracle only) --------------

def _try_import_yaml():
    """PyYAML is an optional development oracle, never a runtime dependency.

    Point YAMLITE_ORACLE at a directory containing PyYAML to enable the
    differential test; otherwise the class skips.
    """
    oracle = os.environ.get("YAMLITE_ORACLE")
    if oracle and oracle not in sys.path:
        sys.path.insert(0, oracle)
    try:
        import yaml  # noqa: F401
        return yaml
    except ImportError:
        return None


class TestDifferential(unittest.TestCase):
    """Round-trip: dump with PyYAML, parse with yamlite, compare."""

    WORDS = ["name", "desc", "版本", "a-b", "k_1", "x.y", "工具", "trigger"]

    def setUp(self):
        self.yaml = _try_import_yaml()
        if self.yaml is None:
            self.skipTest("PyYAML 不在 sys.path 中，跳过差分测试")

    def _scalar(self, rng):
        kind = rng.choice(["int", "float", "bool", "str", "cn", "none", "quoted", "special"])
        if kind == "int":
            return rng.randint(-999, 9999)
        if kind == "float":
            return round(rng.uniform(-10, 10), rng.randint(0, 5))
        if kind == "bool":
            return rng.choice([True, False])
        if kind == "str":
            return "".join(rng.choice(string.ascii_letters) for _ in range(rng.randint(1, 12)))
        if kind == "cn":
            return "".join(rng.choice("制图公差轴承故障诊断") for _ in range(rng.randint(1, 6)))
        if kind == "none":
            return None
        if kind == "quoted":
            return rng.choice(["has: colon", "it's fine", 'say "hi"', "# not comment", "  pad  "])
        return rng.choice(["http://x/y", "a:b", "-l", ">", "|"])

    def _value(self, rng, depth=0):
        r = rng.random()
        if depth >= 3 or r < 0.55:
            return self._scalar(rng)
        if r < 0.78:
            return [self._value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
        return {rng.choice(self.WORDS) + str(i): self._value(rng, depth + 1)
                for i in range(rng.randint(1, 4))}

    def test_random_documents_roundtrip(self):
        rng = random.Random(20261128)
        for trial in range(200):
            doc = {rng.choice(self.WORDS) + str(i): self._value(rng) for i in range(rng.randint(1, 4))}
            text = self.yaml.safe_dump(doc, allow_unicode=True, default_flow_style=False,
                                       sort_keys=False)
            with self.subTest(trial=trial):
                self.assertEqual(yamlite.loads(text), doc, text)


class TestHardening(unittest.TestCase):
    """Regressions for the v1.1 review. Each one used to be a crash or a wrong answer."""

    def test_tab_inside_block_scalar_is_text(self):
        src = "a: |\n  " + chr(9) + "带 Tab 的内容\n"
        self.assertEqual(yamlite.loads(src), {"a": chr(9) + "带 Tab 的内容\n"})

    def test_tab_in_indentation_still_rejected(self):
        src = "a:" + chr(10) + chr(9) + "b: 1" + chr(10)
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads(src)

    def test_anchor_on_block_mapping(self):
        src = "a: &x\n  b: 1\nc: *x\n"
        self.assertEqual(yamlite.loads(src), {"a": {"b": 1}, "c": {"b": 1}})

    def test_anchor_on_block_sequence(self):
        src = "a: &x\n  - 1\n  - 2\nc: *x\n"
        self.assertEqual(yamlite.loads(src), {"a": [1, 2], "c": [1, 2]})

    def test_deep_nesting_raises_yaml_error_not_recursion(self):
        src = "".join("  " * i + f"k{i}:\n" for i in range(600))
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads(src)

    def test_nesting_within_limit_still_parses(self):
        depth = 50
        src = "".join("  " * i + f"k{i}:\n" for i in range(depth)) + "  " * depth + "leaf: 1\n"
        parsed = yamlite.loads(src)
        node = parsed
        for i in range(depth):
            node = node[f"k{i}"]
        self.assertEqual(node["leaf"], 1)

    def test_flow_mapping_duplicate_key_rejected(self):
        with self.assertRaises(yamlite.YamlError):
            yamlite.loads("a: {x: 1, x: 2}\n")


if __name__ == "__main__":
    unittest.main()
