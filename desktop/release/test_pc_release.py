#!/usr/bin/env python3
"""Tests for pc_release.py and its workflow. Needs git and Go, but neither GitHub nor a browser.

Publishing is tried out on copies of a small repository, with a stand-in for the gh program.
"""

import base64
import contextlib
import datetime
import io
import json
import os
import pathlib
import re
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

import pc_release

FIRST = "linux-159.0.8154.113"
ON = {"PC_RELEASES": "yes", "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule",
      "GITHUB_REPOSITORY": "a/b", "FIRST_RELEASE": ""}
TWO_KEYS = [base64.b64encode(bytes([number]) * 32).decode() for number in (1, 2)]


class DecisionTest(unittest.TestCase):
    def test_tags(self):
        for tag, expected in {FIRST: ("159.0.8154.113", 0), FIRST + "-2": ("159.0.8154.113", 2),
                              "159.0.8154.113": None, "windows-159.0.8154.113": None,
                              FIRST + "-0": None, FIRST + "\n": None, "linux-1.2.3": None}.items():
            self.assertEqual(pc_release.parse_tag("linux", tag), expected, tag)

    def test_the_phone_app_ignores_our_tags(self):
        self.assertIsNone(pc_release.phone.parse_tag(FIRST))
        self.assertIsNone(pc_release.phone.parse_tag("windows-159.0.8154.113-1"))

    def test_version_numbers(self):
        self.assertEqual(pc_release.pc_version("159.0.8154.113", 2), "159.0.8154.11302")
        for wrong in (("159.0.8154.656", 0), ("159.0.8154.655", 36), ("159.0.8154.1", 100), ("1.2.3", 0)):
            with self.assertRaises(ValueError):
                pc_release.pc_version(*wrong)

    def test_next_release(self):
        def after(newest, announced, published=(), changed=False):
            return pc_release.next_release(newest, set(announced), set(published), changed)
        old, new = ("159.0.8154.112", 0), ("159.0.8154.113", 0)
        self.assertEqual(after(new[0], []), new)
        self.assertEqual(after(new[0], [old]), new)
        self.assertIsNone(after(new[0], [new]))
        self.assertIsNone(after(old[0], [new]))
        self.assertEqual(after(new[0], [new], changed=True), (new[0], 1))
        self.assertEqual(after(old[0], [new, (new[0], 9)], changed=True), (new[0], 10))
        # Published, but the run broke off before installed copies heard of it.
        self.assertEqual(after(new[0], [old], [old, new, (new[0], 1)]), (new[0], 2))

    def test_refuses_unless_everything_is_switched_on(self):
        def reason(done=frozenset({("159.0.8154.112", 0)}), keys=TWO_KEYS, published=(), **changes):
            with (mock.patch.dict(os.environ, ON | changes),
                  mock.patch.object(pc_release, "built_in_keys", lambda: keys)):
                return pc_release.refusal("linux", FIRST, done, set(published))
        self.assertIsNone(reason())
        for switch in ("no", "", "Yes", "true"):
            self.assertIn("switched off", reason(PC_RELEASES=switch))
        self.assertIn("main", reason(GITHUB_REF="refs/heads/other"))
        for keys in ([], TWO_KEYS[:1], TWO_KEYS[:1] * 2):
            self.assertIn("two keys", reason(keys=keys))
        by_hand = {"GITHUB_EVENT_NAME": "workflow_dispatch"}
        self.assertIn("by hand", reason(done=set()))
        self.assertIn("by hand", reason(done=set(), **by_hand))
        self.assertIn("by hand", reason(done=set(), **by_hand, FIRST_RELEASE=FIRST + "-1"))
        self.assertIn("by hand", reason(done=set(), FIRST_RELEASE=FIRST))
        self.assertIsNone(reason(done=set(), **by_hand, FIRST_RELEASE=FIRST))
        lost = [("159.0.8154.113", 1), ("159.0.8154.113", 2)]
        self.assertIsNone(reason(published=[("159.0.8154.111", 0), ("159.0.8154.112", 0), lost[0]]))
        self.assertIn("not announced", reason(published=lost))
        self.assertIn("not announced", reason(published=lost, **by_hand))
        self.assertIsNone(reason(published=lost, **by_hand, FIRST_RELEASE=FIRST))

    def test_attempts(self):
        now = datetime.datetime(2027, 1, 10, tzinfo=datetime.timezone.utc)

        def allowed(hours, title=f"PC release {FIRST} failed", user="github-actions[bot]"):
            issues = [{"title": title, "body": "Commit abc", "user": {"login": user},
                       "created_at": (now - datetime.timedelta(hours=h)).isoformat()} for h in hours]
            with mock.patch.object(pc_release, "gh_json", lambda *_: issues):
                return pc_release.attempt_allowed(FIRST, "abc", now)
        self.assertTrue(allowed([1]))
        self.assertFalse(allowed([1, 5]))
        self.assertTrue(allowed([21, 30]))
        self.assertTrue(allowed([1, 5], user="somebody"))
        self.assertTrue(allowed([1, 5], title=f"Release {FIRST} failed"))

    def test_reads_the_keys(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
                pc_release, "UPDATER", pathlib.Path(folder)):
            file = pathlib.Path(folder, "internal/config/config.go")
            file.parent.mkdir(parents=True)

            def keys(text):
                file.write_text("package config\n\n" + text)
                return pc_release.built_in_keys()
            self.assertEqual(keys("var Keys = []string{}\n"), [])
            first, second = TWO_KEYS
            self.assertEqual(keys(f'var Keys = []string{{\n\t"{first}", // "first"\n\t"{second}",\n}}\n'),
                             TWO_KEYS)
            for wrong in ('var Keys = []string{"abc"}', f'var Keys = []string{{"{first[:-5]}="}}', "",
                          "var Keys = []string{}\nvar Keys = []string{}"):
                with self.assertRaises(ValueError):
                    keys(wrong)


