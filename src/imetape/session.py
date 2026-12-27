"""Run one program in a pseudo-terminal and talk to it."""

from __future__ import annotations

import errno
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios
import time

from .screen import Screen

IUTF8 = 0x4000  # same value on Linux and macOS; not in every termios module


class SessionError(Exception):
    """The program could not be driven, so there is no result to judge."""

    def __init__(self, message: str, evidence: str = ""):
        super().__init__(message)
        self.evidence = evidence


class Session:
    def __init__(
        self,
        command: list[str],
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        backspace: int = 0x7F,
        columns: int = 120,
        rows: int = 40,
    ):
        self.screen = Screen(columns, rows)
        self.master, self.slave = pty.openpty()
        try:
            fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
            # Tell the line discipline which erase byte this "terminal" sends.
            mode = termios.tcgetattr(self.slave)
            mode[0] |= IUTF8
            mode[6][termios.VERASE] = bytes([backspace])
            termios.tcsetattr(self.slave, termios.TCSANOW, mode)
            os.set_blocking(self.master, False)
            self.process = subprocess.Popen(
                command,
                stdin=self.slave,
                stdout=self.slave,
                stderr=self.slave,
                env=env,
                cwd=cwd,
                start_new_session=True,
                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
            )
        except (OSError, subprocess.SubprocessError) as error:
            os.close(self.master)
            os.close(self.slave)
            raise SessionError(f"cannot start {command[0]!r}: {error}") from error
        # The slave stays open here. It lets us ask how many bytes the program
        # has not read yet, and keeps late output readable after it exits.

    def exit_text(self) -> str | None:
        """How the program ended, or None while it runs."""
        code = self.process.poll()
        if code is None:
            return None
        if code < 0:
            try:
                name = signal.Signals(-code).name
            except ValueError:
                name = f"signal {-code}"
            return f"program was killed by {name}"
        return f"program exited with code {code}"

    def failed(self) -> bool:
        """True if the program has ended with an error."""
        return self.process.poll() not in (None, 0)

    def pump(self, seconds: float) -> bool:
        """Wait up to `seconds` for output; return True if some arrived."""
        if not select.select([self.master], [], [], max(0.0, seconds))[0]:
            return False
        try:
            data = os.read(self.master, 65536)
        except OSError as error:
            if error.errno in (errno.EIO, errno.EAGAIN, errno.ENXIO, errno.ENOTTY):
                time.sleep(0.005)
                return False
            raise
        self.screen.feed(data)
        while self.screen.replies:
            self._write(self.screen.replies.pop(0), 1.0)
        return bool(data)

    def pump_for(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.pump(left)

    def settle(self, quiet: float, limit: float) -> bool:
        """Read until no output arrives for `quiet` seconds."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if not self.pump(quiet):
                return True
        return False

    def unread(self) -> int:
        """Bytes the program has not read yet, as far as the kernel tells.

        In canonical mode this is 0 until the line is complete.
        """
        try:
            raw = fcntl.ioctl(self.slave, termios.FIONREAD, struct.pack("i", 0))
        except OSError:  # macOS revokes the terminal when the program ends
            return 0
        return struct.unpack("i", raw)[0]

    def canonical(self) -> bool:
        """True if the kernel collects and edits whole lines."""
        try:
            return bool(termios.tcgetattr(self.slave)[3] & termios.ICANON)
        except termios.error:
            return False

    def _write(self, data: bytes, timeout: float) -> None:
        end = time.monotonic() + timeout
        while data:
            left = end - time.monotonic()
            if left <= 0:
                raise SessionError("program stopped reading its input")
            if select.select([], [self.master], [], left)[1]:
                try:
                    data = data[os.write(self.master, data) :]
                except BlockingIOError:
                    time.sleep(0.005)
                except OSError as error:
                    ended = self.exit_text() or f"terminal closed: {error}"
                    raise SessionError(ended + " while text was being typed") from error

    def send(self, data: bytes, gap: float, timeout: float) -> None:
        """Write one chunk, wait `gap`, then wait until it has been read.

        Without the last step a slow program would get two chunks in one read
        and the profile would not be what its name says.
        """
        self._write(data, timeout)
        self.pump_for(gap)
        end = time.monotonic() + timeout
        while self.unread():
            if ended := self.exit_text():
                raise SessionError(ended + " while text was being typed")
            if time.monotonic() > end:
                raise SessionError("program stopped reading its input")
            self.pump(0.005)

    def _members(self) -> list[int]:
        """Live processes in the session that this program leads."""
        leader = self.process.pid
        if os.path.isdir("/proc/self"):
            pids = [int(p) for p in os.listdir("/proc") if p.isdigit()]
        else:
            listing = subprocess.run(["ps", "-axo", "pid="], capture_output=True, text=True)
            pids = [int(p) for p in listing.stdout.split()]
        found = []
        for pid in pids:
            try:
                if os.getsid(pid) == leader:
                    found.append(pid)
            except OSError:
                pass
        return found

    def close(self) -> None:
        """End the program and every process still in its session."""
        if self.master < 0:
            return
        for sig, wait in ((signal.SIGTERM, 0.3), (signal.SIGKILL, 2.0)):
            members = self._members()
            for pid in members:
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
            end = time.monotonic() + wait
            while members and time.monotonic() < end:
                self.process.poll()
                members = self._members()
                try:
                    self.pump(0.01)  # a full output buffer would block its exit
                except (OSError, SessionError):
                    pass
        self.process.wait()
        os.close(self.master)
        os.close(self.slave)
        self.master = self.slave = -1
