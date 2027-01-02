# Drystone

The goal: a Chromium browser for Android without Google's sign-in, usage reports and tracking.
Passwords and passkeys go to whichever password manager the phone uses.

**Status: early.** Please report what doesn't work.

## Install

You need Android 10 or newer on a 64-bit ARM phone, which nearly all current phones are.

1. Open the [newest release](https://github.com/rdrC1/drystone-browser/releases/latest) on the phone
   and download `Drystone.apk`.
2. Open the file. Android asks once whether your browser may install apps.
3. From then on Drystone [updates itself](#updates).

Every release is signed with the same key. This is the SHA-256 of its certificate, which
`apksigner verify --print-certs Drystone.apk` shows as well:

    5aaca47977677f788bc4a35eca76db37688341b86f97f68115f459fe58c2a1b5

[Help](docs/help.md) says what is different from other browsers. Google Password Manager doesn't
offer passkeys in Drystone yet. Others, such as Bitwarden, do.

## How it works

The repository holds only our changes, not Chromium itself.

| Path | What it is |
| --- | --- |
| `chromium-version.txt` | The Chromium release we build |
| `patches/` | Our changes, applied in order |
| `icons/` | Our icons, and the script that draws them |
| `args.gn` | Build settings |
| `scripts/check_release.py` | Checks in a minute whether our changes fit the newest Chromium |
| `scripts/prepare.sh` | Downloads Chromium and applies the patches and icons |
| `scripts/build.sh` | Builds a test APK |
| `scripts/compile_share.sh`, `scripts/next_part.py`, `scripts/list_objects.py` | Compile one share of the files, for a build on many machines |
| `scripts/finish.sh` | Builds the APK from all shares |
| `scripts/check_codecs.py` | Proves that a built app has no H.264 or AAC codec |
| `scripts/check_google.py` | Finds Google addresses, and Java code with connections of its own, that `docs/google-addresses.md` doesn't explain |
| `scripts/configure.sh`, `scripts/environment.sh` | Settings both of these use |
| `scripts/compressed_disk.sh` | Makes room for the build on a small disk |
| `safe_browsing/` | Texts about dangerous sites |
| `docs/help.md` | The page behind "Help" in the menu |
| `updater/` | The app's own updater, with a test app |
| `scripts/release.py`, `scripts/sign.sh`, `scripts/publish.sh` | The steps of a release |
| `tools/signing-key.html` | Creates and checks the signing key, without a network |
| `.github/workflows/release.yml` | Follows new Chromium versions |
| `.github/workflows/fast-build.yml` | Builds the app: small changes on one machine, everything on 16, started by hand |
| `.github/workflows/compare.yml` | Builds a release again from nothing and compares the two |

## Build

You need x86-64 Ubuntu 24.04 with at least 16 GB of memory and 70 GB of free disk.

    scripts/prepare.sh ~/drystone-work
    scripts/build.sh ~/drystone-work

This makes a test app. It has the id `io.github.rdrc1.drystone.test` and Chromium's public test key,
never turns into the real app and does not receive updates.

## Patches

1. **Use the phone's password manager.** Chromium can hand logins and passkeys to
   Android, but it is off by default and refuses when the manager is Google's. This
   turns it on for every manager. Google Password Manager also has to approve the
   browser before it answers passkey requests.
2. **Name the app Drystone.**
3. **Leave out headset code.** Chromium's APK always contains about 20 MB of libraries for
   Android headsets. AR on phones stays. The app is not meant to run on a headset.
4. **Leave out rare menu languages.** The menus come in 51 languages instead of 81, and in
   English for all others. Web pages are not affected.
5. **Start without Google.** There are no welcome screens, no Google sign-in, no news feed and
   no suggested sites, and site icons are not requested from Google. DuckDuckGo is the search
   engine, and suggestions while typing are off. Both can be changed in the settings.
6. **Stop other Google functions.** Gemini, promotion cards, the Google services page and
   Google's terms are gone. The browser no longer asks Google for the time, for signed-in
   accounts, for a video protection key at every start, or for lists that only serve Google
   functions. Security data from Google stays on: revoked certificates, phishing and abusive
   ads. The check for leaked passwords is off, because it needs a key from Google. Drystone
   doesn't translate pages, because that sends their text to Google.
7. **Say Drystone in every language.** The texts of the app use its own name. Credits to the
   Chromium project stay.
8. **Play H.264 and AAC with the phone's decoders.** Both formats are covered by patents, so
   the app has no codec of its own for them. Chromium expects FFmpeg to decode AAC, so this
   adds what was missing: `.aac` files, sounds that web pages decode themselves, and the exact
   start and end of a sound. `patches/ffmpeg/` lets FFmpeg find the packets in `.aac` files.
9. **No check for dangerous sites through Google.** Chromium's check only works in Google's own
   Chrome, yet the safety check said that it was on. Google also no longer hears the address of a
   suspicious page, or of a page where you type a password saved for another site.
10. **Put the address bar at the bottom.** It is easier to reach there. The start page, the tab
   overview, typing an address and searching in a page still have it at the top, as in Chrome.
   The settings and a long press on the bar move it.
11. **Send no page data to Google.** Chromium describes every form on a page to Google's autofill
   service, also on sign-in pages. The phone recognises the fields without it. The setting that
   sends visited addresses to Google stays off and has no switch, and pages are never preloaded
   through Google's servers.
12. **Update itself.** Connects `updater/` to the browser (patch 0020).
13. **Warn about dangerous sites** from a public list, on the phone (patch 0022).

## Updates

The finished app looks for a new release in this repository every six hours, downloads it over
Wi-Fi and installs it while nobody uses the phone. On Android 12 and newer this needs one
permission, once; on older versions Android asks each time. Android refuses every update that is
not signed with the same key or is older than the installed version. The code is in `updater/`.

**Update when I close Drystone** in Settings > About Drystone > Updates installs a downloaded update
as soon as the app is swiped away. It is off at first and needs Android 12 or newer.

After "Update now", Android 17 opens the app again. Older versions don't, so a notification leads
back to the open tabs.

A workflow looks for new stable Chromium versions every four hours, then builds, signs, tests and
publishes them. [docs/releasing.md](docs/releasing.md) has the details.

## Dangerous sites

Drystone compares each page with about 1.2 million dangerous sites from four public lists, on the
phone. No address leaves the phone for this. The warning is Chromium's red page, and you can go on
if you are sure. The app looks every three hours for a small file with new sites (a few KB) and a
large one that changes once a day (5 MB). With a data limit, it fetches the large one once a week.

This is a basic protection that misses most new sites. Of 131 phishing hosts that appeared in the
feed of OpenPhish in the night to 26 December 2026, the lists of the evening before knew 21%.
Whoever controls this repository controls the lists, as with the app itself.
[safe_browsing/about-the-list.md](safe_browsing/about-the-list.md) says where they come from.

## Privacy and terms

[Privacy policy](PRIVACY.md) and [terms of use](TERMS.md).

## Licence

[BSD 3-Clause](LICENSE), like Chromium. Chromium itself also contains code under other
licences, which the finished app lists on its `chrome://credits` page.
