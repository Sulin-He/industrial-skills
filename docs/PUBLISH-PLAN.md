# 发布方案（A、B 已完成；C、D 决定不做）

本文只给判据和代价，不替你拍板。**已执行**：主仓库 `Sulin-He/industrial-skills` 推送至 `ff3ffbaa`；独立插件仓库 `Sulin-He/dsh-industrial-skills` 创建并带 `dsh-plugin` topic。两次发布均校验 API 身份为 `Sulin-He`，仓库 owner 也是 `Sulin-He`。

**决定不做**：`npm publish` 与 awesome 目录收录 PR。

理由（2026-11-29）：`www.npmjs.com` 被 Cloudflare 人机验证拦住，注册与建令牌都需要换网络或走命令行注册；而 npm 在这里只是**分发渠道**，不是插件运行的前提。已发布的 GitHub 仓库带 `dsh-plugin` topic，社区目录靠抓取 GitHub 仓库做静态校验，不依赖 npm。不发 npm 的唯一损失是市场卡片上少一条「一键安装命令」，用户改用一行源码安装命令即可。为一条便利命令去注册账号、占用不可撤回的包名，不划算。

npm 公开包发布本身免费（npmjs.com Products：$7/月是 Pro/Teams 的私有包与团队权限），卡住的是网络，不是费用。若日后想补，步骤仍在 `docs/npm-login-guide.html`，发布脚本是 `tools/npm_publish.py`。

## 一、现状

| 项 | 状态 |
|---|---|
| 主仓库远端 | `ff3ffbaa`，公开，owner `Sulin-He` |
| 插件仓库 | `a847da6e`，公开，`dsh-plugin` topic 已设置 |
| GitHub 网络 | 2026-11-28 晚曾连接失败；`api.github.com` 与 `codeload.github.com` 可用，`git push` 走 HTTPS 曾被重置 |
| 插件体检 | `python tools/preflight_plugin.py` → 29/29 通过 |
| 插件包体积 | 98 KB |

## 二、要发的东西

1. 主仓库 `Sulin-He/industrial-skills`：三个技能、MCP 服务器、两个可交互界面、CWRU 数据、文档与截图
2. DSH 插件包 `dsh-plugin/`：设置页 + 四步向导，可单独发 npm

## 三、四条渠道与代价

| 渠道 | 动作 | 代价 | 不可逆程度 | 收益 |
|---|---|---|---|---|
| A | `git push origin main` | 一条命令，需网络恢复 | 中：公开历史可用 revert 改，但已被看到 | GitHub 上能看到全部成果 |
| B | 给仓库加 `dsh-plugin` topic | 网页点一下或 API 一次 | 低：可随时删 | 1024 Store 等社区目录自动抓取收录，成本最低 |
| C | `npm publish` 发布 `@sulin-he/dsh-industrial-skills` | 需 npm 账号与登录态 | **高**：包名永久占用，版本不可覆盖 | 解锁 `dsh plugin --profile web add` 一键安装 |
| D | 向 `awesome-dsh-plugin` 发收录 PR | 需 fork + PR，人工审核 | 中：PR 公开 | 精选目录曝光，可控 |

依据：`frank-fan-1058/dsh-document-view/docs/PUBLISHING.md`（查证日期 2026-11-15）、`dsh-plugin.org` 提交插件教程、本机 `@changfenhuang/dsh-genui` 的 `package.json` 与 `cordis.patch.yml`。1024 Store / SkillHub 是社区目录，与 DeepSeek 官方无从属关系。

## 四、我的建议顺序

**先 A + B，C 和 D 再单独决定。** 理由：A 和 B 成本低、可逆；C 会永久占用 npm 包名，D 需要人工审核，都值得单独确认后再做。

如果只做一件事：B。加了 topic 后市场会自动静态校验 `dsh.bundle.patch` 与 patch 文件，两项我们都有。

## 五、需要你定的三件事

1. **推不推 GitHub**：A 做不做？
2. **发不发 npm**：C 做不做？不发的话插件只能「浏览模式」，用户得用 `dsh plugin add file:./dsh-plugin` 从源码装。
3. **插件放哪个仓库**：继续放在主仓库的 `dsh-plugin/` 子目录（简单，但市场收录校验的是仓库根目录的 `package.json`），还是拆成独立仓库（多一个仓库，但直接满足静态校验）？

第 3 点是硬约束：静态校验读的是**仓库默认分支根目录**的 `package.json`。主仓库根目录目前没有，所以若要走 B 的自动收录，需要二选一——在主仓库根加一个 `package.json`，或者把 `dsh-plugin/` 拆成独立仓库。

## 六、发布前的固定动作

```
python tools/preflight_plugin.py       # 29 项清单
python -m unittest discover -s tests  # 238 项
node web/test_core.js                 # 13 项
python skills/skill-audit/scripts/audit.py skills --recursive
```

全部通过才发。发布后我会把远端 SHA、topic、npm 包名和收录链接逐项回报。

## 七、风险

- 公开后即便 revert，提交历史仍可能被缓存或 fork 留存。
- npm 包名一旦占用不能转让给同名包；版本号不能覆盖重发。
- 社区市场收录状态初始为 `unconfirmed`，需人工核实才变 `verified`，时间不由我们控制。
- 插件未在真实 DSH 启动中装载验证（避免改动你正在用的 profile）；首次安装后请看控制台是否有 `[industrial-skills]` 告警。所有注册路径有失败保护，不会带崩 web shell。
