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

| Tool | What it does | Size |
|---|---|---|
| `drawing-tutor` | Common errors in mechanical drawings, plus GB / ISO / ASME reading differences | 60 entries, 30-item checklist, 7 adoption mappings |
| `vibration-zero` | Bearing fault diagnosis from a vibration record | 15 records, 60 slices, 36/60 |
| `skill-audit` | Quality and security check for an Agent Skill | 15 static checks, 2 plugin rules, 5 behavioural checks |

---

## 1. drawing-tutor

Engineering drawing has a small set of errors that recur every term: whether a
rib gets hatching when cut longitudinally, whether a half section is divided by a
wavy or a chain line, whether a fit is written hole-first or shaft-first.

The tool keeps 60 of those as a searchable list, in six groups: projection,
section, tolerance, dimension, surface texture, and standard parts. Describe the
symptom, get the cause, the fix and the clause it comes from.

```bash
python skills/drawing-tutor/scripts/diagnose.py --symptom "剖视图里肋板画了剖面线"
```

### The reading checklist

The tool cannot see. That is its boundary, not a bug waiting to be fixed. The
workaround is to separate reading from judging: a fixed checklist of 30
questions, where whoever can see the sheet fills in facts only and the rules do
the judging.

```bash
python skills/drawing-tutor/scripts/check_drawing.py --checklist
python skills/drawing-tutor/scripts/check_drawing.py --input obs.json
```

Below 18 answered fields the tool refuses to judge and exits 4. Few answers mean
"not looked at", not "clean".

The side effect is that a judgement becomes reviewable: who filled what, and
which rule fired, all sit in the JSON.

### Standards comparison

GB, ISO and ASME are easy to mix up. The tool carries 7 adoption relationships
and 6 differences that matter when reading, each with a verification status.

```bash
python skills/drawing-tutor/scripts/standards.py --list
python skills/drawing-tutor/scripts/standards.py --divergence DIV-02
```

`verified` means confirmed on a standards body page; `system_level` means
convention with no clause number cited; `unverified` means not confirmed, open
the standard yourself.

Building this corrected a fact I had wrong: GB/T 1182-2018 *modifies* ISO
1101:2017 (MOD), it does not adopt it identically (IDT). One letter, and it
changes whether you may assume clause-by-clause correspondence.

A more useful ASME difference: Y14.5-2018 removed symmetry and concentricity
(14 tolerances down to 12). ISO 1101 still defines both. The same symbol carries
different force under the two systems.

---

## 2. vibration-zero

A localised bearing defect produces weak impacts, and each impact rings the
structure at a few kHz. The ringing carries no fault information; its repetition
rate does, and that rate is a geometric constant of the bearing: BPFO for the
outer race, BPFI for the inner, BSF for the rolling element.

The main decision is the envelope spectrum. Three supporting methods are
implemented alongside it.

**Cepstrum.** The envelope spectrum needs the shaft speed to know where to look.
The cepstrum does not: an impact repeating every T seconds peaks at quefrency T.

**Kurtogram.** Envelope analysis needs a demodulation band. Too wide and the
noise wins, too narrow and the impulse smears. The kurtogram scores the envelope
kurtosis of every candidate band and takes the highest. This implementation is a
dyadic filter bank.

**MED.** The transfer path is a low-pass channel, so impacts arrive deformed. MED
designs a filter that maximises output kurtosis, sharpening them again.

**Multi-channel.** Each channel is diagnosed, then combined by an explicit voting
rule. Disagreement is reported as a conflict, not averaged away.

### Result on real data

The repository ships 15 real CWRU drive-end records, four independent 4096-point
slices each: 60 cases, about 2.9 MB, no download needed.

| Record | Truth | Hits | Verdict distribution |
|---|---|---|---|
| 97_normal | normal | 4/4 | normal ×4 |
| 98_normal | normal | 4/4 | normal ×4 |
| 105_inner | inner 0.007" | 4/4 | inner ×4 |
| 106_inner | inner 0.007" | 4/4 | inner ×4 |
| 108_inner | inner 0.007" | 4/4 | inner ×4 |
| 169_inner | inner 0.014" | 4/4 | inner ×4 |
| 118_ball | ball 0.007" | 0/4 | normal ×4 |
| 119_ball | ball 0.007" | 0/4 | normal ×3, outer ×1 |
| 185_ball | ball 0.014" | 0/4 | uncertain ×4 |
| 186_ball | ball 0.014" | 0/4 | uncertain ×4 |
| 130_outer | outer 0.007" | 4/4 | outer ×4 |
| 131_outer | outer 0.007" | 4/4 | outer ×4 |
| 144_outer | outer 0.007" | 4/4 | outer ×4 |
| 197_outer | outer 0.014" | 0/4 | inner ×2, normal ×2 |
| 198_outer | outer 0.014" | 0/4 | normal ×3, inner ×1 |

