# Releases

## What happens

`release.yml` runs every four hours.

1. **Plan.** `scripts/release.py plan` compares the newest stable Chromium and our own changes
   with the last release. Versions that Google serves to less than 5% of phones do not count: they
   can lack fixes that the current one has. If the patches do not fit the new version, everything
   stops here.
2. **Build.** One machine continues from the last release and redoes only what changed. If that is
   too much, 16 machines share it, and one joins the result. Without a last build, they compile
   everything. See
   "Continuing from the last build". `scripts/check_codecs.py` stops the
   release if the app contains FFmpeg's H.264 or AAC decoders or OpenH264.
   `scripts/check_google.py` stops it if the lock against requests to Google is missing. If the app
   only contains new addresses of Google, or new Java code with a connection of its own, the release
   goes on, and an issue asks what they are for.
3. **Sign.** The only job of a release that can read the key. It compiles nothing and runs only our own scripts
   and Android's tools. The app id and the version code are checked before the key is there, and
   afterwards that the signature matches `signing-certificate.pem`.
4. **Test.** The last release is installed in an emulator, updated to the new one and started. Then
   the updater of the new version has to find the newest release. A version with a broken updater
   could never be replaced on any phone.
5. **Publish.** The files must have the checksums that the signing job reported, and the right
   signature. Then come a tag, a release, and the new version number on `main`.

If a step fails, an issue with the label `release-failed` opens. Each release is tried twice, and
then once a day. GitHub stops the schedule when the repository had no commit for 60 days, so do not
leave such issues lying around.

Tags are the Chromium version, plus `-1`, `-2` and so on for further releases of the same version.
Version codes are Chromium's, with this number in the last two digits, so they always rise.

Only changes to the app itself start a release: the files that `SOURCES` in `scripts/release.py`
names. A change in `scripts/` alone waits for the next release. If it closes a security hole, change
one of those files with it.

## Continuing from the last build

Chromium's build keeps everything it made in one output folder and redoes only what changed. Each
release therefore keeps its folder, packed to 3 GB, in GitHub's cache. The next one downloads Chromium
as always, compares the checksum of every source file with those of the last build
(`scripts/reuse.py`), and marks the changed ones. A small change then takes one machine about 25 minutes
instead of almost four hours. A new Chromium version of the same series takes 16 machines longer.

A kept folder becomes part of what gets signed, so:

- **Who can write it.** Only runs on `main` can save to the part of the cache that releases read.
  GitHub keeps what pull requests and other branches save apart.
- **How a release knows it is the right one.** The job that publishes a release writes the folder's
  name and SHA-256 checksum to `last-build.txt`, in the commit that gets the tag. So only the folder of
  a release that was signed, tested and published counts, and changing that file takes the right to
  change `main`. Any other content is refused, and so is any other form of that line.
- **What happens if it is missing, damaged or different.** The build starts from nothing. If the folder
  is the right one but the build fails with it, the release fails, and its second attempt starts from
  nothing. GitHub deletes a folder that nobody read for seven days.
- **What still gets checked.** Everything after the build is the same: codecs, addresses, signature,
  update and start in an emulator.
- **The comparison.** After each release that continued from another, `compare.yml` builds the same
  commit from nothing on fresh machines. Both apps must be the same, byte for byte. The checksum of the
  released one comes from the job that signs it, not from the machine that built it.
- **No answer counts as no.** The next release continues from this one only if the comparison
  succeeded. While it still runs, or if it failed or never started, the next release is built from
  nothing. That one needs no comparison, so the one after it can continue again.
- **If the two differ,** an issue with the label `build-differs` opens, and all releases are built from
  nothing until somebody closes it. Follow "A bad release" below first, because phones still get it.

The comparison ends about four hours after the release. If a machine is broken into while it builds a
release, that release is lost in either way of building. With a kept folder, the next ones would be
too, and the comparison is what finds it.

Google's speed profile changes with almost every version, and every file for the phone is compiled with
it. Releases of one series, such as 159.0.8154, keep the profile of the first one
(`speed-profile.txt`), otherwise more than half of all files would be compiled again.

## A bad release

It cannot be taken back, because Android does not install older versions. The updater runs in a
process of its own and without the browser's native code, so it usually still works when the browser
crashes at the start. Only Chromium's Application class also runs there.

1. **Do not delete the release.** Phones that have it need a higher version code, and GitHub never
   allows its tag again. `releases.txt` remembers all versions, so do not shorten that file either.
2. Mark the last good release as latest: `gh release edit <tag> --latest`. Phones that do not have the
   bad one yet will not get it.
3. Merge the fix. The next run releases it with a higher version code.

## The signing key

Create it with `tools/signing-key.html`, opened from a local file. The key exists in two places:
in the `release` environment of this repository, as the secrets `SIGNING_KEY` and
`SIGNING_KEY_PASSWORD`, and in an encrypted file of which the owner keeps two offline copies, apart
from its password. Only the certificate is public.

`SIGNING_KEY` is the value from the page's button. The whole text of the key file works too. To find
out whether both secrets are right, start `check-key.yml` by hand ("Check the signing key" under
Actions). It names what is wrong and never shows the values.

Settings this relies on:

- Environment `release`: deployment branch `main` only, administrators may not bypass. Set this
  before the secrets, and never store them as secrets of the whole repository: a workflow on any
  branch could read those.
- Rule for `main`: no force pushes, no deletion.
- Releases are immutable.

**If all copies are lost,** installed apps can never be updated again. The only way is a new key
with a new app id, which everybody has to install by hand, without their old data.

**If the key is stolen,** delete the secrets first and check the account and `main`. A thief can sign
updates, but phones only take them from the releases of this repository or from a person who installs
them by hand. Then change to a new key while the old one still exists: `apksigner rotate` makes a
proof, signed with the old key, that Android 9 and newer can accept (`apksigner sign` uses it only
from Android 13 on, unless told otherwise with `--rotation-min-sdk-version 28`). Take away the old
key's right to roll back in that proof. This has not been tried yet. Google's list of browsers for passkeys needs the new
certificate too.

## What an attacker can do

| Who has control of | Can | Cannot |
| --- | --- | --- |
| The network | Delay updates | Change them |
| Releases on GitHub, without the key | Offer broken updates, or none | Get one installed: the signature is missing |
| An old, signed APK | Offer it as new | Get it installed: Android refuses lower version codes |
| Compile machines | Put code into that build | Read the key |
| `main`, or an administrator's GitHub account | Release anything | |

The last line is the one that matters. Whoever can change `main` can change what gets signed, so
the owner's GitHub account needs a passkey or another second factor. Changes there are visible to
everyone. Phones warn when nothing was installed for 35 days, whatever the releases page announces.
