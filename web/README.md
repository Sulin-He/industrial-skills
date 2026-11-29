# 可交互界面

双击 `index.html` 就能用。不需要 Python，不需要装东西，不上传任何数据。

## 打开方式

Windows：右键 `index.html` → 打开方式 → 浏览器。或者拖进浏览器窗口。

第一次打开会看到三张标签页：制图诊断、振动诊断、Skill 审计。

## 三个页签各自做什么

### 制图诊断

左边两个入口：

- **症状检索**：说不清错在哪时用。输入「肋板画了剖面线」，返回条目的成因、改法、标准依据。
- **看图清单**：能看见图时用。30 个问题，每题点「是／否／未看」，右侧实时判定。填满 18 项才给结论，少于 18 项显示「证据不足」。

右边是判定结果和 GB / ISO / ASME 对照表。点开某条体系差异能看到三方写法、会出什么事、怎么核对。

### 振动诊断

把 CSV 拖进虚线框，或直接粘贴数值。填采样率和转速，点「诊断」。

输出结论、置信度、时域特征、三个特征频率，以及一张包络谱图——图上用虚线标出 BPFO / BPFI / BSF 的理论位置，峰有没有落在虚线附近一眼就能看出来。

多列 CSV 按多通道处理。首列如果单调等步长、且没有表头或表头写着 time/时间，会被判为时间轴跳过；列名是 displacement 这类则保留。

这个页签只做全带包络。峭度图选带和 MED 解卷积没移植过来，需要时用命令行版或 MCP。

### Skill 审计

选一个含 `SKILL.md` 的文件夹，浏览器本地读完做静态检查：frontmatter、name 与目录是否一致、description 长度与触发词、引用文件是否存在、凭据形状的字符串、绝对个人路径、目录体积。

Python 语法检查和 `--dynamic` 冒烟不在这里做——那要真正执行代码，浏览器里不合适。

## 深链接

可以把一次查询直接发给别人：

```
index.html#q=肋板画了剖面线
index.html#sample
```

`#q=` 打开就执行检索；`#sample` 会载入一份带三处错误的观测样例，适合当演示。

## 数值是否可信

振动页的算法与 Python 版逐位对齐，两边都比对过：

```bash
python web/parity_check.py          # 合成信号
python web/parity_check.py --cwru   # 仓库里的实测记录
node web/test_core.js               # CSV 解析、FFT 与暴力 DFT 对照、特征值
```

`parity_check.py` 打印一张对照表，判定、得分、RMS、峭度、BPFO、各次谐波的峰底噪比逐项比较。需要 Node.js，没有就跳过。

## 文件说明

| 文件 | 内容 |
|---|---|
| `index.html` | 页面结构与样式，无外链 |
| `data.js` | 由 `build_data.py` 从三个 JSON 生成，不要手改 |
| `vib.js` | 振动算法：FFT、Hilbert 包络、包络谱、CSV 解析 |
| `app.js` | 三个页签的界面逻辑与规则引擎 |
| `test_core.js` | 纯函数测试，`node web/test_core.js` |
| `parity_check.py` | 与 Python 端的一致性比对 |

改了 `skills/drawing-tutor/references/*.json` 之后要重新生成数据：

```bash
python web/build_data.py
```

## 为什么数据要内联

浏览器把每个 `file://` 地址当成独立源，页面不能 `fetch()` 旁边的 JSON 文件。所以数据被打包进 `data.js`，用 `<script src>` 加载——这一条不受同源策略限制。也正因为如此，这个页面可以双击打开，不需要起本地服务器。

## 已知限制

- 只在 Edge 和 Chrome 上验证过。Safari 的 `webkitdirectory` 行为略有不同，拖拽文件夹可能取不到文件。
- 大文件（几十兆的 CSV）会在主线程解析，界面会卡几秒。
- 审计页的凭据检测比命令行版少几条规则，高熵值判定没有移植。
- 没有做移动端适配，窄屏下能读但不好操作。
