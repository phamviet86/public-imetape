# Results

Written by `scripts/make_results.py`; do not edit.

- Date: 2026-12-27
- imetape 0.1.0, Linux x86_64, whole corpus, all profiles, Telex
- Every profile is **synthetic**: made from the typing model and the corpus, not recorded.
- Each row describes one version of a component inside our small host app in `examples/`. It says nothing about programs that use the component in another way.
- A program that handles a read in several tasks can give slightly different counts in another run.
- Cells show correct results / typed cases. An accepted design choice counts as correct and is listed below each table.

| Component | Versions | Correct | Corrupted | Untested |
| --- | --- | --- | --- | --- |
| Reference (Python) | this repository | 876 | 0 | 0 |
| Reference (JavaScript) | this repository, Node.js 22.23.5 | 876 | 0 | 0 |
| ink-text-input | ink-text-input 6.0.0, ink 8.0.0, react 19.3.1, Node.js 22.23.5 | 580 | 296 | 0 |
| @inkjs/ui TextInput | @inkjs/ui 2.0.0, ink 8.0.0, react 19.3.1, Node.js 22.23.5 | 835 | 41 | 0 |
| Node.js readline | Node.js 22.23.5 | 876 | 0 | 0 |
| prompt_toolkit | prompt_toolkit 3.0.53, Python 3.13.18 | 876 | 0 | 0 |
| Textual Input | textual 8.2.8, Python 3.13.18 | 591 | 285 | 0 |
| Bubble Tea textinput | bubbles/v2 v2.2.2, bubbletea/v2 v2.4.1 | 876 | 0 | 0 |

## Reference (Python)

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | – | – |

Accepted design choices: code-point (60).

## Reference (JavaScript)

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | – | – |

Accepted design choices: code-point (60).

## ink-text-input

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | **0/56** | **23/56** | **9/56** | **0/56** | 56/56 | **0/56** | 56/56 |
| chinese | **9/10** | **9/10** | **9/10** | **8/10** | **8/10** | **9/10** | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | **8/9** | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | **6/8** | **6/8** | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | **12/14** | **9/14** | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | **11/12** | **11/12** | 12/12 | – | – |
| emoji | **14/18** | **14/18** | **14/18** | **13/18** | **13/18** | **14/18** | – | – |

Accepted design choices: code-point (29), grapheme (2), enter-not-submitted (55).

One example for each family and suspected cause:

| Profile | Case | Expected | Got | Looks like |
| --- | --- | --- | --- | --- |
| split | zh-outside-bmp-bs | "字" | "字\ud840" | utf16-unit-deleted |
| split | emoji-one-bs | "hi" | "hi\ud83d" | utf16-unit-deleted |
| fused | vi-tone-sac | "má" | "maá" | stale-snapshot, backspace-ignored |
| random | vi-letter-e-circumflex | "êm" | "ême" | no known bug |
| random | zh-bs | "你" | "你好" | backspace-ignored |
| random | ko-bs | "한" | "한글" | backspace-ignored |
| random | ko-jamo-bs | "한그" or "한" | "한ᄀ" | stale-snapshot, text-after-backspace-dropped |
| random | mark-hindi-bs | "ह\u093fन\u094dद" or "ह\u093f" or "ह\u093fन\u094d" | "ह\u093fन" | stale-snapshot, text-after-backspace-dropped |
| random | euro-bs | "caf" | "c" | stale-snapshot, text-after-backspace-dropped |
| random | emoji-heart-bs | "hi❤" or "hi" | "hi❤\ufe0f" | backspace-ignored |
| random | emoji-zwj-bs | "hi👩\u200d" or "hi" | "hi\ud83d" | no known bug |
| with-enter | vi-tone-sac | "má" | "maá\u000d" | backspace-ignored |
| with-enter | zh-bs | "你" | "你好" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | ja-bs | "日本" | "日本語" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | emoji-one-bs | "hi" | "hi😀" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |

Checked by hand: ink splits a mixed read into several input events, and the component computes each of them from the `value` prop of its last render, so the last event wins. The same result (`chaoào`) appears without imetape and without a pty, with fake streams. A backspace removes one UTF-16 unit (`slice(0, cursorOffset - 1)`). ink does not treat a carriage return inside a longer text as Enter; its source says this is on purpose, because of pasted text.

## @inkjs/ui TextInput

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | **9/10** | **9/10** | **9/10** | **9/10** | **8/10** | **9/10** | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | **8/9** | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | **6/8** | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | **9/14** | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | **11/12** | 12/12 | – | – |
| emoji | **14/18** | **14/18** | **14/18** | **14/18** | **13/18** | **14/18** | – | – |

Accepted design choices: code-point (35), enter-not-submitted (111).

One example for each family and suspected cause:

| Profile | Case | Expected | Got | Looks like |
| --- | --- | --- | --- | --- |
| split | zh-outside-bmp-bs | "字" | "字\ud840" | utf16-unit-deleted |
| split | emoji-one-bs | "hi" | "hi\ud83d" | utf16-unit-deleted |
| with-enter | zh-bs | "你" | "你好" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | ja-bs | "日本" | "日本語" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | ko-bs | "한" | "한글" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | mark-latin-bs | "cafe" or "caf" | "cafe\u0301" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | euro-bs | "caf" | "café" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |
| with-enter | emoji-one-bs | "hi" | "hi😀" | stale-snapshot, mixed-read-dropped, backspace-ignored, text-with-enter-lost |

Checked by hand: edits go through a reducer, so mixed reads are right. A backspace removes one UTF-16 unit of the value. Enter submits the value of the last render, so a backspace in the same read as Enter comes too late. Enter inside a longer text: see ink-text-input.

## Node.js readline

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | – | – |

Accepted design choices: code-point (60).

## prompt_toolkit

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | – | – |

Accepted design choices: code-point (60).

## Textual Input

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | **1/56** | **54/56** | **13/56** | **0/56** | 56/56 | **0/56** | **3/56** |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | **14/18** | **14/18** | **14/18** | **14/18** | **14/18** | 18/18 | – | – |

Accepted design choices: code-point (55).

One example for each family and suspected cause:

| Profile | Case | Expected | Got | Looks like |
| --- | --- | --- | --- | --- |
| split | emoji-zwj | "👩\u200d💻" | "👩💻" | format-character-dropped |
| fused | vi-tone-sac | "má" | "ma" | mixed-read-dropped, backspaces-applied-last |
| fused | vi-tone-before-end | "toán" | "toao" | backspaces-applied-last |
| fused | vi-upper-word | "ĐẠI HỌC" | "DAI HOỌ" | no known bug |
| random | emoji-zwj-bs | "hi👩\u200d" or "hi" | "hi👩" | mixed-read-dropped, format-character-dropped |
| with-enter | vi-tone-sac | "má" | "ma" | stale-snapshot, mixed-read-dropped, backspaces-applied-last, text-with-enter-lost |
| marker | vi-letter-d-stroke | "đi" | "i" | text-after-backspace-dropped, non-ascii-dropped |
| marker-split | vi-tone-sac | "má" | "á" | marker-not-inserted |

Checked by hand: the key parser returns the right keys in the right order. In a mixed read the text is usually inserted first and the backspaces act afterwards. The same result (`chao` for `chào`) appears without imetape and without a pty, with Textual's own test driver. `Input` accepts only keys for which Python's `str.isprintable()` is true, which excludes U+200D (emoji joiner) and U+202F.

## Bubble Tea textinput

| Family | split | fused | midchar | random | with-enter | paste | marker | marker-split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vietnamese | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 | 56/56 |
| chinese | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | – | – |
| japanese | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 | – | – |
| korean | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | – | – |
| combining | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | – | – |
| european | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | – | – |
| emoji | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | – | – |

Accepted design choices: code-point (60).
