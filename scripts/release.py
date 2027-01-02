#!/usr/bin/env python3
"""Decides when to release, and prepares and describes a release. Used by release.yml.

    scripts/release.py plan                      is a new release needed? (needs the gh program)
    scripts/release.py apply <version> <code>    changes the settings to those of a release
    scripts/release.py describe <tag> <code> <folder>
                                                 packs <folder>/Drystone.apk for the updater
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import check_release

REPO = check_release.REPO
TEST_ID = 'chrome_public_manifest_package = "io.github.rdrc1.drystone.test"'
FINAL_ID = 'chrome_public_manifest_package = "io.github.rdrc1.drystone"'
# Every release there ever was, also deleted ones: their version codes are used up.
HISTORY = REPO / "releases.txt"
# The output folder that the last release left: its name in GitHub's cache and its checksum. If that
# release continued from another, the checksum of its app follows, which must have passed compare.yml.
LAST_BUILD = REPO / "last-build.txt"
LAST_BUILD_LINE = r"(last-build-[A-Za-z0-9_-]+ [0-9a-f]{64})(?: ([0-9a-f]{64}))?\n?"
# A change in one of these changes the app, so it starts a release. scripts/prepare.sh and
# speed-profile.txt are left out: what they change can wait for the next release, and every phone
# would download a release that is the same as before.
SOURCES = ["args.gn", "dark/BUILD.gn", "dark/edge", "dark/java", "dark/res", "icons/overlay",
           "patches", "safe_browsing/BUILD.gn", "safe_browsing/java", "safe_browsing/res",
           "updater/BUILD.gn", "updater/java", "updater/res"]


def version_code(version, revision):
    """Chromium's own scheme, but the last two digits count our releases of the same Chromium."""
    if not re.fullmatch(r"\d+(\.\d+){3}", version):
        raise ValueError(f"not a Chromium version: {version!r}")
    _, _, build, patch = check_release.as_numbers(version)
    if patch > 999 or not 0 <= revision <= 99:
        raise ValueError(f"no version code for {version}, revision {revision}")
    code = (build * 1000 + patch) * 100 + revision
    if code >= 2**31:
        raise ValueError(f"version code of {version} is too high for Android")
    return code


def tag_name(version, revision):
    return f"{version}-{revision}" if revision else version


def parse_tag(tag):
    """Returns (version, revision), or None if the tag is not one of our releases."""
    match = re.fullmatch(r"(\d+(?:\.\d+){3})(?:-([1-9]\d?))?", tag)
    return (match[1], int(match[2] or 0)) if match else None


def next_release(newest, tags, changed):
    """Returns (version, revision) of the release to make now, or None.

    newest is the newest stable Chromium, tags are our releases, and changed tells whether the
    app would differ from the last release even with the same Chromium.
    """
    done = [release for release in map(parse_tag, tags) if release]
    if not done:
        return newest, 0
    last = max(done, key=lambda release: version_code(*release))
    if version_code(newest, 0) // 100 > version_code(*last) // 100:
        return newest, 0
    # Chromium sometimes takes a version back. Phones never go back, so we stay as well.
    if changed:
        return last[0], last[1] + 1
    return None


def run(*command):
    return subprocess.run(command, cwd=REPO, check=True, capture_output=True, text=True).stdout


def attempt_allowed(tag, commit, now=None):
    """Every release gets two attempts at once, and then one a day."""
    issues = json.loads(run("gh", "api", "-X", "GET", "repos/{owner}/{repo}/issues",
                            "-f", "state=open", "-f", "labels=release-failed",
                            "-f", "per_page=100"))
    failures = [issue for issue in issues if issue["title"] == failure_title(tag)
                and commit in (issue["body"] or "")
                and issue["user"]["login"] == "github-actions[bot]"]
    times = sorted(datetime.datetime.fromisoformat(issue["created_at"]) for issue in failures)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return len(times) < 2 or now - times[-1] > datetime.timedelta(hours=20)


def last_build(tag):
    """What the next build may continue from, or nothing for a build from nothing."""
    def issues(label):
        return json.loads(run("gh", "api", "-X", "GET", "repos/{owner}/{repo}/issues",
                              "-f", "state=open", "-f", f"labels={label}", "-f", "per_page=100"))
    line = re.fullmatch(LAST_BUILD_LINE, LAST_BUILD.read_text()) if LAST_BUILD.exists() else None
    if not line or issues("build-differs"):
        return ""
    # A second attempt must not fail for the same reason.
    if any(issue["title"] == failure_title(tag) for issue in issues("release-failed")):
        return ""
    folder, app = line.groups()
    return folder if app is None or passed_comparison(app) else ""


