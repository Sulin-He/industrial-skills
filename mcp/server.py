#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP server for the three tools, standard library only.

Why this exists: an Agent Skill is a folder of instructions plus a command-line
script. That works in hosts that read SKILL.md — WorkBuddy, Claude Code, DeepSeek
Harness — and does not work at all in Codex, which has no notion of SKILL.md. The
Model Context Protocol is the one interface all four understand.

Transport is stdio with newline-delimited JSON-RPC 2.0, which is what the MCP
stdio transport specifies. No HTTP, no dependencies, no build step.

    python mcp/server.py            # speaks MCP on stdin/stdout
    python mcp/server.py --selftest # hands the tools a known input and prints results

Point a host at it:

    # Codex  ~/.codex/config.toml
    [mcp_servers.industrial_skills]
    command = "python"
    args = ["C:/path/to/industrial-skills/mcp/server.py"]

    # DeepSeek Harness  ~/.dsh/mcp.json
    {"mcpServers": {"industrial_skills": {"command": "python",
      "args": ["C:/path/to/industrial-skills/mcp/server.py"]}}}

    # WorkBuddy  ~/.workbuddy/mcp.json — same shape as above
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_NAME = "industrial-skills"
SERVER_VERSION = "1.2.0"

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = PROTOCOL_VERSIONS[0]


def _load(name: str, path: str):
    """Load a module from an explicit path, so nothing depends on cwd.

    The module's own directory is appended to sys.path because these scripts
    import their siblings (`audit.py` needs `dynamic`, `secretscan`, `yamlite`).
    Appended, not inserted: putting it first would let a file named `json.py` in
    a skill override the standard library.
    """
    folder = os.path.dirname(path)
    if folder not in sys.path:
        sys.path.append(folder)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # Register before executing: `@dataclass` looks the class's module up in
    # sys.modules and crashes if the loader never put it there.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_PATHS = {
    "drawing_diagnose": os.path.join(BASE, "skills", "drawing-tutor", "scripts", "diagnose.py"),
    "drawing_knowledge": os.path.join(BASE, "skills", "drawing-tutor", "references", "errors.json"),
    "drawing_standards": os.path.join(BASE, "skills", "drawing-tutor", "references", "standards.json"),
    "vib_path": os.path.join(BASE, "skills", "vibration-zero"),
    "audit_path": os.path.join(BASE, "skills", "skill-audit", "scripts", "audit.py"),
}


# ---------------------------------------------------------------------------
# Tool implementations. Each returns a JSON-serialisable dict.
# ---------------------------------------------------------------------------

def _drawing_module():
    return _load("_mcp_drawing", _PATHS["drawing_diagnose"])


def _drawing_data():
    with io.open(_PATHS["drawing_knowledge"], encoding="utf-8") as fh:
        return json.load(fh)


def tool_drawing_search(symptom: str, top_k: int = 3):
    dg = _drawing_module()
    data = _drawing_data()
    hits = dg.diagnose(symptom, data, top_k=max(1, min(int(top_k or 3), 10)), min_score=0.05)
    return {
        "query": symptom,
        "count": len(hits),
        "results": [
            {
                "id": h["entry"]["id"],
                "title": h["entry"]["title"],
                "category": h["entry"]["category"],
                "severity": h["entry"]["severity"],
                "score": h["score"],
                "matched_terms": h["matched"],
                "cause": h["entry"]["cause"],
                "fix": h["entry"]["fix"],
                "standard": h["entry"]["standard"],
            }
            for h in hits
        ],
    }


def tool_drawing_check(observations, min_answered_ratio: float = 0.6):
    fields = None
    with io.open(
        os.path.join(BASE, "skills", "drawing-tutor", "references", "inspection_fields.json"),
        encoding="utf-8",
    ) as fh:
        fields = json.load(fh)

    index = {}
    for section in fields["sections"]:
        for spec in section["fields"]:
            index[spec["key"]] = dict(spec, section=section["id"])

    if isinstance(observations, str):
        observations = json.loads(observations)
    if not isinstance(observations, dict):
        return {"error": "observations 必须是对象，键为字段名"}

    unknown = [k for k in observations if k not in index]
    answered = sum(1 for k, v in observations.items() if k in index and v is not None)
    minimum = int(len(index) * min_answered_ratio + 0.999)

    if answered < minimum:
        return {
            "verdict": "insufficient_evidence",
            "answered": answered,
            "total_fields": len(index),
            "minimum_required": minimum,
            "note": "看清的项太少，不下结论。填得少不等于图纸合格。",
            "unknown_fields": unknown,
        }

    dg = _drawing_module()
    data = _drawing_data()
    # Reuse the CLI's rule engine rather than reimplementing it.
    checker = _load(
        "_mcp_check", os.path.join(BASE, "skills", "drawing-tutor", "scripts", "check_drawing.py")
    )
    triggered = checker.evaluate(observations, checker.load_rules())
    return {
        "verdict": "judged",
        "answered": answered,
        "total_fields": len(index),
        "triggered": [
            {
                "code": r["code"],
                "kind": r["kind"],
                "title": r["title"],
                "severity": r["severity"],
                "cause": r["cause"],
                "fix": r["fix"],
                "standard": r["standard"],
            }
            for r in triggered
        ],
        "unknown_fields": unknown,
    }


