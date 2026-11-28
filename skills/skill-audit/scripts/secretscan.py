# -*- coding: utf-8 -*-
"""secretscan: layered credential detection, standard library only.

The previous version matched six hardcoded regular expressions. That catches
keys with a recognisable prefix (ghp_, AKIA, sk-) and nothing else. A 32-byte
random token issued by an internal service has no prefix, so it walked straight
past the audit.

This module adds the two layers every production scanner converged on:

  1. format-aware patterns for vendor keys (near-zero false positives)
  2. Shannon entropy over candidate tokens, gated by context

Layer 2 alone is noisy by construction: hashes, UUIDs, base64 image data and
minified JS are all high entropy and none of them are secrets. TruffleHog's own
post-mortem reports an "incredibly high false-positive to true-positive ratio"
for entropy-plus-regex scanning, which is why they added live credential
verification. A linter that runs offline cannot verify a credential, so this
module spends its effort on the other two levers: an allowlist of known
high-entropy non-secrets, and a requirement that a candidate either carries a
vendor prefix or sits in a line that talks about a secret.

Thresholds follow gitleaks: its generic rule uses entropy 4.5 on 20+ character
alphanumeric strings. Hex needs a lower bar because a hex alphabet caps entropy
at 4.0.

Findings never echo the full secret. A scanner that prints the key into a CI log
has moved the leak, not found it.
"""

from __future__ import annotations

import base64
import binascii
import math
import re

# --- layer 1: vendor formats -------------------------------------------------

VENDOR_PATTERNS = [
    (r"\bgh[pousr]_[A-Za-z0-9]{16,}", "GitHub token", "critical"),
    (r"\bgithub_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained PAT", "critical"),
    (r"\bsk-ant-[A-Za-z0-9_\-]{20,}", "Anthropic API key", "critical"),
    (r"\bsk-proj-[A-Za-z0-9_\-]{20,}", "OpenAI project key", "critical"),
    (r"\bsk-[A-Za-z0-9]{32,}", "OpenAI-style API key", "critical"),
    (r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "AWS access key id", "critical"),
    (r"\bAIza[0-9A-Za-z_\-]{35}\b", "Google API key", "critical"),
    (r"\bxox[baprs]-[A-Za-z0-9\-]{10,}", "Slack token", "critical"),
    (r"https://hooks\.slack\.com/services/T[A-Za-z0-9_]+/B[A-Za-z0-9_]+/[A-Za-z0-9_]+",
     "Slack incoming webhook", "critical"),
    (r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_\-]+",
     "Discord webhook", "critical"),
    (r"\bnpm_[A-Za-z0-9]{36}\b", "npm token", "critical"),
    (r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{10,}", "PyPI token", "critical"),
    (r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}", "Stripe live key", "critical"),
    (r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b", "Telegram bot token", "critical"),
    (r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
     "JWT", "warning"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block", "critical"),  # audit:ignore A8
    (r"-----BEGIN OPENSSH PRIVATE KEY-----", "OpenSSH private key", "critical"),  # audit:ignore A8
    (r"[a-z][a-z0-9+.\-]*://[^\s:/@]{1,64}:[^\s/@]{3,64}@", "URL with embedded password", "critical"),
    (r"(?i)\bAccountKey\s*=\s*[A-Za-z0-9+/=]{40,}", "Azure storage account key", "critical"),
]

VENDOR_RE = [(re.compile(p), label, sev) for p, label, sev in VENDOR_PATTERNS]

# --- layer 2: entropy -------------------------------------------------------

# gitleaks uses 4.5 for generic 20+ alphanumeric strings. A hex string cannot
# exceed log2(16)=4.0, so it needs its own, lower threshold.
ENTROPY_BASE64 = 4.5
ENTROPY_HEX = 3.2
ENTROPY_ALNUM = 4.2

MIN_LEN_BASE64 = 20
MIN_LEN_HEX = 32
MIN_LEN_ALNUM = 24

CANDIDATE_RE = re.compile(r"[A-Za-z0-9+/_\-]{16,}={0,2}")

HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")

# Tokens that are high entropy and appear constantly in ordinary repos.
ALLOWLIST_RES = [
    re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"),
    re.compile(r"^[0-9a-fA-F]{24}$"),          # MongoDB ObjectId
    re.compile(r"^[0-9a-fA-F]{40}$"),          # git SHA-1
    re.compile(r"^[0-9a-fA-F]{64}$"),          # SHA-256
    re.compile(r"^[0-9a-f]{7,12}$"),           # abbreviated commit
    re.compile(r"^(?:sha|md5|blake)[0-9a-z]*$", re.I),
]

PLACEHOLDER_WORDS = (
    "example", "sample", "dummy", "placeholder", "your", "xxx", "xxxx",
    "redacted", "changeme", "replace", "fake", "mock", "test", "demo",
    "todo", "fixme", "insert", "here",
)

# Only the variable-name side of a line tells us a value is meant to be secret.
# The lookarounds treat `_` as a separator, so `access_token` and `api_key`
# match while `tokenizer` does not. `\b` alone fails on underscores.
SECRET_CONTEXT = re.compile(
    r"(?i)(?<![a-z0-9])(password|passwd|pwd|secret|token|api[_-]?key|apikey|"
    r"access[_-]?key|private[_-]?key|client[_-]?secret|credential|auth[_-]?key|"
    r"bearer|authorization)(?![a-z0-9])"
)

PATH_LIKE = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/])|[/\\][A-Za-z0-9_.\-]+[/\\]")


