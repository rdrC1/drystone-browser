#!/usr/bin/env python3
"""Tests a PC build of Drystone.

    desktop/test/run.py <browser program> [--quick] [--online] [--only a,b] [--out folder]
    desktop/test/run.py <stock Chromium of the same version> --selftest

Run as a normal user (the sandbox does not work as root), on Linux under a display, for example
xvfb-run. Prints one line for every test that did not pass and writes all results to out/report.txt.
--selftest breaks the browser on purpose and requires every test to fail.
"""

import argparse
import pathlib
import sys
import tempfile
import time
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import harness  # noqa: E402
import tests  # noqa: E402


class Env:
    pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("browser")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--version", default="159.0.8154")
    parser.add_argument("--out", default="test-results")
    options = parser.parse_args()

    out = pathlib.Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = harness.serve(harness.Pages)
    lines, bad = [], 0
    for test in tests.TESTS:
        if options.only and test.name not in options.only.split(","):
            continue
        if options.quick and not test.quick:
            continue
        if test.online and not options.online:
            continue
        env = Env()
        env.browser = str(pathlib.Path(options.browser).resolve())
        env.work = tempfile.mkdtemp(prefix=f"{test.name}-", dir=out.resolve())
        env.version = options.version
        env.extra = []
        env.port = pages.server_address[1]
        env.proxy = harness.Proxy(test.online)
        env.browsers = []

        def start(*args, env=env, **kw):
            env.browsers.append(harness.Browser(env, args, **kw))
            return env.browsers[-1]

        env.start = start
        env.url = lambda path, host="a.test", env=env: f"http://{host}:{env.port}/{path}"
        if options.selftest and test.sabotage:
            test.sabotage(env)
        began = time.monotonic()
        try:
            note = test.run(env) or ""
            result = "PASS"
        except harness.Failed as error:
            result, note = "FAIL", str(error)
        except Exception as error:
            result, note = "ERROR", repr(error)
            (pathlib.Path(env.work) / "traceback.txt").write_text(traceback.format_exc())
        finally:
            for browser in env.browsers:
                browser.kill() if browser.process.poll() is None else None
            env.proxy.shutdown()
        if options.selftest:
            # A broken browser has to be noticed.
            good = result == "FAIL"
            result = "CAUGHT" if good else "MISSED"
        else:
            good = result == "PASS"
        bad += not good
        line = f"{result:6} {test.name} ({time.monotonic() - began:.0f} s) {note}"
        lines.append(line)
        if not good:
            print(line, flush=True)
    summary = f"{len(lines) - bad} of {len(lines)} " + ("caught" if options.selftest else "passed")
    (out / "report.txt").write_text("\n".join([*lines, summary]) + "\n")
    print(summary)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
