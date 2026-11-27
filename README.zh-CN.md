# industrial-skills

大一上，我做了三个小工具。

不是因为我技术好，是因为我需要的东西，没有一个是我能直接跑起来的。

**[English README](README.md)**

---

## 起因

我的笔记本 C 盘只剩 39 GB，没装 NumPy。

我搜「轴承故障诊断」，看到的第一行代码永远是：

```bash
pip install numpy scipy scikit-learn
```

然后让你去下载一个 200 MB 的数据集。

三件事，任何一件失败，后面的代码就不用跑了。

所以我把同样的工具，用 Python 标准库重写了一遍。不装包，不建虚拟环境，不下载数据集，clone 下来直接跑。

它们不比专业工具快。它们只是**能启动**。

---

## 这三个东西分别解决什么

### 一、`drawing-tutor` —— 我的图到底错在哪

工程制图课上一个学期会被问七遍同一个问题：**"肋板纵向剖切，到底要不要画剖面线？"**

老师每次都耐心讲，但我知道第八遍的时候他会烦。

这个工具把那 24 个反复出现的错误做成了可检索的清单。你用一句话描述症状，它还你：错在哪、为什么错、正确做法、依据哪条国标。

```bash
python skills/drawing-tutor/scripts/diagnose.py --symptom "剖视图里肋板画了剖面线"
```

```
[1] SE-01  匹配度 0.56
    纵向剖切肋板被画了剖面线
    成因：当剖切平面纵向通过肋板、轮辐、薄壁等结构时，这些结构按不剖处理…
    修正：保留肋板完整轮廓，其区域不填充剖面线…
    依据：GB/T 4458.6
```

**它看不懂图。** 你得用文字描述症状。这是它只有 24 KB、能秒开的代价。

---

### 二、`vibration-zero` —— 不装 NumPy 也能做轴承诊断

这个稍微有点意思。

轴承上有个小坑的时候，它不会发出明显的噪音。它每秒会轻轻敲几千下，每一下都把结构激起几 kHz 的共振。

**共振本身不携带故障信息，它的重复频率才携带。** 而这个频率，恰好等于轴承的一个几何常数——外圈叫 BPFO，内圈叫 BPFI，滚动体叫 BSF。

要把它找出来，得先解调：取包络，再对包络做变换。原本看不见的故障频率，就浮出来了。

整条链路都是手写的：

| 部件 | 文件 | 说明 |
|---|---|---|
| 基-2 FFT | `dsp.py` | 用暴力 DFT 对标的，不是自己验自己 |
| Hilbert 包络 | `dsp.py` | 通过 FFT 构造解析信号 |
| 十个时域特征 | `features.py` | RMS、峭度、峰值因子…… |
| 故障频率 | `bearing.py` | 由几何参数算 BPFO / BPFI / BSF / FTF |
| 合成故障 | `synth.py` | 周期冲击激起共振 |
| 诊断 | `diagnosis.py` | 包络谱证据 vs 理论频率 |

```bash
python skills/vibration-zero/scripts/demo.py --all
```

```
[PASS] 注入=normal 诊断=normal    置信度=medium 得分=2.23
[PASS] 注入=outer  诊断=outer     置信度=high   得分=75.45
[PASS] 注入=inner  诊断=inner     置信度=high   得分=58.67
[PASS] 注入=ball   诊断=ball      置信度=high   得分=40.33
```

**必须说清楚的一件事：** 这些信号是我用同一套冲击模型生成的，而检测算法也是围绕这套模型设计的。

4/4 只能证明**流程接对了**，不能证明**在真实数据上也准**。下一步是用 CWRU 实测数据验证，我预计分数会掉得很厉害。

它还会主动标出自己的不确定。CWRU 6205 在 1797 rpm 下，BPFO 的 3 次谐波是 322.08 Hz，BPFI 的 2 次谐波是 324.38 Hz，只差 0.7%。一个真实的外圈峰，会被顺带算成内圈的证据。它不偷偷选一个，而是直接说：

```
! 2X 峰值 322.3 Hz 亦可由 BPFO x3 解释，证据归属存疑
```

---

### 三、`skill-audit` —— 发出去之前，先检查一遍

现在有工具能自动生成 `SKILL.md` 了。但很少有人检查生成出来的东西**到底能不能用**。

我反复踩的三个坑：

1. **description 写得太抽象，模型永远不触发它。** 最常见，也最隐蔽——你写了一个永远加载不进来的技能。
2. **文档里引用了不存在的脚本。** 用户照着做，直接报错。
3. **API Key 或本机路径被写进文件。** 发一次，就永远留在 Git 历史里。

```bash
python skills/skill-audit/scripts/audit.py skills --recursive
```

它第一次跑的时候，**把矛头指向了自己**——报告说它自己的文档里写了绝对路径。这件事被我记进了审查报告，不是编的演示。

---

## 三十秒上手

```bash
git clone https://github.com/Sulin-He/industrial-skills.git
cd industrial-skills

python skills/drawing-tutor/scripts/diagnose.py --symptom "半径漏写R"
python skills/vibration-zero/scripts/demo.py --all
python skills/skill-audit/scripts/audit.py skills --recursive
python -m unittest discover -s tests
```

只要有 Python 3.9 以上，别的都不用装。

---

## 为什么非要"零依赖"

因为它确实牺牲了性能，我不打算掩饰。

16384 点的 FFT，纯 Python 大约 0.3 秒，NumPy 不到 1 毫秒。分析一分钟 12 kHz 的数据需要 44 次变换，大约 13 秒。单条记录没问题，批量处理就别想了。

零依赖只买到一件事：**在一台什么都没装的机器上，它能跑。**

对一个系统盘快满的学生笔记本来说，这就是"能开始"和"没法开始"的区别。

正确的定位是：**它是入口，不是生产工具。** 当你觉得它慢了，就该换 NumPy 和 SciPy 了——除了安装这一步，它们什么都更好。

---

## 它做不到什么

| 工具 | 局限 |
|---|---|
| `drawing-tutor` | 只认文字，看不懂图。只覆盖 GB 体系，不覆盖 ISO/ASME 的差异条款 |
| `vibration-zero` | 只支持单通道。只做包络分析，没有倒谱、谱峭度、解卷积。只在合成信号上验证过 |
| `skill-audit` | 只做静态检查。YAML 解析是简化版。密钥检测是黑名单 |

这三个东西都替代不了教材、标准或工程师。

它们只替代一个瞬间：你本来要打开搜索框，把同一个问题输入第五遍的那个瞬间。

---

## 版本

`v1.0.0` —— 三个工具都能跑，81 个测试通过，零第三方依赖。

后续计划：

- `v1.1` —— 用 CWRU 真实数据验证 `vibration-zero`，如实报告准确率下降多少
- `v1.2` —— `drawing-tutor` 知识库扩充（现在 24 条，目标 60 条）
- `v1.3` —— `skill-audit` 支持规则插件，不改核心就能加检查项

详见 [CHANGELOG.md](CHANGELOG.md)。

---

## 许可

MIT。随便用，随便改，拿去教学也行。
