#!/usr/bin/env python3
"""Decides when to release the PC browser, and publishes it. Used by desktop-release.yml.

    desktop/release/pc_release.py plan <system>                  is a new release needed?
    desktop/release/pc_release.py apply <Chromium version> <revision>
                                                                 sets the version of this checkout
    desktop/release/pc_release.py inspect <system> <tag> <folder>
                                                                 checks <folder>/<package>, needs no key
    desktop/release/pc_release.py sign <system> <tag> <folder>   signs it
    desktop/release/pc_release.py check <system> <tag> <folder>  checks the signed package
    desktop/release/pc_release.py publish <system> <tag> <folder>
    desktop/release/pc_release.py gave-way <system>              ends with 0 if the phone app is in need
                                                                 of the machines

Nothing here writes to main or touches the phone app's releases. Tags begin with the system, which
the phone app's release.py ignores, and no PC release is ever the "latest" one, because phones
look for their updates there. How it all fits together: desktop/release/README.md
"""

import base64
import binascii
import datetime
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "desktop/build")]
import build  # noqa: E402
import check_release  # noqa: E402
import release as phone  # noqa: E402

DESKTOP = REPO / "desktop"
UPDATER = DESKTOP / "updater"
SYSTEMS = {"linux": {"platform": "linux-x64", "name": "Linux", "package": "drystone-{}-linux-x64.tar.xz"}}
# Installed copies read this branch: one signed description per system. releases.txt there lists
# every PC release that was announced.
BRANCH = "pc-updates"
LABEL = "pc-release-failed"
SIGNER = ["go", "run", "-mod=vendor", "./cmd/drystone-sign"]
# A change in one of these changes the browser, so it starts a release. {} is the system. The patches
# are not here, because patches/series says which of them count.
SOURCES = ["dark/edge/*", "desktop/args/common.gn", "desktop/args/{}.gn", "desktop/features/*",
           "desktop/icons/overlay/*", "desktop/patches/series", "desktop/{}/*", "desktop/updater/go.*",
           "desktop/updater/cmd/drystone-updater/*", "desktop/updater/internal/*",
           "desktop/updater/vendor/*", "icons/overlay*", "patches/ffmpeg/*"]


def run(*command, **options):
    return subprocess.run(command, cwd=REPO, check=True, stdout=subprocess.PIPE, text=True,
                          **options).stdout


def gh_json(path, *fields):
    return json.loads(run("gh", "api", "-X", "GET", "repos/{owner}/{repo}/" + path,
                          *(word for field in fields for word in ("-f", field))))


# ---- Versions and tags

def tag_name(system, version, revision):
    return f"{system}-{version}" + (f"-{revision}" if revision else "")


def parse_tag(system, tag):
    """Returns (Chromium version, revision), or None if it is not a release for this system."""
    match = re.fullmatch(re.escape(system) + r"-([1-9]\d*(?:\.\d+){3})(?:-([1-9]\d?))?", tag)
    return (match[1], int(match[2] or 0)) if match else None


def pc_version(version, revision):
    """The browser's own number, see set_version in desktop/scripts/prepare.py."""
    *first, patch = check_release.as_numbers(version)
    if len(first) != 3 or patch > 655 or not 0 <= revision <= 99 or patch * 100 + revision > 65535:
        raise ValueError(f"no version number for {version}, revision {revision}")
    return ".".join(map(str, [*first, patch * 100 + revision]))


def order(release):
    return check_release.as_numbers(release[0]), release[1]


def next_release(newest, announced, published, changed):
    """Returns (version, revision) of the release to make now, or None.

    announced are the releases that installed copies know about. published can have more, if a run
    broke off in between. Nobody can change those, so they only use up their number.
    """
    last = max(announced, key=order, default=None)
    if last is None or check_release.as_numbers(newest) > check_release.as_numbers(last[0]):
        version, revision = newest, 0
    elif changed:
        # Chromium sometimes takes a version back. Installed copies never go back, so we stay.
        version, revision = last[0], last[1] + 1
    else:
        return None
    while (version, revision) in published:
        revision += 1
    return version, revision


