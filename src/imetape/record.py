"""Record what a real input method sends for one agreed sample text."""

from __future__ import annotations

import os
import re
import select
import sys
import termios
import tty

from .cases import Tape, check_text
from .editor import check_input
from .report import show_reads


def record(text: str, tool: str) -> Tape:
    """Read keys until the first Enter, or 60 seconds without a key, and keep
    them only if they spell `text`."""
    check_text(text)
    fd = sys.stdin.fileno()
    if not os.isatty(fd):
        raise ValueError("record needs a terminal")
    print(
        "Turn your input method on. Everything you type now is recorded, including text that you\n"
        f"delete again, so do not type anything private.\nType exactly: {text}\nThen press Enter.",
        file=sys.stderr, flush=True,
    )
    saved = termios.tcgetattr(fd)
    reads: list[bytes] = []
    try:
        tty.setraw(fd)
        while select.select([fd], [], [], 60)[0]:
            data = os.read(fd, 4096)
            if b"\x03" in data or not data:
                raise KeyboardInterrupt
            line = re.split(b"[\r\n]", data, maxsplit=1)
            if line[0]:
                reads.append(line[0])
            if len(line) > 1:  # drop Enter and whatever follows it
                break
    finally:
        # Also discard keys that arrived after Enter.
        termios.tcsetattr(fd, termios.TCSAFLUSH, saved)
    try:
        check_input(reads, ())
        tape = Tape(text, "captured", reads, tool)
        tape.check()
    except ValueError as error:
        raise ValueError(f"nothing was saved: {error}") from error
    print("Recorded, one bracket for each read: " + show_reads(reads), file=sys.stderr)
    return tape
