#!/usr/bin/env python3
"""Lets a build continue from the output folder of an earlier one, so that it only redoes what changed.

    scripts/reuse.py remember <work folder>   writes the checksum of every source file to out/release
    scripts/reuse.py date <work folder>       dates the source files for the build

The build decides by a file's date whether it changed. A fresh download has only new dates, which
would redo everything. So files that still have the checksum from the earlier build get a fixed old
date, and all others today's. Without an earlier build, all get the old date: scripts/configure.sh.
"""

import concurrent.futures
import hashlib
import os
import pathlib
import stat
import sys

# 2020-01-01. The shared compiler module contains the dates, so it has to be the same everywhere.
OLD = 1577836800
LIST = 'out/release/drystone-sources.txt'


def files(source):
    """All files and links of the source, without git's own and without what the build makes."""
    stack = [source]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name != '.git' and entry.path != f'{source}/out':
                        stack.append(entry.path)
                elif entry.name != '.git':
                    yield entry.path


def checksum(path):
    status = os.lstat(path)
    if stat.S_ISLNK(status.st_mode):
        return 'link ' + hashlib.blake2b(os.readlink(path).encode()).hexdigest()[:40]
    with open(path, 'rb') as file:
        digest = hashlib.file_digest(file, 'blake2b').hexdigest()[:40]
    return ('program ' if status.st_mode & 0o100 else 'file ') + digest


def checksums(paths):
    return [(path, checksum(path)) for path in paths]


def read_all(source):
    paths = sorted(files(source))
    parts = [paths[start:start + 2000] for start in range(0, len(paths), 2000)]
    with concurrent.futures.ProcessPoolExecutor() as pool:
        return {path[len(source) + 1:]: value
                for part in pool.map(checksums, parts) for path, value in part}


def remember(source):
    now = read_all(source)
    target = pathlib.Path(source, LIST)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(''.join(f'{value} {name}\n' for name, value in sorted(now.items())),
                      encoding='utf-8', errors='surrogateescape')
    print(f'{len(now)} source files')


def date(source):
    before = {}
    known = pathlib.Path(source, LIST)
    if known.exists():
        for line in known.read_text(encoding='utf-8', errors='surrogateescape').split('\n')[:-1]:
            kind, digest, name = line.split(' ', 2)
            before[name] = f'{kind} {digest}'
    now = read_all(source) if before else dict.fromkeys(
        path[len(source) + 1:] for path in files(source))
    changed = [name for name, value in now.items() if before and before.get(name) != value]
    for name in now.keys() - set(changed):
        os.utime(f'{source}/{name}', (OLD, OLD), follow_symlinks=False)
    for name in changed:
        os.utime(f'{source}/{name}', follow_symlinks=False)
    gone = before.keys() - now.keys()
    if before:
        print(f'{len(now)} source files, {len(changed)} new or changed, {len(gone)} gone')
        for name in sorted(changed)[:100]:
            print(f'  {name}')


if __name__ == '__main__':
    commands = {'remember': remember, 'date': date}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]](os.path.realpath(sys.argv[2]) + '/src')
