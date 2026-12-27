"""A one-line terminal input that survives any way its bytes are cut."""

import codecs
import json
import os
import re
import sys
import termios
import tty

TOKEN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1bO.|[^\x1b]", re.S)
UNFINISHED = re.compile(r"\x1b(\[[0-?]*[ -/]*|O)?\Z")


class LineInput:
    def __init__(self):
        self.text = ""
        self.cursor = 0
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._rest = ""  # an escape sequence whose end has not arrived

    def feed(self, data):
        """Apply one read. Return the lines that were submitted in it."""
        # 1. Keep incomplete characters and escape sequences for the next read.
        text = self._rest + self._decoder.decode(data)
        cut = UNFINISHED.search(text)
        self._rest = text[cut.start():] if cut else ""
        if cut:
            text = text[: cut.start()]
        # 2. Apply every key in order, each one to the state the last one left.
        submitted = []
        for key in TOKEN.findall(text):
            if key == "\r":
                submitted.append(self.text)
                self.text, self.cursor = "", 0
            elif key in "\x7f\b":
                if self.cursor:
                    self.text = self.text[: self.cursor - 1] + self.text[self.cursor :]
                    self.cursor -= 1
            elif key == "\x1b[D":
                self.cursor = max(0, self.cursor - 1)
            elif key == "\x1b[C":
                self.cursor = min(len(self.text), self.cursor + 1)
            elif key >= " " and key[0] != "\x1b":
                self.text = self.text[: self.cursor] + key + self.text[self.cursor :]
                self.cursor += 1
        return submitted


def main():
    saved = termios.tcgetattr(0)
    line = LineInput()
    try:
        tty.setraw(0)
        print("> ", end="", flush=True)
        while data := os.read(0, 4096):
            if b"\x03" in data:
                break
            for text in line.feed(data):
                print("\r\x1b[KRESULT=" + json.dumps(text) + "\r\n", end="")
            # Draw once per read, after all of it has been applied.
            print(f"\r\x1b[K> {line.text}", end="", flush=True)
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, saved)


if __name__ == "__main__":
    sys.exit(main())
