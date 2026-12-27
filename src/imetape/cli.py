"""Command line."""

from __future__ import annotations

import argparse
import re
import signal
import sys
import traceback
from importlib import resources
from pathlib import Path

from . import __version__
from .cases import FAMILIES, Case, Tape, check_text, fits, load_corpus, load_tape
from .editor import simulate
from .model import METHODS, ModelError, type_text
from .profiles import PROFILES
from .report import line, show_reads, text_summary, to_json, to_junit
from .runner import OK, Options, exit_code, run


class UsageError(Exception):
    pass


def _backspace(value: str) -> int:
    try:
        number = int(value, 0)
    except ValueError:
        number = -1
    if number not in (0x7F, 0x08):
        raise argparse.ArgumentTypeError("must be 0x7f or 0x08")
    return number


def _submit(value: str) -> bytes:
    named = {"enter": b"\r", "newline": b"\n", "none": b""}
    if value in named:
        return named[value]
    try:
        return value.encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1")
    except UnicodeError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _regex(value: str) -> str:
    try:
        re.compile(value)
    except (re.error, OverflowError) as error:
        raise argparse.ArgumentTypeError(f"bad pattern: {error}") from error
    return value


def _pattern(value: str) -> str:
    if re.compile(_regex(value)).groups != 1:
        raise argparse.ArgumentTypeError("needs exactly one (group) around the text")
    return value


def _size(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)x(\d+)", value)
    if not match or not all(2 <= int(n) <= 1000 for n in match.groups()):
        raise argparse.ArgumentTypeError("must look like 120x40, from 2x2 to 1000x1000")
    return int(match[1]), int(match[2])


def _seconds(value: str) -> float:
    number = float(value)
    if not 0 <= number < 3600:
        raise argparse.ArgumentTypeError("must be between 0 and 3600 seconds")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imetape",
        description="Test whether a terminal program survives real-world non-ASCII keyboard input.",
    )
    parser.add_argument("--version", action="version", version=f"imetape {__version__}")
    commands = parser.add_subparsers(dest="action", required=True)

    p = commands.add_parser(
        "run", help="type the corpus into a program and check the result",
        usage="imetape run [options] -- <command> [args ...]",
        epilog="Exit status: 0 all correct, 1 corrupted text, 2 could not test.",
    )
    reading = p.add_argument_group("reading the result (choose one way)")
    reading.add_argument("--expect-regex", type=_pattern, metavar="RE",
                         help="find the text in what the program prints after submit; one (group)")
    reading.add_argument("--result-file", metavar="PATH",
                         help="read the last line the program appends to PATH; 'auto' makes a "
                              "temporary file, named in $IMETAPE_RESULT_FILE")
    reading.add_argument("--screen-regex", type=_pattern, metavar="RE",
                         help="find the text on the rendered screen; one (group)")
    reading.add_argument("--decode", choices=("text", "json"), default="text",
                         help="json: the group is a JSON string")
    what = p.add_argument_group("what to type")
    what.add_argument("--family", action="append", choices=FAMILIES, help="repeatable; default all")
    what.add_argument("--profile", action="append", choices=PROFILES, help="repeatable; default all")
    what.add_argument("--method", choices=(*METHODS, "both"), default="telex", help="for vietnamese")
    what.add_argument("--case", action="append", metavar="ID", help="repeatable; see 'imetape list'")
    what.add_argument("--quick", action="store_true", help="only a small part of the corpus")
    what.add_argument("--no-mid-line", action="store_true", help="skip cases that need the left arrow")
    what.add_argument("--tape", action="append", metavar="FILE", default=[], help="also replay a tape")
    what.add_argument("--seed", type=int, default=0, help="for the random profile")
    drive = p.add_argument_group("driving the program")
    drive.add_argument("--ready", type=_regex, metavar="RE", help="wait for this output; default: wait until output stops; '' if "
                            "the program prints nothing at the start")
    drive.add_argument("--submit", type=_submit, default=b"\r", metavar="KEYS",
                       help="enter (default), newline, none, or any text or escapes to send, such "
                            "as '\\x04' or ':send\\r'")
    drive.add_argument("--reuse", action="store_true",
                       help="keep one process while results are right; it must empty its input after "
                            "each submit")
    drive.add_argument("--backspace", type=_backspace, default=0x7F, metavar="BYTE", help="0x7f or 0x08")
    drive.add_argument("--gap", type=_seconds, default=0.03, metavar="S", help="pause after each write")
    drive.add_argument("--idle", type=_seconds, default=0.3, metavar="S", help="quiet time that means ready")
    drive.add_argument("--ready-timeout", type=_seconds, default=15, metavar="S")
    drive.add_argument("--timeout", type=_seconds, default=5, metavar="S", help="for each answer")
    drive.add_argument("--stable", type=_seconds, default=1, metavar="S",
                       help="a wrong answer counts only if it stays unchanged this long")
    drive.add_argument("--size", type=_size, default=(120, 40), metavar="COLSxROWS")
    out = p.add_argument_group("reports")
    out.add_argument("--json", metavar="FILE", help="'-' writes JSON to stdout instead of text")
    out.add_argument("--junit", metavar="FILE", help="write JUnit XML")
    out.add_argument("-v", "--verbose", action="store_true", help="also list correct cases")
    p.add_argument("command", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)

    p = commands.add_parser("bytes", help="print the writes for a text")
    p.add_argument("text")
    p.add_argument("--method", choices=(*METHODS, "commit"), default="commit",
                   help="commit: the text arrives finished; telex, vni: typed with corrections")
    p.add_argument("--profile", choices=PROFILES, default="fused")
    p.add_argument("--backspace", type=_backspace, default=0x7F)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--json", action="store_true", help="print a tape for 'run --tape'")

    p = commands.add_parser("record", help="record a real input method typing a sample text")
    p.add_argument("text", help="public sample text; other input is not saved")
    p.add_argument("--tool", required=True, help="input method, version, system and terminal")
    p.add_argument("-o", "--output", required=True, metavar="FILE")

    commands.add_parser("list", help="list families, profiles and cases")
    commands.add_parser("explain", help="why text gets corrupted, and how to fix it")
    return parser


