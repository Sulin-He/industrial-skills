# 使用截图

五张图来自本机实测，不是示意稿。每张都写了它证明什么、怎么复现。

---

## 一、DeepSeek Harness 认出了这些技能

![技能中心](shots/dsh-01-skills.png)

第一次安装后，技能中心列出「用户技能（~/.dsh/skills）20 个」，其中 `drawing-tutor`、`vibration-zero`、`skill-audit` 三条带「可调用（模型 / 用户）」标记，路径指向各自的 `SKILL.md`。

这一步的意义：DeepSeek Harness 的技能扫描认 `~/.dsh/skills` 这个位置，把目录拷进去就能被发现，不需要改它的配置文件。技能列表在启动时扫描，新增技能后要重启 Harness。

复现：把技能目录复制到 `~/.dsh/skills/`，重启 Harness，左侧「技能中心」。

### 外部仓库的技能也装进来了

![全部技能](shots/dsh-03-all-skills.png)

重启后用户技能从 20 个涨到 23 个。`agent-desktop`、`auto-ontology` 和随后按字母排列的 `scrapling` 都在列表里，同样标着「可调用」。

装进来的来源：

| 仓库 | 技能 | 状态 |
|---|---|---|
| `mattpocock/skills` | 17 个工程与效率技能 | 已装，见 `tools/import_skills.py` |
| `D4Vinci/Scrapling` | 官方 `scrapling-official` | 已装并实测抓取成功 |
| `vercel-labs/agent-desktop` | 从二进制导出的官方技能 | 已装，`agent-desktop status` 正常 |
| `NVIDIA/auto-ontology` | 本机编写的接入说明 | 已装；需要 Docker、uv、NVIDIA key，当前机器没有这三项 |

Scrapling 装在独立目录 `~/.workbuddy/external-libs/scrapling`，运行前要把该目录加入 `PYTHONPATH`，技能正文里写了具体命令。

---

## 二、技能真的被调用，不是被列出来而已

![制图回答](shots/dsh-02-drawing-answer.png)

问「肋板纵向剖切时，剖面区要不要画剖面线」，回答直接给结论「不画」，引用 GB/T 4458.6，并生成一张纵向剖切与横向剖切的对照表。

回答里的三处特征来自 `SKILL.md`：说清「哪个视图、什么结构、什么现象」、用 30 项观测清单逐项核对、跨体系差异单独核对。这说明模型读的是技能正文，不是只看标题。

复现：在 Harness 新开会话，粘贴同一句话。

---

## 三、浏览器界面：制图诊断

![制图页](shots/ui-1-drawing.png)

左边是症状检索和 30 项看图清单，右边是判定结果与 GB / ISO / ASME 对照表。清单填满 18 项才给结论，不足则显示「证据不足」。

复现：双击 `web/index.html`，或直接打开 `index.html#sample` 载入一份带三处错误的样例。

---

## 四、浏览器界面：振动诊断

![振动页](shots/ui-2-vibration.png)

上半部是结论与特征表（RMS、峰值、峭度、峰值因子、四个特征频率），下半部是包络谱。图上三条虚线标出 BPFO / BPFI / BSF 的理论位置，BPFO 处那根线高出背景一个量级，一眼能看出冲击的重复频率落在哪。

这个页面的算法与 Python 版逐位一致，比对脚本是 `web/parity_check.py`。

复现：双击 `web/index.html`，切到「振动诊断」，点「诊断」；或打开 `index.html#tab=vibration&demo-vib` 用内置合成信号演示。

---

## 五、浏览器界面：Skill 审计

![审计页](shots/ui-3-audit.png)

选一个含 `SKILL.md` 的文件夹，浏览器本地读完做静态检查：frontmatter、name 与目录是否一致、description 长度与触发词、引用文件是否存在、凭据形状的字符串、绝对路径、目录体积。

浏览器里不做 Python 语法检查和 `--dynamic` 冒烟——那要真正执行代码。这两项留给命令行版。

复现：双击 `web/index.html`，切到「Skill 审计」，拖入任意技能目录。

---

## 截图之外：命令行与 MCP

三个宿主里的调用方式不同：

| 宿主 | 入口 | 说明 |
|---|---|---|
| WorkBuddy / Claude Code | `~/.workbuddy/skills/` 或 `~/.claude/skills/` | 认 SKILL.md |
| DeepSeek Harness | `~/.dsh/skills/` | 认 SKILL.md，见上图 |
| Codex CLI | `~/.codex/config.toml` 里的 `[mcp_servers]` | **不认 SKILL.md**，只能走 MCP |

MCP 服务器的配置示例在 `mcp/README.md`。
