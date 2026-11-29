# MCP 接入

这个目录把三个工具暴露成 MCP 服务器，让不认识 SKILL.md 的宿主也能用。

## 为什么需要它

Agent Skill 是一套文件夹加命令行的东西。它依赖宿主读 `SKILL.md`：

| 宿主 | 读 SKILL.md | 读 MCP |
|---|---|---|
| WorkBuddy / Claude Code | 是 | 是 |
| DeepSeek Harness | 是（放在 `~/.dsh/skills` 或 `~/.agents/skills`） | 是 |
| Codex CLI | **否** | 是 |

Codex 没有 SKILL.md 这个概念，只认 MCP。没有这个服务器，它在 Codex 里等于不存在。

## 启动

服务器走 stdio，换行分隔的 JSON-RPC 2.0，零依赖。

```bash
python mcp/server.py              # 在 stdin/stdout 上说 MCP
python mcp/server.py --selftest   # 不带宿主，五个工具各跑一次
```

`--selftest` 输出五行 PASS/FAIL，用来确认服务器本身没坏。

## 配置各宿主

把路径换成本机的实际位置。假设仓库在 `C:/tools/industrial-skills`。

### Codex CLI

`~/.codex/config.toml`：

```toml
[mcp_servers.industrial_skills]
command = "python"
args = ["C:/tools/industrial-skills/mcp/server.py"]
```

也可以用命令行加：`codex mcp add industrial_skills -- python C:/tools/industrial-skills/mcp/server.py`，然后 `/mcp` 查看是否连上。

### DeepSeek Harness

`~/.dsh/mcp.json`（默认位置，具体以 dsh 文档为准）：

```json
{
  "mcpServers": {
    "industrial_skills": {
      "command": "python",
      "args": ["C:/tools/industrial-skills/mcp/server.py"]
    }
  }
}
```

DeepSeek Harness 同时也读 SKILL.md。想省掉 MCP 这一层，把三个技能目录拷到 `~/.dsh/skills/` 即可。

### WorkBuddy

`~/.workbuddy/mcp.json`：

```json
{
  "mcpServers": {
    "industrial_skills": {
      "command": "python",
      "args": ["C:/tools/industrial-skills/mcp/server.py"]
    }
  }
}
```

写完要在连接器管理页面右上角的自定义入口点一次「信任」，服务器不会自动启用。

### Claude Code

项目根目录 `.mcp.json`，结构同上。

## 五个工具

| 名称 | 输入 | 返回 |
|---|---|---|
| `drawing_search` | `symptom` 症状描述，`top_k` 可选 | 匹配条目：编号、标题、成因、改法、依据、匹配度 |
| `drawing_check` | `observations` 键值对象，键见 `inspection_fields.json` | `judged` 加触发的错误，或 `insufficient_evidence` |
| `drawing_standards` | `query` 关键词，或 `divergence_id` | 采标对照与体系差异 |
| `vibration_diagnose` | `csv` 全文、`fs`、`rpm`、`bearing`、`band`、`med` | 结论、置信度、时域特征、特征频率、包络谱证据、文本报告 |
| `skill_audit` | `path` 目录、`dynamic` 是否执行脚本 | critical / warning / info 分级结果 |

`drawing_check` 的 30 个字段名在这份文件里：`skills/drawing-tutor/references/inspection_fields.json`。
看不清的项留空或填 `null`，填得少于 18 项会返回 `insufficient_evidence`，不给结论。

## 协议实现范围

实现了 MCP 的四个基本方法：`initialize`、`notifications/initialized`、`tools/list`、`tools/call`，外加 `ping`。

没有实现 resources、prompts、sampling、roots。这三个工具都是「调用一次拿结果」，不需要这些能力。

协议版本按客户端请求回显，支持 `2025-06-18`、`2025-03-26`、`2024-11-05` 三个；客户端要别的版本时回落到 `2025-06-18`。

## 已知限制

- **只支持 stdio。** 没有 HTTP 传输，因此不能部署成远程服务给多人共用。
- **工具是一次性调用。** 服务器不保存会话状态，每次调用都要把 CSV 全文传进来。几兆的记录会被 JSON 传输放大，超过几千行建议直接用命令行版读文件。
- **错误以 `isError` 返回，不抛异常。** 宿主看到的是工具失败，不是服务器崩溃。
- **没有做鉴权。** 本地 stdio 进程，谁能启动它谁就能用。别把它的路径交给不可信的宿主。
