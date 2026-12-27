#!/usr/bin/env python3
"""Copy the tested example code into docs/fix-guide.md and into the package."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def with_code(match):
    source = (ROOT / match[1]).read_text("utf-8")
    source = re.split(r"\n+(?:def main|if \(import)", source)[0].strip()
    # Imports that only the runnable part needs would confuse a reader.
    for name in ("json", "os", "sys", "termios", "tty"):
        source = re.sub(rf"^import {name}\n", "", source, flags=re.M)
    return f"<!-- {match[1]} -->\n```{match[2]}\n{source}\n```"


guide = ROOT / "docs/fix-guide.md"
text = re.sub(r"<!-- (\S+) -->\n```(\w+)\n.*?```", with_code, guide.read_text("utf-8"), flags=re.S)
guide.write_text(text, "utf-8")
(ROOT / "src/imetape/fix-guide.md").write_text(text, "utf-8")
