"""Record what a real input method sends for one agreed sample text."""

from __future__ import annotations

import os
import select
import sys
import termios
import tty

from .cases import Tape
from .editor import same_text, simulate


def record(text: str, tool: str) -> Tape:
    """Read keys until Enter, or 60 seconds without a key, and keep them only if they spell `text`."""
    fd = sys.stdin.fileno()
    if not os.isatty(fd):
        raise ValueError("record needs a terminal")
    print(f"Turn your input method on and type exactly: {text}\nThen press Enter.", file=sys.stderr)
    saved = termios.tcgetattr(fd)
    reads: list[bytes] = []
    try:
        tty.setraw(fd)
        while True:
            if not select.select([fd], [], [], 60)[0]:
                break
            data = os.read(fd, 4096)
            if b"\x03" in data or not data:
                raise KeyboardInterrupt
            if data.endswith(b"\r"):
                if data != b"\r":
                    reads.append(data[:-1])
                break
            reads.append(data)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
    if not same_text(simulate(reads), text):
        raise ValueError("the keys do not spell the sample text, so nothing was saved")
    return Tape(text, "captured", reads, tool)
