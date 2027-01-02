#!/usr/bin/env python3
"""Runs a build on one machine, and stops it early if it turns out to be work for many.

Usage: scripts/small_build.py <command...>
How much there is to do is only known once the build has made its generated files again: a changed
template can touch thousands of files, or none. Ends with 75 if it stopped the build.
"""

import os
import re
import signal
import subprocess
import sys
import time

# After this many seconds, at most so many steps may be left. One machine compiles about 17 of
# Blink's files in a minute, and joining the app takes a few minutes on top.
PATIENCE = 8 * 60
MOST = 500
TOO_BIG = 75
PROGRESS = re.compile(r'(?:\x1b\[[0-9;]*m)*\[(\d+)/(\d+)\]')


def too_big(line, seconds, patience=PATIENCE, most=MOST):
    progress = PROGRESS.match(line)
    return bool(progress) and seconds > patience and int(progress[2]) - int(progress[1]) > most


def main(command):
    start = time.monotonic()
    stopped = False
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          errors='replace', start_new_session=True) as build:
        for line in build.stdout:
            print(line, end='', flush=True)
            if not stopped and too_big(line, time.monotonic() - start):
                stopped = True
                print('Too much for one machine.', flush=True)
                # autoninja starts the real build as a child, which has to hear it, too.
                os.killpg(build.pid, signal.SIGINT)
    return TOO_BIG if stopped else build.returncode


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
