# industrial-skills

Three small engineering tools written against the Python standard library. No
packages to install, no datasets to download, `git clone` and run.

**[中文说明](README.zh-CN.md)**

---

## Why

I wanted to run a bearing-fault example for a course project. The tutorial's
first line was `pip install numpy scipy scikit-learn`, the second was a 200 MB
dataset. My C: drive had 39 GB free, NumPy would not install, and nothing after
line one ever ran.

So I rewrote the useful parts using only the standard library. It is slower: a
16384-point FFT takes about 0.3 s here versus under 1 ms in NumPy. That trade is
deliberate. What I needed was the ability to start on a machine with nothing
installed, not speed.

---

## The three tools

| Tool | What it does | State |
|---|---|---|
| `drawing-tutor` | Common errors in mechanical drawings, plus GB / ISO / ASME reading differences | 24 entries, 30-item inspection checklist, 7 adoption mappings |
| `vibration-zero` | Bearing fault diagnosis from a vibration record | 16/28 slices of real CWRU records |
| `skill-audit` | Quality and security check for an Agent Skill | 15 static + 5 behavioural checks |

---

## 1. drawing-tutor

Engineering drawing has a small set of errors that recur every term: whether a
rib gets hatching when cut longitudinally, whether a half section is divided by a
wavy or a chain line, whether a fit is written hole-first or shaft-first.

The tool keeps 24 of those as a searchable list. Describe the symptom, get the
cause, the fix and the clause it comes from.

```bash
python skills/drawing-tutor/scripts/diagnose.py --symptom "剖视图里肋板画了剖面线"
```

It cannot see. That is not a bug waiting to be fixed, so this version takes the
indirect route: the reading is broken into 30 fixed questions. Whoever can see
the sheet fills in facts only; the rules do the judging.

```bash
python skills/drawing-tutor/scripts/check_drawing.py --checklist
python skills/drawing-tutor/scripts/check_drawing.py --input obs.json
```

The side effect is that the judgement becomes reviewable. Who filled what, and
which rule fired, all sit in the JSON. "I think this section view is wrong" is
not reviewable.

Building the standards layer corrected me on a fact I had wrong. GB/T 1182-2018
*modifies* ISO 1101:2017 (MOD), it does not adopt it identically (IDT). One
letter, and it changes whether you may assume clause-by-clause correspondence.
Every row in the mapping table carries its verification status; `unverified`
means I could not confirm it and you should open the standard yourself.

---

## 2. vibration-zero

A localised bearing defect produces weak impacts, and each impact rings the
structure at a few kHz. The ringing carries no fault information; its repetition
rate does, and that rate is a geometric constant of the bearing: BPFO for the
outer race, BPFI for the inner, BSF for the rolling element.

The main decision is still the envelope spectrum. This version adds three more
methods.

**Cepstrum.** The envelope spectrum needs the shaft speed to know where to look.
The cepstrum does not: an impact repeating every T seconds peaks at quefrency T.

**Kurtogram.** Envelope analysis needs a demodulation band. Too wide and the
noise wins, too narrow and the impulse smears. The kurtogram scores the envelope
kurtosis of every candidate band and takes the highest. This implementation is a
dyadic filter bank; it omits the 1/3-ternary rows of Antoni's original.

**MED.** The transfer path is a low-pass channel, so impacts arrive deformed. MED
designs a filter that maximises output kurtosis, which is the same as making the
signal as impulsive as possible.

**Multi-channel.** Two channels agreeing is worth more than one. Three channels
disagreeing produce a conflict report, not an average.

### Result on real data

Earlier versions were tested on synthetic signals only, 4/4. That is not a
result: the generator and the detector share the same physical assumption, so
the test proves the wiring is connected and nothing else.

This version ships 7 real CWRU drive-end records, four independent 4096-point
slices each, in `references/cwru/`: 28 cases, about 1.4 MB, no download needed.

The result is a distribution, not a point, and the reason is in the table.

| Record | Truth | Hits | Verdict distribution |
|---|---|---|---|
| 97_normal | normal | 4/4 | normal ×4 |
| 105_inner | inner 0.007" | 4/4 | inner ×4 |
| 118_ball | ball 0.007" | 0/4 | normal ×4 |
| 130_outer | outer 0.007" | 4/4 | outer ×4 |
| 169_inner | inner 0.014" | 4/4 | inner ×4 |
| 185_ball | ball 0.014" | 0/4 | uncertain ×4 |
| 197_outer | outer 0.014" | 0/4 | inner ×2, normal ×2 |

**16/28 = 57.1%.** By class: normal 4/4, inner 8/8, outer 4/8, ball 0/8.

The three failures are not the same kind of failure, which is exactly why one
slice per record was not enough:

- **Ball faults are missed consistently.** All 8 slices miss. 118 always reads
  `normal`; 185 always reads `uncertain`, which at least says the evidence was
  insufficient rather than inventing a healthy verdict. BSF sits at roughly 1.3
  times the local floor and 2×BSF at 2.4–2.7, all under the threshold of 3.0.
- **197_outer swings around the threshold.** Two slices say inner, two say
  normal, none says outer. This is not a harmonic-attribution mistake, it is
  weak outer-race evidence plus a decision boundary. The previous version of
  this file described it as the former, which was a mechanism invented from a
  single draw.
- **Inner, and the strong outer record, are detected every time.** 8/8 and 4/4.
  That part is trustworthy.

All four preprocessing modes — full band, kurtogram band selection, MED,
MED with band selection — score 16/28. The three methods added in v1.1 do not
improve accuracy on this dataset, and that is written down rather than buried.

### Cepstrum, honestly

Two halves, and the second one is worse than the previous version admitted.

On a synthetic impulse train, injected at 107.36 Hz, the cepstrum measured
107.14 Hz: 0.20% error.

