#!/usr/bin/env python3
"""Tests scripts/next_part.py. Usage: scripts/test_next_part.py"""

import next_part


def job(name, *conclusions):
    steps = [{'name': 'Prepare', 'conclusion': 'success'}]
    steps += [{'name': f'Compile part {number} of 4', 'conclusion': conclusion}
              for number, conclusion in enumerate(conclusions, 1)]
    return {'name': name, 'steps': steps}


jobs = [
    job('compile (0)', 'success', 'success', 'success', 'success'),
    job('build / compile (1)', 'success', None, None, None),
    job('compile (2)', None, None, None, None),
    {'name': 'compile (3)', 'steps': None},
    job('compile (9)', 'success', None, None, None),
    job('finish', 'success', None, None, None),
]
count = next_part.finished(jobs, 4)
assert count == [4, 1, 0, 0], count


def options(count, own, helped=()):
    seen = []
    next_part.choose(count, own, set(helped), lambda items: seen.extend(items) or items[0])
    return seen


# First the machines that have finished nothing, but never one's own share.
assert options(count, 0) == [(share, part) for share in (2, 3) for part in range(4)]
assert options(count, 2) == [(3, part) for part in range(4)]
# Then the parts that nobody has started, then the rest, then nothing.
assert options([4, 1, 2, 4], 0) == [(1, 2), (1, 3), (2, 3)]
assert options([4, 1, 2, 4], 0, [(1, 2), (1, 3), (2, 3)]) == [(1, 1), (2, 2)]
assert options([4, 3, 4, 4], 0) == [(1, 3)]
assert options([4, 4, 4, 4], 0) == []
assert next_part.choose([4, 4], 0, set()) is None
print('ok')