def tool_drawing_standards(query: str = "", divergence_id: str = ""):
    with io.open(_PATHS["drawing_standards"], encoding="utf-8") as fh:
        data = json.load(fh)
    if divergence_id:
        for div in data["divergences"]:
            if div["id"].lower() == divergence_id.lower():
                return {"divergence": div}
        return {"error": f"没有 {divergence_id}，可用：" + "、".join(d["id"] for d in data["divergences"])}
    if query:
        hits = [
            div for div in data["divergences"]
            if query in " ".join(str(v) for v in div.values() if isinstance(v, str))
        ]
        return {"query": query, "count": len(hits), "divergences": hits}
    return {"mappings": data["mappings"], "divergences": data["divergences"]}


def tool_vibration_diagnose(csv: str, fs: float, rpm: float, bearing: str = "6205",
                            band: str = "none", med: bool = False):
    if _PATHS["vib_path"] not in sys.path:
        sys.path.insert(0, _PATHS["vib_path"])
    from vibzero import bearing as bearing_mod, diagnosis  # noqa: E402

    if bearing not in bearing_mod.KNOWN_BEARINGS:
        return {"error": f"未知轴承 {bearing}，可用：" + "、".join(sorted(bearing_mod.KNOWN_BEARINGS))}

    rows = []
    for line in csv.replace(";", ",").replace("\t", ",").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",") if p.strip()]
        try:
            values = [float(p) for p in parts]
        except ValueError:
            continue
        if values:
            rows.append(values[-1])
    if len(rows) < 256:
        return {"error": f"只解析到 {len(rows)} 个样本，至少需要 256 个"}

    band_arg = None
    if band and band not in ("none", ""):
        if band == "auto":
            band_arg = "auto"
        else:
            fc, bw = band.replace(":", ",").split(",")
            band_arg = (float(fc), float(bw))

    report = diagnosis.diagnose(
        rows, float(fs), float(rpm), bearing_mod.KNOWN_BEARINGS[bearing],
        band=band_arg, deconvolve=bool(med),
    )
    return {
        "verdict": report["verdict"],
        "label": report["label"],
        "confidence": report["confidence"],
        "best_score": report["best_score"],
        "code": report["code"],
        "features": report["features"],
        "characteristic_freqs": report["characteristic_freqs"],
        "cepstrum": report["cepstrum"],
        "band": report["band"],
        "deconvolution": report["deconvolution"],
        "evidence": [
            {"fault": e["fault"], "score": e["score"], "hit": e["hit"], "details": e["details"]}
            for e in report["evidence"]
        ],
        "report_text": diagnosis.render_report(report),
    }


def tool_skill_audit(path: str, dynamic: bool = False):
    audit = _load("_mcp_audit", _PATHS["audit_path"])
    if not os.path.isdir(path):
        return {"error": f"目录不存在：{path}"}
    result = audit.audit_skill(path, run_dynamic=bool(dynamic))
    return {
        "target": result.target,
        "counts": result.counts(),
        "issues": [
            {
                "code": i.code,
                "severity": i.severity,
                "location": i.location,
                "message": i.message,
                "advice": i.advice,
            }
            for i in result.sorted_issues()
        ],
        "report_text": audit.render_text([result]) if hasattr(audit, "render_text") else "",
    }


TOOLS = [
    {
        "name": "drawing_search",
        "description": "按症状描述检索机械制图错误（60 条知识库，覆盖投影、剖视、公差、尺寸、表面结构、常用件）。返回成因、改法和标准依据。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symptom": {"type": "string", "description": "症状描述，例如「剖视图里肋板画了剖面线」"},
                "top_k": {"type": "integer", "description": "返回条数，默认 3", "minimum": 1, "maximum": 10},
            },
            "required": ["symptom"],
        },
        "handler": tool_drawing_search,
    },
    {
        "name": "drawing_check",
        "description": "按 30 项观测清单判定一张工程图的错误。观测是键值对象，只填事实不填结论。看清不足 60% 时返回 insufficient_evidence。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "observations": {
                    "type": "object",
                    "description": "字段名到取值的映射，字段见 drawing_fields 工具或 SKILL.md",
                }
            },
            "required": ["observations"],
        },
        "handler": tool_drawing_check,
    },
    {
        "name": "drawing_standards",
        "description": "查询 GB / ISO / ASME 的采标关系与体系差异，例如第三角投影、对称度在 ASME 2018 已删除、µin 与 µm 的区别。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词，例如「粗糙度」「对称度」"},
                "divergence_id": {"type": "string", "description": "差异编号，例如 DIV-02"},
            },
        },
        "handler": tool_drawing_standards,
    },
    {
        "name": "vibration_diagnose",
        "description": "从振动信号诊断滚动轴承故障。输入 CSV 文本（一列或多列幅值）、采样率与转速，返回包络谱证据、倒谱旁证和结论。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "csv": {"type": "string", "description": "CSV 文本内容，至少 256 行"},
                "fs": {"type": "number", "description": "采样率 Hz"},
                "rpm": {"type": "number", "description": "转速 rpm"},
                "bearing": {"type": "string", "description": "轴承型号，默认 6205（可选 6203）"},
                "band": {"type": "string", "description": "none | auto | fc,bw"},
                "med": {"type": "boolean", "description": "是否先做 MED 解卷积"},
            },
            "required": ["csv", "fs", "rpm"],
        },
        "handler": tool_vibration_diagnose,
    },
    {
        "name": "skill_audit",
        "description": "审计一个 Agent Skill 目录：frontmatter、触发词、引用文件、凭据泄露、语法、体积、文档参数一致性。返回 critical / warning / info 分级结果。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Skill 目录的绝对路径"},
                "dynamic": {"type": "boolean", "description": "是否执行脚本做 --help 冒烟（默认 false）"},
            },
            "required": ["path"],
        },
        "handler": tool_skill_audit,
    },
]

