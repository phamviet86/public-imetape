# Changelog

## 0.1.0 - unreleased

First version.

- `run`, `bytes`, `record`, `list` and `explain` commands.
- Seven input families and eight synthetic delivery profiles.
- Text, JSON and JUnit XML reports.
- An unclear answer is "untested", never "corrupted": half-printed lines, late redraws,
  slow answers, several different answers, invalid UTF-8, and programs that fail after
  their answer.
- Reports hold the bytes that were really sent, and say when the kernel edits the line.
- Tapes state whether they contain the submit key. `record` stops at the first Enter and
  refuses control sequences.
- Results for six input components in `docs/results.md`.
