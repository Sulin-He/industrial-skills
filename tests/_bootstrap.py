# -*- coding: utf-8 -*-
"""Put the three skill packages on sys.path for the test suite."""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

for _sub in (
    "skills/vibration-zero",
    "skills/drawing-tutor/scripts",
    "skills/skill-audit/scripts",
):
    _path = os.path.join(_ROOT, _sub)
    if _path not in sys.path:
        sys.path.insert(0, _path)

ROOT = _ROOT
