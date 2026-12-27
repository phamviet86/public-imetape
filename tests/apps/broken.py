"""Deliberately broken programs. Usage: broken.py <bug>"""

import json
import os
import select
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
    if bug == "impatient" and data[0] >= 0xC0:
        try:
            data.decode()
        except UnicodeDecodeError:  # gives up on half a character after 50 ms
            if not select.select([0], [], [], 0.05)[0]:
                continue
            data += os.read(0, 4096)
    beyond_ascii = any(b > 127 for b in data)
    if bug == "hang" and beyond_ascii:
        time.sleep(60)
    if bug == "crash" and beyond_ascii:
        os.kill(os.getpid(), signal.SIGKILL)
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
        accented = not text.isascii()
        if accented and bug in ("answers-then-dies", "answers-then-fails"):
            say("\r\nRESULT=" + json.dumps(text) + "\r\n")
            if bug == "answers-then-dies":
                os.kill(os.getpid(), signal.SIGKILL)
            os._exit(3)
        if accented and bug == "slow-answer":
            time.sleep(1.8)
        if accented and bug == "two-parts":
            say("\r\nTEXT=" + text[0])
            time.sleep(0.3)
            say(text[1:] + "\r\n")
        if accented and bug == "two-answers":
            say("\r\nRESULT=" + json.dumps(text[0]) + "\r\n")
        if accented and bug == "invalid-utf8":
            sys.stdout.flush()
            os.write(1, b"\r\nTEXT=" + text.encode()[:-1] + b"\r\n")
        if bug == "invalid-utf8-file":
            with open(os.environ["IMETAPE_RESULT_FILE"], "ab") as out:
                out.write((text.encode()[:-1] if accented else text.encode()) + b"\n")
        if accented and bug == "adds-line-breaks":
            text = text[0] + "\r\r\r" + text[1:]
        if text.isascii():
            say("\r\nTEXT=" + text + "\r\n")
        if bug == "bad-ascii":
            text = text.upper()
        if bug == "decomposes":
            import unicodedata
            text = unicodedata.normalize("NFD", text)
        say("\r\nRESULT=" + json.dumps(text) + "\r\n")
    if bug == "late-redraw" and not line.text.isascii():
        say("\r\x1b[K> " + line.text[0])
        time.sleep(0.4)
    say(f"\r\x1b[K> {line.text}")
