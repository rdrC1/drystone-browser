#!/usr/bin/env python3
"""Packs public lists of dangerous sites into the two files that the app downloads.

    scripts/pack_danger_list.py pack <folder>    makes the files in folder/new and folder/sites,
                                                 which hold the last ones
    scripts/pack_danger_list.py check <folder>   are these complete files?
    scripts/pack_danger_list.py age <folder>     fails if the largest list stopped changing

sites.bin has everything and is made again when there is a new version of the largest list. new.bin
is small: it has what the lists that change all day added in the last days, so that the app can
fetch it often. Most dangerous sites are only used for hours.

Each entry stands for a domain and all its subdomains. Left out are popular sites, because a
mistake there would warn many people, and domains such as github.io, where every subdomain belongs
to somebody else.

Both files are compressed with zlib. Inside, with numbers in big-endian order:
    8 bytes    "DRYSITE1"
    8 bytes    time of the list, in seconds since 1970
    4 bytes    number of entries
    65537 * 4  index: how many entries have a hash that starts with less than these 16 bits
    entries    4 bytes each: bits 16 to 47 of the SHA-256 hash of the domain, sorted
    32 bytes   SHA-256 of everything before
"""

import calendar
import hashlib
import io
import json
import lzma
import pathlib
import re
import struct
import sys
import time
import urllib.request
import zipfile
import zlib

LARGEST = ("https://raw.githubusercontent.com/hagezi/dns-blocklists/main/"
           "wildcard/tif-onlydomains.txt")
# These change all day. The number is the fewest entries that can be right.
OTHERS = {
    "cert-pl": ("https://hole.cert.pl/domains/v2/domains.txt", 40_000),
    "metamask": ("https://raw.githubusercontent.com/MetaMask/eth-phishing-detect/main/src/"
                 "config.json", 40_000),
    "phishdestroy": ("https://raw.githubusercontent.com/phishdestroy/destroylist/main/list.txt",
                     80_000),
}
# With words that they must have, so that we notice a change. The list of CERT Polska has none.
LICENCES = {
    "LICENSE": ("https://raw.githubusercontent.com/hagezi/dns-blocklists/main/LICENSE",
                b"GNU GENERAL PUBLIC LICENSE"),
    "LICENSE-metamask": ("https://raw.githubusercontent.com/MetaMask/eth-phishing-detect/main/"
                         "LICENSE", b"Do whatever you like with the original work"),
    "LICENSE-phishdestroy": ("https://raw.githubusercontent.com/phishdestroy/destroylist/main/"
                             "LICENSE", b"MIT License"),
}
POPULAR = "https://tranco-list.eu/top-1m.csv.zip"
SUFFIXES = "https://publicsuffix.org/list/public_suffix_list.dat"
# Always on the list, so that anyone can see the warning without visiting a dangerous site. It is
# reserved for examples and nobody needs it.
TEST_DOMAIN = "example.net"

# Many unrelated sites are under these names, and a list can have the name itself.
SHARED = {"fb-app.hu", "joomlaportal.hu", "matav.hu"}

DAY = 24 * 3600
MAGIC = b"DRYSITE1"
POPULAR_SITES = 100_000
ENTRIES = {"sites": (300_000, 3_000_000), "new": (1, 1_000_000)}
# A larger change from one day to the next is probably a mistake at the source.
MAX_CHANGE = 0.3
# The app refuses longer files.
MAX_BYTES = 16 * 1024 * 1024
MAX_AGE = 3 * DAY
# The app may use a sites.bin that is a week old, see DangerListJob.
NEW_FOR = 8 * DAY
# A list that cannot be fetched is used this long in its last version.
KEEP_FOR = 14 * DAY
DOMAIN = re.compile(r"(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z0-9-]{2,63}")


