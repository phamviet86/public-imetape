import json
import unicodedata
import unittest

from imetape.cases import fits, load_corpus
from imetape.editor import simulate
from imetape.model import METHODS, ModelError, correction, type_text, word_keys
from imetape.profiles import PROFILES, chunks

# Written by hand: word, Telex keys, VNI keys.
KEYS = [
    ("má", "mas", "ma1"),
    ("mà", "maf", "ma2"),
    ("mả", "mar", "ma3"),
    ("mã", "max", "ma4"),
    ("mạ", "maj", "ma5"),
    ("câu", "caau", "ca6u"),
    ("trăng", "trawng", "tra8ng"),
    ("đi", "ddi", "d9i"),
    ("êm", "eem", "e6m"),
    ("tôi", "tooi", "to6i"),
    ("mơ", "mow", "mo7"),
    ("mưa", "muwa", "mu7a"),
    ("chào", "chaof", "chao2"),
    ("tiếng", "tieengs", "tie6ng1"),
    ("Việt", "Vieetj", "Vie6t5"),
    ("nước", "nuowcs", "nuo7c1"),
    ("được", "dduowcj", "d9uo7c5"),
    ("Nguyễn", "Nguyeenx", "Nguye6n4"),
    ("khuỷu", "khuyur", "khuyu3"),
    ("gì", "gif", "gi2"),
    ("già", "giaf", "gia2"),
    ("quả", "quar", "qua3"),
    ("ĐẠI", "DDAIJ", "D9AI5"),
]

# Written by hand: word, Telex, and (backspaces, text) for each key press.
BURSTS = [
    ("chào", [(0, "c"), (0, "h"), (0, "a"), (0, "o"), (2, "ào")]),
    ("nước", [(0, "n"), (0, "u"), (0, "o"), (2, "ươ"), (0, "c"), (2, "ớc")]),
    ("tiếng", [(0, "t"), (0, "i"), (0, "e"), (1, "ê"), (0, "n"), (0, "g"), (3, "ếng")]),
    ("đi", [(0, "d"), (1, "đ"), (0, "i")]),
    ("hoà", [(0, "h"), (0, "o"), (0, "a"), (1, "à")]),
    ("hòa", [(0, "h"), (0, "o"), (0, "a"), (2, "òa")]),
]


class ModelTest(unittest.TestCase):
    def test_keys_match_the_hand_written_table(self):
        for word, telex, vni in KEYS:
            self.assertEqual(word_keys(word, "telex"), telex)
            self.assertEqual(word_keys(word, "vni"), vni)

    def test_bursts_match_the_hand_written_table(self):
        for word, expected in BURSTS:
            steps = type_text(word, "telex")
            self.assertEqual([(s.backspaces, s.insert) for s in steps], expected, word)

    def test_a_letter_can_move_the_tone(self):
        steps = type_text("hoàng", "telex", tone_key="vowel")
        self.assertEqual([s.after for s in steps], ["h", "ho", "hoa", "hòa", "hoàn", "hoàng"])
        self.assertEqual((steps[4].backspaces, steps[4].insert), (2, "oàn"))

    def test_correction_keeps_the_common_prefix(self):
        self.assertEqual(correction("chao", "chào"), (2, "ào"))
        self.assertEqual(correction("ma", "mai"), (0, "i"))

    def test_words_outside_the_model_are_rejected(self):
        for text in ("thuở", "xoonǵ", "ñ", "日本", unicodedata.normalize("NFD", "chào")):
            with self.assertRaises(ModelError):
                type_text(text, "telex")


class ProfileTest(unittest.TestCase):
    EVENTS = ["c", "h", "a", "o", "\x7f\x7fào"]

    def test_bytes_of_each_profile(self):
        plain = [b"c", b"h", b"a", b"o"]
        expected = {
            "split": [b"\x7f", b"\x7f", b"\xc3\xa0", b"o"],
            "fused": [b"\x7f\x7f\xc3\xa0o"],
            "midchar": [b"\x7f\x7f\xc3", b"\xa0o"],
            "marker": [b"\xe2\x80\xaf\x7f\x7f\x7f\xc3\xa0o"],
            "marker-split": [b"\xe2\x80\xaf", b"\x7f", b"\x7f", b"\x7f", b"\xc3\xa0", b"o"],
        }
        for profile, tail in expected.items():
            self.assertEqual(chunks(self.EVENTS, profile), plain + tail, profile)

    def test_random_is_repeatable(self):
        self.assertEqual(chunks(self.EVENTS, "random", 7), chunks(self.EVENTS, "random", 7))
        self.assertEqual(b"".join(chunks(self.EVENTS, "random", 7)), "".join(self.EVENTS).encode())

    def test_all_profiles_are_labelled(self):
        self.assertEqual({p.origin for p in PROFILES.values()}, {"synthetic"})


class CorpusTest(unittest.TestCase):
    cases = load_corpus()

    def test_every_case_gives_an_accepted_text_in_every_profile(self):
        for case in self.cases:
            for profile in PROFILES:
                if fits(case, profile):
                    for method in METHODS:
                        for backspace in "\x7f\x08":
                            case.reads(method, profile, backspace, 3)  # checks itself

    def test_ids_are_unique(self):
        self.assertEqual(len({c.id for c in self.cases}), len(self.cases))

    def test_vietnamese_covers_every_tone_and_letter(self):
        text = "".join(c.typed for c in self.cases)
        self.assertEqual(text, unicodedata.normalize("NFC", text))
        marks = set(unicodedata.normalize("NFD", text))
        self.assertLessEqual(set("\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b"), marks)
        self.assertLessEqual(set("ăâđêôơưĐ"), set(text))

    def test_choices_match_their_names(self):
        for case in self.cases:
            if "code-point" in case.accept:
                self.assertEqual(case.accept["code-point"], case.text[:-1], case.id)
                self.assertTrue(case.text.startswith(case.accept["grapheme"]), case.id)
                self.assertNotEqual(case.accept["grapheme"], case.accept["code-point"], case.id)

    def test_combining_text_really_is_decomposed(self):
        self.assertIn("\u0301", next(c for c in self.cases if c.id == "mark-latin").text)
        self.assertIn("\u1112", next(c for c in self.cases if c.id == "ko-jamo").text)


class SimulateTest(unittest.TestCase):
    READS = [b"c", b"h", b"a", b"o", b"\x7f\x7f\xc3\xa0o"]

    def test_known_bugs(self):
        expected = {
            "": "chào",
            "stale-snapshot": "chaoào",
            "mixed-read-dropped": "chao",
            "text-after-backspace-dropped": "ch",
            "backspaces-applied-last": "chao",
            "non-ascii-dropped": "cho",
        }
        for bug, text in expected.items():
            self.assertEqual(simulate(self.READS, bug), text, bug)


if __name__ == "__main__":
    unittest.main()
