---
name: industrial-skills-genui
description: 在 DeepSeek Harness 会话里把三个工程工具渲染成可点击的原生界面。当用户要"打开工具台""点选清单""交互操作""填表判定""看包络谱""在 Harness 里用这些工具"时使用。触发词：工具台、交互界面、原生界面、GenUI、点选、填表、可视化诊断、industrial-skills、制图清单、振动诊断界面、Skill 审计面板。
---

# 三个工程工具的 GenUI 界面

这个技能只在装有 `@changfenhuang/dsh-genui` 的 DeepSeek Harness 里生效。其他宿主没有 dsh-ui 渲染器，请不要输出围栏。

用户要的是**能点的界面**，不是一段讲解。收到触发词后，先在回答正文里输出一个 `dsh-ui` 围栏，把工具做成表单、按钮、图表和结果卡片。按钮必须带非空 `action`，否则渲染成禁用态。所有面向用户的文字用中文。

## 工具在哪

```
仓库根：C:/Users/heyad/WorkBuddy/2026-11-26-19-04-52/industrial-skills
```

| 用途 | 可执行命令 |
|---|---|
| 制图症状检索 | `python skills/drawing-tutor/scripts/diagnose.py --symptom "症状"` |
| 制图清单判定 | `python skills/drawing-tutor/scripts/check_drawing.py --input obs.json` |
| 标准对照 | `python skills/drawing-tutor/scripts/standards.py --list` |
| 振动实测验证 | `python skills/vibration-zero/scripts/validate_cwru.py` |
| 振动 CSV 诊断 | `python skills/vibration-zero/scripts/diagnose.py --csv 文件 --fs 12000 --rpm 1797` |
| Skill 审计 | `python skills/skill-audit/scripts/audit.py 目录 --recursive` |

界面里的按钮被点击后，按 action 去执行对应命令，用**真实输出**渲染结果。不要凭空编数值，也不要把界面画出来了却什么都没算。

## 首页：三个入口

用户第一次触发时，读 `references/interface-templates.md` 的「首页总览」，输出带三个按钮的总览：

> 界面模板见 `references/interface-templates.md`，按需读取对应小节。

收到 `open-drawing` 之类回传后，回复一个 `panel:true` 的围栏，换成对应工具的表单。Panel 会原位更新，不会把聊天记录刷满。

### 界面只保留一套

一次回答里只输出一个 `dsh-ui` 围栏。首页在聊天正文里出现一次，之后所有内容都回 `panel:true` 更新，不要再补一份内联首页，否则屏幕上会出现两个「工业工具台」。

**不要输出 GenUI 的组件模板库。** 带「全部 / 仪表盘 / 数据 / 流程 / 图表 / 交互 / 测验 / 高级」标签页、里面是「项目仪表盘」「方案对比表」「随堂测验」「FAQ 手风琴」这类卡片的面板，是插件自带的示例画廊，不是工具台的内容。模型不要主动渲染它，也不要把它当成工具执行结果。本机实测出现过一次，界面被无关的模板卡片占了半屏。

宿主自己打开的「模板」面板属于插件 UI，用户点右上角 × 即可关闭；模型不要为它生成内容，也不要在文字里解释它。

## 制图：清单表单

用 `segmented-control` 做「是／否／未看」，用 `submit` 一次收集。字段名与 `inspection_fields.json` 里的 key 对应。至少列出最关键的 8 到 12 项，不要一次塞满 30 项。

> 界面模板见 `references/interface-templates.md`，按需读取对应小节。

收到回传后，把 `fields` 写成 JSON 存成临时 obs，跑 `check_drawing.py --input`，再把结果渲染成 `callout` 加逐条 `card`：编号、标题、成因、改法、依据。返回 `insufficient_evidence` 时直说证据不足，不要给结论。

## 振动：参数表单与谱图

> 界面模板见 `references/interface-templates.md`，按需读取对应小节。

拿到数据后跑诊断命令，把结果渲染成：`stat` 显示得分与峭度，`table` 列 BPFO / BPFI / BSF 的峰底噪比，`chart`（line）画包络谱的前若干频点，结论用 `tone` 语义色的 `callout`。置信度 low 时必须写"证据不足，不能下结论"。

## 审计：目录输入与结果

> 界面模板见 `references/interface-templates.md`，按需读取对应小节。

跑 `audit.py 目录 --recursive`，把 critical / warning 按严重度渲染成卡片，每条给编号、位置、问题、建议。没有问题时用 `tone:"success"` 的 `callout`，并补一句"静态检查看不出逻辑对错"。

## 硬约束

- 围栏语言标记只写 `dsh-ui` 六个字符，不加标点。
- 一次回答只输出一个围栏；首页之后统一用 `panel:true` 原位更新。
- 不渲染组件模板库、示例画廊或与三个工具无关的装饰性卡片。
- 交互组件必须带 `action`，不带就是禁用态。
- 本地能完成的状态变化（切换页签、展开明细）不要走模型往返；只有要执行工具时才发 action。
- 不索取密码、API Key、令牌。审计界面只接目录路径。
- 数值必须来自实际命令输出。没有跑命令时，界面上写"尚未运行"，不要填估计值。
- 结果里引用标准要写标准号，例如 GB/T 4458.6。
- 用户没要界面时，正常用文字回答，不要硬塞围栏。

## 宿主差异

DeepSeek Harness 有 GenUI 渲染器，这个技能在这里生效。WorkBuddy、Codex 没有这个渲染器，那边用 MCP 服务器或命令行；双击 `web/index.html` 可以打开独立的可交互页面。
