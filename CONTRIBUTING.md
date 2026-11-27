# Contributing

This is a one-person project, but it is not a closed one. Three things are genuinely useful, in order of value:

## 1. Add a knowledge entry to `drawing-tutor`

The most valuable contribution, and the easiest. If you hit a drawing mistake that is not in the list yet:

1. Open `skills/drawing-tutor/references/errors.json`.
2. Append an object with every field filled:

```json
{
  "id": "SE-09",
  "category": "section",
  "title": "简短说清这个错误",
  "symptoms": ["至少三个不同说法", "包括同学常说的口语", "不要只写术语"],
  "cause": "为什么错——讲原理，不讲结论",
  "fix": "怎么改——可操作，能照着做",
  "standard": "GB/T xxxx",
  "severity": "high"
}
```

3. Run `python -m unittest discover -s tests` — the knowledge-base tests will reject
   duplicate IDs, missing fields, unknown categories, and entries with fewer than
   three symptoms.

**Two rules that matter.** A new entry must not lower the ranking of existing ones
for their own test queries (see `tests/test_drawing.py`). And `symptoms` should
contain how students actually describe the problem, not how the textbook does.

## 2. Test on real vibration data

`vibration-zero` has only ever been run on synthetic signals. If you have a real
record with a known fault — CWRU, Paderborn, JNU, XJTU-SY, or your own bench — run:

```bash
python skills/vibration-zero/scripts/diagnose.py --csv your_record.csv --fs 12000 --rpm 1797
```

and open an issue with the resulting verdict, the true label, and the sampling
parameters. **Negative results are more useful than positive ones.** A case where
it gets the wrong answer is worth more than a case where it agrees.

## 3. Report a false positive in `skill-audit`

If the auditor flags something that is actually fine, that is a bug — false
positives are what kill auditing tools. Include:

- the rule code (A1–A12)
- the smallest `SKILL.md` that reproduces it
- why you believe the flag is wrong

## What I will likely decline

- Pull requests that add a third-party dependency. Zero dependency is the
  point of the project, not an oversight.
- Formatting-only changes. Run your own formatter, but do not send the diff.
- New tools without tests. Every behaviour in this repo has a test; new behaviour
  is expected to arrive with one.

## Local setup

None required.

```bash
git clone https://github.com/Sulin-He/industrial-skills.git
cd industrial-skills
python -m unittest discover -s tests
```

Python 3.9 or newer. No `pip install`, no virtual environment — if you need one
to run the tests, something has gone wrong and it is worth an issue.

## Commit messages

`type(scope): 中文或英文主题` — `fix(dsp): 修正零底噪时的返回值` / `feat(synth): 增加转速上限校验`.

One logical change per commit. If a commit touches two tools, it is probably
two commits.