def fetch(url, length=-1):
    """Returns a file from the internet, or only its first bytes."""
    request = urllib.request.Request(url, headers={"User-Agent": "Drystone list packer"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:
                return answer.read(length)
        except OSError:
            if attempt == 3:
                raise
            time.sleep(10 * 2**attempt)


def read_domains(lines):
    """Returns the domains in a list. Few other lines are fine, such as an address with a path."""
    lines = [line.strip().lower() for line in lines]
    entries = [line for line in lines if line and not line.startswith("#")]
    domains = {entry for entry in entries if DOMAIN.fullmatch(entry)}
    if len(domains) < 0.9 * len(entries):
        raise ValueError(f"{len(entries) - len(domains)} of {len(entries)} lines are no domains")
    return domains


def read_time(text):
    """Returns the time that the largest list gives in its first lines."""
    header = re.search(r"^# Last modified: (.+) UTC$", text, re.M)
    if not header:
        raise ValueError("The list does not say how old it is")
    return calendar.timegm(time.strptime(header[1], "%d %b %Y %H:%M"))


def read_other(name, text):
    lines = json.loads(text)["blacklist"] if name == "metamask" else text.splitlines()
    domains = read_domains(lines)
    if len(domains) < OTHERS[name][1]:
        raise ValueError(f"Only {len(domains)} entries")
    return domains


def read_popular(archive):
    with zipfile.ZipFile(io.BytesIO(archive)) as file:
        rows = file.read(file.namelist()[0]).decode().split()
    sites = {row.split(",")[1] for row in rows[:POPULAR_SITES]}
    if len(sites) != POPULAR_SITES:
        raise ValueError("The list of popular sites is too short")
    return sites


def read_suffixes(text):
    lines = [line.strip() for line in text.splitlines()]
    rules = [line for line in lines if line and not line.startswith(("//", "!"))]
    names = {rule.removeprefix("*.").encode("idna").decode() for rule in rules}
    if len(names) < 8000:
        raise ValueError("The list of public suffixes is too short")
    return names


def shorten(name):
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:6], "big")


def pack(domains, made, left_out=frozenset()):
    """Makes the file. No name that is left out can be found in it."""
    hashes = {shorten(name) for name in domains} - {shorten(name) for name in left_out}
    hashes = sorted(hashes | {shorten(TEST_DOMAIN)})
    counts = [0] * 65537
    for value in hashes:
        counts[(value >> 32) + 1] += 1
    for i in range(65536):
        counts[i + 1] += counts[i]
    body = b"".join((MAGIC, struct.pack(">QI", made, len(hashes)),
                     struct.pack(">65537I", *counts),
                     struct.pack(f">{len(hashes)}I", *(v & 0xFFFFFFFF for v in hashes))))
    return body + hashlib.sha256(body).digest()


def read_packed(path):
    unpacker = zlib.decompressobj()
    try:
        data = unpacker.decompress(path.read_bytes(), MAX_BYTES + 1)
    except zlib.error as error:
        raise ValueError(f"{path.name} is damaged") from error
    if len(data) > MAX_BYTES or not unpacker.eof or unpacker.unused_data:
        raise ValueError(f"{path.name} is too long or cut off")
    return data


def read_header(data):
    """Returns the time and the number of entries of a packed file, or raises an error."""
    made, count = struct.unpack_from(">QI", data, 8)
    if (data[:8] != MAGIC or len(data) != 20 + 65537 * 4 + 4 * count + 32
            or hashlib.sha256(data[:-32]).digest() != data[-32:]):
        raise ValueError("The file is damaged")
    return made, count


def read_hashes(data):
    """Returns what pack() stored of the domains."""
    _, count = read_header(data)
    index = struct.unpack_from(">65537I", data, 20)
    entries = struct.unpack_from(f">{count}I", data, 20 + 65537 * 4)
    return {bucket << 32 | entries[i]
            for bucket in range(65536) for i in range(index[bucket], index[bucket + 1])}


def fetch_others(kept):
    """Returns the text and time of each list that changes all day.

    A list that cannot be fetched or read comes from the folder with the last ones.
    """
    times = kept / "times.json"
    times = json.loads(times.read_text()) if times.is_file() else {}
    texts = {}
    for name, (url, _) in OTHERS.items():
        try:
            text = fetch(url).decode()
            read_other(name, text)
            texts[name] = text, int(time.time())
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"::warning::{name}: {error}")
            if time.time() - times.get(name, 0) < KEEP_FOR:
                old = lzma.decompress((kept / f"{name}.txt.xz").read_bytes()).decode()
                texts[name] = old, times[name]
    return texts


