#!/usr/bin/env python3
"""Lists the files that the machines of a split build compile, for scripts/compile_share.sh.

Usage: siso query graph -C out/release | scripts/list_objects.py <file with all inputs of the app>

About thirty of the 72,000 files need a generator that is itself compiled from thousands of files,
such as V8's mksnapshot. A machine that got one of them would compile thousands of files that other
machines compile as well. They are left out, and scripts/finish.sh compiles them, when everything
they need is there.
"""

import json
import sys

# The most files that another one may need before it. Many of them need 1,131 for V8's code.
MOST = 1200
INPUTS = ('inputs', 'implicit_inputs', 'order_only_inputs')


def read_graph(lines, wanted):
    """Which step makes each file, and what each step needs."""
    maker, needs = {}, []
    for line in lines:
        step = json.loads(line)
        made = [step['output'], *step.get('extra_outputs', [])]
        if any(file in wanted for file in made):
            maker.update(dict.fromkeys(made, len(needs)))
            needs.append([file for kind in INPUTS for file in step.get(kind, [])])
    needs = [{maker[file] for file in files if file in maker} for files in needs]
    return maker, needs


def count_needed(objects, maker, needs):
    """How many other objects each one needs before it, directly or not."""
    number = {maker[name]: position for position, name in enumerate(objects)}
    # One bit for each object. Most steps need the same ones as another, so keep each set once.
    known, sets = {}, {}
    for start in number:
        stack = [(start, False)]
        while stack:
            step, ready = stack.pop()
            if step in known:
                continue
            if not ready:
                stack.append((step, True))
                stack += [(other, False) for other in needs[step] if other not in known]
                continue
            needed = 0
            for bits in {id(known[other]): known[other] for other in needs[step]}.values():
                needed |= bits
            if step in number:
                needed |= 1 << number[step]
            known[step] = sets.setdefault(needed, needed)
    return [known[maker[name]].bit_count() - 1 for name in objects]


def main():
    with open(sys.argv[1], encoding='utf-8') as file:
        wanted = set(file.read().splitlines())
    objects = sorted(name for name in wanted if name.endswith('.o'))
    maker, needs = read_graph(sys.stdin, wanted)
    counts = count_needed(objects, maker, needs)
    for name, count in zip(objects, counts):
        if count <= MOST:
            print(name)
        else:
            print(f'Left to the last job, needs {count} others: {name}', file=sys.stderr)


if __name__ == '__main__':
    main()