**36/60 = 60.0%.** By class: normal 8/8, inner 16/16, outer 12/20, ball 0/16.

Nine records are right in every slice, six are wrong in every slice, and none
wavers between right and wrong. The failures cluster in two places:

- **Ball faults are missed entirely.** Across 16 slices the BSF peak sits at
  about 1.3 times the local floor and 2×BSF at 2.4–2.7, all under the threshold
  of 3.0. The evidence exists; it is not strong enough.
- **The 0.014" outer records (197, 198) are missed entirely.** Their kurtosis is
  2.9–3.1, close to Gaussian, so the impacts barely exist in the drive-end
  signal. The verdict swings between inner and normal, which says the evidence
  sits right at the boundary. The 0.007" outer records (130, 131, 144) are all
  detected.

All four preprocessing modes — full band, kurtogram band selection, MED, MED with
band selection — score 36/60. The three supporting methods do not improve
accuracy on this dataset, and that is written down rather than buried.

### Cepstrum, measured

On a synthetic impulse train, injected at 107.36 Hz, the cepstrum measured
107.14 Hz: 0.20% error.

On the 48 real fault slices, the top envelope-cepstrum peak matched the true
characteristic frequency zero times. Relaxing to the top three gives 3/48, all in
the ball records, which are not detected anyway.

The method is kept because it is accurate on the clean impulse trains a textbook
uses. In practice it is reported as corroboration, never as the verdict.

### Harmonic attribution

BPFO's third harmonic and BPFI's second differ by 0.7%, so in principle they can
impersonate each other. Four scoring weights were tried on the 60 slices
(0.7/0.3, 0.9/0.1, fundamental only, harmonics only). The first three give
identical results; the fourth is worse.

The errors on this dataset have nothing to do with harmonic attribution: the
records that fail have no evidence at all, rather than evidence attributed to the
wrong source. No arbitration rule was added.

### Kurtogram band selection

Test signal: white noise plus an impulse train confined to one band, five
different bands.

A 16-tap half-band filter picked the right band in 4 of 5 cases; its transition
band is about 0.2 fs wide, so adjacent bands leak and the kurtosis peak lands one
bin over. 33 taps scores 5 of 5 in 0.9 s. 65 taps also scores 5 of 5 but takes
1.7 s. The default is 33.

---

## 3. skill-audit

Tools now generate SKILL.md files, but few people check whether the result works.
Three recurring failures: a description too abstract to ever trigger, a document
that references a script that does not exist, a credential or an absolute path
left in the file.

```bash
python skills/skill-audit/scripts/audit.py skills --recursive
python skills/skill-audit/scripts/audit.py skills --recursive --dynamic
```

### Checks

Fifteen static checks cover file existence, frontmatter types and duplicate keys,
description trigger words, document length, referenced files, credentials,
absolute paths, Python syntax, directory size, per-file size, and reconciliation
between documented flags and the script's argparse.

Three behave differently from the previous release:

**A11 is critical.** It means "the scan did not finish", and an unfinished scan
cannot be reported as a pass. The previous version downgraded it to a warning and
left the exit code at 0, so a directory containing a real credential but
exceeding the size budget was certified clean. The report now names the files
that were never checked.

**A13 executes nothing.** It reads the script's `add_argument` calls and
reconciles them against the `--flag` strings in the documentation, catching "the
docs promise `--json`, the script never defines it".

**A14 catches duplicate keys.** The same key twice is illegal in YAML; the old
parser silently kept the last one.

### Secret detection

The old version was six regular expressions: it caught keys with a recognisable
prefix and nothing else. A 32-byte random token from an internal service has no
prefix, so it walked straight past.

Three tiers now: vendor format (critical), high entropy with a secret keyword on
the same line (warning), high entropy without context (info, non-blocking). The
thresholds were calibrated against labelled corpora:

| Corpus | Samples | Precision | Recall |
|---|---|---|---|
| Tuning | 66 | 1.000 | 1.000 |
| Hold-out | 22 | 1.000 | 1.000 |

The hold-out was written after the thresholds were fixed and never used to tune
them. Its genuine first-pass score was recall 0.750: two misses, one real (Slack
webhooks were not covered) and one my own labelling mistake (an all-zero
placeholder marked as a secret). Both numbers are in `tests/test_secretscan.py`.

Reported values are always masked. A scanner that prints the key into a CI log
has moved the leak, not found it.

