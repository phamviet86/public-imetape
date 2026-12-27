# Why typed text gets corrupted, and how to fix it

## What a program receives

A terminal program does not see keys. It reads bytes from a terminal, and three
things about those bytes surprise many input handlers:

1. **One read is not one key.** A read can hold several characters, several
   backspaces, text and Enter, or all of these. Input methods commit whole words
   at once. Vietnamese keyboard tools rewrite a word by sending backspaces and new
   letters together: typing `chaof` in Telex can end with `<BS><BS>ào` in one read.
2. **One read can end inside a character.** Every character outside ASCII is two
   to four bytes in UTF-8, and a read may stop after the first.
3. **One visible character can be several code points,** and in JavaScript one
   code point can be two string units.

The composition itself (underlined text, candidate windows) happens in the
terminal or the operating system. The program sees only what is committed.

## What goes wrong

| Result looks like | Usual cause |
| --- | --- |
| `chaoào` for `chào` | Each edit of one read starts from the same old value, for example a React prop captured at render time. The last edit wins. |
| `chao` for `chào` | A read that mixes backspaces and text is dropped, or the backspaces run after the text. |
| `cào` for `chào` | U+202F, which some tools send first together with one more backspace, is ignored, but its backspace is not. |
| `\ufffd` characters | Each read is decoded on its own, so a character cut in two is lost. |
| Last word missing after Enter | Enter in the same read submits the value from before that read. |
| Half an emoji stays after a backspace | The backspace removes one UTF-16 unit instead of a whole code point. |

## How to fix it

1. Decode with a streaming decoder that keeps an unfinished character for the
   next read. Do the same for an unfinished escape sequence. (A lone Escape key
   looks like the start of a sequence, so a real program also needs a short timeout.)
2. Split the read into keys: control bytes and escape sequences one by one, text
   in between.
3. Apply the keys **in order**, each to the state that the previous one produced.
   Never read the value from a render, a closure or a copy taken before the read.
   In React, keep the state in a reducer or a ref, and submit from it too.
4. Draw after the whole read has been applied.
5. Insert every printable character, also those your language calls unprintable,
   such as U+202F and U+200D. If you must drop one, do not let the backspace that
   was meant for it delete something else.
6. Decide what a backspace deletes: a code point or a grapheme cluster. Unicode
   allows both ([UAX #29](https://www.unicode.org/reports/tr29/)). Half a code
   point is never right.
7. Enter in one read with text is ambiguous: it can be fast typing or a paste.
   Turn on [bracketed paste](https://invisible-island.net/xterm/ctlseqs/ctlseqs.html)
   (`ESC [ ? 2004 h`), so that you do not have to guess.

## A correct example in JavaScript

<!-- examples/reference/line-input.mjs -->
```js
// A one-line terminal input that survives any way its bytes are cut.
import { StringDecoder } from "node:string_decoder";

const TOKEN = /\x1b\[[0-?]*[ -/]*[@-~]|\x1bO.|[^\x1b]/gsu;
const UNFINISHED = /\x1b(\[[0-?]*[ -/]*|O)?$/;

export class LineInput {
  chars = []; // one item per code point, never half an emoji
  cursor = 0;
  #decoder = new StringDecoder("utf8");
  #rest = ""; // an escape sequence whose end has not arrived

  // Apply one read. Return the lines that were submitted in it.
  feed(data) {
    // 1. Keep incomplete characters and escape sequences for the next read.
    let text = this.#rest + this.#decoder.write(data);
    const cut = text.search(UNFINISHED);
    this.#rest = cut < 0 ? "" : text.slice(cut);
    if (cut >= 0) text = text.slice(0, cut);
    // 2. Apply every key in order, each one to the state the last one left.
    const submitted = [];
    for (const [key] of text.matchAll(TOKEN)) {
      if (key === "\r") {
        submitted.push(this.chars.join(""));
        this.chars = [];
        this.cursor = 0;
      } else if (key === "\x7f" || key === "\b") {
        if (this.cursor > 0) this.chars.splice(--this.cursor, 1);
      } else if (key === "\x1b[D") {
        this.cursor = Math.max(0, this.cursor - 1);
      } else if (key === "\x1b[C") {
        this.cursor = Math.min(this.chars.length, this.cursor + 1);
      } else if (key >= " " && key[0] !== "\x1b") {
        this.chars.splice(this.cursor++, 0, key);
      }
    }
    return submitted;
  }
}
```

## A correct example in Python

<!-- examples/reference/line_input.py -->
```python
"""A one-line terminal input that survives any way its bytes are cut."""

import codecs
import re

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
```

Both examples run under the imetape tests. They delete one code point per
backspace and leave out paste handling and the timeout for a lone Escape key.
