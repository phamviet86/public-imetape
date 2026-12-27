import unittest

from imetape.screen import Screen


def show(*data, size=(10, 4)):
    screen = Screen(*size)
    for part in data:
        screen.feed(part if isinstance(part, bytes) else part.encode())
    return screen


class ScreenTest(unittest.TestCase):
    def test_text(self):
        table = [
            ("ab\r\ncd", "ab\ncd"),
            ("abc\r\x1b[Kx", "x"),
            ("abc\b\bX", "aXc"),
            ("\x1b[1;31mred\x1b[0m", "red"),
            ("\x1b]0;title\x07ok\x1b]8;;x\x1b\\!", "ok!"),
            ("0123456789ab", "0123456789\nab"),
            ("one\x1b[2;3Htwo", "one\n  two"),
            ("abcdef\r\x1b[2C\x1b[2P", "abef"),
            ("abcd\r\x1b[2@", "  abcd"),
            ("abcd\r\x1b[2X", "  cd"),
            ("1\r\n2\r\n3\r\n4\r\n5", "2\n3\n4\n5"),
            ("a\x1b[3b", "aaaa"),
            ("main\x1b[?1049halt\x1b[?1049l", "main"),
            ("1\r\n2\r\n3\x1b[2;1H\x1b[M", "1\n3"),
            ("1\r\n2\x1b[1;1H\x1b[L0", "0\n1\n2"),
            ("e\u0301x", "e\u0301x"),
        ]
        for data, expected in table:
            self.assertEqual(show(data).text(), expected, repr(data))

    def test_wide_characters_take_two_cells(self):
        self.assertEqual(show("你好x").x, 5)
        self.assertEqual(show("\u1112\u1161\u11ab").x, 2)

    def test_sequences_and_characters_cut_across_reads(self):
        self.assertEqual(show(b"a\x1b[", b"2", b"Cb\xc3", b"\xa0").text(), "a  bà")

    def test_answers_cursor_position(self):
        self.assertEqual(show("ab\x1b[6n").replies, [b"\x1b[1;3R"])

    def test_tracks_bracketed_paste(self):
        self.assertTrue(show("\x1b[?2004h").bracketed_paste)
        self.assertFalse(show("\x1b[?2004h", "\x1b[?2004l").bracketed_paste)


if __name__ == "__main__":
    unittest.main()
