"""Typing model: word -> keystrokes -> screen states -> correction bursts.

The model covers ordinary Vietnamese syllables typed with Telex or VNI on a
tool that outputs precomposed (NFC) Unicode. It is not a full input method: it
has no spell check, no undo by pressing a key twice, and no macros. Words that
are plain ASCII are literal input: the tool is treated as switched off. A word it
cannot type is rejected with ModelError, never approximated.

Correction rule ("shortest suffix"): when a key changes letters that are
already on screen, keep the longest common prefix of the old and the new word,
send one backspace for every character of the old word after that prefix, then
send the characters of the new word after that prefix.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

GRAVE, ACUTE, HOOK, TILDE, DOT = "\u0300", "\u0301", "\u0309", "\u0303", "\u0323"
CIRCUMFLEX, BREVE, HORN = "\u0302", "\u0306", "\u031b"
STROKE = "stroke"  # đ has no Unicode decomposition

TONE_KEYS = {
    "telex": {ACUTE: "s", GRAVE: "f", HOOK: "r", TILDE: "x", DOT: "j"},
    "vni": {ACUTE: "1", GRAVE: "2", HOOK: "3", TILDE: "4", DOT: "5"},
}
METHODS = tuple(TONE_KEYS)
VOWELS = "aeiouy"
# A tone on these open vowel pairs is placed by a setting of the tool.
OPEN_PAIRS = ("oa", "oe", "uy")


class ModelError(ValueError):
    """The text cannot be typed by this model."""


@dataclass
class Letter:
    base: str  # one ASCII letter, case kept
    shape: str = ""  # "", CIRCUMFLEX, BREVE, HORN or STROKE

    @property
    def low(self) -> str:
        return self.base.lower()


@dataclass(frozen=True)
class Step:
    """One key press and what the tool does to the word on screen."""

    key: str
    before: str
    after: str
    backspaces: int
    insert: str
    literal: bool = False  # typed as is, as if the tool were switched off

    @property
    def is_burst(self) -> bool:
        return self.backspaces > 0


def split_letter(char: str) -> tuple[Letter, str]:
    """Return the letter without its tone, and the tone mark ("" if none)."""
    if char in "đĐ":
        return Letter("d" if char == "đ" else "D", STROKE), ""
    base, *marks = unicodedata.normalize("NFD", char)
    tone = "".join(m for m in marks if m in TONE_KEYS["telex"])
    shape = "".join(m for m in marks if m in (CIRCUMFLEX, BREVE, HORN))
    if len(tone) > 1 or len(shape) > 1 or len(tone) + len(shape) != len(marks):
        raise ModelError(f"unsupported character {char!r}")
    return Letter(base, shape), tone


def tone_index(letters: list[Letter], placement: str) -> int:
    """Index of the letter that carries the tone, or -1 without a vowel."""
    low = "".join(x.low for x in letters)
    start = 0
    while start < len(low) and low[start] not in VOWELS:
        start += 1
    # "qu" and "gi" are consonants when another vowel follows.
    if low[:2] in ("qu", "gi") and len(low) > 2 and low[2] in VOWELS:
        start = 2
    end = start
    while end < len(low) and low[end] in VOWELS:
        end += 1
    if start == end:
        return -1
    shaped = [i for i in range(start, end) if letters[i].shape]
    if shaped:
        return shaped[-1]
    if end < len(low):  # a final consonant follows
        return end - 1
    size = end - start
    if size == 1:
        return start
    if size == 2:
        new_style = placement == "new" and low[start:end] in OPEN_PAIRS
        return start + 1 if new_style else start
    return start + 1


def render(letters: list[Letter], tone: str, placement: str) -> str:
    at = tone_index(letters, placement) if tone else -1
    out = []
    for i, x in enumerate(letters):
        if x.shape == STROKE:
            out.append("đ" if x.base == "d" else "Đ")
        else:
            mark = tone if i == at else ""
            out.append(unicodedata.normalize("NFC", x.base + x.shape + mark))
    return "".join(out)


def _press(letters: list[Letter], tone: str, key: str, method: str) -> str:
    """Apply one key to `letters` in place and return the new tone."""
    low = key.lower()
    has_vowel = tone_index(letters, "old") >= 0
    for mark, tone_key in TONE_KEYS[method].items():
        if low == tone_key and has_vowel:
            return mark
    last = letters[-1] if letters else None
    if method == "telex":
        if last and not last.shape and low == last.low and low in "aeo":
            last.shape = CIRCUMFLEX
            return tone
        if last and not last.shape and low == last.low == "d":
            last.shape = STROKE
            return tone
        horn = breve = low == "w"
    else:
        if low == "6" and last and not last.shape and last.low in "aeo":
            last.shape = CIRCUMFLEX
            return tone
        if low == "9" and last and not last.shape and last.low == "d":
            last.shape = STROKE
            return tone
        horn, breve = low == "7", low == "8"
    if last and not last.shape:
        if breve and last.low == "a":
            last.shape = BREVE
            return tone
        if horn and last.low in "ou":
            previous = letters[-2] if len(letters) > 1 else None
            if last.low == "o" and previous and previous.low == "u":
                previous.shape = HORN  # "uo" + horn key gives "ươ"
            last.shape = HORN
            return tone
    if not (key.isascii() and key.isalpha()):
        raise ModelError(f"key {key!r} has no effect here in {method}")
    letters.append(Letter(key))
    return tone


def screens(keys: str, method: str, placement: str = "old") -> list[str]:
    """Screen content of one word after each key."""
    letters: list[Letter] = []
    tone, out = "", []
    for key in keys:
        tone = _press(letters, tone, key, method)
        out.append(render(letters, tone, placement))
    return out


def word_keys(word: str, method: str, tone_key: str = "end") -> str:
    """Keys that type `word`.

    A shape key follows its letter ("ươ" is typed u, o, horn). The tone key
    comes at the end of the word, or right after the vowels with "vowel".
    """
    parts = [split_letter(c) for c in word]
    letters = [p[0] for p in parts]
    tones = [p[1] for p in parts if p[1]]
    if len(tones) > 1:
        raise ModelError(f"more than one tone in {word!r}")
    keys: list[str] = []
    after_vowels = 0
    for i, x in enumerate(letters):
        keys.append(x.base)
        following = letters[i + 1] if i + 1 < len(letters) else None
        shared_horn = (
            x.low == "u" and x.shape == HORN
            and following is not None
            and following.low == "o" and following.shape == HORN
        )
        if x.shape and not shared_horn:
            if method == "telex":
                key = "w" if x.shape in (BREVE, HORN) else x.low
                keys.append(key.upper() if x.base.isupper() else key)
            else:
                keys.append({CIRCUMFLEX: "6", HORN: "7", BREVE: "8", STROKE: "9"}[x.shape])
        if x.low in VOWELS:
            after_vowels = len(keys)
    if tones:
        key = TONE_KEYS[method][tones[0]]
        if letters[-1].base.isupper():
            key = key.upper()
        keys.insert(len(keys) if tone_key == "end" else after_vowels, key)
    return "".join(keys)


def correction(before: str, after: str) -> tuple[int, str]:
    """Backspace count and replacement text under the shortest-suffix rule."""
    n = 0
    while n < min(len(before), len(after)) and before[n] == after[n]:
        n += 1
    return len(before) - n, after[n:]


def type_word(word: str, method: str, tone_key: str = "end") -> list[Step]:
    """Steps for one word. The tone placement is taken from the spelling."""
    if word.isascii():
        # Literal input. A real tool in Telex mode turns "aa" into "â"; to get
        # plain "aa" people switch it off, or press the key once more.
        return [Step(c, word[:i], word[: i + 1], 0, c, literal=True) for i, c in enumerate(word)]
    keys = word_keys(word, method, tone_key)
    for placement in ("old", "new"):
        states = screens(keys, method, placement)
        if states[-1] == word:
            break
    else:
        raise ModelError(
            f"the {method} model gives {states[-1]!r}, not {word!r}, for keys {keys!r}"
        )
    steps, before = [], ""
    for key, after in zip(keys, states):
        backspaces, insert = correction(before, after)
        steps.append(Step(key, before, after, backspaces, insert))
        before = after
    return steps


def type_text(text: str, method: str, tone_key: str = "end") -> list[Step]:
    """Steps for a phrase. Every non-letter ends the word being composed."""
    if method not in METHODS:
        raise ModelError(f"unknown method {method!r}")
    if unicodedata.normalize("NFC", text) != text:
        raise ModelError("the text must be in Unicode NFC")
    steps: list[Step] = []
    word = ""
    for char in text + "\0":
        if char.isalpha():
            word += char
            continue
        if word:
            steps += type_word(word, method, tone_key)
            word = ""
        if char != "\0":
            if not (char.isascii() and char.isprintable()):
                raise ModelError(f"unsupported character {char!r}")
            steps.append(Step(char, "", char, 0, char, literal=True))
    return steps
