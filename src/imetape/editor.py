"""Simulated line editors: one correct, the others with a known bug.

`simulate` predicts what an editor holds after a list of reads. The correct
one, which deletes one code point per backspace, checks our own byte streams.
The faulty ones let a report say which known bug a wrong result looks like.
"""

from __future__ import annotations

import codecs
import re
import unicodedata

from .profiles import BACKSPACES, MARKER, PASTE_END, PASTE_START

_TOKEN = re.compile(r"\x1b\[[0-9;?]*[@-~]|\x1bO.|.", re.S)

BUGS = {
    "stale-snapshot": "every edit in a read starts from the text before that read",
    "mixed-read-dropped": "a read that mixes backspaces and text is discarded",
    "text-after-backspace-dropped": "only the backspaces of a mixed read are applied",
    "backspaces-applied-last": "text in a read is inserted before the backspaces in it take effect",
    "backspace-ignored": "backspaces have no effect (check --backspace)",
    "marker-not-inserted": "U+202F is skipped but its backspace still deletes a letter",
    "format-character-dropped": "invisible joiners such as U+200D are discarded",
    "multibyte-split": "a character cut across two reads is decoded in pieces",
    "first-character-only": "only the first character of a read is kept",
    "non-ascii-dropped": "every character outside ASCII is discarded",
    "text-with-enter-lost": "text that arrives in one read with Enter is not submitted",
    "utf16-unit-deleted": "a backspace deletes half of a surrogate pair",
}


def _printable(token: str) -> bool:
    return token[0] >= " " and token[0] not in BACKSPACES


def _apply(state: tuple[str, int], token: str) -> tuple[str, int]:
    text, at = state
    if token in BACKSPACES:
        return (text[: at - 1] + text[at:], at - 1) if at else state
    if token in ("\x1b[D", "\x1bOD"):
        return text, max(0, at - 1)
    if token in ("\x1b[C", "\x1bOC"):
        return text, min(len(text), at + 1)
    if not _printable(token):
        return state
    return text[:at] + token + text[at:], at + len(token)


def _runs(tokens: list[str]) -> list[str]:
    """Join neighbouring printable characters, as many key parsers do."""
    out: list[str] = []
    for token in tokens:
        if out and _printable(token) and _printable(out[-1]):
            out[-1] += token
        else:
            out.append(token)
    return out


def simulate(reads: list[bytes], bug: str = "") -> str:
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    state = ("", 0)
    for data in reads:
        text = data.decode("utf-8", "replace") if bug == "multibyte-split" else decoder.decode(data)
        tokens = _TOKEN.findall(text)
        deletes = [t for t in tokens if t in BACKSPACES]
        mixed = 0 < len(deletes) < len(tokens)
        if bug == "mixed-read-dropped" and mixed:
            continue
        if bug == "text-with-enter-lost" and "\r" in tokens and len(tokens) > 1:
            continue
        if bug == "text-after-backspace-dropped" and mixed:
            tokens = deletes
        elif bug == "backspaces-applied-last":
            tokens = [t for t in tokens if t not in BACKSPACES] + deletes
        elif bug == "format-character-dropped":
            tokens = [t for t in tokens if unicodedata.category(t[0]) != "Cf"]
        elif bug == "backspace-ignored":
            tokens = [t for t in tokens if t not in BACKSPACES]
        elif bug == "marker-not-inserted":
            tokens = [t for t in tokens if t != MARKER]
        elif bug == "first-character-only":
            tokens = tokens[:1]
        elif bug == "non-ascii-dropped":
            tokens = [t for t in tokens if t.isascii()]
        snapshot = state
        for token in _runs(tokens) if bug == "stale-snapshot" else tokens:
            if bug == "utf16-unit-deleted" and token in BACKSPACES and state[1]:
                before = state[0][: state[1]]
                if before[-1] > "\uffff":
                    state = (before[:-1] + "\ufffd" + state[0][state[1] :], state[1])
                    continue
            state = _apply(snapshot if bug == "stale-snapshot" else state, token)
    return state[0]


def check_input(reads: list[bytes], controls: tuple[str, ...]) -> None:
    """Refuse reads that hold anything but text, backspaces and `controls`."""
    text = b"".join(reads).decode("utf-8")  # raises ValueError if it is not UTF-8
    for token in _TOKEN.findall(text):
        plain = len(token) == 1 and unicodedata.category(token) != "Cc"
        if not plain and token not in controls and token not in ("\x7f", "\x08"):
            raise ValueError(f"unexpected control sequence {token!r}")


TAPE_CONTROLS = ("\x1b[C", "\x1b[D", PASTE_START, PASTE_END)


def same_text(a: str, b: str) -> bool:
    """True if both are canonically equivalent in Unicode."""
    return unicodedata.normalize("NFC", a) == unicodedata.normalize("NFC", b)


def diagnose(reads: list[bytes], got: str) -> list[str]:
    """Names of the known bugs that would give exactly this wrong result."""
    got = re.sub("[\ud800-\udfff]", "\ufffd", got)
    return [bug for bug in BUGS if same_text(simulate(reads, bug), got)]
