# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Planned
- `vibration-zero`: validate against real CWRU drive-end data and publish the accuracy
  drop honestly. Current synthetic-only results are not a performance claim.
- `drawing-tutor`: expand the knowledge base from 24 to 60 entries.
- `skill-audit`: rule plugin mechanism so checks can be added without touching the core.
- `skill-audit`: regression test for the URL-exclusion fix (M1) — currently uncovered.
- `vibration-zero`: log-compress the evidence score. A zero noise floor currently
  returns `1e6`, which makes `best_score` unreadable and collapses the confidence
  thresholds into a single bucket.
- Test coverage for 0 dB and −5 dB signal-to-noise ratio.
- Test coverage for signal lengths between 256 and 512 samples (zero-padding zone).

---

## [1.0.0] — 2026-11-27

First public release. Three tools, zero third-party dependencies, 81 tests.

### Added

**`drawing-tutor`**
- 24-entry knowledge base of recurring errors in GB mechanical drawing:
  orthographic projection (6), section views (8), tolerances and fits (4),
  dimensioning (4), surface texture (2).
- Symptom-to-cause matcher with coverage × depth scoring.
- CLI: `--symptom`, `--list`, `--category`, `--id`, `--json`.
- Every entry carries a standard reference (GB/T 4458.1/5.6, GB/T 1800.2, GB/T 1182, GB/T 131).

**`vibration-zero`**
- Radix-2 Cooley-Tukey FFT, verified against brute-force DFT at 8/16/64 points.
- IFFT, Hann-windowed single-sided amplitude spectrum, Hilbert envelope,
  envelope spectrum.
- Ten time-domain features: RMS, peak, peak-to-peak, skewness, kurtosis,
  crest / shape / impulse / clearance factors.
- Bearing kinematics: BPFO, BPFI, BSF, FTF. Bundled CWRU 6205-2RS and 6203-2RS geometry.
- Synthetic fault generator for normal / outer / inner / ball conditions.
- Envelope-evidence diagnosis with a peak-to-local-floor criterion.
- Harmonic conflict reporting: when one fault's harmonic lands within 3% of
  another's, the report flags the ambiguity instead of silently choosing.
- CLI: `scripts/demo.py` (synthetic), `scripts/diagnose.py` (CSV input).

**`skill-audit`**
- 12 static checks (A1–A12) covering frontmatter validity, description
  triggerability, size budgets, broken references, secret patterns,
  absolute personal paths, and Python syntax.
- Recursive mode, JSON output, strict mode.
- Self-auditing: the tool passes its own checks.

### Fixed

Three defects found during the pre-release review. Full report in the repository's
review notes.

- **C1 — inverted semantics on a zero noise floor.** `band_ratio()` returned `0.0`
  when the local floor was numerically zero, which reads as "no evidence" when it
  is in fact the strongest possible evidence. Now returns a finite sentinel
  (`1e6`) so the result stays JSON-serialisable.
- **C2 — uncapped rpm caused runaway loops.** `synthesize()` accepted any positive
  rpm; at extreme values the impulse period fell below one sample and
  `_place_periodic` degenerated into tens of millions of iterations. Now capped at
  200 000 rpm with an explicit period check.
- **C3 — size guards ran after file reads.** `audit.py` read every file into memory
  before checking the size budget, so a single huge file could exhaust memory.
  Guards now run before each read, and the walk aborts when the directory budget
  is exceeded.

### Changed

- Test output no longer dumps the drawing knowledge base into the runner log.
- `audit.py` strips URLs before scanning for local references, so a GitHub link
  containing `scripts/…` is no longer reported as a missing file.

### Known limitations

- `vibration-zero` is validated on synthetic signals only. The generator and the
  detector share the same physical model, so the 4/4 pass rate proves wiring, not
  accuracy.
- `drawing-tutor` is text-only and covers the GB system only.
- `skill-audit` performs static checks only; it cannot tell whether a skill's
  logic is correct, only whether its shape is.

---

## Versioning policy

While the major version is 0 or 1:

- **Patch** (`1.0.x`) — bug fixes, no behaviour change, knowledge-base additions
  that do not alter the matching threshold.
- **Minor** (`1.x.0`) — new checks, new tools, or behaviour changes that could
  affect existing output. Breaking changes land here and are called out explicitly.
- **Major** (`2.0.0`) — reserved for a restructure that breaks the CLI or the
  returned data shape.

Every entry must state what changed for the user, not what changed in the code.
