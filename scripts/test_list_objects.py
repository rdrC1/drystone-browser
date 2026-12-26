#!/usr/bin/env python3
"""Tests scripts/list_objects.py. Usage: scripts/test_list_objects.py"""

import json

import list_objects

GRAPH = [
    # A generator made from two files, and the file made with it.
    {'output': 'a.o', 'rule': 'cxx', 'inputs': ['a.cc']},
    {'output': 'b.o', 'rule': 'cxx', 'inputs': ['b.cc'], 'order_only_inputs': ['stamp']},
    {'output': 'tool', 'rule': 'link', 'inputs': ['a.o', 'b.o'], 'extra_outputs': ['tool.map']},
    {'output': 'gen.h', 'rule': 'action', 'implicit_inputs': ['tool']},
    {'output': 'c.o', 'rule': 'cxx', 'inputs': ['c.cc'], 'implicit_inputs': ['gen.h', 'a.o']},
    # The same again through a file that a step only makes on the side.
    {'output': 'd.o', 'rule': 'cxx', 'inputs': ['d.cc'], 'order_only_inputs': ['tool.map', 'c.o']},
    {'output': 'stamp', 'rule': 'phony'},
    # Not part of the app.
    {'output': 'test.o', 'rule': 'cxx', 'inputs': ['c.o']},
]
wanted = {'a.o', 'b.o', 'c.o', 'd.o', 'tool', 'tool.map', 'gen.h', 'stamp', 'a.cc'}
objects = ['a.o', 'b.o', 'c.o', 'd.o']
maker, needs = list_objects.read_graph(map(json.dumps, GRAPH), wanted)
assert 'test.o' not in maker
assert list_objects.count_needed(objects, maker, needs) == [0, 0, 2, 3]
print('ok')
