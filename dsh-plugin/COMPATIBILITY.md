# 兼容性

| 项 | 值 |
|---|---|
| 宿主 | DeepSeek Harness，web profile |
| Node.js | >= 22.19 |
| 平台 | Windows / macOS / Linux（只依赖浏览器） |
| 网络 | 不需要出网；路由仅回环 |
| 依赖 | 运行时零第三方依赖；设置页组件惰性加载宿主已有的 React |

已核对的结构依据：本机 `~/.dsh/profiles/desktop/node_modules/@changfenhuang/dsh-genui` 的 `package.json`（`dsh.bundle.patch` / `dsh.client.inject`）与 `cordis.patch.yml`；社区设置页插件 `zebbkira/dsh-skills-mcp-manager` 的 `src/index.ts`、`src/client/index.ts`、`src/routes.ts`（`apply(ctx)`、`settings.section` 槽位、`WebRoute` 的 `kind/path/handler` 格式）；DeepSeek Harness 官方 `docs/user/develop/basic/index.md`。

静态校验：JSON、YAML、ESM 语法均通过；向导页面在 Edge 无头模式下逐步截图验证（选工具、体检、结果、包络谱图）。

未在真实 DSH 启动中装载验证：为避免改动正在使用的 profile，安装动作留给用户执行。装载后如设置页未出现，请查看控制台以 `[industrial-skills]` 开头的告警；插件所有注册路径都有失败保护，不会带崩 web shell。
