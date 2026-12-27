"""Type cases into a program and judge what comes out."""

from __future__ import annotations

import codecs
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
_RAW_BYTE = re.compile("[\udc80-\udcff]")  # a byte that was not UTF-8


LONGEST_PAUSE = 0.03  # seconds inside one character


def _ends_inside_character(data: bytes) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    decoder.decode(data)
    return bool(decoder.getstate()[0])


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
    stable: float = 1.0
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
    evidence: str = ""  # what was seen when no verdict was possible
    canonical: bool = False  # the kernel edited the line, not the program
    writes: list[bytes] = field(default_factory=list)  # what was really sent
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
        self._pause = 0.0  # longest wait inside one character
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
        return data[: data.rfind(b"\n") + 1].decode("utf-8", "surrogateescape")

    def _find(self, session: Session, ended: bool) -> str | None:
        """The answer that is visible now, if it is complete and unambiguous."""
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
            if not ended:  # a line that is still being printed is not an answer
                text = text[: text.rfind("\n") + 1]
        answers: list[str] = []
        for match in re.finditer(pattern, text, re.M):
            answer = match[1]
            if answer is None:
                continue
            if _RAW_BYTE.search(answer):
                raw = answer.encode("utf-8", "surrogateescape").hex(" ")
                raise SessionError("the answer is not valid UTF-8", evidence=f"bytes {raw}")
            if o.decode == "json":
                try:
                    answer = json.loads(answer)
                except ValueError:
                    continue
                if not isinstance(answer, str):
                    raise SessionError(f"the answer is JSON but not a string: {answer!r}")
            answers.append(answer)
        if o.screen_regex:
            answers = answers[-1:]
        if len(set(answers)) > 1:
            raise SessionError("the program printed several different answers",
                               evidence=ascii(answers))
        return answers[0] if answers else None

    def _await_answer(self, session: Session, timeout: float,
                      right: Callable[[str], bool]) -> str | None:
        """Wait for an answer. A wrong one must stay unchanged for a while,
        because the program may still be drawing."""
        o = self.options
        end = time.monotonic() + timeout
        last, since = None, 0.0
        while True:
            # Check for the end first and read second, so that output written
            # just before the program exits is still seen.
            ended = session.exit_text()
            busy = session.pump(0.02)
            now = time.monotonic()
            found = self._find(session, bool(ended) and not busy)
            if found is not None:
                if found != last:
                    last, since = found, now
                wait = max(0.1, 2 * o.gap) if right(found) else o.stable
                if now - since >= wait or (ended and not busy):
                    if session.failed():
                        raise SessionError(f"{session.exit_text()} right after its answer",
                                           evidence=ascii(found))
                    return found
                if now > end + o.stable + 1:
                    raise SessionError("the answer kept changing", evidence=ascii(found))
                continue
            last = None
            if ended and not busy:
                raise SessionError(ended + " and no answer was found" + _tail(session))
            if now > end:
                return None

    def _type(self, reads: list[bytes], submitted: bytes, right: Callable[[str], bool],
              result: Result) -> tuple[str, bool]:
        """Type one line. Return the program's text, and whether an Enter that
        came in one read with text had to be sent again."""
        o = self.options
        if self._session and self._session.process.poll() == 0:
            self._stop()  # it ended normally after the last answer
        session = self._session or self._start()

        def send(data: bytes, gap: float) -> None:
            # Some programs give up on half a character after a while, so do
            # not wait there, and notice when a busy machine made it long.
            nonlocal cut
            if cut:
                self._pause = max(self._pause, time.monotonic() - cut)
            inside = _ends_inside_character(data)
            cut = time.monotonic() if inside else 0.0
            result.writes.append(data)
            session.send(data, min(gap, 0.005) if inside else gap, o.timeout)

        self._pause = cut = 0.0

        def missing() -> SessionError:
            hint = ""
            if not (o.screen_regex or self._result_path) and self._find(session, True) is not None:
                hint = "; it matches a line that never ended (try --screen-regex)"
            return SessionError(f"no answer found within {o.timeout:g} s{hint}" + _tail(session))

        for number, data in enumerate(reads, 1):
            if ended := session.exit_text():
                raise SessionError(ended + " while text was being typed" + _tail(session))
            if not session.screen.bracketed_paste and data.startswith(PASTE_START.encode()):
                data = data.removeprefix(PASTE_START.encode()).removesuffix(PASTE_END.encode())
            if submitted and number == len(reads):
                session.settle(3 * o.gap, 2.0)
                result.canonical = session.canonical()
                self._mark(session)
                send(data, 0.0)
                found = self._await_answer(session, o.timeout, right)
                if found is not None:
                    return found, False
                # The mark stays, so a late first answer is still noticed.
                send(submitted, 0.0)
                found = self._await_answer(session, o.timeout, right)
                if found is None:
                    raise missing()
                return found, True
            send(data, o.gap)
        session.settle(3 * o.gap, 2.0)
        result.canonical = session.canonical()
        self._mark(session)
        if o.submit:
            send(o.submit, 0.0)
        found = self._await_answer(session, o.timeout, right)
        if found is None:
            raise missing()
        return found, False

    def attempt(self, result: Result, reads: list[bytes], submitted: bytes = b"",
                after: str = "") -> Result:
        """Type `reads` and fill in `result`, which stays untested on any error.

        `submitted` is the submit sequence if the last read already ends with
        it. `after` is the text to the right of the cursor.
        """
        begin = time.monotonic()
        # An Enter that is kept as text sits at the cursor, exactly once.
        kept = [
            text[: len(text) - len(after)] + enter + after
            for text in result.accepted.values()
            for enter in {submitted.decode("latin-1"), "\r", "\n"}
        ] if submitted else []

        def judge(got: str) -> tuple[bool, str]:
            for choice, text in result.accepted.items():
                if same_text(got, text):
                    return True, choice
            return False, ""

        def right(got: str) -> bool:
            return judge(got)[0] or any(same_text(got, k) for k in kept)

        again = False
        try:
            got, again = self._type(reads, submitted, right, result)
        except SessionError as error:
            result.reason, result.evidence = str(error), error.evidence
            self._stop()
        else:
            result.actual = got
            matches, choice = judge(got)
            if matches or right(got):
                result.status = OK
                if again:
                    choice = ENTER_CHOICE
                elif not matches:
                    choice = "enter-included"
                result.choice = choice
                if matches and got not in result.accepted.values():
                    result.reason = "same text in another Unicode normalization form"
            elif self._pause > LONGEST_PAUSE:
                result.actual, result.evidence = None, ascii(got)
                result.reason = (f"this machine paused {self._pause * 1000:.0f} ms inside a "
                                 "character, so a wrong answer proves nothing")
                self._stop()
            else:
                result.status = CORRUPTED
                typed = result.writes
                if submitted:
                    typed = [*reads[:-1], reads[-1].removesuffix(submitted) + b"\r"]
                elif self.options.submit:
                    typed = typed[:-1]
                result.looks_like = diagnose(typed, got)
            # A wrong or a late answer can leave text behind that would spoil
            # the next case.
            if not self.options.reuse or again or result.status == CORRUPTED:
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
            ), case.reads("", "split"), after=case.after)
            if result.status == CORRUPTED:
                # Plain ASCII already fails: the setup is wrong, not the input.
                result.status, result.looks_like = UNTESTED, []
                result.reason = f"plain ASCII came back as {result.actual!r}"
            return add(result).status == OK

        if not control(False):
            return results
        mid_line_ok = not any(c.mid_line for c in cases) or control(True)
        for profile in profiles:
            for case in cases:
                if not fits(case, profile):
                    continue
                pasted = profile == "paste" or not case.is_rewrite
                for method in [""] if pasted else methods:
                    reads = case.reads(method or methods[0], profile, backspace,
                                       options.seed, options.submit)
                    result = Result(case.id, case.family, profile, "synthetic", method,
                                    UNTESTED, case.accepted)
                    if case.mid_line and not mid_line_ok:
                        result.reason = "moving the cursor already failed with plain ASCII"
                        add(result)
                    else:
                        submitted = options.submit if profile == "with-enter" else b""
                        add(runner.attempt(result, reads, submitted, case.after))
        for number, tape in enumerate(tapes, 1):
            add(runner.attempt(Result(f"tape-{number}", "tape", "tape", tape.origin, tape.tool,
                                      UNTESTED, {"": tape.text}), tape.reads, tape.submit))
    return results


def _tail(session: Session) -> str:
    lines = [x.strip() for x in session.screen.plain.splitlines() if x.strip()]
    return f"; last output: {lines[-1][-200:]!r}" if lines else "; it printed nothing"
