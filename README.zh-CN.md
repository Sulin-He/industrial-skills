# industrial-skills

三个用 Python 标准库写的工程工具。不装包，clone 下来就能跑。

**[English README](README.md)**

---

## 起因

大一下学期做课程设计，想跑一个轴承故障诊断的例子。教程第一行是 `pip install numpy scipy scikit-learn`，第二行是下载两百兆的数据集。

我的 C 盘只剩 39 GB，NumPy 没装上，后面的代码一行都没跑起来。

后来用标准库重写了一遍。慢是肯定的，16384 点 FFT 纯 Python 要 0.3 秒，NumPy 不到 1 毫秒。这个交换我认：我要的是在一台什么都没装的机器上能开始跑，不是跑得快。

---

## 三个工具

| 工具 | 用途 | 规模 |
|---|---|---|
| `drawing-tutor` | 查机械制图的常见错误，核对 GB / ISO / ASME 的读图差异 | 60 条知识，30 项看图清单，7 条采标对照 |
| `vibration-zero` | 从振动信号判断轴承有没有故障 | 15 条实测记录，60 个切片，36/60 |
| `skill-audit` | 发布前检查一个 Agent Skill 的质量和安全 | 15 项静态检查，2 条可插拔规则，5 项行为检查 |

---

## 一、drawing-tutor

工程制图课上同一个问题会被问很多遍：肋板纵向剖切，到底要不要画剖面线。

这个工具把 60 类反复出现的错误做成可检索的清单，分成投影、剖视、公差、尺寸、表面结构、常用件六组。你说一句症状，它返回成因、改法和依据。

```bash
python skills/drawing-tutor/scripts/diagnose.py --symptom "剖视图里肋板画了剖面线"
```

### 看图清单

工具看不见图，这一点没法绕过去。所以把"看图"拆成 30 个固定问题，能看见图的一方只填事实，判定交给规则。

```bash
python skills/drawing-tutor/scripts/check_drawing.py --checklist
python skills/drawing-tutor/scripts/check_drawing.py --input obs.json
```

填完了有一个好处：判断可以复查。谁填的、填了什么、触发了哪条规则，全在 JSON 里。"我觉得这个剖视图有问题"没法复查。

看清的项少于 18 项时，工具不给结论，退出码 4。填得少只说明没看清，不能当成图纸合格。

### 标准对照

GB、ISO、ASME 三套体系容易混。工具收了 7 条采标关系和 6 条实际读图差异，每条都标了核实状态。

```bash
python skills/drawing-tutor/scripts/standards.py --list
python skills/drawing-tutor/scripts/standards.py --divergence DIV-02
```

`verified` 是在标准发布机构页面上确认过的；`system_level` 属于体系惯例、不引用条款号；`unverified` 是没查到，用之前自己翻标准前言。

做这块的时候被纠正了一次：GB/T 1182-2018 是**修改采用** ISO 1101:2017，不是等同采用。差一个字，含义差一件事：修改采用意味着存在技术性差异，不能假设条文一一对应。

ASME 那边还有一条更实用的差异：Y14.5-2018 删掉了对称度和同轴度（14 种公差减为 12 种），ISO 1101 仍然保留。同一个符号，在两套体系里的效力不一样。

---

## 二、vibration-zero

轴承有局部缺陷时，冲击本身很弱，但每一下都会激起几 kHz 的结构共振。共振不携带故障信息，它的重复频率才携带，而这个频率等于轴承的几何常数：外圈 BPFO、内圈 BPFI、滚动体 BSF。

主判定是包络谱。此外实现了三种辅助方法。

**倒谱**：包络谱得先知道转速才知道往哪看，倒谱不用。冲击每 T 秒重复一次，倒谱就在 T 处出一个峰。

**峭度图**：包络分析要先选解调频带，选宽了噪声赢，选窄了冲击被抹平。峭度图把候选频带的包络峭度全算一遍，取最高的那一带。实现是二进滤波器组。

**MED 解卷积**：传递路径是个低通，冲击传到加速度计已经变形。MED 找一个滤波器让输出峭度最大，把冲击还原得尖锐一些。

