"""Text, JSON and JUnit XML reports."""

from __future__ import annotations

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter

from . import __version__
from .editor import BUGS
from .runner import CORRUPTED, OK, UNTESTED, Result, exit_code

_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


CANONICAL_NOTE = (
    "the program reads whole lines (canonical mode). The kernel edits and joins the input, so "
    "the profiles describe attempted write boundaries, not reads."
)


def visible(text: str) -> str:
    """Quote text and show invisible and combining characters as escapes."""
    out = []
    for char in text:
        if char == " " or unicodedata.category(char)[0] not in "CZM":
            out.append(char)
        else:
            out.append(f"\\u{ord(char):04x}" if char <= "\uffff" else f"\\U{ord(char):08x}")
    return '"' + "".join(out) + '"'


def show_reads(reads: list[bytes]) -> str:
    """One bracket per write, control and invisible characters named."""

    def show(data: bytes) -> str:
        out = ""
        for char in data.decode("utf-8", "surrogateescape"):
            code = ord(char)
            if char in "\x7f\x08":
                out += "<BS>"
            elif char == "\x1b":
                out += "<ESC>"
            elif char == "\r":
                out += "<CR>"
            elif 0xDC80 <= code <= 0xDCFF:
                out += f"<{code - 0xDC00:02X}>"
            elif char == " " or unicodedata.category(char)[0] not in "CZM":
                out += char
            else:
                out += f"<U+{code:04X}>"
        return f"[{out}]"

    return "".join(map(show, reads))


def line(result: Result) -> str:
    where = f"{result.profile:<12} {result.method:<5} {result.id:<22}"
    expected = " or ".join(visible(t) for t in result.accepted.values())
    if result.status == OK:
        notes = [f"choice: {result.choice}"] * bool(result.choice) + [result.reason] * bool(result.reason)
        return f"ok         {where} {visible(result.actual or '')}" + "".join(f"  ({n})" for n in notes)
    if result.status == CORRUPTED:
        hint = f"  looks like: {', '.join(result.looks_like)}" if result.looks_like else ""
        return f"CORRUPTED  {where} expected {expected} got {visible(result.actual or '')}{hint}"
    seen = f"  saw: {result.evidence}" if result.evidence else ""
    return f"UNTESTED   {where} {result.reason}{seen}"


def summary(results: list[Result]) -> list[dict]:
    """Counts per family and profile, in the order they ran."""
    counts: dict[tuple[str, str], Counter] = {}
    for r in results:
        counts.setdefault((r.family, r.profile), Counter())[r.status] += 1
    return [
        {"family": f, "profile": p, **{s: c[s] for s in (OK, CORRUPTED, UNTESTED)}}
        for (f, p), c in counts.items()
    ]


def choices(results: list[Result]) -> dict[str, int]:
    return dict(Counter(r.choice for r in results if r.choice))


def text_summary(results: list[Result]) -> str:
    table: dict[str, dict[str, str]] = {}
    for c in summary(results):
        cell = f"{c[OK]}/{c[OK] + c[CORRUPTED] + c[UNTESTED]}" + "?" * bool(c[UNTESTED])
        table.setdefault(c["family"], {})[c["profile"]] = cell
    profiles = list(dict.fromkeys(c["profile"] for c in summary(results) if c["profile"] != "control"))
    rows = ["Correct / typed" + (" (? = some could not be tested)" if any(
        r.status == UNTESTED for r in results) else "")]
    if profiles:
        rows.append(" " * 12 + "".join(f"{p:>{len(p) + 2}}" for p in profiles))
    for family, cells in table.items():
        if family == "control":
            rows.append(f"{family:<12}  {cells['control']}")
        else:
            rows.append(f"{family:<12}" + "".join(
                f"{cells.get(p, '-'):>{len(p) + 2}}" for p in profiles))
    if made := choices(results):
        rows.append("Accepted design choices: " + ", ".join(f"{k} ({n})" for k, n in made.items()))
    if any(r.canonical for r in results):
        rows.append("Note: " + CANONICAL_NOTE)
    for bug in sorted({b for r in results for b in r.looks_like}):
        rows.append(f"{bug}: {BUGS[bug]}")
    code = exit_code(results)
    verdict = ("all text came back correct", "some text was corrupted",
               "could not test everything")[code]
    if code == 1 and any(r.status == UNTESTED for r in results):
        verdict += ", and some could not be tested"
    return "\n".join([*rows, f"Result: {verdict} (exit {code})"])


def to_json(results: list[Result], command: list[str]) -> str:
    items = []
    for r in results:
        item = {k: v for k, v in vars(r).items() if k != "writes"}
        item["writes_hex"] = [x.hex() for x in r.writes]
        items.append(item)
    data = {
        "tool": "imetape",
        "version": __version__,
        "command": command,
        "exit_code": exit_code(results),
        "summary": summary(results),
        "choices": choices(results),
        "notes": [CANONICAL_NOTE] if any(r.canonical for r in results) else [],
        "results": items,
    }
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if re.search("[\ud800-\udfff]", text):  # half an emoji cannot be UTF-8
        text = json.dumps(data, indent=2)
    return text + "\n"


def to_junit(results: list[Result]) -> str:
    def clean(text: str) -> str:
        return _NOT_XML.sub("\ufffd", text)

    def attributes(rows: list[Result]) -> dict[str, str]:
        return {
            "tests": str(len(rows)),
            "failures": str(sum(r.status == CORRUPTED for r in rows)),
            "errors": str(sum(r.status == UNTESTED for r in rows)),
            "time": f"{sum(r.seconds for r in rows):.3f}",
        }

    root = ET.Element("testsuites", {"name": "imetape", **attributes(results)})
    suites: dict[str, list[Result]] = {}
    for r in results:
        name = ".".join(filter(None, (r.family, r.profile, r.method)))
        suites.setdefault(name, []).append(r)
    for name, rows in suites.items():
        suite = ET.SubElement(root, "testsuite", {"name": clean(name), **attributes(rows)})
        for r in rows:
            case = ET.SubElement(suite, "testcase", {
                "classname": clean(f"imetape.{name}"), "name": clean(r.id), "time": f"{r.seconds:.3f}",
            })
            if r.status == OK:
                continue
            tag = "failure" if r.status == CORRUPTED else "error"
            message = re.sub(" +", " ", line(r)) if r.status == CORRUPTED else (
                r.reason + f"; saw: {r.evidence}" * bool(r.evidence))
            node = ET.SubElement(case, tag, {"message": clean(message), "type": r.status})
            node.text = clean("writes: " + (show_reads(r.writes) or "none"))
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
