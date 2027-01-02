# Drystone

Drystone is an open-source web browser for Android, based on Chromium. It has no Google sign-in, usage
reports or tracking, blocks Chromium's own requests to Google except for a short, documented list, and
works with the password manager you choose.

**[Download the latest release](https://github.com/rdrC1/drystone-browser/releases/latest)** ·
[Help](docs/help.md) · [Privacy policy](PRIVACY.md) · [Terms of use](TERMS.md) ·
[Report a problem](https://github.com/rdrC1/drystone-browser/issues)

## Features

- **Private by default.** No account, sync, analytics or crash reports. DuckDuckGo is the default
  search engine, and search suggestions are off. Both can be changed.
- **Few connections to Google.** [Google addresses in the app](docs/google-addresses.md) lists every
  Google address in the app and its purpose.
- **Your password manager.** Passwords and passkeys are handled by the Android password manager you
  choose, such as Bitwarden.
- **Stronger isolation.** Every site runs in its own process, except on phones with little memory.
  Sites you have not used before run with limited JavaScript optimisation for about a day, and WebGPU
  is off. The last two can be changed in the settings.
- **Warnings about dangerous sites.** Pages are compared with public lists on the phone, without
  sending any address.
- **Dark websites.** Light websites are darkened when the browser is dark, and a pitch black theme is
  available for OLED screens.
- **Automatic updates.** Drystone updates itself from the releases of this repository.

## Installation

Drystone requires Android 10 or later on a 64-bit ARM phone, which includes nearly all current phones.

1. Open the [latest release](https://github.com/rdrC1/drystone-browser/releases/latest) on your phone
   and download `Drystone.apk`.
2. Open the file. Android asks whether your browser may install apps; this is needed once.
3. Drystone then [keeps itself up to date](#updates).

### Verifying the download

`SHA256SUMS` in each release contains the checksums of the app files. All releases are signed with the
same key. `apksigner verify --print-certs Drystone.apk` must show this SHA-256 certificate digest:

    5aaca47977677f788bc4a35eca76db37688341b86f97f68115f459fe58c2a1b5

## Known limitations

- Google Password Manager does not offer passkeys in Drystone, because Google has to approve each
  browser. Other password managers can. Some ask you to trust Drystone first, and some refuse browsers
  they do not know.
- Drystone cannot translate pages, because Chromium's translation sends their text to Google.
- There is no sync between devices.

## Updates

Drystone checks this repository for a new release about every six hours, downloads it over an unmetered
connection such as Wi-Fi, and installs it while the phone is not in use. On Android 12 and later, this
requires a one-time permission. Earlier versions of Android ask before each update. Android rejects
any update that is signed with a different key or is older than the installed version.

To install downloaded updates as soon as you swipe the app away, turn on **Settings > About Drystone >
Updates > Update when I close Drystone** (Android 12 and later).

New stable versions of Chromium are detected several times a day, then built, signed, tested and
published automatically. [Releases](docs/releasing.md) describes the process.

## Warnings about dangerous sites

Drystone compares each page with about 1.2 million entries from four public lists. The comparison
happens on the phone, and you can continue past a warning.

These lists offer basic protection and miss most new sites. In a test on 26 December 2026, the lists of
the previous evening contained 21% of 131 phishing hosts that the OpenPhish feed added overnight.
[About the lists](safe_browsing/about-the-list.md) describes the sources and their licences.

## Building

The repository contains only the changes to Chromium, not Chromium itself. You need x86-64 Ubuntu 24.04
with at least 16 GB of memory and 70 GB of free disk space.

    scripts/prepare.sh ~/drystone-work
    scripts/build.sh ~/drystone-work

This produces a test app with the ID `io.github.rdrc1.drystone.test`, signed with Chromium's public test
key. It can be installed next to the released app and does not receive updates.

| Path | Contents |
| --- | --- |
| `chromium-version.txt` | The Chromium version in use |
| `args.gn` | Build settings |
| `speed-profile.txt` | The profile used to optimise the build for speed |
| `patches/` | Changes to Chromium, [described here](docs/patches.md) |
| `updater/`, `safe_browsing/`, `dark/` | Drystone's own components: updates, warnings about dangerous sites, dark theme |
| `icons/` | The icons, and the script that draws them |
| `scripts/` | Build, test and release scripts. Each file starts with a description |
| `tools/signing-key.html` | Offline page that creates and checks a signing key |
| `.github/workflows/` | Automatic builds, tests and releases |

## Contributing

Bug reports and pull requests are welcome. Please report security vulnerabilities privately, as described
in the [security policy](SECURITY.md).

## Licence

Drystone's own code is available under the [BSD 3-Clause licence](LICENSE), the same licence as Chromium.
Patches are available under the licence of the files they change. Most of these are under the same BSD
licence, with the following exceptions:

- `style_adjuster.cc`, `style_engine.cc` and `computed_style.h` in `third_party/blink` are under the
  [GNU Lesser General Public License](LICENSES/LGPL-2.1.txt), version 2 or later.
- Five other files in `third_party/blink` are under a [2-clause BSD licence](LICENSES/BSD-2-Clause.txt),
  which lists them.
- `patches/ffmpeg/` changes FFmpeg, which is under the
  [GNU Lesser General Public License](LICENSES/LGPL-2.1.txt), version 2.1 or later.

The app contains further open-source components. Their licences are listed in the app at
`chrome://credits`. The source code of a release consists of this repository at the tag of the release
and the Chromium version in `chromium-version.txt`, which `scripts/prepare.sh` downloads and combines.

Drystone is an independent project and is not affiliated with, endorsed by or sponsored by Google.
Chromium, Chrome, Google and Android are trademarks of Google LLC.