class InspectTest(unittest.TestCase):
    def test_only_takes_the_updater_of_this_source_code(self):
        # The address stands in for the keys, which the source code does not have yet.
        address = "https://raw.githubusercontent.com/rdrC1/drystone-browser/pc-updates/"
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
                pc_release, "built_in_keys", lambda: [address]):
            updater = pathlib.Path(folder, "updater")
            subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", updater,
                            "./cmd/drystone-updater"], cwd=pc_release.UPDATER, check=True,
                           env=os.environ | {"CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64"})
            right = updater.read_bytes()

            def inspect(content):
                package, _ = pc_release.package_of("linux", FIRST, folder)
                with tarfile.open(package, "w:xz") as archive:
                    info = tarfile.TarInfo(package.name.removesuffix(".tar.xz") + "/drystone-updater")
                    info.size = len(content)
                    archive.addfile(info, io.BytesIO(content))
                pc_release.inspect("linux", FIRST, folder)
            inspect(right)
            self.assertIn(address.encode(), right)
            for wrong in (right.replace(b"/rdrC1/", b"/rdrC2/"), right + b"x", right[:-1] + b"x"):
                with self.assertRaisesRegex(ValueError, "another updater"):
                    inspect(wrong)
            with mock.patch.object(pc_release, "built_in_keys", lambda: ["A" * 43 + "="]):
                with self.assertRaisesRegex(ValueError, "lacks our keys"):
                    inspect(right)


class WorkflowTest(unittest.TestCase):
    """What must stay true of the workflows, whoever changes them."""
    release = (pc_release.REPO / ".github/workflows/desktop-release.yml").read_text()

    def test_is_switched_off_while_there_are_no_keys(self):
        if not pc_release.built_in_keys():
            self.assertIn("  PC_RELEASES: 'no'\n", self.release)
            self.assertNotIn("schedule:", self.release)
        self.assertEqual(len(re.findall(r"PC_RELEASES:", self.release)), 1)

    def test_stays_away_from_the_phone_app(self):
        # Not its key, its environment, its group or its cache.
        self.assertNotRegex(self.release, r"secrets\.SIGNING_KEY|environment: release\b|group: release\b")
        self.assertNotIn("actions/cache", self.release)
        self.assertEqual(re.findall(r"secrets\.\w+", self.release), ["secrets.PC_SIGNING_KEY"])
        phone = (pc_release.REPO / ".github/workflows/release.yml").read_text()
        self.assertNotIn("desktop", phone)


