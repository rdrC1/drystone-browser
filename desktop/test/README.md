# Tests of the PC builds

    desktop/test/run.py <browser program> --online

Run as a normal user under a display (`xvfb-run`), with `python3`, `xdotool` and `xprop` installed.
Only failures are printed; `test-results/report.txt` has every result. `--quick` runs the checks for a
broken build only, which take under a minute.

Every test must be able to fail: `--selftest` with a stock Chromium of the same version breaks the
browser on purpose, and every test has to notice.

`distro.sh` installs a package with its `install.sh` on a fresh system (a Fedora or Ubuntu container),
runs the tests on the installed copy and removes it again.

Linux only so far: the keyboard input and the window check need X11.
