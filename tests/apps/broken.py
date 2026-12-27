"""Deliberately broken programs. Usage: broken.py <bug>"""

import json
import os
import signal
import subprocess
import sys
import time
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples" / "reference")]

from imetape.editor import BUGS, simulate  # noqa: E402
from line_input import LineInput  # noqa: E402

bug = sys.argv[1]


def say(text):
    print(text, end="", flush=True)


if bug == "never-ready":
    time.sleep(60)
if bug == "exits-early":
    say("bye\r\n")
    sys.exit(3)
if bug == "stubborn":  # ignores polite signals and has a child that does too
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    child = subprocess.Popen(["sleep", "300"], process_group=0) if sys.version_info >= (3, 11) else (
        subprocess.Popen(["sleep", "300"], preexec_fn=os.setpgrp))
    Path(os.environ["PIDS"]).open("a").write(f"{os.getpid()} {child.pid}\n")

tty.setraw(0)
say("> ")
reads, line = [], LineInput()
while data := os.read(0, 4096):
    beyond_ascii = any(b > 127 for b in data)
    if bug == "hang" and beyond_ascii:
        time.sleep(60)
    if bug == "crash" and beyond_ascii:
        os.kill(os.getpid(), signal.SIGSEGV)
    if bug == "silent":
        continue
    if bug == "paste-aware" and len(data) > 1 and data.endswith(b"\r"):
        data = data[:-1]  # takes Enter inside a longer read for a pasted newline
    if bug == "enter-as-text" and len(data) > 1 and data.endswith(b"\r"):
        line.feed(data[:-1])
        line.text = line.text[: line.cursor] + "\r" + line.text[line.cursor :]
        line.cursor += 1
        continue
    if bug in BUGS:
        reads.append(data)
        if data.endswith(b"\r"):
            say("\r\nRESULT=" + json.dumps(simulate(reads, bug)) + "\r\n> ")
            reads = []
        continue
    for text in line.feed(data):
        if bug == "bad-ascii":
            text = text.upper()
        if bug == "decomposes":
            import unicodedata
            text = unicodedata.normalize("NFD", text)
        say("\r\nRESULT=" + json.dumps(text) + "\r\n")
    say(f"\r\x1b[K> {line.text}")