def newest_stable(system):
    """The newest version that Google serves, but never older than the one we build ourselves."""
    check_release.RELEASES = check_release.RELEASES.replace("/android/", f"/{system}/")
    pinned = (DESKTOP / "chromium-version.txt").read_text().strip()
    return max(check_release.newest_stable(), pinned, key=check_release.as_numbers)


# ---- What there is

def announced_tags():
    """Every PC release that was announced. An empty list if there never was one."""
    if not run("git", "ls-remote", "--heads", "origin", f"refs/heads/{BRANCH}").strip():
        return []
    run("git", "fetch", "-q", "origin", f"refs/heads/{BRANCH}")
    return run("git", "show", "FETCH_HEAD:releases.txt").split()


def releases_of(system, tags):
    return {release for release in (parse_tag(system, tag) for tag in tags) if release}


def has_changed(system, tag):
    series = [line.split("#")[0].split() for line in
              (DESKTOP / "patches/series").read_text().splitlines()]
    sources = [words[0] for words in series if words and words[1:] in ([], [system])]
    sources += [source.format(system) for source in SOURCES]
    names = run("git", "diff", "--name-only", "--no-renames", f"refs/tags/{tag}", "HEAD").split("\n")
    return any(fnmatch.fnmatchcase(name, source) for name in names for source in sources
               if not name.endswith("_test.go"))


def built_in_keys():
    """The public keys that installed copies trust."""
    text = (UPDATER / "internal/config/config.go").read_text()
    found = re.findall(r"^var Keys = \[\]string\{(.*?)\}", text, re.M | re.S)
    if len(found) != 1:
        raise ValueError("config.go does not have the keys exactly once")
    keys = re.findall(r'"([^"]*)"', re.sub(r"//.*", "", found[0]))
    for key in keys:
        try:
            if len(base64.b64decode(key, validate=True)) != 32:
                raise ValueError(f"not a public key: {key}")
        except binascii.Error as error:
            raise ValueError(f"not a public key: {key}") from error
    return keys


def published_releases(system):
    return releases_of(system, [r["tag_name"] for r in gh_json("releases", "per_page=100")
                                if not r["draft"]])


def refusal(system, tag, done, published):
    """Why this run must not release, or None. Looked up at the start and again before publishing.

    done are the announced releases for this system. Published ones that were never announced can't be
    taken back, and each run would add another. So after two, somebody has to look first."""
    if os.environ.get("PC_RELEASES") != "yes":
        return "PC releases are switched off."
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        return "Only main can release."
    if len(set(built_in_keys())) != 2:
        return "The updater does not have its two keys yet."
    last = max(map(order, done), default=None)
    lost = [release for release in published if last is None or order(release) > last]
    by_hand = (os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
               and os.environ.get("FIRST_RELEASE") == tag)
    if len(lost) >= 2 and not by_hand:
        return (f"{len(lost)} releases were published but not announced. Find out why, then start the "
                f"next one by hand, with its name {tag}.")
    if not done and not by_hand:
        return f"The first release for {system} has to be started by hand, with its name {tag}."
    return None


def failure_title(tag):
    return f"PC release {tag} failed"


def attempt_allowed(tag, commit, now=None):
    """Every release gets two attempts at once, and then one a day."""
    times = sorted(datetime.datetime.fromisoformat(issue["created_at"])
                   for issue in gh_json("issues", "state=open", f"labels={LABEL}", "per_page=100")
                   if issue["title"] == failure_title(tag) and commit in (issue["body"] or "")
                   and issue["user"]["login"] == "github-actions[bot]")
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return len(times) < 2 or now - times[-1] > datetime.timedelta(hours=20)


def plan(system):
    done = releases_of(system, announced_tags())
    published = published_releases(system)
    last = max(done, key=order, default=None)
    release = next_release(newest_stable(system), done, published,
                           last is not None and has_changed(system, tag_name(system, *last)))
    if not release:
        print("The last release is up to date.")
        return output(needed="false")
    tag = tag_name(system, *release)
    pc_version(*release)
    print(f"Next release: {tag}")
    reason = refusal(system, tag, done, published)
    if not reason and not attempt_allowed(tag, run("git", "rev-parse", "HEAD").strip()):
        reason = "It failed twice with these changes. The next attempt is a day after the last."
    if not reason and build.phone_app_waits():
        reason = "The phone app needs the machines."
    if reason:
        print(reason)
        return output(needed="false")
    output(needed="true", tag=tag, version=release[0], revision=release[1])


