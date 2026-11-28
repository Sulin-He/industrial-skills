---
name: skill-audit
description: 审计 Agent Skill 目录的质量与安全，含 15 项静态检查和 5 项行为检查。静态检查覆盖 frontmatter 类型与重复键、description 能否被触发、正文长度、引用文件是否存在、凭据泄露（厂商格式 + 熵值上下文判定）、绝对路径、Python 语法、文档里写的参数是否真实存在；行为检查可选执行 SKILL.md 里的脚本做冒烟测试。当用户写完或拿到一个 Skill，想在上线前检查质量、排查"为什么我的 Skill 不被触发""这个 Skill 能不能发布""帮我审一下这个 skill""这个密钥扫描器误报太多"时使用。触发词：审计 skill、检查 skill、skill 质量、skill 规范、SKILL.md 检查、发布前检查、skill 安全扫描、密钥扫描、熵检测、为什么 skill 不触发。
---

# Skill 质量审计器

## 它解决的问题

现在有工具能一键生成 SKILL.md，但很少有人检查生成出来的东西能不能用。反复出现的坑是这几个：

- description 写得太抽象，模型永远不触发它。最隐蔽，因为文件看起来完全正常。
- 文档里写的命令跑不通，用户照着做就报错。
- API Key 或本机绝对路径写进文件，一发布就永久留在 Git 历史里。

17 类问题做成了可自动检查的规则。

## 什么时候用

- 写完一个 Skill，上线前过一遍
- 用户抱怨"Skill 装了但没反应"
- 从别处拿一个 Skill 来用，先看看有没有问题
- 在 CI 里做发布前门禁
- 手上的密钥扫描器误报太多，想用熵值加白名单重新判一遍

## 怎么用

```bash
python scripts/audit.py skills/drawing-tutor
python scripts/audit.py skills --recursive
python scripts/audit.py skills --recursive --json
python scripts/audit.py skills/skill-audit --strict
python scripts/audit.py skills --recursive --dynamic
```

退出码：`0` 通过，`1` 有 critical（或 strict 模式下的 warning），`2` 路径错误。

`--dynamic` 会执行被审计目录里的脚本，所以默认关闭。这一点在下面单独说。

## 检查项

### 静态（默认开启）

| 编号 | 检查内容 | 严重度 |
|---|---|---|
| A0 | 审计器自身是否跑完（崩了要报出来，不能吞掉） | critical |
| A1 | SKILL.md 是否存在 | critical |
| A2 | frontmatter 能否解析（完整 YAML 子集，不是简化版） | critical |
| A3 | name / description 齐全且类型为字符串 | critical |
| A4 | name 与目录名一致 | warning |
| A5 | description 够长且有触发提示 | warning |
| A6 | SKILL.md 不超过 500 行 | warning |
| A7 | 引用的 scripts/references/assets 文件存在 | critical |
| A8 | 凭据：厂商格式 + 熵值 + 上下文，三档告警 | critical / warning / info |
| A9 | 绝对个人路径 | warning |
| A10 | scripts 下的 Python 能过语法解析 | critical |
| A11 | 目录体积不超 2 MB；超限即中止，剩余文件未检查 | critical |
| A12 | 单文件不超 1 MB（超限跳过内容扫描） | warning |
| A13 | 文档里写的命令行参数确实存在 | warning |
| A14 | frontmatter 无重复键 | critical |
| A15 | 引用的数据文件是合法 JSON / YAML | critical |

A13 是静态的：读脚本的 `add_argument` 调用，跟文档里出现的 `--flag` 对账，不执行任何代码。它挡的是"文档写了 `--json`，脚本根本没这个参数"这类错误。

### 行为（`--dynamic` 才跑）

| 编号 | 检查内容 |
|---|---|
| D1 | SKILL.md 里出现的脚本，`--help` 返回 0 |
| D2 | 没有脚本卡死超过超时时间（默认 10 秒） |
| D3 | `--help` 输出里没有 traceback |
| D4 | 所有 JSON 文件能解析 |
| D5 | 所有 YAML 文件能解析 |

`--dynamic` 默认不开，因为它会运行目标目录里的代码。审计一个来路不明的 Skill 时，默认执行它等于自己开了一个后门。要用就显式加参数，并且知道你信得过那个目录；开启时会在 stderr 打一行提示。子进程用 `-s` 启动，并只传最小环境变量。

## 三档密钥告警

旧版本是六条正则，只能抓到带固定前缀的 key（`ghp_`、`AKIA`、`sk-`）。内部服务发的 32 位随机串没有前缀，直接就过去了。

现在分三档：

