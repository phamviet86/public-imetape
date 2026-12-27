#!/usr/bin/env python3
"""Run imetape against the example host apps and write docs/results.md.

Needs the example dependencies; see AGENTS.md. Takes several minutes.
"""

import json
import platform
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from imetape.report import visible  # noqa: E402

EX = ROOT / "examples"
PYTHON = str(EX / ".venv/bin/python")
FILE = ["--ready", "ready", "--result-file", "auto"]
STDOUT = ["--expect-regex", "RESULT=(.*)"]


def npm(folder, *names):
    lock = json.loads((EX / folder / "package-lock.json").read_text())["packages"]
    return ", ".join(f"{n} {lock[f'node_modules/{n}']['version']}" for n in names)


def output(*command, cwd=None):
    return subprocess.run(command, capture_output=True, text=True, check=True, cwd=cwd).stdout.strip()


def pip(name):
    return f"{name} " + output(PYTHON, "-c", f"import importlib.metadata as m; print(m.version('{name}'))")


NODE = "Node.js " + output("node", "--version").lstrip("v")
GO = output("go", "list", "-m", "charm.land/bubbles/v2", "charm.land/bubbletea/v2", cwd=EX / "bubbletea")

# name, versions, options, command, what we checked by hand for these versions
COMPONENTS = [
    ("Reference (Python)", "this repository", STDOUT,
     [sys.executable, str(EX / "reference/line_input.py")], ""),
    ("Reference (JavaScript)", f"this repository, {NODE}", STDOUT,
     ["node", str(EX / "reference/line-input.mjs")], ""),
    ("ink-text-input", npm("ink-text-input", "ink-text-input", "ink", "react") + f", {NODE}", FILE,
     ["node", str(EX / "ink-text-input/host.mjs")],
     "Checked by hand: ink splits a mixed read into several input events, and the component computes "
     "each of them from the `value` prop of its last render, so the last event wins. The same result "
     "(`chaoào`) appears without imetape and without a pty, with fake streams. A backspace removes one "
     "UTF-16 unit (`slice(0, cursorOffset - 1)`). ink does not treat a carriage return inside a longer "
     "text as Enter; its source says this is on purpose, because of pasted text."),
    ("@inkjs/ui TextInput", npm("inkjs-ui", "@inkjs/ui", "ink", "react") + f", {NODE}", FILE,
     ["node", str(EX / "inkjs-ui/host.mjs")],
     "Checked by hand: edits go through a reducer, so mixed reads are right. A backspace removes one "
     "UTF-16 unit of the value. Enter submits the value of the last render, so a backspace in the same "
     "read as Enter comes too late. Enter inside a longer text: see ink-text-input."),
    ("Node.js readline", NODE, FILE, ["node", str(EX / "node-readline/host.mjs")], ""),
    ("prompt_toolkit", pip("prompt_toolkit") + f", Python {platform.python_version()}", FILE,
     [PYTHON, str(EX / "prompt-toolkit/host.py")], ""),
    ("Textual Input", pip("textual") + f", Python {platform.python_version()}", FILE,
     [PYTHON, str(EX / "textual/host.py")],
     "Checked by hand: the key parser returns the right keys in the right order. In a mixed read the "
     "text is usually inserted first and the backspaces act afterwards. The same result (`chao` for `chào`) "
     "appears without imetape and without a pty, with Textual's own test driver. `Input` accepts only "
     "keys for which Python's `str.isprintable()` is true, which excludes U+200D (emoji joiner) and U+202F."),
    ("Bubble Tea textinput", ", ".join(GO.splitlines()).replace("charm.land/", ""), FILE,
     [str(EX / "bubbletea/bubbletea-host")], ""),
]


def test(component):
    name, _, options, command, _ = component
    with tempfile.NamedTemporaryFile(suffix=".json") as out:
        done = subprocess.run(
            [sys.executable, "-m", "imetape", "run", "--reuse", "--decode", "json", *options,
             "--timeout", "2", "--stable", "0.5",
             "--json", out.name, "--", *command],
            cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
            capture_output=True, text=True)
        print(name, "exit", done.returncode, flush=True)
        return json.loads(Path(out.name).read_text("utf-8"))


def table(report):
    cells, profiles = {}, []
    for row in report["summary"]:
        if row["family"] == "control":
            continue
        if row["profile"] not in profiles:
            profiles.append(row["profile"])
        total = row["ok"] + row["corrupted"] + row["untested"]
        text = f"{row['ok']}/{total}" + (f" ({row['untested']} untested)" if row["untested"] else "")
        cells.setdefault(row["family"], {})[row["profile"]] = text if row["ok"] == total else f"**{text}**"
    lines = ["| Family | " + " | ".join(profiles) + " |", "| --- |" + " --- |" * len(profiles)]
    for family, row in cells.items():
        lines.append(f"| {family} | " + " | ".join(row.get(p, "–") for p in profiles) + " |")
    return lines


def examples(report):
    """One failure for each family and suspected bug."""
    seen, lines = set(), []
    for r in report["results"]:
        key = r["family"], tuple(r["looks_like"][:1]), r["status"]
        if r["status"] == "ok" or key in seen:
            continue
        seen.add(key)
        expected = " or ".join(visible(t) for t in r["accepted"].values())
        got = visible(r["actual"]) if r["actual"] is not None else r["reason"]
        lines.append(f"| {r['profile']} | {r['id']} | {expected} | {got} | {', '.join(r['looks_like']) or 'no known bug'} |")
    if lines:
        lines[:0] = ["", "One example for each family and suspected cause:", "",
                     "| Profile | Case | Expected | Got | Looks like |", "| --- | --- | --- | --- | --- |"]
    return lines


def main():
    with ThreadPoolExecutor(8) as pool:
        reports = list(pool.map(test, COMPONENTS))
    counts = [[sum(r["status"] == s for r in rep["results"]) for s in ("ok", "corrupted", "untested")]
              for rep in reports]
    lines = [
        "# Results", "",
        "Written by `scripts/make_results.py`; do not edit.", "",
        f"- Date: {datetime.now(timezone.utc):%Y-%m-%d}",
        f"- imetape {reports[0]['version']}, {platform.system()} {platform.machine()}, "
        "whole corpus, all profiles, Telex, `--timeout 2 --stable 0.5`",
        "- The random profile uses seed 0, so `imetape run --case <id> --profile random` sends the same bytes.",
        "- Every profile is **synthetic**: made from the typing model and the corpus, not recorded.",
        "- Each row describes one version of a component inside our small host app in `examples/`. It says "
        "nothing about programs that use the component in another way.",
        "- A program that handles a read in several tasks can give slightly different counts in another run.",
        "- Cells show correct results / typed cases. An accepted design choice counts as correct and is "
        "listed below each table.", "",
        "| Component | Versions | Correct | Corrupted | Untested |", "| --- | --- | --- | --- | --- |",
    ]
    for (name, versions, *_), (ok, bad, unknown) in zip(COMPONENTS, counts):
        lines.append(f"| {name} | {versions} | {ok} | {bad} | {unknown} |")
    for (name, _, _, _, note), report in zip(COMPONENTS, reports):
        lines += ["", f"## {name}", "", *table(report)]
        if report["choices"]:
            lines += ["", "Accepted design choices: "
                      + ", ".join(f"{k} ({n})" for k, n in report["choices"].items()) + "."]
        lines += examples(report)
        if note:
            lines += ["", note]
    (ROOT / "docs/results.md").write_text("\n".join(lines) + "\n", "utf-8")


if __name__ == "__main__":
    main()