def _choose_cases(args: argparse.Namespace) -> list[Case]:
    cases = load_corpus()
    if args.case:
        unknown = set(args.case) - {c.id for c in cases}
        if unknown:
            raise UsageError(f"unknown case: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c.id in args.case]
    if args.family:
        cases = [c for c in cases if c.family in args.family]
    if args.quick:
        cases = [c for c in cases if c.quick]
    if args.no_mid_line:
        cases = [c for c in cases if not c.mid_line]
    return cases


def _run(args: argparse.Namespace) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise UsageError("no command given; put it after --")
    if args.screen_regex and (args.expect_regex or args.result_file):
        raise UsageError("--screen-regex cannot be combined with another way of reading")
    if not (args.screen_regex or args.expect_regex or args.result_file):
        raise UsageError("say how to read the result: --expect-regex, --result-file or --screen-regex")
    if args.reuse and not args.submit:
        raise UsageError("--reuse needs a submit key that empties the input")
    if not args.submit and not args.screen_regex:
        raise UsageError("--submit none works only with --screen-regex")
    profiles = args.profile or [p for p in PROFILES if args.submit or p != "with-enter"]
    if "with-enter" in profiles and not args.submit:
        raise UsageError("profile with-enter needs a submit key")
    cases, tapes = _choose_cases(args), [load_tape(t) for t in args.tape]
    if not tapes and not any(fits(c, p) for c in cases for p in profiles):
        raise UsageError("no case matches these options")
    options = Options(
        command, args.expect_regex, args.result_file, args.screen_regex, args.decode, args.ready,
        args.submit, args.reuse, args.backspace, args.gap, args.idle, args.ready_timeout,
        args.timeout, args.stable, args.seed, *args.size,
    )
    text = args.json != "-"

    def show(result) -> None:
        if text and (args.verbose or result.status != OK):
            print(line(result), flush=True)

    methods = list(METHODS) if args.method == "both" else [args.method]
    results = run(options, cases, methods, profiles, tapes, show)
    if text:
        print(text_summary(results))
    if args.json == "-":
        sys.stdout.write(to_json(results, command))
    elif args.json:
        Path(args.json).write_text(to_json(results, command), "utf-8")
    if args.junit:
        Path(args.junit).write_text(to_junit(results), "utf-8")
    return exit_code(results)


def _bytes(args: argparse.Namespace) -> int:
    check_text(args.text)
    typed = args.method != "commit"
    case = Case("bytes", "", [] if typed else [args.text], args.text if typed else "")
    if not fits(case, args.profile):
        raise UsageError(f"profile {args.profile} needs --method telex or vni")
    reads = case.reads(args.method, args.profile, chr(args.backspace), args.seed)
    submit = b"\r" if args.profile == "with-enter" else b""
    if args.json:
        tape = Tape(args.text, "synthetic", reads, f"{args.method} {args.profile}", submit)
        sys.stdout.write(tape.to_json())
        return 0
    if typed and args.profile != "paste":
        for step in type_text(args.text, args.method):
            sent = "<BS>" * step.backspaces + step.insert
            print(f"key {step.key!r:<5} screen {step.after!r:<12} sends {sent}" + "  (literal)" * step.literal)
        if any(s.literal and s.key.isalpha() for s in type_text(args.text, args.method)):
            print(f"note: plain ASCII words are literal input, not converted by {args.method}")
    print(f"writes: {show_reads(reads)}")
    print("hex:    " + " | ".join(r.hex(" ") for r in reads))
    print(f"result: {simulate(reads)}")
    return 0


def _record(args: argparse.Namespace) -> int:
    from .record import record

    if Path(args.output).exists():
        raise UsageError(f"{args.output} already exists")
    tape = record(args.text, args.tool)
    Path(args.output).write_text(tape.to_json(), "utf-8")
    print(f"saved {len(tape.reads)} reads to {args.output}")
    return 0


def _list(_: argparse.Namespace) -> int:
    print("Families")
    for name, about in FAMILIES.items():
        print(f"  {name:<13} {about}")
    print("Profiles")
    for p in PROFILES.values():
        print(f"  {p.name:<13} {p.summary} [{p.origin}]")
    print("Cases (* = part of --quick)")
    for case in load_corpus():
        keys = f" + {case.backspaces} backspace" if case.backspaces else ""
        print(f"  {case.id:<22}{'*' if case.quick else ' '} {case.before + case.text + case.after}{keys}")
    return 0


def _explain(_: argparse.Namespace) -> int:
    sys.stdout.write(resources.files("imetape").joinpath("fix-guide.md").read_text("utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # Turn a kill into an exception, so that the tested program is stopped too.
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda got, _: sys.exit(128 + got))
    actions = {"run": _run, "bytes": _bytes, "record": _record, "list": _list, "explain": _explain}
    try:
        return actions[args.action](args)
    except (UsageError, ModelError, ValueError, OSError) as error:
        print(f"imetape: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except Exception:  # a crash of imetape must not look like exit 1, corruption
        traceback.print_exc()
        return 2
