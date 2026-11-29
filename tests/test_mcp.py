# -*- coding: utf-8 -*-
"""MCP server: protocol shape and tool behaviour.

The server is what makes these tools reachable from Codex and DeepSeek Harness,
neither of which reads SKILL.md. A protocol mistake here means the tool silently
disappears from the host's catalogue, so the shape is asserted directly.
"""

import importlib.util
import json
import os
import unittest

import _bootstrap  # noqa: F401

SERVER = os.path.join(_bootstrap.ROOT, "mcp", "server.py")

_spec = importlib.util.spec_from_file_location("ii_mcp_server", SERVER)
server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server)


def call(name, arguments):
    resp = server.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
         "params": {"name": name, "arguments": arguments}}
    )
    return resp, json.loads(resp["result"]["content"][0]["text"])


class TestHandshake(unittest.TestCase):
    def test_initialize_echoes_a_known_protocol(self):
        resp = server.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "1"}}}
        )
        result = resp["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["serverInfo"]["name"], "industrial-skills")
        self.assertTrue(result["instructions"])

    def test_unknown_protocol_falls_back(self):
        resp = server.handle(
            {"jsonrpc": "2.0", "id": 2, "method": "initialize",
             "params": {"protocolVersion": "1999-01-01"}}
        )
        self.assertIn(resp["result"]["protocolVersion"], server.PROTOCOL_VERSIONS)

    def test_notification_has_no_response(self):
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_ping(self):
        self.assertEqual(server.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"], {})

    def test_unknown_method_is_an_error(self):
        resp = server.handle({"jsonrpc": "2.0", "id": 4, "method": "does/not/exist"})
        self.assertEqual(resp["error"]["code"], -32601)


class TestToolCatalogue(unittest.TestCase):
    def test_five_tools_with_schemas(self):
        resp = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(
            names,
            {"drawing_search", "drawing_check", "drawing_standards",
             "vibration_diagnose", "skill_audit"},
        )
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["description"])

    def test_every_tool_is_callable(self):
        sample = "\n".join(f"{0.01 * ((i % 13) - 6):.6f}" for i in range(2048))
        cases = {
            "drawing_search": {"symptom": "肋板画了剖面线"},
            "drawing_check": {"observations": {"ribs_hatched": True}},
            "drawing_standards": {"divergence_id": "DIV-01"},
            "vibration_diagnose": {"csv": sample, "fs": 12000, "rpm": 1797},
            "skill_audit": {"path": os.path.join(_bootstrap.ROOT, "skills", "skill-audit")},
        }
        for name, args in cases.items():
            with self.subTest(tool=name):
                resp, payload = call(name, args)
                self.assertFalse(resp["result"]["isError"], payload)
                self.assertNotIn("error", payload)


class TestToolBehaviour(unittest.TestCase):
    def test_search_returns_entry_fields(self):
        _, payload = call("drawing_search", {"symptom": "半剖用了波浪线"})
        self.assertGreater(payload["count"], 0)
        first = payload["results"][0]
        for key in ("id", "title", "cause", "fix", "standard", "severity"):
            self.assertIn(key, first)
        self.assertEqual(first["id"], "SE-04")

    def test_search_rejects_non_matching_text_gracefully(self):
        _, payload = call("drawing_search", {"symptom": "今天天气不错"})
        self.assertEqual(payload["count"], 0)

    def test_check_refuses_when_evidence_is_thin(self):
        _, payload = call("drawing_check", {"observations": {"ribs_hatched": True}})
        self.assertEqual(payload["verdict"], "insufficient_evidence")
        self.assertGreater(payload["minimum_required"], 1)

    def test_check_judges_a_full_sample(self):
        with open(
            os.path.join(_bootstrap.ROOT, "skills", "drawing-tutor", "references",
                         "samples", "obs_01_gb_section.json"),
            encoding="utf-8",
        ) as fh:
            obs = json.load(fh)
        _, payload = call("drawing_check", {"observations": obs})
        self.assertEqual(payload["verdict"], "judged")
        codes = {t["code"] for t in payload["triggered"]}
        self.assertIn("SE-01", codes)

    def test_vibration_rejects_short_input(self):
        _, payload = call("vibration_diagnose", {"csv": "0.1\n0.2\n", "fs": 12000, "rpm": 1797})
        self.assertIn("error", payload)

    def test_vibration_rejects_unknown_bearing(self):
        sample = "\n".join("0.0" for _ in range(512))
        _, payload = call(
            "vibration_diagnose",
            {"csv": sample, "fs": 12000, "rpm": 1797, "bearing": "9999"},
        )
        self.assertIn("error", payload)

    def test_standards_unknown_id_lists_options(self):
        _, payload = call("drawing_standards", {"divergence_id": "DIV-99"})
        self.assertIn("error", payload)
        self.assertIn("DIV-01", payload["error"])

    def test_audit_unknown_path(self):
        _, payload = call("skill_audit", {"path": os.path.join(_bootstrap.ROOT, "nope")})
        self.assertIn("error", payload)

    def test_unknown_tool_is_an_error(self):
        resp = server.handle(
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
             "params": {"name": "nope", "arguments": {}}}
        )
        self.assertEqual(resp["error"]["code"], -32601)

    def test_bad_arguments_are_reported_not_raised(self):
        resp = server.handle(
            {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
             "params": {"name": "drawing_search", "arguments": {"nope": 1}}}
        )
        self.assertTrue(resp["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