- **critical**：命中厂商格式（GitHub、AWS、Anthropic、OpenAI、Slack、npm、Stripe、JWT、PEM 私钥、带密码的连接串等）
- **warning**：高熵值串 + 同一行有密钥类关键词
- **info**：高熵值串但没有上下文，可能是哈希或 ID，不算失败

阈值不是拍的，是量的。标定结果：

| 语料 | 样本数 | 精确率 | 召回率 |
|---|---|---|---|
| 调参集 `tests/fixtures/secret_corpus.json` | 66 | 1.000 | 1.000 |
| 留出集 `tests/fixtures/secret_holdout.json` | 22 | 1.000 | 1.000 |

留出集是在阈值定好之后写的，没有参与调参。但它第一轮的真实成绩是 **召回率 0.750**，两条漏报：一条是真漏（Slack webhook 没覆盖），一条是我自己标错了（把全零占位符标成密钥）。补上 webhook 规则、改正标注之后才到 1.000。两个数字都记在 `tests/test_secretscan.py` 的文档字符串里，没有抹掉第一轮。

语料里的样本带一个 `@@` 分隔符（例如 `ghp_@@0000…`）。这不是笔误：字面量形式的厂商密钥会触发 GitHub push protection，甚至向厂商上报；加载器会去掉 `@@`，判定语义不受影响。`tests/test_secretscan.py` 里有一条测试守着「语料文件本身不含可触发的字面量」。

自己重跑：

```bash
python tests/calibrate_secrets.py
```

报告的密钥值一律遮罩（前四位 + 后四位 + 长度；短于 4 位全遮）。审计器把密钥打到 CI 日志里，等于把泄露换了个地方。

每个文件最多列 5 条 info 级高熵值，超出的合并成一行「另有 N 条」。这不是为了好看：一个锁文件能产生几十条哈希告警，把它们全列出来会把真正的那一条埋掉。

## 行内豁免

有些行本来就该出现密钥形状的字符串，比如检测规则本身、文档里的"错误示例"。在这些行尾加注释：

```python
(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", ...)  # audit:ignore A8
```

只对该行生效，不会漏到下一行。A8 和 A9 支持。

## 判读与处置

critical 必须修，不能发布。尤其是 A8：发现凭据后第一件事是去对应平台撤销该 token，只从文件里删是不够的，Git 历史里还在。

A11 现在是 critical，不是 warning。理由是语义的：它表示「我没扫完」，而「没扫完」不能算「通过」。之前的版本把它降成 warning，退出码仍然是 0，于是一个藏了真凭据但体积超限的目录会被判为干净。这是审计工具最不该犯的错。

warning 建议修。A5 最值得重视，description 不写触发词，这个 Skill 永远不会被加载。

info 只是提示，不阻塞。

## 回答用户时的规矩

1. 按严重度排序，critical 在前。
2. 每条给可操作建议，不要只说"有问题"。
3. 分清"必须改"和"建议改"，别把 warning 说成致命错误。
4. 发现凭据泄露时，第一句话是"立刻去撤销"，不是"删掉这一行"。
5. 报准确率时要说明是在哪个语料上量的，以及那个语料有没有参与调参。

## 已知限制

1. **静态检查看不出逻辑对错。** 它能判断形状对不对，判断不了这个 Skill 干的事有没有意义。
2. **`--dynamic` 只做 `--help` 冒烟。** 参数解析通过不代表功能正确，更不代表在真实输入上正确。
3. **YAML 是子集，不是全量。** 支持块映射、块序列、块标量（含 chomping 与缩进指示符）、引号（含跨行）、流式集合、注释、锚点（标量与块集合）、多行纯量；嵌套超过 100 层直接报错。不支持合并键 `<<`、`? 复杂键`、同一文件多文档。超出子集会报错并给行号，不会静默错解。
4. **引用检查基于正则。** 只识别 `scripts/`、`references/`、`assets/` 三类相对路径。
5. **熵检测有固有误报。** 哈希、UUID、base64 图片本来就是高熵。留出集里能压到 0 误报，是因为那 22 条样本覆盖了这些类别；换一个代码库，误报率会变。
6. **A10 只查语法。** 语法正确但一跑就崩的脚本能通过，要抓它得开 `--dynamic`。

## 目录结构

```
skill-audit/
├── SKILL.md
└── scripts/
    ├── audit.py      # 入口：检查编排、报告渲染
    ├── yamlite.py    # YAML 子集解析器
    ├── secretscan.py # 凭据检测：厂商格式 + 熵值 + 白名单
    └── dynamic.py    # 行为检查：命令提取、冒烟、数据文件校验
```
