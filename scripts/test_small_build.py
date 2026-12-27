#!/usr/bin/env python3
"""Tests scripts/small_build.py. Usage: scripts/test_small_build.py"""

import sys
import tempfile
import time

import small_build

assert not small_build.too_big('[10/9000] 1m S CXX a.o', 479)
assert small_build.too_big('[10/9000] 8m01s S CXX a.o', 481)
assert small_build.too_big('\x1b[1m[10/9000] 8m01s S CXX a.o', 481)
assert not small_build.too_big('[600/1100] 9m S CXX a.o', 540)
assert not small_build.too_big('ninja: Entering directory', 9999)

# A build that would go on forever is interrupted, as with Ctrl+C.
small_build.PATIENCE = 0
small_build.too_big.__defaults__ = (0, 500)
with tempfile.NamedTemporaryFile('w', suffix='.py') as script:
    script.write('import time\n'
                 'try:\n'
                 '    while True: print("[1/900] S CXX a.o", flush=True); time.sleep(0.1)\n'
                 'except KeyboardInterrupt: print("stopped cleanly", flush=True)\n')
    script.flush()
    start = time.monotonic()
    assert small_build.main([sys.executable, script.name]) == small_build.TOO_BIG
    assert time.monotonic() - start < 10
assert small_build.main([sys.executable, '-c', 'print("[1/20] S")']) == 0
assert small_build.main([sys.executable, '-c', 'raise SystemExit(3)']) == 3
print('ok')