def shannon_entropy(s: str) -> float:
    """Shannon entropy in bits per character."""
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    total = 0.0
    for c in counts.values():
        p = c / n
        total -= p * math.log2(p)
    return total


def mask(token: str) -> str:
    """Show enough to locate the token, not enough to use it."""
    if len(token) <= 4:
        return "*" * len(token)
    if len(token) <= 10:
        return token[:2] + "*" * (len(token) - 2)
    return f"{token[:4]}…{token[-4:]}（{len(token)} 字符）"


class Finding:
    __slots__ = ("rule", "severity", "token", "entropy", "line", "reason")

    def __init__(self, rule, severity, token, entropy, line, reason):
        self.rule = rule
        self.severity = severity
        self.token = token
        self.entropy = entropy
        self.line = line
        self.reason = reason

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Finding({self.rule}, {self.severity}, line={self.line})"


def _entropy_class(token: str):
    """Return (threshold, min_len, label) for the token's alphabet."""
    if HEX_RE.match(token):
        return ENTROPY_HEX, MIN_LEN_HEX, "hex"
    if B64_RE.match(token) and any(c.isdigit() for c in token):
        return ENTROPY_BASE64, MIN_LEN_BASE64, "base64"
    return ENTROPY_ALNUM, MIN_LEN_ALNUM, "alnum"


def _looks_like_placeholder(token: str) -> bool:
    low = token.lower()
    if any(w in low for w in PLACEHOLDER_WORDS):
        return True
    # A token built from a handful of distinct characters is a filler value,
    # not a credential. This also covers short repeating units: a period of 1
    # to 4 characters cannot produce more than 4 distinct characters, so the
    # separate "is it periodic" loop that used to live here never fired and
    # has been removed rather than left as decoration.
    if len(set(low)) <= 4:
        return True
    return False


def _allowlisted(token: str) -> bool:
    return any(rx.match(token) for rx in ALLOWLIST_RES)


def _looks_like_encoded_text(token: str) -> bool:
    """True when base64 decodes to readable text rather than random bytes.

    A credential is high entropy because it is random. Base64 of a sentence is
    high entropy too, but it decodes to English. Without this check, every
    documentation page that embeds base64 prose becomes a finding.
    """
    if not B64_RE.match(token) or len(token) < 16:
        return False
    try:
        raw = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
    except (binascii.Error, ValueError):
        return False
    if len(raw) < 8:
        return False
    printable = sum(1 for b in raw if 32 <= b < 127 or b in (9, 10, 13))
    return printable / len(raw) >= 0.9


def scan_text(text: str) -> list[Finding]:
    """Scan text and return findings, ordered by line."""
    findings: list[Finding] = []
    if not text:
        return findings

    lines = text.split("\n")

    for lineno, line in enumerate(lines, start=1):
        # Layer 1: vendor formats. Always critical/warning, no entropy gate.
        for rx, label, sev in VENDOR_RE:
            for m in rx.finditer(line):
                findings.append(
                    Finding(label, sev, m.group(0), None, lineno, "匹配厂商密钥格式")
                )

        # Layer 2: entropy over candidate tokens.
        has_context = SECRET_CONTEXT.search(line) is not None
        is_data_uri = "base64," in line and "data:" in line
        if is_data_uri:
            continue
        for m in CANDIDATE_RE.finditer(line):
            token = m.group(0).strip("-_=+/")
            threshold, min_len, kind = _entropy_class(token)
            if len(token) < min_len:
                continue
            if PATH_LIKE.search(token):
                continue
            if _allowlisted(token):
                continue
            if _looks_like_placeholder(token):
                continue
            # Encoded prose is not a credential. Encoded data next to a secret
            # keyword still gets reported, because context outranks shape.
            if not has_context and _looks_like_encoded_text(token):
                continue
            h = shannon_entropy(token)
            # A secret keyword in the same line is independent evidence, so it
            # buys a lower entropy bar. Without context the bar stays high,
            # because "high entropy" alone describes half the identifiers in a
            # repository. 0.3 bits is enough to separate base64 of prose from
            # base64 of a key without opening the door to hashes.
            bar = threshold - 0.3 if has_context else threshold
            if h < bar:
                continue

            if has_context:
                sev, rule, reason = "warning", "高熵值 + 密钥关键词", (
                    f"{kind} 串熵值 {h:.2f}（阈值 {threshold}），所在行含密钥类关键词"
                )
            else:
                sev, rule, reason = "info", "高熵值字符串", (
                    f"{kind} 串熵值 {h:.2f}（阈值 {threshold}），"
                    "无密钥关键词上下文，可能是哈希或 ID"
                )
            findings.append(Finding(rule, sev, token, round(h, 3), lineno, reason))

    return findings


def dedupe(findings: list[Finding]) -> list[Finding]:
    """Keep the most severe finding per (line, token)."""
    rank = {"critical": 0, "warning": 1, "info": 2}
    best: dict[tuple[int, str], Finding] = {}
    for f in findings:
        key = (f.line, f.token)
        if key not in best or rank[f.severity] < rank[best[key].severity]:
            best[key] = f
    return sorted(best.values(), key=lambda f: (f.line, rank[f.severity]))


def summarize(findings: list[Finding]) -> dict:
    out = {"critical": 0, "warning": 0, "info": 0}
    for f in findings:
        out[f.severity] = out.get(f.severity, 0) + 1
    return out
