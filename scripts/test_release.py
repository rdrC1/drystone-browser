#!/usr/bin/env python3
"""Tests for scripts/release.py. Run it directly."""

import unittest

import release


class ReleaseTest(unittest.TestCase):
    def test_version_codes_always_rise(self):
        steps = [("159.0.8154.112", 0), ("159.0.8154.112", 1), ("160.0.8195.35", 0),
                 ("160.0.8195.60", 0), ("160.0.8195.60", 99), ("160.0.8195.61", 0)]
        codes = [release.version_code(*step) for step in steps]
        self.assertEqual(codes, sorted(set(codes)))
        self.assertEqual(codes[3], 819506000)

    def test_impossible_version_codes(self):
        for version, revision in [("160.0.8195.1000", 0), ("160.0.8195.60", 100),
                                  ("160.0.8195", 0), ("160.0.99999.1", 0), ("1.0.1.1\n", 0)]:
            with self.assertRaises(ValueError):
                release.version_code(version, revision)

    def test_tags(self):
        self.assertEqual(release.parse_tag("160.0.8195.60"), ("160.0.8195.60", 0))
        self.assertEqual(release.parse_tag("160.0.8195.60-12"), ("160.0.8195.60", 12))
        for tag in ["test", "160.0.8195.60-0", "160.0.8195.60-", "v160.0.8195.60"]:
            self.assertIsNone(release.parse_tag(tag))

    def test_next_release(self):
        old, new = "159.0.8154.112", "160.0.8195.60"
        self.assertEqual(release.next_release(new, [], False), (new, 0))
        self.assertEqual(release.next_release(new, ["test", old], False), (new, 0))
        self.assertIsNone(release.next_release(new, [old, new], False))
        self.assertEqual(release.next_release(new, [old, new], True), (new, 1))
        self.assertEqual(release.next_release(new, [new + "-9", new], True), (new, 10))

    def test_never_goes_back(self):
        old, new = "159.0.8154.112", "160.0.8195.60"
        self.assertIsNone(release.next_release(old, [new], False))
        self.assertEqual(release.next_release(old, [new], True), (new, 1))


if __name__ == "__main__":
    unittest.main()