**多通道**：多个测点分别诊断，然后按一致性表决。说法不一致就报冲突，不做平均。

### 实测结果

仓库里带了 15 条 CWRU 实测记录，每条 4 段独立的 4096 点切片，共 60 例，约 2.9 MB，不用另外下载数据集。

| 记录 | 真实 | 命中 | 判定分布 |
|---|---|---|---|
| 97_normal | 正常 | 4/4 | normal ×4 |
| 98_normal | 正常 | 4/4 | normal ×4 |
| 105_inner | 内圈 0.007" | 4/4 | inner ×4 |
| 106_inner | 内圈 0.007" | 4/4 | inner ×4 |
| 108_inner | 内圈 0.007" | 4/4 | inner ×4 |
| 169_inner | 内圈 0.014" | 4/4 | inner ×4 |
| 118_ball | 滚动体 0.007" | 0/4 | normal ×4 |
| 119_ball | 滚动体 0.007" | 0/4 | normal ×3，outer ×1 |
| 185_ball | 滚动体 0.014" | 0/4 | uncertain ×4 |
| 186_ball | 滚动体 0.014" | 0/4 | uncertain ×4 |
| 130_outer | 外圈 0.007" | 4/4 | outer ×4 |
| 131_outer | 外圈 0.007" | 4/4 | outer ×4 |
| 144_outer | 外圈 0.007" | 4/4 | outer ×4 |
| 197_outer | 外圈 0.014" | 0/4 | inner ×2，normal ×2 |
| 198_outer | 外圈 0.014" | 0/4 | normal ×3，inner ×1 |

**36/60 = 60.0%**。分类：正常 8/8，内圈 16/16，外圈 12/20，滚动体 0/16。

九条记录每个切片都判对，六条每个切片都判错，没有一条时对时错。失败集中在两处：

- **滚动体故障全部漏检。** 16 个切片的 BSF 峰底噪比只有 1.3 左右，2×BSF 到 2.4–2.7，都卡在 3.0 的阈值下面。证据在，但不够。
- **0.014" 外圈（197、198）全部漏检。** 这两条记录的峭度只有 2.9–3.1，接近高斯噪声，冲击在驱动端信号里几乎不存在。判定在 inner 和 normal 之间摆，说明证据刚好在阈值边缘。0.007" 的三条外圈（130、131、144）反而全中。

四种预处理——全带、峭度图选带、MED、MED+选带——在 60 例上都是 36/60。三个辅助方法没有改善这个数据集上的准确率，这件事照实写。

### 倒谱的实测

合成冲击串上，注入 107.36 Hz，倒谱测到 107.14 Hz，误差 0.20%。

CWRU 的 48 个故障切片上，包络倒谱的首位峰值命中 0 次；放宽到前三位，命中 3 次，且全在滚动体那 16 个切片里——而滚动体本来就检不出。

倒谱留着的理由是它在教科书式的干净冲击串上确实准。实际使用中它只作旁证，不作定论。

### 谐波归属

外圈的三次谐波和内圈的二次谐波只差 0.7%，理论上会互相冒充。用 60 个切片试了四种打分权重（0.7/0.3、0.9/0.1、只看基频、只算谐波），前三种结果完全一样，第四种更差。

这批数据上的错误与谐波归属无关：判错的记录根本没有证据，而不是证据归错了人。所以没有引入额外的仲裁规则。

### 峭度图选带

构造成分有限的冲击：白噪声加只落在某个频带里的冲击串，五个不同频带，看选带准不准。

16 阶滤波器命中 4/5，过渡带太宽，相邻频带互相渗漏，峭度峰落到隔壁。33 阶命中 5/5，耗时 0.9 秒。65 阶也是 5/5，但要 1.7 秒。最后用 33。

---

## 三、skill-audit

现在有工具能自动生成 SKILL.md，但很少有人检查生成出来的东西能不能用。反复踩的三个坑：description 写得太抽象导致模型永远不触发、文档引用了不存在的脚本、密钥或本机路径写进文件。