def gave_way(_system):
    sys.exit(0 if build.phone_app_waits() else 1)


def output(**values):
    lines = "".join(f"{key}={value}\n" for key, value in values.items())
    print(lines, end="")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as file:
            file.write(lines)


def apply(version, revision):
    pc_version(version, int(revision))
    (DESKTOP / "chromium-version.txt").write_text(version + "\n")
    (DESKTOP / "revision").write_text(f"{int(revision)}\n")


# ---- Signing and checking

def package_of(system, tag, folder):
    """The package, and the arguments with which drystone-sign describes it."""
    release = parse_tag(system, tag)
    if not release:
        raise ValueError(f"not a tag for {system}: {tag!r}")
    version = pc_version(*release)
    package = pathlib.Path(folder).resolve() / SYSTEMS[system]["package"].format(version)
    return package, [SYSTEMS[system]["platform"], version, tag, str(package)]


def description_of(system, package):
    return package.with_name(SYSTEMS[system]["platform"] + ".json")


def signer(*arguments):
    return subprocess.run([*SIGNER, *arguments], cwd=UPDATER, check=True, stdout=subprocess.PIPE,
                          text=True).stdout


def inspect(system, tag, folder):
    """An updater without our keys could never be replaced, and one with another key would take
    updates from somebody else. So the package must have exactly the updater of this source code."""
    package, _ = package_of(system, tag, folder)
    top = package.name.removesuffix(".tar.xz")
    with tarfile.open(package) as archive:
        packed = archive.extractfile(f"{top}/drystone-updater").read()
    with tempfile.TemporaryDirectory() as work:
        # Apart from ours: Go does not write a file again that says it is finished already.
        theirs, ours = pathlib.Path(work, "packed"), pathlib.Path(work, "drystone-updater")
        # The same Go as on the machine that packed it, or the files would differ.
        theirs.write_bytes(packed)
        found = run("go", "version", str(theirs)).strip().rpartition(" ")[2]
        if not re.fullmatch(r"go1\.\d+(\.\d+)?", found):
            raise ValueError(f"the package has another updater, made with {found!r}")
        # As in desktop/linux/package.py.
        subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", ours,
                        "./cmd/drystone-updater"], cwd=UPDATER, check=True,
                       env=os.environ | {"CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64",
                                         "GOTOOLCHAIN": found})
        content = ours.read_bytes()
    keys = built_in_keys()
    if not keys or not all(key.encode() in content for key in keys):
        raise ValueError("the updater lacks our keys")
    if packed != content:
        raise ValueError("the package has another updater than this source code")


def sign(system, tag, folder):
    package, arguments = package_of(system, tag, folder)
    description_of(system, package).write_text(signer("sign", *arguments))
    with package.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    package.with_name("SHA256SUMS").write_text(f"{digest}  {package.name}\n")
    check(system, tag, folder)


def check(system, tag, folder):
    package, arguments = package_of(system, tag, folder)
    signer("check", *arguments, str(description_of(system, package)))
    subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"], cwd=package.parent, check=True)


# ---- Publishing

def publish(system, tag, folder):
    package, _ = package_of(system, tag, folder)
    release, done = parse_tag(system, tag), releases_of(system, announced_tags())
    reason = refusal(system, tag, done, published_releases(system))
    if reason:
        raise ValueError(reason)
    if done and order(release) <= max(map(order, done)):
        raise ValueError(f"{tag} is not newer than the last release")
    check(system, tag, folder)

    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    clear_away(tag)
    # The tag has the exact source code. main stays as it is, so that the phone app's releases,
    # which do write to it, never run into this one.
    apply(*release)
    run("git", "add", "desktop/chromium-version.txt", "desktop/revision")
    if run("git", "status", "--porcelain", "--untracked-files=no").strip():
        run("git", "commit", "-q", "-m", f"Release {tag}")
    run("git", "tag", tag)
    run("git", "push", "-q", "origin", f"refs/tags/{tag}")

    # A draft first: once a release is published, GitHub does not let anyone change it.
    run("gh", "release", "create", tag, "--draft", "--verify-tag", "--latest=false",
        "--title", f"Drystone {tag.removeprefix(system + '-')} for {SYSTEMS[system]['name']}",
        "--notes", notes(system, release, package), str(package),
        str(package.with_name("SHA256SUMS")))
    run("gh", "release", "edit", tag, "--draft=false", "--latest=false")
    keep_phones_safe()
    check_download(tag, package)
    # Only now do installed copies hear about it.
    announce(tag, description_of(system, package))


