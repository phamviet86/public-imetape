"""A small terminal emulator, just enough to read one input line back.

Supported: printable text with wrapping, wide and combining characters, CR LF
BS TAB, cursor movement (CUU CUD CUF CUB CNL CPL CHA CUP HVP VPA), erase and
edit (ED EL ECH ICH DCH IL DL), scrolling (SU SD, DECSTBM, IND, RI, NEL), REP,
save and restore cursor, and the alternate screen (which starts empty).
Ignored: colours, other modes, mouse, charsets, OSC and DCS strings, tab stops
set by the program, insert mode, origin mode and scrollback. Emoji sequences
are kept as text, but every code point advances the cursor by its own width.
"""

from __future__ import annotations

import codecs
import re
import unicodedata

_SEQUENCE = re.compile(
    r"\x1b\[(?P<csi>[0-?]*)[ -/]*(?P<final>[@-~])"
    r"|\x1b[\]P_^X](?:[^\x07\x1b]|\x1b(?!\\))*(?:\x07|\x1b\\)"
    r"|\x1b[ #%()*+\-./][ -~]"
    r"|\x1b(?P<esc>[0-OQ-WYZ\\`-~])"
)


def width(char: str) -> int:
    if unicodedata.category(char) in ("Mn", "Me", "Cf") or "\u1160" <= char <= "\u11ff":
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