High-entropy findings are capped at 5 per file with a count of the rest. A
lockfile can produce dozens of hash warnings, and listing them all buries the one
that matters.

### Rule plugins

Each module under `scripts/rules/` is one rule, exposing `CODE`, `TITLE`,
`SEVERITY` and `check(skill_dir)`. Adding a check does not touch `audit.py`.

Plugins are loaded from the auditor's own directory, never from the directory
being audited. An auditor that executes code from its input has handed the
verdict to its input.

Two ship with it: A16 looks for TODO, FIXME and 待补 in SKILL.md prose (code
fences excluded), A17 flags any reference file over 200 KB.

A16 misfired on its own first run, treating the 占位 inside "占位符" as an author
marker. The word list was narrowed.

### Behavioural checks

`--dynamic` runs `--help` on every script named in SKILL.md with a timeout,
catches tracebacks, and parses every JSON/YAML in the directory.

It is off by default because it executes code from the directory being audited.
Turning it on prints a warning to stderr.

### YAML parsing

What used to read only `key: value` is now a real subset parser: block mappings,
block sequences, nesting, block scalars with chomping, quoted scalars that wrap
across lines, flow collections, comments, anchors on scalars and on collections,
multi-line plain scalars. Nesting beyond 100 levels raises instead of reaching
the interpreter's recursion limit.

Checked differentially: PyYAML generated 200 random documents, this parser read
them, values compared, all agree. PyYAML is a development oracle only and is
never imported at runtime.

---

**Author: [Sulin-He](https://github.com/Sulin-He)** · MIT · Released 2026-11-29

The native DeepSeek Harness plugin lives in its own repository: **[Sulin-He/dsh-industrial-skills](https://github.com/Sulin-He/dsh-industrial-skills)** (`dsh-plugin` topic, auto-discovered by community marketplaces). Install from source with `dsh plugin --profile web add file:./dsh-plugin`.

## Four-step wizard and DSH plugin

Open `web/wizard.html` by double-click. Four steps: pick a tool, fill parameters with defaults and inline validation, pass a local preflight gate, then read the result with copy and re-run. `dsh-plugin/` is the native DeepSeek Harness Web UI plugin that mounts the same wizard as a settings page.

Publishing options: [docs/PUBLISH-PLAN.md](docs/PUBLISH-PLAN.md).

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

## Performance

Zero dependencies is paid for in speed.

A 16384-point FFT takes roughly 0.3 s in pure Python, under 1 ms with NumPy.
Analysing one minute of 12 kHz data needs 44 transforms, about 13 seconds. Fine
for a single record, hopeless in bulk.

The kurtogram takes 0.9 s on 8192 points, 25 MED iterations about 0.3 s, and all
60 CWRU slices about 8 s.

A hand-written FFT also has no community validation. It is checked against a
brute-force DFT, but only up to 64 points. Numerical behaviour at 16384 points is
not verified.

---

## What these tools cannot do

| Tool | Limit |
|---|---|
| `drawing-tutor` | Cannot see a drawing; the checklist is an indirect route. Standards mapping stops at adoption relationships, not clause-level comparison. 60 entries cover common classroom errors, not everything. Title-as-query retrieval hits 51/60 on the first try |
| `vibration-zero` | 15 records, 60 slices, 36/60. Ball faults entirely missed, 0.014" outer records entirely missed, cepstrum has no discriminating power on real data, kurtogram dyadic only, multi-channel shows agreement but cannot locate a defect |
| `skill-audit` | Static checks cannot judge whether the logic is right; `--dynamic` is a `--help` smoke test; entropy false-positive rate will shift on a different codebase |

None of them replaces a textbook, a standard, or an engineer.

Each replaces one moment: the one where you were about to open a search box and
type the same question for the fifth time.

---

## Versions

`v1.2.0` — 221 tests, no third-party dependencies.

- `v1.0.0` three working tools, 81 tests
- `v1.1.0` close each tool's biggest gap, and move validation from synthetic
  signals to real data
- `v1.1.1` a review pass that treated the v1.1.0 code as someone else's. A list
  of fixes, one of them in the documentation: the published 4/7 and the "harmonic
  overlap" explanation for 197_outer were both artefacts of using one slice per
  record
- `v1.2.0` knowledge base 24→60, CWRU 28→60 cases, rule plugins, harmonic
  attribution closed with data

See [CHANGELOG.md](CHANGELOG.md).

---

## Licence

MIT. Use it, change it, teach with it.

The measurement data under `references/cwru/` is third-party and not covered by
that licence; see [REFERENCES.md](REFERENCES.md).
