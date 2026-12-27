# imetape

Test whether a terminal program survives real-world non-ASCII keyboard input.

If you maintain a terminal program with a text input (a prompt, a chat box, a
REPL), your users type more than ASCII. Their input methods send whole words at
once, rewrite words with backspaces, or put the last syllable and Enter in one
burst. Many programs lose or garble that text. imetape types such bursts into
your program through a pseudo-terminal and reports which texts come out wrong.
It needs no input method, no display and no keyboard, so it runs in CI.

## Example

A small app built on `ink-text-input` 6.0.0 and `ink` 8.0.0, and the Vietnamese
word `chào`, typed as `chaof` with the Telex method:

```console
$ imetape run --ready ready --result-file auto --decode json --case vi-word-chao \
    --profile split --profile fused -- node examples/ink-text-input/host.mjs
CORRUPTED  fused        telex vi-word-chao           expected "chào" got "chaoào"  looks like: stale-snapshot, backspace-ignored
Correct / typed
              split  fused
control       1/1
vietnamese      1/1    0/1
backspace-ignored: backspaces have no effect (check --backspace)
stale-snapshot: every edit in a read starts from the text before that read
Result: some text was corrupted (exit 1)
```

The bytes are the same in both profiles. With `split` every backspace and every letter
arrives alone, and the word is right. With `fused` the two backspaces and `ào` arrive
in one read, and the word is wrong. An input that applies every key in order passes
both; `imetape explain` shows one in JavaScript and one in Python.

[docs/results.md](docs/results.md) has the results for six input components.

## Install

Python 3.10 or later on Linux or macOS. There are no other dependencies. Windows
is not supported yet.

```sh
pip install git+https://github.com/phamviet86/public-imetape
```

## Quick start

Tell imetape how to start your program and how to read back what it understood.
Choose one way to read:

| Option | Use it when |
| --- | --- |
| `--expect-regex 'You said: (.*)'` | the program prints the text after Enter |
| `--result-file auto` | you can make a test build append the text, one line for each submit, to the file named in `$IMETAPE_RESULT_FILE` |
| `--screen-regex '^> (.*)$' --submit none` | the text is only visible in the input line |

```sh
imetape run --quick --expect-regex 'You said: (.*)' -- ./my-program --some-flag
```

The program restarts for every text. If it empties its input after Enter and keeps
running, add `--reuse`, which is much faster; then it restarts only after a wrong
result. Other useful options:

- `--ready '^> '` waits for a prompt. Without it, imetape waits until output stops.
  Use `--ready ''` for a program that prints nothing at the start.
- `--quick` types a small part of the corpus. `--family`, `--profile` and `--case`
  select more exactly; `imetape list` shows the names.
- `--decode json` reads the result as a JSON string, which is safest for emoji and
  invisible characters.
- `--stable 2` for a program that draws slowly. A wrong answer counts only if it stays
  unchanged this long (default 1 second); until then imetape keeps watching.
- `--submit ':send\r'` for a program that needs more than Enter.
- `--backspace 0x08` for programs that expect Ctrl-H.
- `imetape bytes 'chào' --method telex --profile marker` prints the bytes of a case.

## In CI

```yaml
- run: pip install git+https://github.com/phamviet86/public-imetape
- run: imetape run --quick --reuse --expect-regex 'You said: (.*)' --junit imetape.xml -- ./my-program
```

| Exit status | Meaning |
| --- | --- |
| 0 | every text came back correct |
| 1 | at least one text was corrupted |
| 2 | imetape could not test: wrong options, a crash, a hang, no clear answer, or plain ASCII already failed |

When in doubt, the verdict is "untested". That includes a program that ends with an
error right after its answer, a line that never ends, several different answers, and an
answer that is not valid UTF-8. The report keeps what was seen as evidence.
`--json FILE` and `--junit FILE` write reports.

## What it types

A **family** is a kind of text. A terminal program receives only finished text. The
composition before it (underlined text, candidate windows) happens in the terminal
or the operating system, is not visible on the pty, and is not tested here.

| Family | What reaches the program |
| --- | --- |
| `vietnamese` | Telex or VNI tools that rewrite a word: backspaces, then the new letters |
| `chinese`, `japanese` | committed words of several wide characters, some outside the BMP |
| `korean` | committed Hangul as syllables, as words, and as conjoining jamo |
| `combining` | base letters with separate marks: Latin, Devanagari, Thai, Arabic, Hebrew |
| `european` | finished letters from dead keys and compose keys |
| `emoji` | variation selectors, skin tones, joined sequences, flags |

A **profile** is the way the bytes are cut into writes: `split`, `fused`, `midchar`
(a write ends inside a character), `random`, `with-enter` (text and Enter together),
`paste`, and `marker` and `marker-split` (bursts that start with U+202F, as some
tools send). All profiles are **synthetic**: we generate them from descriptions in
public issues. None is a recording.

