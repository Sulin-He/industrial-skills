# -*- coding: utf-8 -*-
"""Calibrate secretscan against the labeled corpus and print a confusion matrix.

Run: python tests/calibrate_secrets.py
This is a development tool, not part of the shipped audit path.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "skill-audit", "scripts"))
import secretscan  # noqa: E402

CORPUS = os.path.join(HERE, "fixtures", "secret_corpus.json")


def main() -> int:
    data = json.load(open(CORPUS, encoding="utf-8"))
    for s in data["samples"]:
        s["text"] = s["text"].replace("@@", "")
    tp = fp = fn = tn = 0
    fp_list, fn_list = [], []

    for s in data["samples"]:
        findings = secretscan.dedupe(secretscan.scan_text(s["text"]))
        flagged = [f for f in findings if f.severity in ("critical", "warning")]
        hit = bool(flagged)
        if s["expect"] == "secret":
            if hit:
                tp += 1
            else:
                fn += 1
                fn_list.append((s["id"], s["kind"], s["text"][:60],
                                [f"{f.rule}:{f.severity}" for f in findings]))
        else:
            if hit:
                fp += 1
                fp_list.append((s["id"], s["kind"], s["text"][:60],
                                [f"{f.rule}:{f.severity}" for f in flagged]))
            else:
                tn += 1

    total = tp + fp + fn + tn
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print(f"samples={total}  TP={tp} FP={fp} FN={fn} TN={tn}")
    print(f"precision={precision:.3f}  recall={recall:.3f}  "
          f"false_positive_rate={fp / (fp + tn) if fp + tn else 0:.3f}")

    if fp_list:
        print("\n-- 误报 --")
        for row in fp_list:
            print("  ", row)
    if fn_list:
        print("\n-- 漏报 --")
        for row in fn_list:
            print("  ", row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