def notes(system, release, package):
    return (f"For {SYSTEMS[system]['name']}, based on Chromium {release[0]}. Installed copies update "
            f"themselves. For a first installation, download {package.name}, unpack it and run "
            "its install.sh.")


def clear_away(tag):
    """Removes what a failed attempt left behind. A published release is never touched."""
    for found in gh_json("releases", "per_page=100"):
        if found["tag_name"] == tag and not found["draft"]:
            raise ValueError(f"{tag} is already published")
        if found["tag_name"] == tag:
            run("gh", "api", "-X", "DELETE", f"repos/{{owner}}/{{repo}}/releases/{found['id']}")
    if run("git", "ls-remote", "origin", f"refs/tags/{tag}").strip():
        run("git", "push", "-q", "origin", "--delete", f"refs/tags/{tag}")
    if run("git", "tag", "--list", tag).strip():
        run("git", "tag", "--delete", tag)


def keep_phones_safe():
    """Phones look for updates in the release marked as latest. It must never be one for PCs."""
    if phone.parse_tag(gh_json("releases/latest")["tag_name"]):
        return
    tags = [r["tag_name"] for r in gh_json("releases", "per_page=100")
            if not r["draft"] and phone.parse_tag(r["tag_name"])]
    newest = max(tags, key=lambda tag: phone.version_code(*phone.parse_tag(tag)))
    run("gh", "release", "edit", newest, "--latest")
    raise ValueError("GitHub marked this release as the latest. The phone app's is marked again, "
                     "and this release was not announced.")


def check_download(tag, package):
    """Downloads the package as everybody else does."""
    address = (f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/"
               f"{tag}/{package.name}")
    with package.open("rb") as file:
        expected = hashlib.file_digest(file, "sha256").hexdigest()
    if download_sum(address) != expected:
        raise ValueError("the published file is not the one that was signed")


def download_sum(address):
    for wait in (5, 20, 60, 0):
        try:
            with urllib.request.urlopen(address, timeout=60) as answer:
                digest = hashlib.sha256()
                while block := answer.read(1 << 20):
                    digest.update(block)
                return digest.hexdigest()
        except OSError as error:  # Also every answer that is not a file.
            if not wait:
                raise
            print(f"{error}, trying again", file=sys.stderr)
            time.sleep(wait)


def announce(tag, description):
    with tempfile.TemporaryDirectory() as folder:
        def git(*command):
            return run("git", "-C", folder, *command)
        if announced := announced_tags():
            run("git", "worktree", "add", "-q", "--detach", folder, "FETCH_HEAD")
        else:
            run("git", "worktree", "add", "-q", "--detach", folder, "HEAD")
            git("checkout", "-q", "--orphan", "first-announcement")
            git("rm", "-rfq", ".")
            pathlib.Path(folder, "README.md").write_text(
                "Installed copies of Drystone for PC look for updates here. Each file is signed.\n")
        pathlib.Path(folder, description.name).write_bytes(description.read_bytes())
        pathlib.Path(folder, "releases.txt").write_text("\n".join([*announced, tag]) + "\n")
        git("add", "--all")
        git("commit", "-q", "-m", f"Announce {tag}")
        git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
        run("git", "worktree", "remove", "--force", folder)


def main():
    commands = {"plan": (plan, 1), "apply": (apply, 2), "inspect": (inspect, 3),
                "sign": (sign, 3), "check": (check, 3),
                "publish": (publish, 3), "gave-way": (gave_way, 1)}
    command, count = commands.get("".join(sys.argv[1:2]), (None, 0))
    arguments = sys.argv[2:]
    if not command or len(arguments) != count or command is not apply and arguments[0] not in SYSTEMS:
        sys.exit(__doc__)
    try:
        command(*arguments)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(f"{type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
