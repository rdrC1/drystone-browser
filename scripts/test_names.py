#!/usr/bin/env python3
"""Checks how patches/0007 puts the name Drystone into Hungarian texts."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATCH = ROOT / "patches/0007-say-drystone-in-every-language.patch"
# An ending without a hyphen, one that does not fit the name, or the wrong article.
WRONG = re.compile(
    r"Drystone(?:[a-záéíóöőúüű]"
    r"|-(?:ot|et|öt|mal|vel|má|vé|ben|be|ből|nek|hez|ről|re|től|nél)\b)"
    r"|\b[Aa]z\s+Drystone")


def patched_code():
    """The patterns and functions that the patch adds to grit."""
    added = []
    for line in PATCH.read_text(encoding="utf-8").splitlines():
        if line.startswith("+_BROWSER_NAME_PATTERN"):
            added.append(line[1:])
        elif added and line.startswith("+# Messages that credit"):
            break
        elif added:
            added.append(line[1:])
    names = {"re": re}
    exec("\n".join(added), names)
    return names


class HungarianNames(unittest.TestCase):
    def setUp(self):
        self.code = patched_code()

    def translate(self, text):
        text = self.code["_BROWSER_NAME_PATTERN"].sub("Drystone", text)
        return self.code["_FixHungarian"](text)

    def test_endings_of_chromium_and_chrome(self):
        for source, expected in [
            ("Chromiumot", "Drystone-t"),
            ("Chrome-ot", "Drystone-t"),
            ("Chromiumban", "Drystone-ban"),
            ("Chrome-ban", "Drystone-ban"),
            ("Chromiumba", "Drystone-ba"),
            ("Chromiumból", "Drystone-ból"),
            ("Chromiumnak", "Drystone-nak"),
            ("Chromiumhoz", "Drystone-hoz"),
            ("Chromiumon", "Drystone-on"),
            ("Chromiummal", "Drystone-nal"),
            ("Chrome-mal", "Drystone-nal"),
            ("Google Chrome‑ot", "Drystone-t"),
            ("Chromium-beállítások", "Drystone-beállítások"),
            ("Chrome-bejelentkezés", "Drystone-bejelentkezés"),
            ("az Chromium", "a Drystone"),
            ("Az Chrome", "A Drystone"),
            ("a Chromium böngésző", "a Drystone böngésző"),
        ]:
            with self.subTest(source):
                self.assertEqual(self.translate(source), expected)
                self.assertNotRegex(self.translate(source), WRONG)

    def test_other_products_stay(self):
        for text in ["Chromebookot", "Chromecastra", "chrome://flags", "ChromeOS-ben"]:
            with self.subTest(text):
                self.assertEqual(self.translate(text), text)

    def test_only_hungarian(self):
        self.assertIn("if lang == 'hu':\n+      msg = _FixHungarian(msg)",
                      PATCH.read_text(encoding="utf-8"))

    def test_our_own_texts(self):
        files = list(ROOT.glob("*/res/values-hu/*.xml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertNotRegex(path.read_text(encoding="utf-8"), WRONG)


if __name__ == "__main__":
    unittest.main()
