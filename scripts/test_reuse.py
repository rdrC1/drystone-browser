#!/usr/bin/env python3
"""Tests scripts/reuse.py. Usage: scripts/test_reuse.py"""

import os
import pathlib
import tempfile
import time

import reuse

with tempfile.TemporaryDirectory() as folder:
    source = pathlib.Path(folder, 'src')
    for name in ('a', '.git', 'b/.git', 'b/out', 'out/release'):
        (source / name).mkdir(parents=True)
    for name in ('a/same', 'a/other', 'a/program', 'a/gone', 'a/with space é', 'b/out/kept',
                 '.git/index', 'b/.git/index', 'out/release/app'):
        (source / name).write_text(name)
    (source / 'a/link').symlink_to('same')
    (source / 'a/turned').symlink_to('same')

    def old():
        """Names of the files with the fixed old date."""
        return {path.relative_to(source).as_posix() for path in source.rglob('*')
                if (path.is_symlink() or path.is_file()) and path.lstat().st_mtime == reuse.OLD}

    everything = {'a/same', 'a/other', 'a/program', 'a/gone', 'a/with space é', 'b/out/kept',
                  'a/link', 'a/turned'}
    # Without an earlier build, all source files look old, but not git's files or the output.
    reuse.date(str(source))
    assert old() == everything, old()

    # A fresh download with some changes. The size of "other" stays the same.
    reuse.remember(str(source))
    (source / 'a/other').write_text('a/OTHER')
    (source / 'a/program').chmod(0o755)
    (source / 'a/gone').unlink()
    (source / 'a/turned').unlink()
    (source / 'a/turned').symlink_to('other')
    (source / 'a/new').write_text('new')
    for path in source.rglob('*'):
        if not path.is_dir():
            os.utime(path, (1, 1), follow_symlinks=False)
    before = time.time() - 5
    reuse.date(str(source))
    assert old() == {'a/same', 'a/with space é', 'b/out/kept', 'a/link'}, old()
    for name in ('a/other', 'a/program', 'a/turned', 'a/new'):
        assert (source / name).lstat().st_mtime > before, name
print('ok')
