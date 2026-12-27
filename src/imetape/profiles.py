"""Delivery profiles: how input is cut into writes to the terminal.

The input is a list of events. An event is what one key press or one commit of
an input method sends. A profile decides which bytes travel together.

All profiles here are synthetic. They describe patterns that public issues
report; none of them is a recording of an input method.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

MARKER = "\u202f"  # NARROW NO-BREAK SPACE
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
BACKSPACES = "\x7f\x08"


@dataclass(frozen=True)
class Profile:
    name: str
    summary: str
    rewrites_only: bool = False  # makes sense only for correction bursts
    origin: str = "synthetic"


PROFILES = {
    p.name: p
    for p in (
        Profile("split", "every character and every backspace in its own write"),
        Profile("fused", "everything one key press or commit sends in one write"),
        Profile("midchar", "like fused, cut inside the first multi-byte character"),
        Profile("random", "all input cut at seeded random character boundaries"),
        Profile("with-enter", "like fused, with Enter in the same write as the last event"),
        Profile("paste", "the finished text as one paste, bracketed if the program asked for it"),
        Profile("marker", "correction bursts that start with U+202F and a backspace for it", True),
        Profile("marker-split", "like marker, with every character in its own write", True),
    )
}


def _cut_inside(text: str) -> list[bytes]:
    data = text.encode()
    for i, char in enumerate(text):
        if len(char.encode()) > 1:
            at = len(text[:i].encode()) + 1
            return [data[:at], data[at:]]
    return [data]


def chunks(events: list[str], profile: str, seed: int | str = 0) -> list[bytes]:
    """Byte strings to write, one write per item.

    "with-enter" and "paste" need more than the events; see cases.py.
    """
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}")
    if PROFILES[profile].rewrites_only:
        events = [
            MARKER + e[0] + e if len(e) > 1 and e[0] in BACKSPACES else e for e in events
        ]
    if profile.endswith("split"):
        return [c.encode() for e in events for c in e]
    if profile == "midchar":
        return [part for e in events for part in _cut_inside(e)]
    if profile == "random":
        stream, out = "".join(events), []
        rng = random.Random(seed)
        while stream:
            size = rng.randint(1, 6)
            out.append(stream[:size].encode())
            stream = stream[size:]
        return out
    return [e.encode() for e in events]