class Screen:
    def __init__(self, columns: int = 120, rows: int = 40):
        self.columns, self.rows = columns, rows
        self.replies: list[bytes] = []  # answers owed to the program
        self.plain = ""  # printed text without escape codes, in arrival order
        self.bracketed_paste = False
        self._decoder = codecs.getincrementaldecoder("utf-8")("surrogateescape")
        self._pending = ""
        self._last = " "
        self._other: tuple | None = None
        self._reset()

    def _reset(self) -> None:
        self.cells = self._blank(self.rows)
        self.x = self.y = 0
        self._wrap = False
        self._saved = (0, 0)
        self.top, self.bottom = 0, self.rows - 1

    def text(self) -> str:
        """Rows joined by newlines, without trailing spaces."""
        return "\n".join("".join(r).rstrip() for r in self.cells).rstrip("\n")

    def feed(self, data: bytes) -> None:
        text = self._pending + self._decoder.decode(data)
        self._pending = ""
        i = 0
        while i < len(text):
            if text[i] != "\x1b":
                self._char(text[i])
                i += 1
                continue
            match = _SEQUENCE.match(text, i)
            if match is None:
                if len(text) - i < 4096:  # wait for the rest
                    self._pending = text[i:]
                    return
                i += 1
                continue
            if match["final"]:
                self._csi(match["csi"], match["final"])
            elif match["esc"]:
                self._esc(match["esc"])
            i = match.end()

    def _char(self, char: str) -> None:
        if char == "\r":
            self.x, self._wrap = 0, False
        elif char in "\n\v\f":
            self.plain += "\n"
            self._index()
        elif char == "\b":
            self.x, self._wrap = max(0, self.x - 1), False
        elif char == "\t":
            self.plain += "\t"
            self.x = min(self.columns - 1, (self.x // 8 + 1) * 8)
        elif char >= " " and char != "\x7f":
            self.plain += char
            self._print(char)

    def _print(self, char: str) -> None:
        size = width(char)
        if size == 0:
            at = self.x if self._wrap else self.x - 1
            if at > 0 and self.cells[self.y][at] == "":
                at -= 1  # right half of a wide character
            if at >= 0:
                self.cells[self.y][at] += char
            return
        if self._wrap or self.x + size > self.columns:
            self.x = 0
            self._index()
        self.cells[self.y][self.x] = char
        if size == 2:
            self.cells[self.y][self.x + 1] = ""
        self._last = char
        self.x += size
        if self.x >= self.columns:
            self.x, self._wrap = self.columns - 1, True

    def _blank(self, count: int) -> list[list[str]]:
        return [[" "] * self.columns for _ in range(count)]

    def _scroll(self, count: int, top: int | None = None) -> None:
        """Move the scroll region up by `count` rows (down if negative)."""
        top = self.top if top is None else top
        region = self.cells[top : self.bottom + 1]
        n = min(abs(count), len(region))
        if count >= 0:
            region = region[n:] + self._blank(n)
        else:
            region = self._blank(n) + region[: len(region) - n]
        self.cells[top : self.bottom + 1] = region

    def _index(self) -> None:
        self._wrap = False
        if self.y == self.bottom:
            self._scroll(1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _esc(self, final: str) -> None:
        if final == "7":
            self._saved = (self.x, self.y)
        elif final == "8":
            (self.x, self.y), self._wrap = self._saved, False
        elif final == "D":
            self._index()
        elif final == "E":
            self.x = 0
            self._index()
        elif final == "M":
            if self.y == self.top:
                self._scroll(-1)
            else:
                self.y = max(0, self.y - 1)
        elif final == "c":
            self._reset()

    def _csi(self, params: str, final: str) -> None:
        if params[:1] in ("?", ">", "<", "="):
            if params[0] == "?" and final in "hl":
                self._private_mode(params[1:].split(";"), final == "h")
            return
        numbers = [int(p) if p.isdigit() else 0 for p in params.split(";")]
        first, second = numbers[0], numbers[1] if len(numbers) > 1 else 0
        n = max(1, first)
        if final == "n":
            if first == 5:
                self.replies.append(b"\x1b[0n")
            elif first == 6:
                self.replies.append(f"\x1b[{self.y + 1};{self.x + 1}R".encode())
            return
        if final == "c":
            self.replies.append(b"\x1b[?62;22c")
            return
        if final == "m":
            return
        if final == "b":
            for _ in range(min(n, self.columns)):
                self._print(self._last)
            return
        self._wrap = False
        row, blank = self.cells[self.y], [" "] * self.columns
        if final == "A":
            self.y = max(0, self.y - n)
        elif final in "Be":
            self.y = min(self.rows - 1, self.y + n)
        elif final in "Ca":
            self.x = min(self.columns - 1, self.x + n)
        elif final == "D":
            self.x = max(0, self.x - n)
        elif final == "E":
            self.x, self.y = 0, min(self.rows - 1, self.y + n)
        elif final == "F":
            self.x, self.y = 0, max(0, self.y - n)
        elif final in "G`":
            self.x = min(self.columns, n) - 1
        elif final in "Hf":
            self.y = min(self.rows, n) - 1
            self.x = min(self.columns, max(1, second)) - 1
        elif final == "d":
            self.y = min(self.rows, n) - 1
        elif final in "JK":
            if first == 0:
                row[self.x :] = blank[self.x :]
            elif first == 1:
                row[: self.x + 1] = blank[: self.x + 1]
            else:
                row[:] = blank
            if final == "J" and first != 1:
                start = self.y + 1 if first == 0 else 0
                self.cells[start:] = self._blank(self.rows - start)
            elif final == "J":
                self.cells[: self.y] = self._blank(self.y)
        elif final == "X":
            stop = min(self.columns, self.x + n)
            row[self.x : stop] = blank[self.x : stop]
        elif final == "P":
            row[:] = (row[: self.x] + row[self.x + n :] + blank)[: self.columns]
        elif final == "@":
            row[:] = (row[: self.x] + [" "] * n + row[self.x :])[: self.columns]
        elif final in "LM" and self.top <= self.y <= self.bottom:
            self._scroll(-n if final == "L" else n, top=self.y)
        elif final in "ST":
            self._scroll(n if final == "S" else -n)
        elif final == "r":
            self.top = min(self.rows, n) - 1
            self.bottom = min(self.rows, second or self.rows) - 1
            if self.top >= self.bottom:
                self.top, self.bottom = 0, self.rows - 1
            self.x = self.y = 0
        elif final == "s":
            self._saved = (self.x, self.y)
        elif final == "u":
            self.x, self.y = self._saved

    def _private_mode(self, modes: list[str], enable: bool) -> None:
        if "2004" in modes:
            self.bracketed_paste = enable
        if not {"1049", "1047", "47"} & set(modes):
            return
        if enable and self._other is None:
            self._other = (self.cells, self.x, self.y)
            self.cells = self._blank(self.rows)
        elif not enable and self._other is not None:
            self.cells, self.x, self.y = self._other
            self._other = None
            self._wrap = False