```bash
python skills/skill-audit/scripts/audit.py skills --recursive
python skills/skill-audit/scripts/audit.py skills --recursive --dynamic
```

### 检查项

静态检查 15 项，覆盖文件存在性、frontmatter 类型与重复键、description 触发词、正文长度、引用文件、凭据、绝对路径、Python 语法、目录体积、单文件体积、文档参数与 argparse 的对账。

三条与旧版行为不同：

**A11 是 critical。** 它表示"没扫完"，而没扫完不能算通过。旧版把它降成 warning、退出码仍为 0，于是一个藏了真凭据但体积超限的目录会被判为干净。现在会列出未扫的文件。

**A13 不执行代码。** 它读脚本的 `add_argument` 调用，跟文档里出现的 `--flag` 对账，挡的是"文档写了 `--json`，脚本根本没这个参数"。

**A14 检测重复键。** 同一个键写两遍，YAML 规范里是非法的，旧版会静默取最后一个。

### 密钥检测

旧版是六条正则，只能抓带固定前缀的 key。内部服务发的 32 位随机串没有前缀，直接过去。

现在分三档：厂商格式（critical）、高熵值加同行的密钥关键词（warning）、高熵值但无上下文（info，不阻塞）。阈值用带标签的语料标定：

| 语料 | 样本 | 精确率 | 召回率 |
|---|---|---|---|
| 调参集 | 66 | 1.000 | 1.000 |
| 留出集 | 22 | 1.000 | 1.000 |

留出集是在阈值定好之后写的，没参与调参。它第一轮的真实成绩是召回率 0.750：两条漏报，一条是真漏（Slack webhook 没覆盖），一条是我自己标错了（把全零占位符标成密钥）。修完才到 1.000。两个数字都留在 `tests/test_secretscan.py` 里。

报告里的密钥值一律遮罩。审计器把密钥打到 CI 日志里，等于把泄露换了个地方。

每个文件最多列 5 条 info，超出的合并成一行。一个锁文件能产生几十条哈希告警，全列出来会把真正的那一条埋掉。

### 规则插件

`scripts/rules/` 下每个模块是一条规则，接口是 `CODE`、`TITLE`、`SEVERITY`、`check(skill_dir)`。加检查不用改 `audit.py`。

插件只从审计器自己的目录加载，不从被审计的目录加载。一个审计器如果执行输入里的代码，它就把判定权交给了输入。

随包带两条：A16 检查 SKILL.md 正文里的 TODO、FIXME、待补（代码块里的不算），A17 检查 references 下单个文件是否超过 200 KB。

A16 上线第一次运行就误报了自己，把"占位符"里的"占位"当成作者标记。词表已经收窄。

### 行为检查

`--dynamic` 会跑 SKILL.md 里出现的脚本的 `--help`，加超时，抓 traceback，顺便把目录里所有 JSON/YAML 解析一遍。

默认关闭，因为它执行被审计目录里的代码。审计一个来路不明的 Skill 时，默认执行等于自己开后门。开启时会在 stderr 打一行提示。

### YAML 解析

从"只认 `key: value`"换成了完整的子集解析器：块映射、块序列、嵌套、块标量（含 chomping）、跨行引号、流式集合、注释、锚点（标量与块集合）、多行纯量。嵌套超过 100 层直接报错，不会撞解释器的递归上限。

验证方式是差分：用 PyYAML 生成 200 份随机文档，逐份比对，全部一致。PyYAML 只在开发时当对照标准，运行时不 import。

---

## 四步向导与 DSH 插件

双击 `web/wizard.html` 打开四步向导：选工具、填参数、本地体检、执行结果。参数有默认值，填错会即时提示，体检有失败项时「运行」按钮不可用。`dsh-plugin/` 是对应的 DeepSeek Harness 原生插件，安装后在设置页出现「工业工具台」入口。

发布方案见 [docs/PUBLISH-PLAN.md](docs/PUBLISH-PLAN.md)。

