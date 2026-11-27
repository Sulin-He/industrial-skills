---
name: skill-audit
description: 审计 Agent Skill 目录的质量与安全。检查 SKILL.md 的 frontmatter 是否完整、description 能否被正确触发、正文是否超长、引用的文件是否存在、是否泄露 API 密钥或个人绝对路径、脚本是否有语法错误、目录体积是否超标。当用户写完或拿到一个 Skill，想在上线前检查质量、排查"为什么我的 Skill 不被触发""这个 Skill 能不能发布""帮我审一下这个 skill"时使用。触发词：审计 skill、检查 skill、skill 质量、skill 规范、SKILL.md 检查、发布前检查、skill 安全扫描、为什么 skill 不触发。
---

# Skill 质量审计器

## 这个 Skill 解决什么问题

Agent Skills 生态在 2026 年快速膨胀——有工具能自动生成 SKILL.md，但很少有人检查生成出来的东西是否可用。

三个最常见的问题：
1. **description 写得太抽象，模型永远不触发它**（最常见，也最隐蔽）
2. **文档引用了不存在的脚本**，用户照着做直接报错
3. **把 API Key 或本机绝对路径写进了 Skill**，一发布就泄露

本 Skill 把这三类问题变成可自动检查的规则。

## 什么时候用

- 用户写完一个 Skill，想在上线前过一遍
- 用户抱怨"我的 Skill 装了但没反应"
- 用户要从别处拿一个 Skill 来用，想先看看有没有问题
- CI 里做发布前门禁

## 怎么用

### 审计单个 Skill

```bash
python scripts/audit.py skills/drawing-tutor
```

### 递归审计整个 skills 目录

```bash
python scripts/audit.py skills --recursive
```

### JSON 输出（供 CI 或 Agent 消费）

```bash
python scripts/audit.py skills --recursive --json
```

### 严格模式（warning 也算失败）

```bash
python scripts/audit.py skills/skill-audit --strict
```

退出码：`0` 通过，`1` 有 critical（或 strict 模式下的 warning），`2` 路径错误。

## 检查项清单

| 编号 | 检查内容 | 严重度 |
|---|---|---|
| A1 | SKILL.md 是否存在 | critical |
| A2 | YAML frontmatter 是否可解析 | critical |
| A3 | name / description 是否齐全 | critical |
| A4 | name 是否与目录名一致 | warning |
| A5 | description 是否够长、是否含触发提示 | warning |
| A6 | SKILL.md 是否超过 500 行 | warning |
| A7 | 引用的 scripts/references/assets 文件是否存在 | critical |
| A8 | 是否含 API Key、私钥等凭据 | critical |
| A9 | 是否含绝对个人路径（Windows 用户目录写法） | warning |
| A10 | scripts 下的 Python 文件能否通过语法解析 | critical |
| A11 | 目录体积是否超过 2 MB（超限立即停止扫描） | warning |
| A12 | 单文件是否超过 1 MB（超限跳过内容扫描） | warning |

## 判读与处置

**critical 必须修，不能发布。** 尤其是 A8（凭据泄露）——发现后要立刻去对应平台撤销该 token，仅从文件里删除是不够的，Git 历史里还留着。

**warning 建议修。** A5 是最值得重视的一条：description 不写触发词，等于这个 Skill 永远不会被加载，写了也白写。

**info 仅作提示。**

## 回答用户时的规则

1. **按严重度排序呈现**，critical 在前。
2. **每条给可操作建议**，不要只说"有问题"。
3. **区分"必须改"和"建议改"**，不要把 warning 说成致命错误。
4. **发现凭据泄露时，第一句话是"立刻去撤销"**，不是"删掉这一行"。

## 已知限制

1. **只做静态检查。** 不执行 Skill 的实际逻辑，因此无法判断"功能是否真的正确"。
2. **frontmatter 解析是简化版。** 只支持 `key: value` 和缩进块两种形式，复杂 YAML（锚点、多文档）会解析失败并误报。
3. **引用检查基于正则。** 只识别 `scripts/`、`references/`、`assets/` 三类相对路径，写在代码块之外的裸文件名不会被检查。
4. **密钥规则是黑名单。** 只覆盖常见前缀，无法发现自定义格式的凭据。
5. **A10 只查语法，不查逻辑。** 语法正确但运行即崩的脚本会通过。
6. **不检查 description 的语义质量。** 长度和触发词都满足，但内容与 Skill 实际功能不符的情况，本工具发现不了。

## 目录结构

```
skill-audit/
├── SKILL.md
└── scripts/
    └── audit.py      # 单文件实现，约 400 行，零依赖
```