def passed_comparison(app):
    """Whether a build from nothing gave the same app. No answer yet counts as no."""
    try:
        runs = json.loads(run("gh", "api", "-X", "GET",
                              "repos/{owner}/{repo}/actions/workflows/compare.yml/runs",
                              "-f", "branch=main", "-f", "event=workflow_dispatch",
                              "-f", "status=success", "-f", "per_page=100"))["workflow_runs"]
    except (subprocess.CalledProcessError, ValueError) as error:
        # A release from nothing takes longer, but it must not wait for GitHub to answer.
        print(f"Can't look up the comparisons: {error}", file=sys.stderr)
        return False
    return any(r["conclusion"] == "success" and r["head_branch"] == "main"
               and r["display_title"].endswith(f", app {app}") for r in runs)


def failure_title(tag):
    return f"Release {tag} failed"


def plan():
    # Published releases only. A draft is left over from an attempt that failed.
    releases = json.loads(run("gh", "api", "repos/{owner}/{repo}/releases?per_page=100"))
    tags = {r["tag_name"] for r in releases if not r["draft"]} | set(HISTORY.read_text().split())
    tags = [tag for tag in tags if parse_tag(tag)]
    changed = False
    if tags:
        last = max(tags, key=lambda tag: version_code(*parse_tag(tag)))
        changed = subprocess.run(["git", "diff", "--quiet", last, "HEAD", "--", *SOURCES],
                                 cwd=REPO).returncode != 0
    result = next_release(check_release.newest_stable(), tags, changed)
    if not result:
        print("The last release is up to date.")
        return output(needed="false")
    tag = tag_name(*result)
    commit = run("git", "rev-parse", "HEAD").strip()
    if not attempt_allowed(tag, commit):
        print(f"{tag} failed twice with these changes. The next attempt is a day after the last.")
        return output(needed="false")
    print(f"Next release: {tag}")
    output(needed="true", version=result[0], tag=tag, code=version_code(*result),
           last_build=last_build(tag))


def output(**values):
    lines = "".join(f"{key}={value}\n" for key, value in values.items())
    print(lines, end="")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as file:
            file.write(lines)


def apply(version, code):
    if version_code(version, code % 100) != code:
        raise ValueError(f"{code} is not a version code of {version}")
    (REPO / "chromium-version.txt").write_text(version + "\n")
    path = REPO / "args.gn"
    text = path.read_text()
    if text.count(TEST_ID) != 1:
        raise ValueError("args.gn does not have the test id exactly once")
    path.write_text(text.replace(TEST_ID, FINAL_ID)
                    + f'\n# Version of this release.\ndrystone_version_code = "{code}"\n'
                    + "\n# 22 MB of tables that only make crash reports readable. There are none.\n"
                    + "exclude_unwind_tables = true\n")


def describe(tag, code, folder):
    release = parse_tag(tag)
    if not release or version_code(*release) != code:
        raise ValueError(f"{code} is not the version code of {tag}")
    folder = pathlib.Path(folder)
    apk = folder / "Drystone.apk"
    packed = folder / "Drystone.apk.gz"
    with apk.open("rb") as source, packed.open("wb") as raw:
        with gzip.GzipFile("", "wb", 9, raw, mtime=0) as target:
            shutil.copyfileobj(source, target, 1 << 20)
    with packed.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    with apk.open("rb") as file:
        apk_digest = hashlib.file_digest(file, "sha256").hexdigest()
    (folder / "SHA256SUMS").write_text(f"{apk_digest}  {apk.name}\n{digest}  {packed.name}\n")
    (folder / "update.json").write_text(json.dumps({
        "versionCode": code,
        "versionName": tag,
        "tag": tag,
        "file": packed.name,
        "size": packed.stat().st_size,
        "sha256": digest,
        "apkSize": apk.stat().st_size,
    }, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    command = commands.add_parser("apply")
    command.add_argument("version")
    command.add_argument("code", type=int)
    command = commands.add_parser("describe")
    command.add_argument("tag")
    command.add_argument("code", type=int)
    command.add_argument("folder")
    arguments = vars(parser.parse_args())
    globals()[arguments.pop("command")](**arguments)


if __name__ == "__main__":
    sys.exit(main())
