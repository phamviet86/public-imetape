# Working on imetape

Python 3.10+, standard library only, Linux and macOS. No build step.

## Commands

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -t .   # about two minutes
PYTHONPATH=src python3 -m imetape list
python3 scripts/sync_guide.py     # after you change the guide or a reference app
python3 scripts/make_results.py   # rewrites docs/results.md; needs the setup below
```

Setup for `make_results.py` (Node.js 22+, Go; Go downloads the toolchain that go.mod asks for):

```sh
(cd examples/ink-text-input && npm ci) && (cd examples/inkjs-ui && npm ci)
python3 -m venv examples/.venv && examples/.venv/bin/pip install -r examples/requirements.txt
(cd examples/bubbletea && go build -o bubbletea-host .)
```

## Layout

| Path | Content |
| --- | --- |
| `src/imetape/model.py` | Telex and VNI: word to keys, screen states and corrections |
| `src/imetape/profiles.py` | how input is cut into writes |
| `src/imetape/corpus.json`, `cases.py` | the texts, accepted results, and tapes |
| `src/imetape/editor.py` | simulated editors: one correct, one for each known bug |
| `src/imetape/screen.py` | small terminal emulator |
| `src/imetape/session.py` | one program in a pty: start, write, read, stop |
| `src/imetape/runner.py` | types cases and judges results |
| `src/imetape/report.py`, `cli.py`, `record.py` | reports, command line, recording |
| `docs/fix-guide.md` | source of `imetape explain`; code blocks come from `examples/reference/` |
| `examples/` | reference apps and host apps for real components |
| `tests/apps/broken.py` | programs that are wrong on purpose |

## Rules

- "Corrupted" needs a result that was read. Everything else that fails is "untested".
  A false accusation is the worst defect of this tool.
- The reference apps must pass every case. If one fails, suspect the harness first.
- `Case.reads` checks each byte stream against the correct simulated editor. Keep it so.
- Label every profile and tape `synthetic` or `captured`. Never add a copied capture
  without a licence that allows it.
- Make no claim about a real program that you did not run. Link to its public issue.
- Everything in the repository is written in English, apart from sample texts.
