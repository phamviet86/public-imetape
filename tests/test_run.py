"""End-to-end tests against real processes in real pseudo-terminals."""

import json
import os
import pty
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = [sys.executable, str(ROOT / "examples/reference/line_input.py")]
ENV = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
BASE = ["--gap", "0.005", "--idle", "0.1"]
READ = ["--expect-regex", "RESULT=(.*)", "--decode", "json"]


sys.path.insert(0, str(ROOT / "src"))
from imetape.profiles import PROFILES  # noqa: E402


def broken(bug):
    return [sys.executable, str(ROOT / "tests/apps/broken.py"), bug]


def imetape(*args, env=ENV):
    return subprocess.run([sys.executable, "-m", "imetape", *args],
                          capture_output=True, text=True, env=env, timeout=600)


def run(options, command, read=READ, env=ENV, retries=10):
    """Run imetape and return its exit code and JSON report.

    A busy machine can pause inside a character; imetape then refuses to judge.
    Only such runs are repeated, because they say nothing about the program.
    """
    for _ in range(retries + 1):
        done = imetape("run", *BASE, *read, "--json", "-", *options, "--", *command, env=env)
        try:
            report = json.loads(done.stdout)
        except ValueError:
            raise AssertionError(done.stdout + done.stderr) from None
        if not any("this machine paused" in (r["reason"] or "") for r in report["results"]):
            break
    return done.returncode, report


def alive(pid):
    try:
        os.kill(pid, 0)
        state = Path(f"/proc/{pid}/stat")
        return not state.exists() or state.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (ProcessLookupError, FileNotFoundError):
        return False


class CorrectProgramTest(unittest.TestCase):
    def test_python_reference_passes_the_whole_corpus(self):
        profiles = [x for p in ("fused", "midchar", "with-enter", "marker") for x in ("--profile", p)]
        code, report = run(["--reuse", *profiles], REFERENCE)
        self.assertEqual([r for r in report["results"] if r["status"] != "ok"], [])
        self.assertEqual(code, 0)
        self.assertGreater(len(report["results"]), 400)
        self.assertEqual(run(["--reuse", "--quick"], REFERENCE)[0], 0)

    def test_vni(self):
        options = ["--reuse", "--method", "vni", "--family", "vietnamese", "--profile", "fused"]
        self.assertEqual(run(options, REFERENCE)[0], 0)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_javascript_reference_passes(self):
        code, _ = run(["--reuse", "--quick"], ["node", str(ROOT / "examples/reference/line-input.mjs")])
        self.assertEqual(code, 0)

    def test_restart_for_each_case(self):
        code, _ = run(["--case", "vi-word-chao", "--case", "emoji-zwj"], REFERENCE)
        self.assertEqual(code, 0)

    def test_other_backspace_byte(self):
        code, report = run(["--reuse", "--case", "vi-word-chao", "--backspace", "0x08",
                            "--profile", "fused"], REFERENCE)
        self.assertEqual(code, 0)
        self.assertIn("0808", report["results"][1]["writes_hex"][-2])

    def test_reading_from_the_screen(self):
        read = ["--screen-regex", "^> (.*)$", "--submit", "none"]
        code, report = run(["--case", "vi-word-chao", "--case", "zh-hello", "--case", "mark-latin"],
                           REFERENCE, read)
        self.assertEqual((code, report["results"][1]["actual"]), (0, "chào"))

    def test_kernel_line_editing(self):
        # sh "read" uses the line discipline of the terminal, with IUTF8 set.
        script = "printf 'ready> '; while read -r x; do echo \"RESULT=$x\"; done"
        code, _ = run(["--reuse", "--case", "vi-word-chao", "--case", "zh-bs", "--ready", "ready>"],
                      ["sh", "-c", script], ["--expect-regex", "RESULT=(.*)"])
        self.assertEqual(code, 0)

    def test_program_without_a_prompt(self):
        code, _ = run(["--ready", "", "--case", "zh-hello", "--profile", "fused"],
                      ["sh", "-c", "read -r x; echo \"RESULT=$x\""], ["--expect-regex", "RESULT=(.*)"])
        self.assertEqual(code, 0)

    def test_another_normalization_form_is_not_corruption(self):
        code, report = run(["--case", "vi-word-chao", "--profile", "split"], broken("decomposes"))
        self.assertEqual(code, 0)
        self.assertIn("normalization", report["results"][-1]["reason"])

    def test_paste_heuristic_is_reported_as_a_choice(self):
        for bug in ("paste-aware", "enter-as-text"):
            code, report = run(["--reuse", "--case", "ko-word", "--case", "ko-mid-line", "--profile",
                                "with-enter"], broken(bug))
            self.assertEqual((code, report["choices"]), (0, {"enter-not-submitted": 2}), bug)


