# -*- coding: utf-8 -*-
"""drawing-tutor inspection protocol: schema, validation, rules."""

import json
import os
import sys
import tempfile
import unittest

import _bootstrap  # noqa: F401

SKILL_DIR = os.path.join(_bootstrap.ROOT, "skills", "drawing-tutor")

# 脚本按路径加载。它曾经叫 inspect.py，与标准库同名，一 import 就拿错模块。
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "dt_check_drawing", os.path.join(SKILL_DIR, "scripts", "check_drawing.py")
)
inspect_cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inspect_cli)


def base_observations():
    return {key: None for key in inspect_cli.field_index(inspect_cli.load_fields())}


class TestFieldSchema(unittest.TestCase):
    def test_every_field_has_a_question_and_type(self):
        fields = inspect_cli.load_fields()
        for section in fields["sections"]:
            self.assertIn("why", section)
            for spec in section["fields"]:
                self.assertIn(spec["type"], ("bool", "enum", "list", "list_number", "string"))
                self.assertTrue(spec["question"], spec["key"])
                if spec["type"] in ("enum", "list"):
                    self.assertTrue(spec["values"], spec["key"])

    def test_template_covers_every_field(self):
        fields = inspect_cli.load_fields()
        index = inspect_cli.field_index(fields)
        self.assertEqual(set(inspect_cli.template(fields)), set(index))


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.index = inspect_cli.field_index(inspect_cli.load_fields())

    def test_wrong_bool_type_is_an_error(self):
        errors, _ = inspect_cli.validate({"ribs_hatched": "yes"}, self.index)
        self.assertTrue(errors)

    def test_unknown_enum_value_is_an_error(self):
        errors, _ = inspect_cli.validate({"projection": "second"}, self.index)
        self.assertTrue(errors)

    def test_unknown_field_is_only_a_warning(self):
        errors, warnings = inspect_cli.validate({"ribs_hatched": True, "ribs_hatch": True}, self.index)
        self.assertEqual(errors, [])
        self.assertTrue(any("未知字段" in w for w in warnings))

    def test_null_is_allowed_and_warned(self):
        errors, warnings = inspect_cli.validate({"ribs_hatched": None}, self.index)
        self.assertEqual(errors, [])
        self.assertTrue(warnings)


class TestRuleCoverage(unittest.TestCase):
    """Every knowledge entry must be reachable from the checklist."""

    def test_all_entries_have_detect_rules(self):
        rules = [r for r in inspect_cli.load_rules() if r["kind"] == "defect"]
        codes = {r["code"] for r in rules}
        with open(os.path.join(SKILL_DIR, "references", "errors.json"), encoding="utf-8") as fh:
            entries = {e["id"] for e in json.load(fh)["errors"]}
        self.assertEqual(codes, entries)

    def test_rules_reference_real_fields(self):
        index = inspect_cli.field_index(inspect_cli.load_fields())
        for rule in inspect_cli.load_rules():
            for cond in rule["detect"].get("all", []) + rule["detect"].get("any", []):
                self.assertIn(cond["field"], index, rule["code"])


class TestEndToEndSamples(unittest.TestCase):
    def _run(self, name):
        path = os.path.join(SKILL_DIR, "references", "samples", name)
        observations = inspect_cli._load(path)
        errors, _warnings = inspect_cli.validate(
            observations, inspect_cli.field_index(inspect_cli.load_fields())
        )
        self.assertEqual(errors, [])
        return inspect_cli.evaluate(observations, inspect_cli.load_rules())

    def test_section_sample_triggers_rib_hatching(self):
        codes = {r["code"] for r in self._run("obs_01_gb_section.json")}
        self.assertIn("SE-01", codes)
        self.assertIn("SE-02", codes)
        self.assertIn("DI-01", codes)

    def test_imported_drawing_triggers_cross_system_rules(self):
        codes = {r["code"] for r in self._run("obs_02_asme_imported.json")}
        self.assertIn("DIV-01", codes)   # 第三角投影
        self.assertIn("DIV-02", codes)   # 对称度在 ASME 2018 已删除
        self.assertIn("DIV-03", codes)   # 英寸图纸，粗糙度数值需按 µin 读

    def test_clean_sample_triggers_nothing(self):
        triggered = self._run("obs_03_clean.json")
        self.assertEqual(triggered, [])


class TestCleanDrawingDoesNotTrip(unittest.TestCase):
    def test_all_good_values_are_silent(self):
        obs = base_observations()
        obs.update(
            {
                "standard_system": "GB",
                "projection": "first",
                "units": "mm",
                "views_aligned_length": True,
                "views_aligned_height": True,
                "views_aligned_width": True,
                "visible_edges_dashed": False,
                "centerlines_missing": False,
                "intersection_simplified": False,
                "ribs_hatched": False,
                "hatch_inconsistent": False,
                "cutting_arrow_wrong": False,
                "half_section_wavy": False,
                "local_section_wavy_bad": False,
                "hidden_edges_missing": False,
                "removed_section_position": False,
                "coincident_section_thick": False,
                "tolerance_code_mismatch": False,
                "fit_order_reversed": False,
                "gdt_frame_order_wrong": False,
                "datum_not_aligned": False,
                "gdt_symbols_used": ["flatness"],
                "dim_text_crossed": False,
                "radius_prefix_missing": False,
                "dim_chain_closed": False,
                "extension_line_no_gap": False,
                "surface_symbol_direction_wrong": False,
                "unified_note_position_wrong": False,
                "surface_roughness_values": [1.6],
                "general_tolerance_note": "GB/T 1804-m",
            }
        )
        self.assertEqual(inspect_cli.evaluate(obs, inspect_cli.load_rules()), [])


class TestInsufficientEvidence(unittest.TestCase):
    """A nearly empty checklist must not read as "no errors"."""

    def _run_cli(self, observations):
        import json as _json
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "obs.json")
            with open(path, "w", encoding="utf-8") as fh:
                _json.dump(observations, fh, ensure_ascii=False)
            return subprocess.run(
                [sys.executable, os.path.join(SKILL_DIR, "scripts", "check_drawing.py"),
                 "--input", path],
                capture_output=True, text=True, encoding="utf-8",
            )

    def test_three_fields_is_not_a_verdict(self):
        proc = self._run_cli({"standard_system": "GB", "projection": "first", "units": "mm"})
        self.assertEqual(proc.returncode, 4)
        self.assertIn("证据不足", proc.stdout)

    def test_full_checklist_returns_a_verdict(self):
        path = os.path.join(SKILL_DIR, "references", "samples", "obs_03_clean.json")
        obs = inspect_cli._load(path)
        proc = self._run_cli(obs)
        self.assertEqual(proc.returncode, 0)

    def test_samples_clear_the_threshold(self):
        for name in ("obs_01_gb_section.json", "obs_02_asme_imported.json", "obs_03_clean.json"):
            obs = inspect_cli._load(os.path.join(SKILL_DIR, "references", "samples", name))
            index = inspect_cli.field_index(inspect_cli.load_fields())
            answered = sum(1 for key in index if obs.get(key) is not None)
            self.assertGreaterEqual(answered, 18, name)


if __name__ == "__main__":
    unittest.main()