GH = '''#!/usr/bin/env python3
"""Stands in for gh: keeps releases in a file, and refuses changes to published ones."""
import json, os, pathlib, shutil, sys
store = pathlib.Path(os.environ["FAKE_GITHUB"])
state = json.loads((store / "state.json").read_text())
words = sys.argv[1:]
(store / "calls").open("a").write(" ".join(words[:3]) + "\\n")
find = lambda tag: next(r for r in state["releases"] if r["tag_name"] == tag)
if words[:3] == ["api", "-X", "GET"]:
    what = words[3].removeprefix("repos/{owner}/{repo}/")
    print(json.dumps({"releases": state["releases"], "issues": [],
                      "releases/latest": {"tag_name": state["latest"]}}[what]))
elif words[:3] == ["api", "-X", "DELETE"]:
    gone = next(r for r in state["releases"] if words[3].endswith(f"/releases/{r['id']}"))
    assert gone["draft"]
    state["releases"].remove(gone)
elif words[:2] == ["release", "create"]:
    assert "--draft" in words and "--latest=false" in words
    (store / words[2]).mkdir(exist_ok=True)
    for file in words[words.index("--notes") + 2:]:
        shutil.copy(file, store / words[2])
    state["releases"].insert(0, {"id": len(state["releases"]) + 50, "tag_name": words[2], "draft": True})
elif words[:2] == ["release", "edit"] and "--latest" in words:
    state["latest"] = words[2]
elif words[:2] == ["release", "edit"]:
    assert words[3:] == ["--draft=false", "--latest=false"]
    find(words[2])["draft"] = False
    if state["careless"]:
        state["latest"] = words[2]
else:
    sys.exit(f"unknown: {words}")
(store / "state.json").write_text(json.dumps(state))
'''