class BrokenProgramTest(unittest.TestCase):
    def check(self, bug, case, profile, actual):
        code, report = run(["--reuse", "--case", case, "--profile", profile], broken(bug))
        result = report["results"][-1]
        self.assertEqual((code, result["status"]), (1, "corrupted"), result)
        self.assertEqual(result["actual"], actual)
        self.assertIn(bug, result["looks_like"])

    def test_stale_snapshot(self):
        self.check("stale-snapshot", "vi-word-chao", "fused", "chaoào")

    def test_multibyte_split(self):
        self.check("multibyte-split", "zh-hello", "midchar", "\ufffd\ufffd\ufffd好")

    def test_backspace_ignored(self):
        self.check("backspace-ignored", "vi-word-chao", "split", "chaoào")

    def test_backspaces_applied_last(self):
        self.check("backspaces-applied-last", "vi-word-chao", "fused", "chao")

    def test_marker_not_inserted(self):
        self.check("marker-not-inserted", "vi-word-chao", "marker", "cào")

    def test_first_character_only(self):
        self.check("first-character-only", "zh-hello", "fused", "你")

    def test_text_with_enter_lost(self):
        self.check("text-with-enter-lost", "ko-syllables", "with-enter", "안녕하세")

    def test_half_an_emoji(self):
        self.check("utf16-unit-deleted", "emoji-one-bs", "fused", "hi\ufffd")


class NoFalseAccusationTest(unittest.TestCase):
    """Each of these once ended in a wrong verdict."""

    TEXT = ["--expect-regex", "^TEXT=(.*)$"]

    def one(self, bug, *options, read=READ, case="zh-hello", profile="fused"):
        code, report = run(["--case", case, "--profile", profile, *options], broken(bug), read)
        return code, report["results"][-1]

    def test_slow_answer_after_enter_in_the_same_read(self):
        code, result = self.one("slow-answer", profile="with-enter")
        self.assertEqual((code, result["actual"], len(result["writes_hex"])), (0, "你好", 1))

    def test_answer_later_than_the_timeout_is_not_corruption(self):
        code, result = self.one("slow-answer", "--timeout", "1", profile="with-enter")
        self.assertNotEqual(result["status"], "corrupted", result)

    def test_line_printed_in_two_parts(self):
        code, result = self.one("two-parts", read=self.TEXT)
        self.assertEqual((code, result["actual"]), (0, "你好"))

    def test_late_redraw(self):
        code, result = self.one("late-redraw", case="vi-tone-huyen",
                                read=["--screen-regex", "^> (.*)$", "--submit", "none"])
        self.assertEqual((code, result["actual"]), (0, "mà"))

    def test_no_long_pause_inside_a_character(self):
        code, result = self.one("impatient", "--gap", "0.1", profile="midchar", case="euro-cafe")
        self.assertNotEqual(result["status"], "corrupted", result)

    def test_different_answers(self):
        code, result = self.one("two-answers")
        self.assertEqual((code, result["status"]), (2, "untested"))
        self.assertIn("several different answers", result["reason"])

    def test_program_that_dies_after_its_answer(self):
        for bug, reason in (("answers-then-dies", "SIGKILL"), ("answers-then-fails", "code 3")):
            code, result = self.one(bug)
            self.assertEqual((code, result["status"], result["actual"]), (2, "untested", None))
            self.assertIn(reason, result["reason"])
            self.assertIn("\\u4f60", result["evidence"])

    def test_invalid_utf8_is_not_judged(self):
        code, result = self.one("invalid-utf8", read=self.TEXT)
        self.assertEqual((code, result["status"]), (2, "untested"))
        self.assertEqual(result["evidence"], "bytes e4 bd a0 e5 a5")

    def test_invalid_utf8_in_a_result_file(self):
        code, result = self.one("invalid-utf8-file", read=["--result-file", "auto"])
        self.assertEqual((code, result["evidence"]), (2, "bytes e4 bd a0 e5 a5"))

    def test_a_real_replacement_character_is_judged(self):
        code, result = self.one("multibyte-split", profile="midchar")
        self.assertEqual((code, result["actual"]), (1, "\ufffd\ufffd\ufffd好"))

    def test_more_than_one_enter_in_the_text_is_corruption(self):
        code, result = self.one("adds-line-breaks", profile="with-enter")
        self.assertEqual((code, result["status"]), (1, "corrupted"))

    def test_reports_show_what_was_sent(self):
        _, result = self.one("two-parts", profile="paste", read=self.TEXT)
        self.assertEqual(bytes.fromhex(result["writes_hex"][0]).decode(), "你好")

    def test_random_bytes_do_not_depend_on_the_selection(self):
        writes = []
        for extra in ([], ["--case", "zh-hello"]):
            _, report = run(["--reuse", "--case", "euro-bs", "--profile", "random", *extra], REFERENCE)
            writes.append(next(r["writes_hex"] for r in report["results"] if r["id"] == "euro-bs"))
        self.assertEqual(*writes)

    def test_canonical_mode_is_reported(self):
        command = ["sh", "-c", "printf '> '; while read -r x; do echo \"RESULT=$x\"; done"]
        _, report = run(["--reuse", "--case", "zh-hello", "--profile", "fused"], command,
                        ["--expect-regex", "RESULT=(.*)"])
        self.assertIn("canonical", report["notes"][0])
        _, report = run(["--reuse", "--case", "zh-hello", "--profile", "fused"], REFERENCE)
        self.assertEqual(report["notes"], [])

    def test_custom_submit(self):
        code, _ = run(["--case", "zh-hello", "--submit", ":go\\r"], ["sh", "-c",
                      "printf '> '; read -r x; echo \"RESULT=${x%:go}\""],
                      ["--expect-regex", "RESULT=(.*)"])
        self.assertEqual(code, 0)


