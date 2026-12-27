"""Test cases: the built-in corpus and tapes."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .editor import same_text, simulate
from .model import type_text
from .profiles import PASTE_END, PASTE_START, PROFILES, chunks

LEFT = "\x1b[D"
TAPE_FORMAT = "imetape-tape-1"
FAMILIES = {
    "vietnamese": "Telex and VNI tools that send backspaces and new letters to rewrite a word",
    "chinese": "committed text from Chinese input methods, also outside the BMP",
    "japanese": "committed text from Japanese input methods, wide and half-width",
    "korean": "committed Hangul, as syllables, as words and as conjoining jamo",
    "combining": "base letters with separate marks: Latin, Devanagari, Thai, Arabic, Hebrew",
    "european": "letters from dead keys and compose keys",
    "emoji": "surrogate pairs in UTF-16, variation selectors, skin tones, ZWJ sequences, flags",
}


@dataclass
class Case:
    id: str
    family: str
    commits: list[str] = field(default_factory=list)  # one item per commit
    typed: str = ""  # Vietnamese: finished text that the typing model types
    tone_key: str = "end"
    backspaces: int = 0  # pressed after the text
    before: str = ""  # ASCII already in the line, left of the cursor
    after: str = ""  # ASCII already in the line, right of the cursor
    accept: dict[str, str] = field(default_factory=dict)  # choice -> whole line
    quick: bool = False

    @property
    def text(self) -> str:
        return self.typed or "".join(self.commits)

    @property
    def accepted(self) -> dict[str, str]:
        """Right results. The key names a design choice, "" if there is none."""
        return self.accept or {"": self.before + self.text + self.after}

    @property
    def is_rewrite(self) -> bool:
        return bool(self.typed)

    @property
    def mid_line(self) -> bool:
        return bool(self.after)

    def events(self, method: str, backspace: str) -> list[str]:
        if self.typed:
            steps = type_text(self.typed, method, self.tone_key)
            return [backspace * s.backspaces + s.insert for s in steps]
        return self.commits + [backspace] * self.backspaces

    def reads(self, method: str, profile: str, backspace: str = "\x7f",
              seed: int = 0, submit: bytes = b"\r") -> list[bytes]:
        """Everything to write for this case, one write per item.

        "with-enter" is the only profile whose reads include the submit key.
        """
        if profile == "paste":
            out = [(PASTE_START + self.text + PASTE_END).encode()]
            out += [backspace.encode()] * self.backspaces
        else:
            out = chunks(self.events(method, backspace), profile, seed)
        if profile == "with-enter":
            out[-1] += submit
        # The rest of the line is plain typing, then the cursor goes back.
        setup = list(self.before + self.after) + [LEFT] * len(self.after)
        out = [s.encode() for s in setup] + out
        if simulate(out) not in self.accepted.values():
            raise AssertionError(f"wrong byte stream for case {self.id}, {profile}")
        return out


def load_corpus() -> list[Case]:
    raw = resources.files("imetape").joinpath("corpus.json").read_text("utf-8")
    return [Case(**item) for item in json.loads(raw)["cases"]]


def fits(case: Case, profile: str) -> bool:
    return case.is_rewrite or not PROFILES[profile].rewrites_only


@dataclass
class Tape:
    """Recorded or generated writes for one text."""

    text: str
    origin: str  # "captured" or "synthetic"
    reads: list[bytes]
    tool: str = ""

    def to_json(self) -> str:
        data = {
            "format": TAPE_FORMAT,
            "origin": self.origin,
            "tool": self.tool,
            "text": self.text,
            "reads_hex": [r.hex() for r in self.reads],
        }
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def load_tape(path: str) -> Tape:
    """Read a tape and check that its bytes really give its text."""
    data = json.loads(Path(path).read_text("utf-8"))
    if not isinstance(data, dict) or data.get("format") != TAPE_FORMAT:
        raise ValueError(f"{path}: not an {TAPE_FORMAT} file")
    try:
        reads = [bytes.fromhex(r) for r in data["reads_hex"]]
        tape = Tape(data["text"], data["origin"], reads, data.get("tool", ""))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path}: bad tape: {error!r}") from error
    if tape.origin not in ("captured", "synthetic"):
        raise ValueError(f"{path}: origin must be 'captured' or 'synthetic'")
    if not same_text(simulate(reads), tape.text):
        raise ValueError(f"{path}: the bytes do not give the text {tape.text!r}")
    return tape