class PublishTest(unittest.TestCase):
    """From the plan to the announcement, with a real signature."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = pathlib.Path(folder.name)
        self.origin, self.repo = self.top / "origin.git", self.top / "repo"
        self.store = self.top / "github"
        for part in (self.store, self.top / "bin"):
            part.mkdir()
        (self.top / "bin/gh").write_text(GH)
        (self.top / "bin/gh").chmod(0o755)
        self.state(latest="159.0.8154.112", careless=False, releases=[
            {"id": 1, "tag_name": "159.0.8154.112", "draft": False},
            {"id": 2, "tag_name": "159.0.8154.109", "draft": False}])

        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.repo], check=True,
                       stderr=subprocess.DEVNULL)
        for name, text in {"desktop/chromium-version.txt": "159.0.8154.113\n", "desktop/revision": "0\n",
                           "desktop/patches/series": "patches/*.patch\ndesktop/w/*.patch windows\n",
                           "patches/1.patch": "a\n", "desktop/w/1.patch": "a\n",
                           "scripts/x": "a\n"}.items():
            self.write(name, text)
        self.commit()

        signer = self.top / "drystone-sign"
        subprocess.run(["go", "build", "-tags", "drystonetest", "-o", signer, "./cmd/drystone-sign"],
                       cwd=pc_release.UPDATER, check=True)
        private, public = (line.split()[1] for line in subprocess.run(
            [signer, "key"], check=True, capture_output=True, text=True).stdout.splitlines())
        environment = ON | {
            "PATH": f"{self.top / 'bin'}:{os.environ['PATH']}", "FAKE_GITHUB": str(self.store),
            "PC_SIGNING_KEY": private, "DRYSTONE_TEST_KEYS": public, "GITHUB_OUTPUT": str(self.top / "out"),
            "GITHUB_EVENT_NAME": "workflow_dispatch", "FIRST_RELEASE": FIRST,
            **{f"GIT_{who}_{what}": "test" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
        self.newest = "159.0.8154.112"
        for patch in (
                mock.patch.dict(os.environ, environment),
                mock.patch.multiple(pc_release, REPO=self.repo, DESKTOP=self.repo / "desktop",
                                    SIGNER=[str(signer)], built_in_keys=lambda: TWO_KEYS,
                                    download_sum=self.download_sum),
                mock.patch.object(pc_release.check_release, "newest_stable", lambda: self.newest),
                mock.patch.object(pc_release.build, "phone_app_waits", lambda: False),
                contextlib.redirect_stdout(io.StringIO())):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def write(self, name, text):
        file = self.repo / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def commit(self):
        """A change that reaches main. Each job of a release starts with a fresh copy of it."""
        for command in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t", "commit", "-qm", "x"],
                        ["push", "-q", "origin", "HEAD:main"]):
            subprocess.run(["git", "-C", self.repo, *command], check=True)

    def state(self, **changes):
        file = self.store / "state.json"
        old = json.loads(file.read_text()) if file.exists() else {}
        file.write_text(json.dumps(old | changes))
        return old

    def download_sum(self, address):
        tag, name = address.split("/")[-2:]
        return pc_release.hashlib.sha256((self.store / tag / name).read_bytes()).hexdigest()

    def git(self, *command):
        return subprocess.run(["git", "-C", self.origin, *command], check=True, capture_output=True,
                              text=True).stdout

    def plan(self):
        out = self.top / "out"
        out.write_text("")
        pc_release.plan("linux")
        return dict(line.split("=", 1) for line in out.read_text().splitlines())

    def signed(self, tag):
        folder = self.top / f"signed-{tag}"
        folder.mkdir(exist_ok=True)
        package, _ = pc_release.package_of("linux", tag, folder)
        with tarfile.open(package, "w:xz") as archive:
            info = tarfile.TarInfo(package.name.removesuffix(".tar.xz") + "/drystone")
            info.size = 3
            archive.addfile(info, io.BytesIO(b"abc"))
        pc_release.sign("linux", tag, folder)
        return folder

    def publish(self, tag):
        pc_release.publish("linux", tag, self.signed(tag))
        # The next run has a fresh copy.
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-B", "main", "origin/main"], check=True)

    def test_from_the_first_release_to_the_third(self):
        main = self.git("rev-parse", "main")
        self.assertEqual(self.plan(), {"needed": "true", "tag": FIRST, "version": "159.0.8154.113",
                                       "revision": "0"})
        self.publish(FIRST)
        self.assertEqual(self.git("show", "pc-updates:releases.txt"), FIRST + "\n")
        self.assertEqual(self.git("ls-tree", "--name-only", "pc-updates").split(),
                         ["README.md", "linux-x64.json", "releases.txt"])
        self.assertEqual(self.git("rev-parse", "main"), main)
        self.assertEqual(self.state()["latest"], "159.0.8154.112")
        self.assertEqual(sorted(path.name for path in (self.store / FIRST).iterdir()),
                         ["SHA256SUMS", "drystone-159.0.8154.11300-linux-x64.tar.xz"])

        os.environ["GITHUB_EVENT_NAME"] = "schedule"
        self.assertEqual(self.plan(), {"needed": "false"})
        for name, needed in {"scripts/x": "false", "desktop/w/1.patch": "false", "patches/1.patch": "true"}.items():
            self.write(name, "b\n")
            self.commit()
            self.assertEqual(self.plan()["needed"], needed, name)
        self.publish(FIRST + "-1")
        self.assertEqual(self.git("show", f"{FIRST}-1:desktop/revision"), "1\n")

        self.newest = "159.0.8154.120"
        self.assertEqual(self.plan()["tag"], "linux-159.0.8154.120")
        self.publish("linux-159.0.8154.120")
        self.assertEqual(self.git("show", "linux-159.0.8154.120:desktop/chromium-version.txt"),
                         "159.0.8154.120\n")
        self.assertEqual(self.git("show", "pc-updates:releases.txt").split(),
                         [FIRST, FIRST + "-1", "linux-159.0.8154.120"])
        self.assertEqual(self.plan(), {"needed": "false"})
        # An old run that somebody starts again must not take copies back.
        with self.assertRaisesRegex(ValueError, "not newer"):
            self.publish(FIRST + "-2")

    def test_switched_off(self):
        os.environ["PC_RELEASES"] = "no"
        self.assertEqual(self.plan(), {"needed": "false"})
        with self.assertRaisesRegex(ValueError, "switched off"):
            self.publish(FIRST)
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)").split(), ["refs/heads/main"])
        self.assertNotIn("release", (self.store / "calls").read_text().replace("releases", ""))

    def test_gives_way_to_the_phone_app(self):
        with mock.patch.object(pc_release.build, "phone_app_waits", lambda: True):
            self.assertEqual(self.plan(), {"needed": "false"})

    def test_clears_away_a_failed_attempt(self):
        with mock.patch.object(pc_release, "keep_phones_safe", side_effect=ValueError("lost")):
            releases = self.state()["releases"]
            self.state(releases=[{"id": 9, "tag_name": FIRST, "draft": True}, *releases])
            self.git("tag", FIRST, "main")
            with self.assertRaisesRegex(ValueError, "lost"):
                self.publish(FIRST)
        # It was published, but never announced. So it can't be changed, and the next one replaces it.
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-B", "main", "origin/main"], check=True)
        with self.assertRaisesRegex(ValueError, "already published"):
            pc_release.clear_away(FIRST)
        os.environ["FIRST_RELEASE"] = FIRST + "-1"
        self.assertEqual(self.plan()["tag"], FIRST + "-1")

    def test_stops_after_two_releases_that_nobody_hears_about(self):
        self.publish(FIRST)
        os.environ["GITHUB_EVENT_NAME"] = "schedule"
        self.newest = "159.0.8154.120"
        made = []
        with mock.patch.object(pc_release, "announce", side_effect=ValueError("push refused")):
            while (planned := self.plan())["needed"] == "true" and len(made) < 5:
                made.append(planned["tag"])
                with self.assertRaisesRegex(ValueError, "push refused"):
                    self.publish(made[-1])
                subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-B", "main", "origin/main"], check=True)
        self.assertEqual(made, ["linux-159.0.8154.120", "linux-159.0.8154.120-1"])
        os.environ |= {"GITHUB_EVENT_NAME": "workflow_dispatch", "FIRST_RELEASE": made[0] + "-2"}
        self.publish(self.plan()["tag"])
        os.environ["GITHUB_EVENT_NAME"] = "schedule"
        self.assertEqual(self.plan(), {"needed": "false"})

    def test_phones_keep_their_latest_release(self):
        self.state(careless=True)
        with self.assertRaisesRegex(ValueError, "latest"):
            self.publish(FIRST)
        self.assertEqual(self.state()["latest"], "159.0.8154.112")
        self.assertNotIn("pc-updates", self.git("for-each-ref"))

    def test_refuses_a_file_that_was_swapped(self):
        folder = self.signed(FIRST)
        package, _ = pc_release.package_of("linux", FIRST, folder)
        package.write_bytes(package.read_bytes() + b"x")
        with self.assertRaises(subprocess.CalledProcessError):
            pc_release.publish("linux", FIRST, folder)
        with self.assertRaises(subprocess.CalledProcessError):  # Signed for another release.
            package = self.signed(FIRST) / package.name
            (self.top / "other").mkdir()
            package.rename(self.top / "other" / package.name.replace("11300", "11301"))
            (folder / "linux-x64.json").rename(self.top / "other/linux-x64.json")
            pc_release.check("linux", FIRST + "-1", self.top / "other")
        self.assertEqual(self.state()["releases"][0]["tag_name"], "159.0.8154.112")
        with mock.patch.object(pc_release, "download_sum", lambda _: "0" * 64):
            with self.assertRaisesRegex(ValueError, "not the one that was signed"):
                self.publish(FIRST)
        self.assertNotIn("pc-updates", self.git("for-each-ref"))


if __name__ == "__main__":
    unittest.main()