TOOL_MAP = {t["name"]: t for t in TOOLS}


# ---------------------------------------------------------------------------
# JSON-RPC plumbing
# ---------------------------------------------------------------------------

def _ok(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _err(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(message: dict):
    """Return a response dict, or None for notifications."""
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    if method == "initialize":
        wanted = params.get("protocolVersion")
        version = wanted if wanted in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL
        return _ok(
            msg_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "三个零依赖工程工具的入口。制图相关先 drawing_search 找条目，"
                    "或 drawing_check 按清单判定；读进口图纸时先 drawing_standards 核对体系差异。"
                    "振动诊断把 CSV 全文传给 vibration_diagnose，band=auto 可自动选带。"
                    "skill_audit 用于 Skill 发布前自检。"
                ),
            },
        )

    if method in ("notifications/initialized", "initialized"):
        return None

    if method == "ping":
        return _ok(msg_id, {})

    if method == "tools/list":
        return _ok(
            msg_id,
            {
                "tools": [
                    {"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
                    for t in TOOLS
                ]
            },
        )

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        tool = TOOL_MAP.get(name)
        if tool is None:
            return _err(msg_id, -32601, f"未知工具：{name}")
        try:
            payload = tool["handler"](**args)
        except TypeError as exc:
            return _ok(
                msg_id,
                {
                    "content": [{"type": "text", "text": f"参数不对：{exc}"}],
                    "isError": True,
                },
            )
        except Exception as exc:  # noqa: BLE001 - a tool error must not kill the server
            return _ok(
                msg_id,
                {
                    "content": [{"type": "text", "text": f"工具执行出错：{type(exc).__name__}: {exc}"}],
                    "isError": True,
                },
            )
        return _ok(
            msg_id,
            {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                "isError": False,
            },
        )

    if msg_id is None:
        return None
    return _err(msg_id, -32601, f"不支持的方法：{method}")


def serve():
    """Read newline-delimited JSON-RPC from stdin, write responses to stdout."""
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            sys.stdout.write(json.dumps(_err(None, -32700, "JSON 解析失败"), ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def selftest():
    """Exercise every tool once and print a one-line verdict each."""
    sample = "\n".join(f"{0.01 * ((i % 17) - 8):.6f}" for i in range(2048))
    cases = [
        ("drawing_search", {"symptom": "肋板画了剖面线"}),
        ("drawing_check", {"observations": {"standard_system": "GB", "projection": "first", "units": "mm"}}),
        ("drawing_standards", {"divergence_id": "DIV-02"}),
        ("vibration_diagnose", {"csv": sample, "fs": 12000, "rpm": 1797}),
        ("skill_audit", {"path": os.path.join(BASE, "skills", "drawing-tutor")}),
    ]
    ok = 0
    for name, args in cases:
        try:
            out = TOOL_MAP[name]["handler"](**args)
            bad = isinstance(out, dict) and out.get("error")
            summary = ""
            if name == "drawing_search":
                summary = f"{out['count']} 条，首条 {out['results'][0]['id'] if out['results'] else '—'}"
            elif name == "drawing_check":
                summary = out.get("verdict", "")
            elif name == "drawing_standards":
                summary = out.get("divergence", {}).get("topic", "")
            elif name == "vibration_diagnose":
                summary = f"{out.get('code')} / {out.get('confidence')}"
            elif name == "skill_audit":
                summary = str(out.get("counts"))
            print(f"{'FAIL' if bad else 'PASS'}  {name:20} {summary}")
            ok += 0 if bad else 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL  {name:20} {type(exc).__name__}: {exc}")
    print(f"\n{ok}/{len(cases)} 通过")
    return 0 if ok == len(cases) else 1


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if "--selftest" in argv:
        return selftest()
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