On the 24 real fault slices, the top envelope-cepstrum peak matched the true
characteristic frequency **zero times**. Relaxing to the top three peaks gives
3/24, all of them in the ball records — the class that is not detected anyway.
The envelope cepstrum has no discriminating power on this data.

Inner-race defects are modulated by shaft rotation and impacts slip between
revolutions, so the cepstral peak broadens; the outer race is stable but too
weak to rise above the 1X modulation. The method is kept because it is accurate
on the clean impulse trains a textbook uses, and it is labelled as corroboration
everywhere it appears.

One inherent behaviour worth knowing: every real record has a low-quefrency ridge
that dominates the global maximum. On 105_inner the global peak sits at 6 Hz
while the true repetition (162 Hz) is seventh. The fix is liftering: search only
20–500 Hz.

### Kurtogram band selection

Test signal: white noise plus an impulse train confined to one band, five
different bands.

A 16-tap half-band filter picked the right band in 4 of 5 cases; its transition
band is about 0.2 fs wide, so adjacent bands leak and the kurtosis peak lands one
bin over. 33 taps scores 5 of 5 in 0.9 s. 65 taps also scores 5 of 5 but takes
1.7 s. The default is 33.

---

## 3. skill-audit

Tools now generate SKILL.md files, but few people check whether the result
works. Three recurring failures: a description too abstract to ever trigger, a
document that references a script that does not exist, a credential or an
absolute path left in the file.

```bash
python skills/skill-audit/scripts/audit.py skills --recursive
python skills/skill-audit/scripts/audit.py skills --recursive --dynamic
```

Three old weaknesses were addressed.

**YAML parsing** went from "only `key: value`" to a real subset parser: block
mappings, block sequences, nesting, block scalars with chomping, quoted scalars
that wrap across lines, flow collections, comments, scalar anchors, multi-line
plain scalars. Constructs outside the subset raise with a line number instead of
being misread.

It was checked differentially: PyYAML generated 200 random documents, this
parser read them, values compared. All 200 agree. PyYAML is a development oracle
only and is never imported at runtime.

**Secret detection** went from six regexes to three tiers: vendor format, high
entropy with a secret keyword on the same line, high entropy without context.
Thresholds were calibrated against labelled corpora:

| Corpus | Samples | Precision | Recall |
|---|---|---|---|
| Tuning | 66 | 1.000 | 1.000 |
| Hold-out | 22 | 1.000 | 1.000 |

The hold-out was written after the thresholds were fixed and never used to tune
them. Its genuine first-pass score was **recall 0.750**: two misses, one real
(Slack webhooks were not covered) and one my own labelling mistake (an all-zero
placeholder marked as a secret). Both were fixed. Both numbers are in
`tests/test_secretscan.py`; the first pass was not quietly deleted.

**Behavioural checks.** `--dynamic` runs `--help` on every script named in
SKILL.md, with a timeout, and parses every JSON/YAML in the directory. It is off
by default because it executes code from the directory being audited.

One check needs no execution: A13 reads the script's `add_argument` calls and
reconciles them against the `--flag` strings in the documentation. It catches
"the docs promise `--json`, the script never defines it".

The auditor has caught itself twice. Once it flagged its own detection rules as
credentials; once it flagged a path used as a documentation example. Both are now
handled with an inline exemption, `# audit:ignore A8`, scoped to one line.

---

## Thirty seconds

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

Python 3.9 or newer. Nothing else.

---

## Why zero dependencies

Because it costs performance, and I am not going to hide that.

A 16384-point FFT takes roughly 0.3 s in pure Python, under 1 ms with NumPy.
Analysing one minute of 12 kHz data needs 44 transforms, about 13 seconds. Fine
for a single record, hopeless in bulk.

Zero dependencies buys exactly one thing: it starts on a machine with nothing
installed.

The right framing is that this is an entry point, not a production tool. The
moment it feels slow, move to NumPy and SciPy; apart from the install step they
are better at everything.

One consequence of that framing should be stated up front: a hand-written FFT has
no community validation. It is checked against a brute-force DFT, but only up to
64 points. Numerical behaviour at 16384 points is not verified.

---

## What these tools cannot do

| Tool | Limit |
|---|---|
| `drawing-tutor` | Cannot see a drawing; the checklist is an indirect route. Standards mapping stops at adoption relationships, not clause-level comparison |
| `vibration-zero` | 7 records, 28 slices, 16/28. Ball faults missed every time, one weak outer record swings around the threshold, cepstrum has no discriminating power on real data, kurtogram dyadic only, multi-channel shows agreement but cannot locate a defect |
| `skill-audit` | Static checks cannot judge whether the logic is right; `--dynamic` is a `--help` smoke test; entropy false-positive rate will shift on a different codebase |

None of them replaces a textbook, a standard, or an engineer.

Each replaces one moment: the one where you were about to open a search box and
type the same question for the fifth time.

---

## Versions

`v1.1.1` — 207 tests, no third-party dependencies.

- `v1.0.0` three working tools, 81 tests
- `v1.1.0` close each tool's biggest gap, and move validation from synthetic
  signals to real data
- `v1.1.1` a review pass that treated the v1.1.0 code as someone else's. A list of
  fixes, one of them in the documentation: the published 4/7 and the "harmonic
  overlap" explanation for 197_outer were both artefacts of using one slice per
  record

Still open:

- `drawing-tutor`: grow the knowledge base from 24 to 60 entries
- `vibration-zero`: a larger CWRU subset, so the distribution rests on more
  than 7 records
- harmonic attribution arbitration — needs enough records to justify a rule
- `skill-audit`: rule plugins

See [CHANGELOG.md](CHANGELOG.md).

---

## Licence

MIT. Use it, change it, teach with it.
