# Updater for PC

One small program in Go, apart from the browser. It looks for updates, checks them, and starts the
browser. On Windows it has never met a real build of Drystone, only stand-ins. There is no key and no release, so a normal build
refuses every update and does not ask for any.

## How an update gets in

1. A description for each system lies on the branch `pc-updates`: version, file, size, SHA-256. It is
   signed with Ed25519. Without a signature by one of the keys in `internal/config`, nothing happens.
2. It must be newer than the installed version, and not older than any version announced before with
   the same key. Per key, because whoever steals one could announce an enormous version to stop all
   updates. The other key can still repair that.
3. The file comes from the releases of this repository. Size and checksum must match.
4. It is unpacked beside the running version. Links, and names outside the folder, are refused.
5. The new version has to start, report the right number, and show a page with an empty profile. Its
   own updater has to find the newest version, otherwise it could never be replaced. If the installed
   version can't show the page either, the test is at fault, and the update goes on.
6. The link `current` changes to the new version in one step. It is used from the next start.

If a new version crashes twice within a minute of its first starts, the one before it starts again, and the
broken version is not installed a second time. Only starts without a page count, and the older version
starts without one: a bad page must not be able to bring it back or reach it. Databases that the older browser would delete come
back from a copy made before the first start. Crashes after a minute, and a window that stays empty,
do not lead back.

On Linux, a user timer of systemd runs it every hour, and it asks every 6 to 8 hours. Without
systemd, it runs while the browser does, and ends a few seconds after it: a download goes on at the
next start, an installation is finished first. Requests say nothing about the computer.

## Folder of an installation (Linux)

| Path | What it is |
| --- | --- |
| `drystone` | The launcher: a link to the updater |
| `updater/` | The updater |
| `versions/<version>/` | The browser. The previous version stays |
| `current` | Link to the version that starts |
| `state/` | What the updater remembers |

## What differs on Windows

Chromium's own installer puts a version into place, beside a running one if necessary, so a version can
only be tested after that. If it fails, the installer of the version before runs with `--allow-downgrade`.
That is why `Updater\state\installers` keeps the installer of the current version. For somebody who
installed Drystone by hand, the first check downloads it once more.

`%LOCALAPPDATA%\Drystone\Updater\` holds `drystone-updater.exe` and `state\`. A task of Windows runs it
every hour, without an administrator. If Windows refuses the task, it runs at each sign-in. It uses the
proxy settings of Windows, also automatic ones, but can't sign in to a proxy.

Shortcuts and links start `chrome.exe` directly, so there is no launcher. What the browser and its
installer have to do:

1. The installer writes its version to `pv` in `HKCU\Software\Drystone`. It puts `drystone-updater.exe`
   into `Application\<version>\`, and runs it from there with `--register` after an installation, and with
   `--unregister` before it removes Drystone.
2. `chrome.exe` looks for `Updater\state\unproven-<its version>` when it starts as the browser, before it
   changes the current folder. If the file is there and `DRYSTONE_STARTED` is not set, it runs
   `Updater\drystone-updater.exe start <its arguments, exactly as written>` and ends. If that program
   can't be started, it goes on. Starts that somebody waits for, such as `--uninstall`, always go on.
   If `Updater\drystone-updater.exe` is missing, it runs
   `Application\<version>\drystone-updater.exe --repair`, which puts it back unless an update is at it.
3. It removes `DRYSTONE_STARTED` from its environment, so that a restarted browser comes back here.

For Windows, the updater is built with `-ldflags="-s -w -H=windowsgui"`. Otherwise a black window appears.

The patch `desktop/patches/windows/0203-start-new-versions-with-the-updater.patch` does 2 and 3. The
installer's part is not done yet.

The updater then copies the databases, starts the browser, and watches it for a minute, as on Linux.

## Signing

`go run ./cmd/drystone-sign sign linux-x64 <version> <tag> <file>` prints the signed description. The
key comes from `PC_SIGNING_KEY`. `tools/pc-signing-key.html` makes the two keys. They have nothing to
do with the key of the phone app.

## Tests

`go test ./...` takes seconds. `test/real.py <package.tar.xz> <folder>` updates a real package with
throwaway keys, under `xvfb-run` and as an ordinary user. With the folder of a newer Chrome as the
third argument, it also goes back from that version.

On Windows, the tests use a copy of themselves as installer, browser and updater, with a real registry, a
real task and real processes. The test of the proxy settings changes them, so it only runs on GitHub.

`vendor/` holds [ulikunitz/xz](https://github.com/ulikunitz/xz) 0.5.18 (BSD licence), which unpacks
the Linux package.