class CouldNotTestTest(unittest.TestCase):
    def check(self, bug, reason, options=(), rows=None):
        code, report = run(["--case", "vi-word-chao", "--profile", "fused", "--timeout", "0.6",
                            "--ready-timeout", "0.6", *options], broken(bug))
        last = report["results"][-1]
        self.assertEqual((code, last["status"]), (2, "untested"), last)
        self.assertRegex(last["reason"], reason)
        self.assertIsNone(last["actual"] if bug != "bad-ascii" else None)
        if rows:
            self.assertEqual(len(report["results"]), rows)

    def test_hang(self):
        self.check("hang", "stopped reading|no answer", rows=2)

    def test_crash(self):
        self.check("crash", "SIGKILL", rows=2)

    def test_never_ready(self):
        self.check("never-ready", "not ready", rows=1)

    def test_ready_pattern_never_matches(self):
        self.check("silent", "--ready", ["--ready", "nothing like this"], rows=1)

    def test_exits_early(self):
        self.check("exits-early", "exited with code 3 before it was ready.*bye", rows=1)

    def test_no_result(self):
        self.check("silent", "no answer found", rows=1)

    def test_control_failure_ends_the_run(self):
        self.check("bad-ascii", "plain ASCII came back as 'HELLO WORLD'", rows=1)

    def test_missing_command(self):
        code, report = run([], ["/no/such/program"])
        self.assertEqual(code, 2)
        self.assertIn("cannot start", report["results"][0]["reason"])


class ProcessTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pids = Path(folder.name) / "pids"
        self.env = dict(ENV, PIDS=str(self.pids))

    def check_gone(self, count):
        pids = [int(p) for p in self.pids.read_text().split()]
        self.assertGreaterEqual(len(pids), count)
        end = time.monotonic() + 3
        while any(map(alive, pids)) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual([p for p in pids if alive(p)], [])

    def test_nothing_is_left_after_a_run(self):
        code, _ = run(["--case", "zh-hello", "--profile", "fused"], broken("stubborn"), env=self.env)
        self.assertEqual(code, 0)
        self.check_gone(4)

    def test_nothing_is_left_after_a_kill(self):
        process = subprocess.Popen(
            [sys.executable, "-m", "imetape", "run", *READ, "--", *broken("stubborn")],
            env=self.env, stdout=subprocess.DEVNULL)
        end = time.monotonic() + 10
        while not self.pids.exists() and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.3)
        process.send_signal(signal.SIGTERM)
        self.assertEqual(process.wait(10), 143)
        self.check_gone(2)


