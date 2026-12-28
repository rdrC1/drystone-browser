#!/usr/bin/env python3
"""Tests for scripts/release.py. Run it directly."""

import datetime
import json
import pathlib
import re
import tempfile
import unittest
import unittest.mock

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

    def test_newest_stable(self):
        def newest(*served):
            answer = {"releases": [{"version": version, "serving": {}} | (
                                       {} if share is None else {"fraction": share})
                                   for version, share in served]}
            with unittest.mock.patch.object(release.check_release, "fetch",
                                            return_value=json.dumps(answer)):
                return release.check_release.newest_stable()

        # As on 2026-12-25 and, with two versions being replaced, on 2026-12-15.
        early, old = ("160.0.8195.60", 0.0025), ("159.0.8154.107", 0)
        self.assertEqual(newest(early, ("159.0.8154.112", 0.995), old), "159.0.8154.112")
        self.assertEqual(newest(("159.0.8154.58", 0.4975), ("159.0.8154.107", 0.24875)),
                         "159.0.8154.107")
        self.assertEqual(newest(("99.0.1.1", 0.5), ("100.0.1.1", 0.5)), "100.0.1.1")
        # Lacks fixes that 159.0.8154.112 has, however many phones get it.
        last = ("159.0.8154.112", 0.5)
        for version in "160.0.8195.60", "160.0.8195.77":
            self.assertEqual(newest((version, 0.5), last), last[0])
            with self.assertRaises(ValueError):
                newest((version, 1))
        for version in "160.0.8195.78", "160.0.8200.1", "161.0.8230.5":
            self.assertEqual(newest((version, 0.5), last), version)
        withdrawn = {"version": "161.0.1.1", "fraction": 1, "serving": {"endTime": "2026-12-25"}}
        nothing = {"version": "161.0.1.1", "fraction": None, "serving": {}}
        for answer in {"releases": [withdrawn]}, {"releases": [nothing]}, {}, [], None:
            with (unittest.mock.patch.object(release.check_release, "fetch",
                                             return_value=json.dumps(answer)),
                  self.assertRaises(ValueError)):
                release.check_release.newest_stable()
        for served in [[], [early, old], [("160.0.8195.60", None)]]:
            with self.assertRaises(ValueError):
                newest(*served)

    def test_attempts(self):
        now = datetime.datetime(2026, 12, 25, 12, tzinfo=datetime.timezone.utc)

        def allowed(*hours, commit="abc", author="github-actions[bot]"):
            issues = [{"title": "Release 1.0.1.1 failed", "body": f"Commit {commit}",
                       "user": {"login": author},
                       "created_at": (now - datetime.timedelta(hours=h)).isoformat()}
                      for h in hours]
            with unittest.mock.patch.object(release, "run", return_value=json.dumps(issues)):
                return release.attempt_allowed("1.0.1.1", "abc", now)

        self.assertTrue(allowed())
        self.assertTrue(allowed(1))
        self.assertFalse(allowed(5, 1))
        self.assertTrue(allowed(30, 26, 21))
        self.assertFalse(allowed(30, 26, 2))
        self.assertTrue(allowed(5, 1, commit="def"))
        self.assertTrue(allowed(5, 1, author="stranger"))

    def test_every_part_of_the_app_starts_a_release(self):
        script = (release.REPO / "scripts/prepare.sh").read_text()
        copied = re.findall(r'"\$repo"/(\w+)/\{([^}]+)\}', script)
        self.assertGreaterEqual(len(copied), 3)
        for folder, names in copied:
            for name in names.split(","):
                self.assertIn(f"{folder}/{name}", release.SOURCES)

    def test_deleted_releases_stay_used(self):
        with tempfile.NamedTemporaryFile("w") as history:
            history.write("160.0.8195.60\n")
            history.flush()
            result = {}
            with (unittest.mock.patch.object(release, "HISTORY", pathlib.Path(history.name)),
                  unittest.mock.patch.object(release, "run", return_value="[]"),
                  unittest.mock.patch.object(release.check_release, "newest_stable",
                                             return_value="160.0.8195.60"),
                  unittest.mock.patch.object(release, "output",
                                             side_effect=lambda **values: result.update(values))):
                # The tag is gone, so Git cannot compare it: that counts as a change.
                release.plan()
            self.assertEqual((result["tag"], result["code"]), ("160.0.8195.60-1", 819506001))

    def test_continues_only_from_a_sound_build(self):
        folder, app = "last-build-arm64-1-1-finish " + "a" * 64, "b" * 64
        good = {"conclusion": "success", "head_branch": "main",
                "display_title": f"Compare 1.0.1.0 (100000), app {app}"}

        def last_build(line, runs=(), **issues):
            def run(*command):
                if any("compare.yml" in part for part in command):
                    if runs is None:
                        raise release.subprocess.CalledProcessError(1, command)
                    return json.dumps({"workflow_runs": list(runs)})
                label = next(part[7:] for part in command if part.startswith("labels="))
                return json.dumps([{"title": title} for title in issues.get(label[:5], [])])
            with tempfile.TemporaryDirectory() as directory:
                path = pathlib.Path(directory, "last-build.txt")
                if line is not None:
                    path.write_text(line)
                with (unittest.mock.patch.object(release, "LAST_BUILD", path),
                      unittest.mock.patch.object(release, "run", run)):
                    return release.last_build("1.0.1.1")

        self.assertEqual(last_build(folder + "\n"), folder)
        self.assertEqual(last_build(None), "")
        self.assertEqual(last_build(" \n"), "")
        self.assertEqual(last_build(folder, build=["Release 1 differs"]), "")
        self.assertEqual(last_build(folder, relea=["Release 1.0.1.1 failed"]), "")
        self.assertEqual(last_build(folder, relea=["Release 1.0.1.2 failed"]), folder)

        # Anything else in the file could change the outputs of the plan.
        for line in (folder + "\nversion=1.0.0.0\n", folder + "\n\n", "\n" + folder, folder[:-1],
                     folder + " x", f"{folder} {app} {app}", "x" + folder):
            self.assertEqual(last_build(line, [good]), "", line)

        # A release that continued from another has to have passed its comparison.
        line = f"{folder} {app}\n"
        self.assertEqual(last_build(line, [good]), folder)
        self.assertEqual(last_build(line), "")
        self.assertEqual(last_build(line, None), "")
        for bad in ({"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": None},
                    {"head_branch": "other"}, {"display_title": "Compare 1, app " + "c" * 64}):
            self.assertEqual(last_build(line, [good | bad]), "", bad)

    def test_never_goes_back(self):
        old, new = "159.0.8154.112", "160.0.8195.60"
        self.assertIsNone(release.next_release(old, [new], False))
        self.assertEqual(release.next_release(old, [new], True), (new, 1))


if __name__ == "__main__":
    unittest.main()