def add_new(domains, known, before, now):
    """Returns the domains that are new, each with the time when it was first seen."""
    new = {}
    for name in domains:
        if name in before:
            if now - before[name] < NEW_FOR:
                new[name] = before[name]
        elif shorten(name) not in known:
            new[name] = now
    return new


def write_new(folder, domains, known, left_out):
    text = folder / "new.txt"
    before = {}
    if text.is_file():
        rows = [line.split() for line in text.read_text().splitlines()]
        before = {name: int(seen) for name, seen in rows}
    now = int(time.time())
    new = add_new(domains, known, before, now)
    data = pack(new, now, left_out)
    check_content("new", data)
    text.write_text("".join(f"{name} {seen}\n" for name, seen in sorted(new.items())))
    (folder / "new.bin.z").write_bytes(zlib.compress(data, 9))
    print(f"new.bin: {len(new)} domains, {len(new.keys() - before.keys())} of them since the "
          f"last time, {len(data)} bytes")


def write_sites(folder, others, left_out, last):
    text = fetch(LARGEST).decode()
    made = read_time(text)
    domains = read_domains(text.splitlines()).union(
        *(read_other(name, other) for name, (other, _) in others.items()))
    found = len(domains)
    domains -= left_out
    data = pack(domains, made, left_out)
    count = check_content("sites", data)
    if last:
        _, before = read_header(last)
        if abs(count - before) > MAX_CHANGE * before:
            raise ValueError(f"{count} entries after {before} in the last list")
    licences = {}
    for name, (url, words) in LICENCES.items():
        licences[name] = fetch(url)
        if words not in licences[name]:
            raise ValueError(f"{name} is another licence now")

    for old in folder.iterdir():
        old.unlink()
    (folder / "sites.bin.z").write_bytes(zlib.compress(data, 9))
    for name, licence in licences.items():
        (folder / name).write_bytes(licence)
    # The licence of the largest list asks for the readable form as well.
    (folder / "hagezi.txt.xz").write_bytes(lzma.compress(text.encode()))
    for name, (other, _) in others.items():
        (folder / f"{name}.txt.xz").write_bytes(lzma.compress(other.encode()))
    (folder / "times.json").write_text(json.dumps({name: at for name, (_, at) in others.items()}))
    print(f"sites.bin: {found} domains on the lists, {found - len(domains)} left out, "
          f"{len(data)} bytes")


def make(folder):
    sites, new = pathlib.Path(folder) / "sites", pathlib.Path(folder) / "new"
    last = sites / "sites.bin.z"
    last = read_packed(last) if last.is_file() else None
    others = fetch_others(sites)
    left_out = (read_popular(fetch(POPULAR)) | read_suffixes(fetch(SUFFIXES).decode())
                | SHARED)
    # Without a sites.bin everything goes there and nothing counts as new.
    changing = set().union(*(read_other(name, text) for name, (text, _) in others.items()))
    known = read_hashes(last) if last else {shorten(name) for name in changing}
    write_new(new, changing - left_out, known, left_out)
    try:
        before = read_header(last)[0] if last else 0
        if read_time(fetch(LARGEST, 4096).decode()) > before or before > time.time() + DAY:
            write_sites(sites, others, left_out, last)
    except (OSError, ValueError) as error:
        # The small file goes out all the same.
        print(f"::warning::The large file stays as it was: {error}")
        if not last:
            raise


def check_content(name, data):
    """Returns the number of entries."""
    made, count = read_header(data)
    if made > time.time() + DAY:
        raise ValueError(f"{name}.bin: made in the future")
    fewest, most = ENTRIES[name]
    if not fewest <= count <= most:
        raise ValueError(f"{name}.bin: {count} entries cannot be right")
    return count


def check(folder):
    for name in ENTRIES:
        data = read_packed(pathlib.Path(folder) / name / f"{name}.bin.z")
        count = check_content(name, data)
        made = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(read_header(data)[0]))
        print(f"{name}.bin: {count} entries, made at {made}")


def check_age(folder):
    made, _ = read_header(read_packed(pathlib.Path(folder) / "sites" / "sites.bin.z"))
    if time.time() - made > MAX_AGE:
        raise ValueError(f"The large file is {(time.time() - made) / DAY:.1f} days old")


if __name__ == "__main__":
    {"pack": make, "check": check, "age": check_age}[sys.argv[1]](sys.argv[2])
