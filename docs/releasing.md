# Releases

## Process

`release.yml` is scheduled every four hours. GitHub can delay or skip scheduled runs, so in practice it
runs several times a day.

1. **Plan.** `scripts/release.py plan` compares the newest stable Chromium and the changes in this
   repository with the last release. Versions that Google serves to less than 5% of phones are ignored,
   because they can lack fixes that the current version has. If a patch does not fit the new version, the
   process stops.
2. **Build.** One machine continues from the output of the last release and rebuilds what changed. If that
   is too much, 16 machines share the work and one more links the result. Without a usable previous build,
   they compile everything. See [Incremental builds](#incremental-builds). `scripts/check_codecs.py` stops
   the release if the app contains FFmpeg's H.264 or AAC decoders or OpenH264. `scripts/check_google.py`
   stops it if the block on requests to Google is missing. If the app only contains new Google addresses,
   or new Java code with connections of its own, the release continues and an issue is opened to have them
   reviewed.
3. **Sign.** This is the only job of a release that can read the signing key. It compiles nothing and runs
   only scripts from this repository and Android's tools. The app ID and the version code are checked before
   the key becomes available, and the signature is compared with `signing-certificate.pem` afterwards.
4. **Test.** The previous release is installed in an emulator, updated to the new one and started. The
   updater of the new version must then find the newest release, because a version with a broken updater
   could not be replaced.
5. **Publish.** The files must match the checksums reported by the signing job and carry the right
   signature. The workflow then creates the tag and the release, and updates the version number on `main`.

If a step fails, an issue with the label `release-failed` is opened. Each release is attempted twice, then
once a day. GitHub disables scheduled workflows after 60 days without activity in the repository, so these
issues should be resolved promptly.

Tags are the Chromium version, followed by `-1`, `-2` and so on for further releases based on the same
version. Version codes are Chromium's, with this number in the last two digits, so they always increase.

Only changes to the app itself start a release, which means the files listed as `SOURCES` in
`scripts/release.py`. A change in `scripts/` alone is included in the next release. If such a change fixes a
security vulnerability, change one of the listed files as well.

## Incremental builds

Chromium's build keeps its results in an output folder and rebuilds only what changed. Each release saves
this folder, packed to about 3 GB, in GitHub's cache. The next release downloads Chromium as usual, compares
the checksum of every source file with those of the previous build (`scripts/reuse.py`) and marks the files
that changed. A small change then takes one machine about 25 minutes instead of almost four hours. A new
Chromium version of the same series takes 16 machines longer.

The saved folder becomes part of what is signed, so the following rules apply:

- **Write access.** Only runs on `main` can save to the part of the cache that releases read. GitHub keeps
  the caches of pull requests and other branches separate.
- **Verification.** The job that publishes a release records the name and SHA-256 checksum of the folder in
  `last-build.txt`, in the tagged commit. Only the folder of a release that was signed, tested and
  published is accepted. Any other content is rejected.
- **Fallback.** If the folder is missing, damaged or different, everything is built from scratch. If the
  build fails with a valid folder, the release fails and its second attempt starts from scratch. GitHub
  deletes folders that have not been read for seven days.
- **Checks.** Everything after the build is the same: codecs, addresses, signature, and the update and start
  in an emulator.
- **Comparison.** After each incremental release, `compare.yml` builds the same commit from scratch on other
  machines. Both apps must be identical, byte for byte. The checksum of the released app comes from the job
  that signs it, not from the machine that built it.
- **Confirmation required.** The next release continues from this one only if the comparison succeeded. If it
  is still running, failed or never started, the next release is built from scratch. Such a release needs no
  comparison, so the following one can be incremental again.
- **Differences.** If the two apps differ, an issue with the label `build-differs` is opened, and all releases
  are built from scratch until it is closed. First follow
  [Replacing a faulty release](#replacing-a-faulty-release), because phones still receive that release.

The comparison finishes about four hours after the release. A machine that is compromised during a build
affects that release with either method. With a saved folder it could also affect later releases, which the
comparison is meant to detect.

Google's speed profile changes with almost every version, and every file for the phone is compiled with it.
Releases of one series, such as 159.0.8154, therefore keep the profile of the first one
(`speed-profile.txt`). Otherwise more than half of all files would have to be compiled again.

## Replacing a faulty release

A release cannot be withdrawn from phones that have installed it, because Android does not install older
versions. The updater runs in a separate process without the browser's native code, so it usually still
works when the browser crashes at startup. Only Chromium's `Application` class also runs there.

1. **Do not delete the release.** Phones that have it need a higher version code, and GitHub never allows
   its tag to be used again. `releases.txt` records all versions, so it must not be shortened either.
2. Mark the last good release as the latest: `gh release edit <tag> --latest`. Phones that do not have the
   faulty release will then not receive it.
3. Merge the fix. The next run publishes it with a higher version code.

## Signing key

The key is created with `tools/signing-key.html`, opened from a local file. It is stored in the `release`
environment of this repository, as the secrets `SIGNING_KEY` and `SIGNING_KEY_PASSWORD`, and in encrypted
offline backups that are kept apart from the password. Only the certificate is public.

`SIGNING_KEY` is the value copied with the button on the page, or the complete text of the key file. To
verify both secrets, start the workflow "Check the signing key" (`check-key.yml`) manually. It reports
what is wrong without showing the values.

The process relies on these settings:

- Environment `release`: deployments only from the branch `main`, and administrators cannot bypass this
  rule. It must be set up before the secrets are added. Secrets of the whole repository are not suitable,
  because workflows on any branch can read them.
- Branch `main`: no force pushes and no deletion.
- Releases are immutable.

**If all copies of the key are lost,** installed apps can no longer be updated. A new key requires a new app
ID, and users have to install that app manually, without their existing data.

**If the key is stolen,** delete the secrets first, then check the account and `main`. Someone with the key can
sign updates, but phones accept them only from the releases of this repository or when installed manually.
Then switch to a new key while the old one still exists: `apksigner rotate` creates a proof signed with the
old key, which Android 9 and later can accept. `apksigner sign` uses it only from Android 13 on, unless
`--rotation-min-sdk-version 28` is set. Remove the old key's rollback capability in that proof. This
procedure has not been tested. The new certificate also has to be registered with Google for passkeys.

## Security model

| Control over | Allows | Does not allow |
| --- | --- | --- |
| The network | Delaying updates | Changing them |
| Releases on GitHub, without the key | Offering broken updates, or none | Installing them: the signature is missing |
| An old, signed APK | Offering it as new | Installing it: Android rejects lower version codes |
| The machines that compile | Adding code to that build | Reading the key |
| `main`, or an administrator's GitHub account | Releasing anything | |

Anyone who can change `main` can change what is signed. Administrator accounts therefore need a passkey or
another second factor, and all changes to `main` are public. The app warns the user when no update has been
installed for 35 days, regardless of what the release page announces.
