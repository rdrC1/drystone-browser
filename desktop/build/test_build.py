#!/usr/bin/env python3
"""Tests of build.py that need no Chromium."""

import unittest
import unittest.mock

import build


class BuildTest(unittest.TestCase):
    def test_every_file_is_compiled_once_and_ours_first(self):
        rest = [f"obj/{number}.o" for number in range(1000)]
        parts = build.deal(rest, ["a.o", "b.o"], 16)
        dealt = [name for share in parts for part in share for name in part]
        self.assertEqual(sorted(dealt), sorted([*rest, "a.o", "b.o"]))
        self.assertIn("a.o", parts[0][0])
        self.assertIn("b.o", parts[1][0])
        sizes = [len(part) for share in parts for part in share]
        self.assertLessEqual(max(sizes) - min(sizes), 2)

    def test_gives_way_only_to_a_real_build_of_the_phone_app(self):
        def waits(jobs):
            def answer(*command, **_):
                if command[2].endswith("/jobs"):
                    return build.json.dumps({"jobs": [{"status": "queued"}] * jobs})
                return '{"workflow_runs": [{"id": 1}]}'
            with (unittest.mock.patch.object(build, "output", answer),
                  unittest.mock.patch.dict(build.os.environ, GITHUB_REPOSITORY="a/b")):
                return build.phone_app_waits()
        self.assertTrue(waits(17))
        self.assertFalse(waits(1))


if __name__ == "__main__":
    unittest.main()
