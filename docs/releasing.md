# Releases

## What happens

`release.yml` runs every four hours.

1. **Plan.** `scripts/release.py plan` compares the newest stable Chromium and our own changes
   with the last release. If the patches do not fit the new version, everything stops here.
2. **Build.** 16 machines compile, one joins the result. `scripts/check_codecs.py` stops the
   release if the app contains FFmpeg's H.264 or AAC decoders or OpenH264.
3. **Sign.** The only job that can read the key. It compiles nothing and runs no third-party code
   except Android's own tools. It checks the app id, the version code and that the result matches
   `signing-certificate.pem`.
4. **Test.** The last release is installed in an emulator, updated to the new one and started.
5. **Publish.** A tag, a release with its files, and the new version number on `main`.

If a step fails, nothing is published and an issue with the label `release-failed` opens. Each
release is tried twice.

Tags are the Chromium version, plus `-1`, `-2` and so on for further releases of the same version.
Version codes are Chromium's, with this number in the last two digits, so they always rise.

A bad release cannot be taken back, because Android does not install older versions. The way out is
a new release with the fix. The updater runs in a process of its own, so it still works when the
browser crashes at the start.

## The signing key

Create it with `tools/signing-key.html`, opened from a local file. The key exists in two places:
in the `release` environment of this repository, as the secrets `SIGNING_KEY` and
`SIGNING_KEY_PASSWORD`, and in one encrypted file that the owner keeps offline, apart from its
password. Only the certificate is public.

Settings this relies on:

- Environment `release`: deployment branch `main` only, administrators may not bypass.
- Rule for `main`: no force pushes, no deletion.
- Releases are immutable.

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
everyone, and phones notice on their own when no update has come for 35 days.
