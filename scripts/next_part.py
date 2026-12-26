#!/usr/bin/env python3
"""Chooses the part that a machine compiles next once its own share is finished.

Usage: scripts/next_part.py <share, from 0> <number of shares> [<share>.<part> already helped with...]
Prints "<share> <part>", or nothing if there is nothing left to do.

Some of GitHub's machines take three times as long as others. Which ones is only known while
they work, so this reads from GitHub which steps of this build are finished. It needs GH_TOKEN,
GITHUB_REPOSITORY and GITHUB_RUN_ID. If GitHub doesn't answer, it guesses.
"""

import json
import os
import random
import re
import subprocess
import sys

PARTS = 4
JOB = re.compile(r'(?:^|/ )compile \((\d+)\)$')
STEP = re.compile(r'^Compile part (\d) of 4$')


def finished(jobs, shares):
    """How many of its own parts each machine has finished. They go in order."""
    count = [0] * shares
    for job in jobs:
        share = JOB.search(job['name'])
        if not share or int(share[1]) >= shares:
            continue
        steps = (STEP.match(step['name'])
                 for step in job.get('steps') or [] if step['conclusion'] == 'success')
        count[int(share[1])] = sum(1 for step in steps if step)
    return count


def choose(count, own, helped, choice=random.choice):
    """The other helpers can't be seen, so chance keeps them apart."""
    left = [(share, part) for share in range(len(count)) if share != own
            for part in range(count[share], PARTS) if (share, part) not in helped]
    # A machine that hasn't even finished its first part needs help most. Of the others, leave
    # out the part they are working on.
    best = ([item for item in left if count[item[0]] == 0]
            or [item for item in left if item[1] > count[item[0]]]
            or left)
    return choice(best) if best else None


def ask_github():
    path = (f'repos/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{os.environ["GITHUB_RUN_ID"]}'
            '/jobs?per_page=100')
    answer = subprocess.run(['gh', 'api', path], check=True, capture_output=True, timeout=60)
    return json.loads(answer.stdout)['jobs']


def main():
    own, shares = int(sys.argv[1]), int(sys.argv[2])
    helped = {tuple(map(int, item.split('.'))) for item in sys.argv[3:]}
    try:
        count = finished(ask_github(), shares)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'GitHub does not say what is finished: {error!r}', file=sys.stderr)
        count = [0] * shares
    print('Finished parts of each share:', *count, file=sys.stderr)
    item = choose(count, own, helped)
    if item:
        print(*item)


if __name__ == '__main__':
    main()