**作者：[Sulin-He](https://github.com/Sulin-He)** · MIT · 发布于 2026-11-29

DeepSeek Harness 原生插件在独立仓库 **[Sulin-He/dsh-industrial-skills](https://github.com/Sulin-He/dsh-industrial-skills)**（已带 `dsh-plugin` topic，供社区市场自动收录）。从源码安装：`dsh plugin --profile web add file:./dsh-plugin`。

## 在 Agent 宿主里使用

三个工具的接入方式不同，取决于宿主认什么：

| 宿主 | 入口 | 说明 |
|---|---|---|
| WorkBuddy / Claude Code | `~/.workbuddy/skills/`、`~/.claude/skills/` | 认 SKILL.md，拷进去即可 |
| DeepSeek Harness | `~/.dsh/skills/` | 认 SKILL.md，技能中心里显示「可调用」 |
| Codex CLI | `~/.codex/config.toml` | 不认 SKILL.md，只能走 MCP |
| 浏览器 | 双击 `web/index.html` | 不装任何东西 |

带截图的逐步说明见 [docs/USAGE.md](docs/USAGE.md)，MCP 配置见 [mcp/README.md](mcp/README.md)。

## 三十秒上手

```bash
git clone https://github.com/Sulin-He/industrial-skills.git
cd industrial-skills

python skills/drawing-tutor/scripts/diagnose.py --symptom "半径漏写R"
python skills/drawing-tutor/scripts/check_drawing.py --input skills/drawing-tutor/references/samples/obs_01_gb_section.json
python skills/vibration-zero/scripts/demo.py --all
python skills/vibration-zero/scripts/demo.py --real
python skills/skill-audit/scripts/audit.py skills --recursive
python -m unittest discover -s tests
```

Python 3.9 以上，别的都不用装。

---

## 性能

零依赖是拿速度换的，这笔账要算清楚。

16384 点 FFT，纯 Python 约 0.3 秒，NumPy 不到 1 毫秒。分析一分钟 12 kHz 的数据要 44 次变换，大约 13 秒。单条记录没问题，批量处理别想。

峭度图在 8192 点上耗时 0.9 秒，MED 迭代 25 次约 0.3 秒，60 个 CWRU 切片全跑一遍约 8 秒。

手写 FFT 还有一个代价：没有社区验证渠道。现在靠暴力 DFT 对标兜底，只覆盖到 64 点。16384 点的数值稳定性没有验证过。

---

## 适用范围

| 工具 | 边界 |
|---|---|
| `drawing-tutor` | 看不见图，靠 30 项清单间接看图。标准对照到采标关系这一层，没有条款级比对。60 条覆盖课堂高频错误，不是穷举。文字检索首位命中 51/60 |
| `vibration-zero` | 15 条记录 60 个切片，36/60。滚动体全漏，0.014" 外圈全漏，倒谱在真实数据上无判别力，峭度图只有二进分支，多通道只能表证一致性、不能定位缺陷 |
| `skill-audit` | 静态检查看不出逻辑对错。`--dynamic` 只做 `--help` 冒烟。熵检测的误报率换一个代码库会变 |

三个工具都替代不了教材、标准或工程师。

它们只替代一个瞬间：你本来要打开搜索框，把同一个问题输入第五遍的那个瞬间。

---

## 版本

`v1.2.0` —— 221 个测试通过，零第三方依赖。

- `v1.0.0` 三个工具能跑，81 个测试
- `v1.1.0` 补齐各自的最大缺口，把验证从合成信号换成真实数据
- `v1.1.1` 一次把自己代码当别人代码审的复审。修了二十余处，其中一处是文档：上一版的 4/7 和"谐波重叠"解释都来自单切片，换成 28 个切片后重写
- `v1.2.0` 知识库 24→60，CWRU 28→60 例，规则插件，谐波仲裁用数据结案

还没做的：件数扩展容易，难的是找到更多愿意看的人。

详见 [CHANGELOG.md](CHANGELOG.md)。

---

## 许可

MIT。代码随便用、随便改、拿去教学也行。

`references/cwru/` 下的测量数据是第三方数据，MIT 不覆盖，详见 [REFERENCES.md](REFERENCES.md)。
