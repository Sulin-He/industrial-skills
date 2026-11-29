# 工业工具台 · DSH 插件

把三个零依赖工程工具做成 DeepSeek Harness 的原生设置页：制图诊断、振动诊断、Skill 审计。

界面是四步向导：选工具 → 填参数（带默认值与即时校验）→ 本地体检（有失败项就禁用运行）→ 执行结果（可复制、可重跑）。数据只在本机浏览器里计算，不上传。

## 安装

本仓库由 [Sulin-He](https://github.com/Sulin-He) 发布，MIT 许可。

前置：Node.js >= 22.19，已装 dsh 命令行。

```bash
npm install -g @deepseek-ai/dsh
dsh plugin --profile web add @sulin-he/dsh-industrial-skills
dsh web
```

重启 web 后，在「设置 → 工业工具台」点「打开四步向导」。也可以直接访问 `http://127.0.0.1:<端口>/api/industrial-skills`。

## 从源码调试

```bash
git clone https://github.com/Sulin-He/dsh-industrial-skills.git
cd dsh-industrial-skills
dsh plugin --profile web add file:.
```

`dsh plugin add` 会读本包 `dsh.bundle.patch`，自动把插件行加进 profile，不需要手改 `cordis.patch.yml`。

## 结构

| 文件 | 作用 |
|---|---|
| `lib/index.js` | 宿主半：注册回环限定的静态路由，把向导页面交给浏览器 |
| `lib/client.js` | 浏览器半：通过 `settings.section` 注册设置页 |
| `wizard/` | 四步向导，纯 HTML + JS，复用主仓库 `web/` 的数据与算法 |
| `cordis.patch.yml` | bundle 插件行 |
| `locale/` | 中英文展示文案 |

## 边界

- 不读取用户数据，不启动子进程，不写文件。
- 路由只接受 127.0.0.1 / localhost 的 GET 与 HEAD。
- 浏览器端不做 Python 语法检查和 `--dynamic` 冒烟，那两项留给命令行版。