class ReportTest(unittest.TestCase):
    def test_junit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "junit.xml"
            done = imetape("run", *BASE, *READ, "--reuse", "--case", "vi-word-chao", "--case",
                           "emoji-one-bs", "--profile", "fused", "--profile", "split", "--junit",
                           str(path), "--", *broken("stale-snapshot"))
            self.assertEqual(done.returncode, 1, done.stderr)
            root = ET.parse(path).getroot()
        self.assertEqual(root.tag, "testsuites")
        self.assertEqual((root.get("tests"), root.get("failures"), root.get("errors")), ("5", "1", "0"))
        self.assertEqual(len(root.findall("./testsuite/testcase")), 5)
        failure = root.find(".//failure")
        self.assertIn("chaoào", failure.get("message"))
        self.assertIn("<BS><BS>ào", failure.text)

    def test_junit_error_for_untested(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "junit.xml"
            imetape("run", *READ, "--junit", str(path), "--", *broken("exits-early"))
            self.assertEqual(ET.parse(path).getroot().get("errors"), "1")

    def test_text_report(self):
        done = imetape("run", *BASE, *READ, "--reuse", "--case", "vi-word-chao", "--profile",
                       "fused", "--", *broken("stale-snapshot"))
        self.assertIn('expected "chào" got "chaoào"  looks like: stale-snapshot', done.stdout)
        self.assertIn("some text was corrupted (exit 1)", done.stdout)


class CommandLineTest(unittest.TestCase):
    def test_usage_errors_exit_2(self):
        for args in (["run", *READ], ["run", "--", "true"], ["run", *READ, "--case", "x", "--", "true"],
                     ["run", "--expect-regex", "no group", "--", "true"],
                     ["run", *READ, "--submit", "none", "--", "true"],
                     ["run", *READ, "--ready", "(", "--", "true"],
                     ["run", *READ, "--size", "65536x2", "--", "true"], ["bytes", ""], ["bytes", "a\nb"],
                     ["bytes", "日本", "--method", "telex"], ["bytes", "a", "--profile", "marker"]):
            self.assertEqual(imetape(*args).returncode, 2, args)

    def test_bytes_and_tape_round_trip(self):
        shown = imetape("bytes", "chào", "--method", "telex", "--profile", "marker").stdout
        self.assertIn("[<U+202F><BS><BS><BS>ào]", shown)
        with tempfile.TemporaryDirectory() as folder:
            tapes = []
            for profile in PROFILES:
                path = Path(folder) / profile
                path.write_text(imetape("bytes", "chào", "--method", "vni", "--profile", profile,
                                        "--json").stdout)
                tapes += ["--tape", str(path)]
            code, report = run([*tapes, "--case", "zh-hello", "--profile", "fused"], REFERENCE)
            self.assertEqual(code, 0)
            self.assertEqual(sum(r["family"] == "tape" for r in report["results"]), len(PROFILES))

    def test_bad_tapes_are_refused(self):
        good = {"format": "imetape-tape-1", "origin": "synthetic", "text": "a", "reads_hex": ["61"]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tape.json"
            for change in ({"text": None}, {"reads_hex": []}, {"reads_hex": [""]}, {"text": "b"},
                           {"reads_hex": ["610d"]}, {"reads_hex": ["61", "1b5b3171"]},
                           {"reads_hex": ["61", "ff"]}, {"reads_hex": [1]}, {"submit_hex": "0d"}):
                path.write_text(json.dumps({**good, **change}))
                done = imetape("run", *READ, "--tape", str(path), "--", "true")
                self.assertEqual((done.returncode, done.stdout), (2, ""), change)
                self.assertNotIn("Traceback", done.stderr)

    def test_literal_input_is_labelled(self):
        shown = imetape("bytes", "aa", "--method", "telex").stdout
        self.assertIn("literal input, not converted by telex", shown)

    def record(self, typed):
        """Run `imetape record` in a pty and type into it."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tape.json"
            master, slave = pty.openpty()
            process = subprocess.Popen(
                [sys.executable, "-m", "imetape", "record", "chào", "--tool", "test", "-o", str(path)],
                stdin=slave, stdout=slave, stderr=slave, env=ENV)
            shown = b""
            while b"press Enter" not in shown:
                shown += os.read(master, 4096)
            time.sleep(0.2)
            for part in typed:
                os.write(master, part)
                time.sleep(0.05)
            code = process.wait(10)
            os.close(slave)
            os.close(master)
            return code, json.loads(path.read_text()) if path.exists() else None

    def test_record_saves_the_sample(self):
        code, tape = self.record([b"c", b"h", b"a", b"o", b"\x7f\x7f\xc3\xa0o", b"\r"])
        self.assertEqual((code, tape["origin"], tape["reads_hex"][-1]), (0, "captured", "7f7fc3a06f"))

    def test_record_stops_at_the_first_enter(self):
        code, tape = self.record(["chào\rprivate".encode()])
        self.assertEqual((code, tape["reads_hex"]), (0, ["chào".encode().hex()]))

    def test_record_refuses_control_sequences(self):
        self.assertEqual(self.record(["chào".encode(), b"\x1b]52;c;c2VjcmV0\x07", b"\r"]), (2, None))

    def test_record_refuses_other_text(self):
        self.assertEqual(self.record([b"secret", b"\r"]), (2, None))

    def test_explain_contains_the_tested_code(self):
        guide = imetape("explain").stdout
        for name in ("line_input.py", "line-input.mjs"):
            source = (ROOT / "examples/reference" / name).read_text()
            body = re.search(r"(?s)^(export )?class LineInput.*?(?=\n\n\ndef main|\n\nif \(import)", source, re.M)
            self.assertIn(body[0], guide)
        self.assertEqual(guide, (ROOT / "docs/fix-guide.md").read_text())


if __name__ == "__main__":
    unittest.main()