Some of the input is a stress case, not what input methods typically send: `midchar`
and `random` cut the bytes in places that a real terminal rarely does, and Korean input
methods normally commit whole syllables, not conjoining jamo. Terminals and networks
are allowed to deliver such input, so a program should survive it, but a failure there
matters less than one with `fused` or `with-enter`.

Some behaviour is a design choice, not a bug. imetape accepts it and tells you
which choice your program makes:

- `code-point` or `grapheme`: what one backspace deletes. Unicode allows both
  ([UAX #29](https://www.unicode.org/reports/tr29/)).
- `enter-not-submitted`: Enter in one read with text is kept as text, as many
  programs do to recognize a paste. The text itself must still be intact, with at most
  that one Enter in it.
- `enter-included`: the answer is right but carries the Enter that submitted it.

## How it works

1. A typing model turns each text into key presses. For Vietnamese it keeps the
   longest common prefix of the old and the new word, sends one backspace for each
   character after it, and then the new ending.
2. The profile cuts the bytes into writes. After each write imetape waits until
   the program has read it, so that two writes do not become one read. A program that
   leaves line editing to the kernel (canonical mode) gets whole lines whatever the
   profile says; the report then notes that the profiles are only attempted.
3. A plain ASCII text goes first. If that fails, the setup is wrong and the run
   ends with status 2.
4. The result is compared with every accepted text. Text that differs only in
   Unicode normalization passes with a note.
5. A wrong result is compared with simulations of known bugs. "Looks like" is a
   hint, not proof.

## Background

Public reports of this kind of problem:

- Vietnamese: [claude-code #7989](https://github.com/anthropics/claude-code/issues/7989)
  and [#44948](https://github.com/anthropics/claude-code/issues/44948),
  [command-code #502](https://github.com/CommandCodeAI/command-code/issues/502),
  and [hermes-agent #55415](https://github.com/NousResearch/hermes-agent/pull/55415),
  which explains the cause from real captures.
- Korean: [gemini-cli #30126](https://github.com/google-gemini/gemini-cli/issues/30126),
  the last syllable is lost when Enter follows at once.
- Chinese: [hermes-agent #86761](https://github.com/NousResearch/hermes-agent/pull/86761),
  text lost when it arrives together with Return.
- Japanese: [ink #759](https://github.com/vadimdemedes/ink/issues/759), text lost when
  one commit arrives as several reads in the same tick. imetape leaves 30 ms between
  writes, so it does not reproduce that timing.

We link these reports; we did not test those programs. Some problems are in the
terminal instead, before any byte reaches the program, and imetape cannot reproduce
them: for example [vscode #334414](https://github.com/microsoft/vscode/issues/334414)
and [orca #70145](https://github.com/stablyai/orca/issues/70145).

## Limits

- Synthetic input only. Real tools can send other patterns; a pass is not a
  guarantee. You can add real ones, see [CONTRIBUTING.md](CONTRIBUTING.md).
- No composition events of macOS, Windows, Wayland, X11 or a browser.
- No Windows support.
- The Vietnamese model types ordinary syllables. It has no spell check, no undo by
  pressing a key twice, and rejects words it cannot type (for example `thuở`). Plain
  ASCII words are literal input: `aa` stays `aa`, where a real Telex tool gives `â`.
- Input is sent as plain text, also when the program turns on the Kitty keyboard
  protocol.
- The built-in terminal emulator is small. `imetape/screen.py` lists what it
  supports. Reading long emoji sequences from the screen is less reliable than a
  printed result or a result file.
- A write is not always one read. imetape waits for each write to be read, but a
  program that reads one byte at a time sees no bursts at all.
- An error that a program meets later than a tenth of a second after a right answer is
  not seen for that text.
- A process that starts its own session can outlive the test.
- `midchar` and `random` pause at most about 30 ms inside a character. A program that gives
  up sooner, or on a slow connection, is not covered. Longer pauses make a wrong answer
  "untested".

## Related projects

- [ime-event-corpus](https://github.com/clipass983/ime-event-corpus) (archived) and
  [ime-regression-kit](https://github.com/Xixn2/ime-regression-kit) replay input
  method events in browsers. Use them for web pages.
- [tui-test](https://github.com/microsoft/tui-test) is a general tool to drive and
  test terminal programs, on Windows too. It has no model of input method bursts.
- [kiro-imefix](https://github.com/luandnh/kiro-imefix),
  [terminal-ime-proxy](https://github.com/d-init-d/terminal-ime-proxy) and
  [claude-code-vietnamese-fix](https://github.com/manhit96/claude-code-vietnamese-fix)
  work around the problem for users of a program that is not fixed yet.

## Licence

[MIT](LICENSE)
