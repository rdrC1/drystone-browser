# Updater for PC

One small program in Go, apart from the browser. It looks for updates, checks them, and starts the
browser. Linux works, Windows is not written yet. There is no key and no release, so a normal build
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
systemd, it runs while the browser does. Requests say nothing about the computer.

## Folder of an installation

| Path | What it is |
| --- | --- |
| `drystone` | The launcher: a link to the updater |
| `updater/` | The updater |
| `versions/<version>/` | The browser. The previous version stays |
| `current` | Link to the version that starts |
| `state/` | What the updater remembers |

## Signing

`go run ./cmd/drystone-sign sign linux-x64 <version> <tag> <file>` prints the signed description. The
key comes from `PC_SIGNING_KEY`. `tools/pc-signing-key.html` makes the two keys. They have nothing to
do with the key of the phone app.

## Tests

`go test ./...` takes seconds. `test/real.py <package.tar.xz> <folder>` updates a real package with
throwaway keys, under `xvfb-run` and as an ordinary user. With the folder of a newer Chrome as the
third argument, it also goes back from that version.

`vendor/` holds [ulikunitz/xz](https://github.com/ulikunitz/xz) 0.5.18 (BSD licence), which unpacks
the Linux package.
