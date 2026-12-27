"""Type cases into a program and judge what comes out."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .cases import Case, Tape, fits
from .editor import diagnose, same_text
from .profiles import PASTE_END, PASTE_START
from .session import Session, SessionError

OK, CORRUPTED, UNTESTED = "ok", "corrupted", "untested"
ENTER_CHOICE = "enter-not-submitted"


@dataclass
class Options:
    command: list[str]
    expect_regex: str | None = None
    result_file: str | None = None
    screen_regex: str | None = None
    decode: str = "text"
    ready: str | None = None
    submit: bytes = b"\r"
    reuse: bool = False
    backspace: int = 0x7F
    gap: float = 0.03
    idle: float = 0.3
    ready_timeout: float = 15.0
    timeout: float = 5.0
    seed: int = 0
    columns: int = 120
    rows: int = 40
    cwd: str | None = None


@dataclass
class Result:
    id: str
    family: str
    profile: str
    origin: str
    method: str
    status: str
    accepted: dict[str, str]
    actual: str | None = None
    choice: str = ""  # which accepted design choice the program made
    reason: str = ""
    looks_like: list[str] = field(default_factory=list)
    reads: list[bytes] = field(default_factory=list)
    seconds: float = 0.0


def exit_code(results: list[Result]) -> int:
    statuses = {r.status for r in results}
    if CORRUPTED in statuses:
        return 1
    return 2 if UNTESTED in statuses or not results else 0


class Runner:
    def __init__(self, options: Options):
        self.options = options
        self._session: Session | None = None
        self._file_offset = 0
        self._output_offset = 0
        self._folder: tempfile.TemporaryDirectory | None = None
        self._result_path = options.result_file
        if options.result_file == "auto":
            self._folder = tempfile.TemporaryDirectory(prefix="imetape-")
            self._result_path = os.path.join(self._folder.name, "result")

    def __enter__(self) -> Runner:
        return self

    def __exit__(self, *_: object) -> None:
        self._stop()
        if self._folder:
            self._folder.cleanup()

    def _stop(self) -> None:
        if self._session:
            self._session.close()
            self._session = None

    def _start(self) -> Session:
        o = self.options
        env = dict(os.environ, TERM="xterm-256color")
        # Libraries change colour or interaction when they see these. The run
        # should not depend on where it happens.
        for name in ("CI", "CONTINUOUS_INTEGRATION", "NO_COLOR", "FORCE_COLOR"):
            env.pop(name, None)
        if self._result_path:
            env["IMETAPE_RESULT_FILE"] = os.path.abspath(self._result_path)
        self._session = Session(o.command, env, o.cwd, o.backspace, o.columns, o.rows)
        self._wait_ready(self._session)
        return self._session

    def _wait_ready(self, session: Session) -> None:
        o = self.options
        pattern = re.compile(o.ready, re.M) if o.ready is not None else None
        end = time.monotonic() + o.ready_timeout
        while time.monotonic() < end:
            quiet = not session.pump(o.idle)
            screen = session.screen
            if pattern:
                ready = pattern.search(screen.plain) or pattern.search(screen.text())
            else:
                ready = quiet and screen.plain.strip()
            if ready:
                # A prompt can appear just before the program enters raw mode,
                # which may discard what was typed until then.
                session.settle(o.idle, 2.0)
            if ended := session.exit_text():
                raise SessionError(ended + " before it was ready" + _tail(session))
            if ready:
                return
        what = f"--ready {o.ready!r} did not match" if pattern else "no quiet moment after output"
        raise SessionError(
            f"program was not ready after {o.ready_timeout:g} s: {what}" + _tail(session)
        )

    def _mark(self, session: Session) -> None:
        """Remember where output and result file end before the submit."""
        self._output_offset = len(session.screen.plain)
        try:
            self._file_offset = os.path.getsize(self._result_path or "")
        except OSError:
            self._file_offset = 0

    def _file_text(self) -> str:
        """Complete lines added to the result file since the mark."""
        try:
            with open(self._result_path or "", "rb") as handle:
                handle.seek(self._file_offset)
                data = handle.read()
        except FileNotFoundError:
            return ""
        return data[: data.rfind(b"\n") + 1].decode("utf-8", "replace")

    def _find(self, session: Session) -> str | None:
        o = self.options
        if o.screen_regex:
            pattern, text = o.screen_regex, session.screen.text()
        elif self._result_path:
            pattern, text = o.expect_regex or r"^(.*)$", self._file_text()
            if not text:
                return None
            text = text.removesuffix("\n")
        else:
            pattern, text = o.expect_regex or "", session.screen.plain[self._output_offset :]
        matches = list(re.finditer(pattern, text, re.M))
        if not matches:
            return None
        found = matches[-1][1] or ""
        if o.decode == "json":
            try:
                found = json.loads(found)
            except ValueError:
                return None
            if not isinstance(found, str):
                raise SessionError(f"result is JSON but not a string: {found!r}")
        return found

    def _await_result(self, session: Session, timeout: float) -> str | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            # Check for the end first and read second, so that output written
            # just before the program exits is still seen.
            ended = session.exit_text()
            session.pump(0.02)
            if self._find(session) is not None:
                session.settle(2 * self.options.gap, 1.0)  # the line may still be arriving
                if (found := self._find(session)) is not None:
                    return found
            if ended and not session.pump(0.05):
                raise SessionError(ended + " and no result was found" + _tail(session))
        return None

    def _type(self, reads: list[bytes], has_submit: bool) -> tuple[str, bool]:
        """Type one line. Return the program's text, and whether an Enter that
        came in one read with text had to be sent again."""
        o = self.options
        session = self._session or self._start()
        for number, data in enumerate(reads, 1):
            if ended := session.exit_text():
                raise SessionError(ended + " while text was being typed" + _tail(session))
            if not session.screen.bracketed_paste and data.startswith(PASTE_START.encode()):
                data = data[len(PASTE_START) : -len(PASTE_END)]
            if has_submit and number == len(reads):
                session.settle(3 * o.gap, 2.0)
                self._mark(session)
                session.send(data, 0.0, o.timeout)
                found = self._await_result(session, min(1.5, o.timeout))
                if found is not None:
                    return found, False
            else:
                session.send(data, o.gap, o.timeout)
        session.settle(3 * o.gap, 2.0)
        self._mark(session)
        if o.submit:
            session.send(o.submit, 0.0, o.timeout)
        found = self._await_result(session, o.timeout)
        if found is None:
            raise SessionError(f"no result found within {o.timeout:g} s" + _tail(session))
        return found, has_submit

    def attempt(self, result: Result, has_submit: bool = False) -> Result:
        """Fill in `result`. It starts as untested and stays so on any error."""
        begin = time.monotonic()
        try:
            got, enter_again = self._type(result.reads, has_submit)
        except SessionError as error:
            result.reason = str(error)
            self._stop()
        else:
            result.actual = got
            # An Enter kept as text sits where the cursor was, maybe mid-line.
            judged = re.sub("[\r\n]", "", got) if enter_again else got
            for choice, text in result.accepted.items():
                if same_text(judged, text):
                    result.status = OK
                    result.choice = ENTER_CHOICE if enter_again else choice
                    if not enter_again and got != text:
                        result.reason = "same text in another Unicode normalization form"
                    break
            else:
                result.status = CORRUPTED
                result.looks_like = diagnose(result.reads, judged)
            # A wrong result can leave text behind that would spoil the next case.
            if not self.options.reuse or result.status == CORRUPTED:
                self._stop()
        result.seconds = round(time.monotonic() - begin, 3)
        return result


CONTROLS = {
    False: Case("control", "control", list("hello world")),
    True: Case("control-mid-line", "control", list("big"), before="hello ", after=" world"),
}


def run(
    options: Options,
    cases: list[Case],
    methods: list[str],
    profiles: list[str],
    tapes: list[Tape],
    on_result: Callable[[Result], None] = lambda _: None,
) -> list[Result]:
    results: list[Result] = []
    backspace = chr(options.backspace)

    def add(result: Result) -> Result:
        results.append(result)
        on_result(result)
        return result

    with Runner(options) as runner:

        def control(mid_line: bool) -> bool:
            case = CONTROLS[mid_line]
            result = runner.attempt(Result(
                case.id, "control", "control", "synthetic", "", UNTESTED, case.accepted,
                reads=case.reads("", "split"),
            ))
            if result.status == CORRUPTED:
                # Plain ASCII already fails: the setup is wrong, not the input.
                result.status, result.looks_like = UNTESTED, []
                result.reason = f"plain ASCII came back as {result.actual!r}"
            return add(result).status == OK

        if not control(False):
            return results
        mid_line_ok = not any(c.mid_line for c in cases) or control(True)
        for profile in profiles:
            for number, case in enumerate(cases):
                if not fits(case, profile):
                    continue
                pasted = profile == "paste" or not case.is_rewrite
                for method in [""] if pasted else methods:
                    reads = case.reads(method or methods[0], profile, backspace,
                                       options.seed + number, options.submit)
                    result = Result(case.id, case.family, profile, "synthetic", method,
                                    UNTESTED, case.accepted, reads=reads)
                    if case.mid_line and not mid_line_ok:
                        result.reason = "moving the cursor already failed with plain ASCII"
                        add(result)
                    else:
                        add(runner.attempt(result, profile == "with-enter"))
        for number, tape in enumerate(tapes, 1):
            add(runner.attempt(Result(f"tape-{number}", "tape", "tape", tape.origin, tape.tool,
                                      UNTESTED, {"": tape.text}, reads=tape.reads)))
    return results


def _tail(session: Session) -> str:
    lines = [x.strip() for x in session.screen.plain.splitlines() if x.strip()]
    return f"; last output: {lines[-1][-200:]!r}" if lines else "; it printed nothing"
